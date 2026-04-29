"""
Nightly data-retention cleanup job.

Deletes telemetry rows older than the configured retention windows to prevent
unbounded disk growth. Designed to run at 03:00 UTC via APScheduler.

Retention periods are controlled by environment variables:
  - ``LOG_RETENTION_DAYS``     (default 90)
  - ``METRIC_RETENTION_DAYS``  (default 90)
  - ``ANOMALY_RETENTION_DAYS`` (default 180)
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete

from app.config import settings
from app.database import AsyncSessionLocal
from app.models.observability import AnomalyEvent, LogEntry, MetricWindow

logger = logging.getLogger(__name__)

_CLASS = "RetentionCleaner"


async def run_retention_cleanup() -> None:
    """Delete telemetry rows that have exceeded their configured retention period.

    Removes:
      - :class:`LogEntry` rows older than ``log_retention_days``.
      - :class:`MetricWindow` rows older than ``metric_retention_days``.
      - Non-escalated :class:`AnomalyEvent` rows older than ``anomaly_retention_days``.
        Escalated anomalies are retained because they are referenced by incidents.

    Side effects:
      - Commits a single transaction after all deletes; rolled back automatically
        on any exception (session context manager behaviour).
    """
    async with AsyncSessionLocal() as db:
        now = datetime.now(timezone.utc)
        log_cutoff = now - timedelta(days=settings.log_retention_days)
        metric_cutoff = now - timedelta(days=settings.metric_retention_days)
        anomaly_cutoff = now - timedelta(days=settings.anomaly_retention_days)

        logger.info(
            "%s - run_retention_cleanup : message : starting cleanup — cutoffs: logs=%s metrics=%s anomalies=%s",
            _CLASS, log_cutoff.date(), metric_cutoff.date(), anomaly_cutoff.date(),
        )

        log_result = await db.execute(
            delete(LogEntry).where(LogEntry.timestamp < log_cutoff)
        )
        metric_result = await db.execute(
            delete(MetricWindow).where(MetricWindow.window_start < metric_cutoff)
        )
        anomaly_result = await db.execute(
            delete(AnomalyEvent).where(
                AnomalyEvent.detected_at < anomaly_cutoff,
                AnomalyEvent.escalated == False,  # noqa: E712
            )
        )

        await db.commit()

        logger.info(
            "%s - run_retention_cleanup : message : cleanup complete — deleted %d logs, %d metric windows, %d anomalies",
            _CLASS,
            log_result.rowcount,
            metric_result.rowcount,
            anomaly_result.rowcount,
        )
