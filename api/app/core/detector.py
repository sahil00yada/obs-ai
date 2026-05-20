"""
Z-score anomaly detection engine.

Runs on a fixed interval (default 30s). For each service, aggregates the recent
metric_windows into 5-minute buckets, computes z-score against the Redis-cached
(or DB-fallback) baseline, and emits anomaly events when the threshold is breached
for the required consecutive window count.
"""
from __future__ import annotations

import json
import logging
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Optional

import numpy as np
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import AsyncSessionLocal, get_redis
from app.models.observability import (
    AnomalyEvent, Baseline, Incident,
    IncidentCause, IncidentSeverity, IncidentStatus, MetricWindow,
)
from app.models.service import Service, ServiceSensitivity

logger = logging.getLogger(__name__)

_CLASS = "AnomalyDetector"

SENSITIVITY_THRESHOLDS = {
    ServiceSensitivity.LOW: settings.zscore_threshold_low,
    ServiceSensitivity.MEDIUM: settings.zscore_threshold_medium,
    ServiceSensitivity.HIGH: settings.zscore_threshold_high,
}
SENSITIVITY_WINDOWS = {
    ServiceSensitivity.LOW: 2,
    ServiceSensitivity.MEDIUM: 3,
    ServiceSensitivity.HIGH: 2,
}


async def _get_baseline(
    service_id: object,
    metric_name: str,
    ts: datetime,
    db: AsyncSession,
) -> Optional[Baseline]:
    """Fetch a baseline from Redis cache, falling back to the database.

    Args:
        service_id: UUID of the service whose baseline is needed.
        metric_name: Name of the metric (e.g. ``"error_rate"``).
        ts: Timestamp used to derive the weekday/hour/minute-bucket key.
        db: Active async database session used for the DB fallback.

    Returns:
        A :class:`Baseline` instance, or ``None`` when no baseline exists yet.
    """
    redis = get_redis()
    cache_key = f"baseline:{service_id}:{metric_name}:{ts.weekday()}:{ts.hour}:{(ts.minute // 5) * 5}"
    if redis:
        cached = await redis.get(cache_key)
        if cached:
            data = json.loads(cached)
            b = Baseline.__new__(Baseline)
            b.p50 = data["p50"]
            b.std_dev = data["std_dev"] or 1.0
            return b

    result = await db.execute(
        select(Baseline).where(
            Baseline.service_id == service_id,
            Baseline.metric_name == metric_name,
            Baseline.weekday == ts.weekday(),
            Baseline.hour == ts.hour,
            Baseline.minute_bucket == (ts.minute // 5) * 5,
        )
    )
    baseline = result.scalar_one_or_none()
    if baseline and redis:
        await redis.setex(
            cache_key, 300,
            json.dumps({"p50": baseline.p50, "std_dev": baseline.std_dev}),
        )
    return baseline


async def run_detection_cycle() -> None:
    """Entry point called by APScheduler every 30 s.

    Opens its own database session so scheduler failures are isolated from the
    API process. Any unhandled exception is logged and swallowed so the
    scheduler does not stop retrying.
    """
    async with AsyncSessionLocal() as db:
        try:
            await _detect(db)
        except Exception as exc:
            logger.error(
                "%s - run_detection_cycle : message : detection cycle failed, reason : %s",
                _CLASS, exc, exc_info=True,
            )


async def _detect(db: AsyncSession) -> None:
    """Iterate every service, compute z-scores, and escalate confirmed anomalies.

    Args:
        db: Active async database session shared across the full detection sweep.
    """
    now = datetime.now(timezone.utc)
    window_start = now - timedelta(seconds=settings.detection_interval_seconds * 3)

    services_r = await db.execute(select(Service))
    services = services_r.scalars().all()

    for service in services:
        threshold = SENSITIVITY_THRESHOLDS[service.sensitivity]
        required_windows = SENSITIVITY_WINDOWS[service.sensitivity]

        windows_r = await db.execute(
            select(MetricWindow)
            .where(
                MetricWindow.service_id == service.id,
                MetricWindow.window_start >= window_start,
            )
            .order_by(MetricWindow.window_start)
        )
        windows = windows_r.scalars().all()
        if not windows:
            await _check_nodata(service, now, db)
            continue

        # Auto-resolve any open NO_DATA incident now that data is flowing
        nodata_r = await db.execute(
            select(Incident).where(
                Incident.service_id == service.id,
                Incident.status == IncidentStatus.OPEN,
                Incident.cause == IncidentCause.NO_DATA,
            )
        )
        nodata_incident = nodata_r.scalars().first()
        if nodata_incident:
            nodata_incident.status = IncidentStatus.RESOLVED
            nodata_incident.resolved_at = datetime.now(timezone.utc)
            nodata_incident.llm_summary += " [Auto-resolved: telemetry resumed.]"

        by_metric: dict = defaultdict(list)
        for w in windows:
            by_metric[w.metric_name].append(w)

        for metric_name, metric_windows in by_metric.items():
            z_scores = []
            for w in metric_windows[-required_windows:]:
                baseline = await _get_baseline(service.id, metric_name, w.window_start, db)
                if not baseline or baseline.std_dev == 0:
                    continue
                z = (w.p50 - baseline.p50) / baseline.std_dev
                z_scores.append((z, w))

            if len(z_scores) < required_windows:
                continue

            if all(abs(z) > threshold for z, _ in z_scores):
                peak_z, peak_window = max(z_scores, key=lambda x: abs(x[0]))
                baseline = await _get_baseline(service.id, metric_name, peak_window.window_start, db)
                if not baseline:
                    continue

                recent_r = await db.execute(
                    select(AnomalyEvent).where(
                        AnomalyEvent.service_id == service.id,
                        AnomalyEvent.metric_name == metric_name,
                        AnomalyEvent.detected_at >= now - timedelta(minutes=15),
                        AnomalyEvent.resolved_at.is_(None),
                    )
                )
                if recent_r.scalar_one_or_none():
                    continue

                logger.info(
                    "%s - _detect : message : anomaly confirmed for service_id : %s, metric : %s, z=%.2f",
                    _CLASS, service.id, metric_name, peak_z,
                )
                anomaly = AnomalyEvent(
                    service_id=service.id,
                    metric_name=metric_name,
                    z_score=round(peak_z, 3),
                    observed_value=peak_window.p50,
                    expected_value=baseline.p50,
                )
                db.add(anomaly)
                await db.flush()

                await _escalate(anomaly, service, db)

    await db.commit()


async def _check_nodata(service: Service, now: datetime, db: AsyncSession) -> None:
    """Open a P2 NoData incident when a previously-active service has gone silent.

    A service is considered silent when it has not sent any telemetry for longer
    than ``settings.nodata_silence_minutes``. Only one open NoData incident is
    created per service at a time — duplicates are suppressed.

    Args:
        service: The service that produced no metric windows in the last sweep.
        now: Current UTC timestamp used to compute the silence duration.
        db: Active async database session.
    """
    if not service.last_seen_at:
        return

    silence = now - service.last_seen_at
    if silence.total_seconds() < settings.nodata_silence_minutes * 60:
        return

    existing_r = await db.execute(
        select(Incident).where(
            Incident.service_id == service.id,
            Incident.status == IncidentStatus.OPEN,
            Incident.cause == IncidentCause.NO_DATA,
        )
    )
    if existing_r.scalar_one_or_none():
        return

    minutes_silent = int(silence.total_seconds() / 60)
    incident = Incident(
        service_id=service.id,
        status=IncidentStatus.OPEN,
        severity=IncidentSeverity.P2,
        cause=IncidentCause.NO_DATA,
        llm_summary=(
            f"No telemetry received from '{service.name}' for {minutes_silent} minutes. "
            "Service may be down, misconfigured, or the OTel SDK may have crashed."
        ),
    )
    db.add(incident)
    await db.flush()

    logger.warning(
        "%s - _check_nodata : message : NoData incident opened for service_id : %s, silent for %d min",
        _CLASS, service.id, minutes_silent,
    )

    import asyncio
    asyncio.create_task(_notify_nodata(incident, service))


async def _notify_nodata(incident: Incident, service: Service) -> None:
    """Fire-and-forget Slack notification for a NoData incident.

    Args:
        incident: The newly created NoData incident.
        service: The service that went silent.
    """
    try:
        from app.services.slack import send_incident_alert
        await send_incident_alert(incident, service, {
            "summary": incident.llm_summary,
            "ranked_causes": [],
        })
    except Exception as exc:
        logger.error(
            "%s - _notify_nodata : message : Slack alert failed, reason : %s for service_id : %s",
            _CLASS, exc, service.id,
        )


async def _escalate(anomaly: AnomalyEvent, service: Service, db: AsyncSession) -> None:
    """Create an Incident from a confirmed AnomalyEvent and queue background enrichment.

    Skips escalation silently when the service is inside an active maintenance
    window. Severity is mapped directly from the peak z-score.

    Args:
        anomaly: The confirmed anomaly that triggered escalation.
        service: The service that owns the anomaly.
        db: Active async database session.
    """
    import asyncio

    from app.core.maintenance import is_in_maintenance

    if await is_in_maintenance(service.id, service.org_id, db):
        logger.info(
            "%s - _escalate : message : escalation suppressed by maintenance window for service_id : %s",
            _CLASS, service.id,
        )
        return

    z = abs(anomaly.z_score)
    if z > 5.0:
        severity = IncidentSeverity.P1
    elif z > 4.0:
        severity = IncidentSeverity.P2
    elif z > 3.0:
        severity = IncidentSeverity.P3
    else:
        severity = IncidentSeverity.P4

    incident = Incident(
        service_id=service.id,
        anomaly_event_id=anomaly.id,
        status=IncidentStatus.OPEN,
        severity=severity,
        cause=IncidentCause.ANOMALY,
    )
    db.add(incident)
    await db.flush()

    anomaly.escalated = True
    anomaly.incident_id = incident.id

    logger.info(
        "%s - _escalate : message : incident created, severity=%s for service_id : %s, incident_id : %s",
        _CLASS, severity.value, service.id, incident.id,
    )

    asyncio.create_task(_enrich_incident(incident.id, anomaly.id, service))


async def _enrich_incident(incident_id: object, anomaly_id: object, service: Service) -> None:
    """Background task: correlate signals, call the LLM, and persist the RCA result.

    Runs in a fresh database session so it does not share the detection cycle's
    transaction. On failure the error is logged and the incident remains open
    with its initial summary so on-call engineers are still notified.

    Args:
        incident_id: Primary key of the incident to enrich.
        anomaly_id: Primary key of the triggering anomaly event.
        service: The service that owns the incident (passed to avoid a re-fetch).
    """
    from app.core.correlator import build_context_packet
    from app.core.llm import generate_root_cause
    from app.core.rag import embed_text
    from app.services.slack import send_incident_alert

    async with AsyncSessionLocal() as db:
        try:
            anomaly_r = await db.execute(select(AnomalyEvent).where(AnomalyEvent.id == anomaly_id))
            anomaly = anomaly_r.scalar_one_or_none()
            incident_r = await db.execute(select(Incident).where(Incident.id == incident_id))
            incident = incident_r.scalar_one_or_none()
            if not anomaly or not incident:
                return

            context = await build_context_packet(anomaly, service, db)
            llm_result = await generate_root_cause(context)

            incident.llm_summary = llm_result.get("summary")
            incident.ranked_causes = llm_result.get("ranked_causes", [])
            incident.correlated_signals = context.get("correlated_signals", [])
            incident.code_context = {
                "deploy_events": context.get("deploy_events", []),
                "similar_incidents": context.get("similar_incidents", []),
            }

            text_to_embed = f"{incident.llm_summary} {anomaly.metric_name} {service.name}"
            incident.embedding = await embed_text(text_to_embed)

            await db.commit()
            await send_incident_alert(incident, service, llm_result)

            logger.info(
                "%s - _enrich_incident : message : RCA complete for incident_id : %s",
                _CLASS, incident_id,
            )
        except Exception as exc:
            logger.error(
                "%s - _enrich_incident : message : enrichment failed, reason : %s for incident_id : %s",
                _CLASS, exc, incident_id, exc_info=True,
            )
