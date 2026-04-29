"""
Baseline computation service.

1. Nightly batch: recomputes seasonal p50/p95/std_dev from 28 days of metric_windows.
2. Real-time EMA update: adjusts baseline on engineer feedback (DISMISSED speeds up
   adaptation more than CONFIRMED).
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone, timedelta
from typing import TYPE_CHECKING

import numpy as np
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, delete

from app.models.observability import Baseline, MetricWindow, FeedbackAction, Incident
from app.models.service import Service

if TYPE_CHECKING:
    pass

logger = logging.getLogger(__name__)

# EMA learning rates per PDF spec
ALPHA_CONFIRMED = 0.05   # slow — one confirm barely moves the baseline
ALPHA_DISMISSED = 0.15   # fast — false positives corrected quicker
MAX_EMA_CHANGE = 0.40    # cap: single event can't shift p50 by more than 40%


async def run_nightly_baseline_batch(db: AsyncSession) -> None:
    """Recompute seasonal baselines for every service from last 28 days of windows."""
    logger.info("Starting nightly baseline batch")
    cutoff = datetime.now(timezone.utc) - timedelta(days=28)

    result = await db.execute(select(Service.id))
    service_ids = [row[0] for row in result.fetchall()]

    updated = 0
    for service_id in service_ids:
        windows_r = await db.execute(
            select(MetricWindow)
            .where(MetricWindow.service_id == service_id, MetricWindow.window_start >= cutoff)
        )
        windows = windows_r.scalars().all()
        if not windows:
            continue

        # Group by (metric_name, weekday, hour, minute_bucket)
        from collections import defaultdict
        buckets: dict = defaultdict(list)
        for w in windows:
            ts = w.window_start
            bucket_key = (
                w.metric_name,
                ts.weekday(),          # 0=Monday
                ts.hour,
                (ts.minute // 5) * 5,  # 0,5,10,…,55
            )
            buckets[bucket_key].append(w.p50)

        for (metric_name, weekday, hour, minute_bucket), values in buckets.items():
            if len(values) < 3:
                continue
            arr = np.array(values, dtype=float)
            p50 = float(np.percentile(arr, 50))
            p95 = float(np.percentile(arr, 95))
            std_dev = float(np.std(arr)) or 1.0

            # Upsert baseline
            existing_r = await db.execute(
                select(Baseline).where(
                    Baseline.service_id == service_id,
                    Baseline.metric_name == metric_name,
                    Baseline.weekday == weekday,
                    Baseline.hour == hour,
                    Baseline.minute_bucket == minute_bucket,
                )
            )
            existing = existing_r.scalar_one_or_none()
            if existing:
                existing.p50 = p50
                existing.p95 = p95
                existing.std_dev = std_dev
                existing.sample_count = len(values)
                existing.last_updated = datetime.now(timezone.utc)
            else:
                db.add(Baseline(
                    service_id=service_id,
                    metric_name=metric_name,
                    weekday=weekday,
                    hour=hour,
                    minute_bucket=minute_bucket,
                    p50=p50, p95=p95, std_dev=std_dev,
                    sample_count=len(values),
                ))
            updated += 1

    await db.commit()
    logger.info(f"Nightly baseline batch complete — {updated} buckets updated")


async def apply_ema_update(incident: Incident, action: FeedbackAction, db: AsyncSession) -> None:
    """Apply EMA update to baselines for the metric that triggered this incident."""
    from app.models.observability import AnomalyEvent

    # Find the triggering anomaly event
    if not incident.anomaly_event_id:
        return

    anomaly_r = await db.execute(
        select(AnomalyEvent).where(AnomalyEvent.id == incident.anomaly_event_id)
    )
    anomaly = anomaly_r.scalar_one_or_none()
    if not anomaly:
        return

    alpha = ALPHA_DISMISSED if action == FeedbackAction.DISMISSED else ALPHA_CONFIRMED
    observed = anomaly.observed_value
    ts = anomaly.detected_at
    weekday = ts.weekday()
    hour = ts.hour
    minute_bucket = (ts.minute // 5) * 5

    baseline_r = await db.execute(
        select(Baseline).where(
            Baseline.service_id == incident.service_id,
            Baseline.metric_name == anomaly.metric_name,
            Baseline.weekday == weekday,
            Baseline.hour == hour,
            Baseline.minute_bucket == minute_bucket,
        )
    )
    baseline = baseline_r.scalar_one_or_none()
    if not baseline:
        return

    new_p50 = alpha * observed + (1 - alpha) * baseline.p50
    # Cap: can't change by more than 40%
    max_shift = baseline.p50 * MAX_EMA_CHANGE
    new_p50 = max(baseline.p50 - max_shift, min(baseline.p50 + max_shift, new_p50))

    baseline.p50 = new_p50
    baseline.last_updated = datetime.now(timezone.utc)
    # (commit handled by caller)
