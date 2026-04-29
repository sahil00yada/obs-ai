"""
Maintenance-window guard used by the anomaly detection and stream consumer pipelines.

This module is intentionally kept free of any HTTP or API concerns so it can be
imported safely from background jobs without creating cyclic dependencies.
"""
from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.observability import MaintenanceWindow

logger = logging.getLogger(__name__)

_CLASS = "MaintenanceGuard"


async def is_in_maintenance(
    service_id: uuid.UUID,
    org_id: uuid.UUID,
    db: AsyncSession,
) -> bool:
    """Return ``True`` when the current moment falls inside an active maintenance window.

    A window matches when **all** of the following are true:

    - It belongs to the same organisation (``org_id``).
    - ``is_active`` is ``True``.
    - The current UTC time is between ``starts_at`` and ``ends_at`` (inclusive).
    - The window targets this specific service **or** is org-wide (``service_id IS NULL``).

    Org-wide windows suppress alerts for every service in the organisation, making
    it easy to schedule platform-wide maintenance without enumerating every service.

    Args:
        service_id: UUID of the service about to be escalated.
        org_id: UUID of the organisation that owns the service.
        db: Active async database session.

    Returns:
        ``True`` if at least one matching window is active right now, ``False`` otherwise.
    """
    now = datetime.now(timezone.utc)
    result = await db.execute(
        select(MaintenanceWindow).where(
            MaintenanceWindow.org_id == org_id,
            MaintenanceWindow.is_active == True,  # noqa: E712
            MaintenanceWindow.starts_at <= now,
            MaintenanceWindow.ends_at >= now,
            or_(
                MaintenanceWindow.service_id == service_id,
                MaintenanceWindow.service_id.is_(None),
            ),
        ).limit(1)
    )
    matched = result.scalar_one_or_none() is not None
    if matched:
        logger.info(
            "%s - is_in_maintenance : message : active window found for service_id : %s, org_id : %s",
            _CLASS, service_id, org_id,
        )
    return matched
