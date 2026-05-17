"""
Redis Stream consumer.

Reads from obs:ingest stream in batches, writes LogEntry + MetricWindow rows,
and auto-opens/resolves incidents based on span error rates.
"""
from __future__ import annotations

import json
import logging
from collections import defaultdict
from datetime import datetime, timezone
from uuid import UUID

from app.config import settings
from app.database import get_redis, AsyncSessionLocal
from app.models.observability import Incident, IncidentCause, IncidentSeverity, IncidentStatus, LogEntry, MetricWindow
from app.models.service import Service
from sqlalchemy import select

logger = logging.getLogger(__name__)

_CLASS = "StreamConsumer"

CONSUMER_GROUP = "obs-consumer"
CONSUMER_NAME = "worker-1"

# Auto-incident thresholds
ERROR_RATE_THRESHOLD = 0.10   # open incident when >10% of spans are errors
ERROR_RATE_RECOVERY = 0.02    # auto-resolve when error rate drops below 2%
MIN_SPANS_FOR_EVAL = 5        # need at least this many spans before firing


async def ensure_consumer_group() -> None:
    """Create the Redis consumer group for the ingest stream if it does not already exist.

    Called once at application startup. The ``mkstream=True`` flag ensures the
    stream key is created alongside the group so the consumer does not need to
    wait for the first ingest event.
    """
    redis = get_redis()
    if not redis:
        return
    try:
        await redis.xgroup_create(settings.ingest_stream_key, CONSUMER_GROUP, id="0", mkstream=True)
    except Exception as e:
        # BUSYGROUP = group already exists, expected on every restart after first deploy.
        # Swallow silently so OTel doesn't count this as an error span.
        if "BUSYGROUP" not in str(e):
            raise


def _get_attr(attrs: list, key: str):
    for a in attrs:
        if a.get("key") == key:
            v = a.get("value", {})
            return (
                v.get("intValue")
                or v.get("stringValue")
                or v.get("doubleValue")
                or v.get("boolValue")
            )
    return None


def _extract_spans(payload: dict) -> list[dict]:
    """Return flat list of span dicts from an OTel JSON payload."""
    spans = []
    for rs in payload.get("resourceSpans", []):
        for ss in rs.get("scopeSpans", rs.get("instrumentationLibrarySpans", [])):
            for span in ss.get("spans", []):
                attrs = span.get("attributes", [])
                status_code = _get_attr(attrs, "http.status_code") or _get_attr(attrs, "http.response.status_code")
                # OTel span status: 2 = ERROR
                otel_status = span.get("status", {}).get("code", 0)
                spans.append({
                    "status_code": int(status_code) if status_code else None,
                    "is_error": otel_status == 2 or (status_code and int(status_code) >= 500),
                    "duration_ns": int(span.get("endTimeUnixNano", 0)) - int(span.get("startTimeUnixNano", 0)),
                    "name": span.get("name", ""),
                })
    return spans


async def _evaluate_error_rate(db, service_id: UUID, org_id: UUID, spans: list[dict]) -> None:
    """Open or resolve an incident based on the current batch error rate."""
    if len(spans) < MIN_SPANS_FOR_EVAL:
        return

    error_count = sum(1 for s in spans if s["is_error"])
    error_rate = error_count / len(spans)

    # Check for existing open incident on this service (auto-created ones have no anomaly_event_id)
    existing_r = await db.execute(
        select(Incident).where(
            Incident.service_id == service_id,
            Incident.status == IncidentStatus.OPEN,
        )
    )
    open_incident = existing_r.scalar_one_or_none()

    if error_rate >= ERROR_RATE_THRESHOLD and not open_incident:
        from app.core.maintenance import is_in_maintenance
        if await is_in_maintenance(service_id, org_id, db):
            logger.info("Skipping error-rate incident for service %s — in maintenance window", service_id)
            return
        svc_r = await db.execute(select(Service).where(Service.id == service_id))
        svc = svc_r.scalar_one_or_none()
        svc_name = svc.name if svc else str(service_id)

        severity = IncidentSeverity.P1 if error_rate >= 0.5 else IncidentSeverity.P2
        incident = Incident(
            service_id=service_id,
            status=IncidentStatus.OPEN,
            severity=severity,
            cause=IncidentCause.ERROR_RATE,
            llm_summary=(
                f"Auto-detected: {error_count}/{len(spans)} spans ({error_rate:.0%}) returned errors "
                f"in the latest telemetry batch for '{svc_name}'. RCA in progress…"
            ),
        )
        db.add(incident)
        await db.flush()  # get incident.id before commit

        # Fire RCA as background task (non-blocking)
        import asyncio
        asyncio.ensure_future(
            _run_rca_safe(str(incident.id), spans)
        )

        logger.warning(
            "%s - _evaluate_error_rate : message : incident opened, error_rate=%.0f%% for service_id : %s, incident_id : %s",
            _CLASS, error_rate * 100, service_id, incident.id,
        )

    # Auto-resolve intentionally disabled — humans must resolve incidents manually.


async def _run_rca_safe(incident_id: str, spans: list[dict]) -> None:
    """Fire-and-forget wrapper around the RCA analyser.

    Swallows all exceptions so a failing RCA does not propagate into the
    stream consumer's main loop and halt ingestion.

    Args:
        incident_id: String UUID of the incident to analyse.
        spans: Span dicts extracted from the triggering telemetry batch.
    """
    try:
        from app.core.rca_analyzer import run_rca
        await run_rca(incident_id, spans)
    except Exception as exc:
        logger.error(
            "%s - _run_rca_safe : message : RCA failed, reason : %s for incident_id : %s",
            _CLASS, exc, incident_id,
        )


async def run_stream_consumer() -> None:
    """Poll Redis stream and flush to Postgres. Called by APScheduler every 5s."""
    redis = get_redis()
    if not redis:
        return

    try:
        messages = await redis.xreadgroup(
            CONSUMER_GROUP,
            CONSUMER_NAME,
            {settings.ingest_stream_key: ">"},
            count=settings.ingest_batch_size,
            block=2000,
        )
    except Exception as e:
        logger.error(
            "%s - run_stream_consumer : message : Redis stream read failed, reason : %s",
            _CLASS, e,
        )
        return

    if not messages:
        return

    stream_messages = messages[0][1] if messages else []
    if not stream_messages:
        return

    message_ids = []
    log_entries = []
    metric_windows = []
    # Accumulate spans per service for error-rate evaluation
    spans_by_service: dict[tuple, list] = defaultdict(list)

    async with AsyncSessionLocal() as db:
        for msg_id, fields in stream_messages:
            message_ids.append(msg_id)
            try:
                payload = json.loads(fields.get(b"payload", fields.get("payload", "{}")))
                service_id = fields.get(b"service_id", fields.get("service_id", ""))
                org_id = fields.get(b"org_id", fields.get("org_id", ""))
                if isinstance(service_id, bytes):
                    service_id = service_id.decode()
                if isinstance(org_id, bytes):
                    org_id = org_id.decode()

                sid = UUID(service_id)
                oid = UUID(org_id)

                # ── Logs ──────────────────────────────────────────────────────
                for log in payload.get("logs", []):
                    log_entries.append(LogEntry(
                        service_id=sid,
                        org_id=oid,
                        level=log.get("level", "info"),
                        message=log.get("message", ""),
                        timestamp=_parse_ts(log.get("timestamp")),
                        meta=log.get("meta"),
                    ))

                # ── OTel log records ──────────────────────────────────────────
                for rl in payload.get("resourceLogs", []):
                    for sl in rl.get("scopeLogs", rl.get("instrumentationLibraryLogs", [])):
                        for record in sl.get("logRecords", []):
                            body = record.get("body", {}).get("stringValue", "")
                            sev = record.get("severityText", "INFO").lower()
                            log_entries.append(LogEntry(
                                service_id=sid,
                                org_id=oid,
                                level=sev,
                                message=body,
                                timestamp=_parse_ts_nano(record.get("timeUnixNano")),
                                meta=None,
                            ))

                # ── Metrics ───────────────────────────────────────────────────
                for metric in payload.get("metrics", []):
                    metric_windows.append(MetricWindow(
                        service_id=sid,
                        metric_name=metric.get("metric_name", "unknown"),
                        window_start=_parse_ts(metric.get("timestamp")),
                        p50=metric.get("value", 0.0),
                        p95=metric.get("value", 0.0),
                        std_dev=0.0,
                        error_count=0,
                        total_count=1,
                    ))

                # ── OTel metric data points ───────────────────────────────────
                for rm in payload.get("resourceMetrics", []):
                    for sm in rm.get("scopeMetrics", rm.get("instrumentationLibraryMetrics", [])):
                        for m in sm.get("metrics", []):
                            name = m.get("name", "unknown")
                            for gauge in m.get("gauge", {}).get("dataPoints", []):
                                val = gauge.get("asDouble") or gauge.get("asInt") or 0
                                metric_windows.append(MetricWindow(
                                    service_id=sid,
                                    metric_name=name,
                                    window_start=_parse_ts_nano(gauge.get("timeUnixNano")),
                                    p50=float(val), p95=float(val), std_dev=0.0,
                                    error_count=0, total_count=1,
                                ))

                # ── Spans → error rate ────────────────────────────────────────
                batch_spans = _extract_spans(payload)
                if batch_spans:
                    error_spans = [s for s in batch_spans if s["is_error"]]
                    logger.info(
                        "%s - run_stream_consumer : message : spans received total=%d errors=%d for service_id : %s",
                        _CLASS, len(batch_spans), len(error_spans), sid,
                    )
                    spans_by_service[(sid, oid)].extend(batch_spans)
                else:
                    logger.info(
                        "%s - run_stream_consumer : message : no spans in payload for service_id : %s",
                        _CLASS, sid,
                    )

            except Exception as e:
                logger.error(
            "%s - run_stream_consumer : message : failed to process stream message, reason : %s",
            _CLASS, e,
        )

        if log_entries:
            db.add_all(log_entries)
        if metric_windows:
            db.add_all(metric_windows)

        # Evaluate error rate per service
        for (sid, oid), spans in spans_by_service.items():
            try:
                await _evaluate_error_rate(db, sid, oid, spans)
            except Exception as e:
                logger.error(
            "%s - run_stream_consumer : message : error rate eval failed, reason : %s for service_id : %s",
            _CLASS, e, sid,
        )

        await db.commit()

    # Acknowledge all processed messages
    if message_ids and redis:
        await redis.xack(settings.ingest_stream_key, CONSUMER_GROUP, *message_ids)

    logger.info(
        "%s - run_stream_consumer : message : batch flushed — %d logs, %d metric windows, %d span batches",
        _CLASS, len(log_entries), len(metric_windows), len(spans_by_service),
    )


def _parse_ts(ts_str) -> datetime:
    if not ts_str:
        return datetime.now(timezone.utc)
    try:
        return datetime.fromisoformat(str(ts_str).replace("Z", "+00:00"))
    except Exception:
        return datetime.now(timezone.utc)


def _parse_ts_nano(nano: int | str | None) -> datetime:
    if not nano:
        return datetime.now(timezone.utc)
    try:
        return datetime.fromtimestamp(int(nano) / 1e9, tz=timezone.utc)
    except Exception:
        return datetime.now(timezone.utc)
