"""Scheduled lifecycle jobs: soft deletes, buffer expiry, notification cleanup."""
import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import select, delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.service import Vertical, PendingServiceRequest, BufferedEvent, PendingRequestStatus
from app.models.org import Notification, NotificationType
from app.services.notification_service import create_notification

logger = logging.getLogger(__name__)


async def check_soft_deletes(db: AsyncSession) -> None:
    """Hard-delete verticals whose grace period has expired."""
    now = datetime.now(timezone.utc)
    result = await db.execute(
        select(Vertical).where(Vertical.is_deleted == True, Vertical.hard_delete_at <= now)
    )
    verticals = result.scalars().all()
    for v in verticals:
        logger.info("Hard deleting vertical %s (%s)", v.id, v.name)
        await db.delete(v)
    if verticals:
        await db.commit()


async def warn_soft_deletes(db: AsyncSession) -> None:
    """Notify orgs 1 hour before a vertical is hard-deleted."""
    now = datetime.now(timezone.utc)
    soon = now + timedelta(hours=1)
    result = await db.execute(
        select(Vertical).where(
            Vertical.is_deleted == True,
            Vertical.hard_delete_at > now,
            Vertical.hard_delete_at <= soon,
        )
    )
    verticals = result.scalars().all()
    for v in verticals:
        await create_notification(
            db, v.org_id, NotificationType.VERTICAL_DELETING,
            f"'{v.name}' deletes in ~1 hour",
            f"Vertical '{v.name}' will be permanently deleted at {v.hard_delete_at.strftime('%H:%M UTC')}. "
            "Reactivate now to cancel.",
            vertical_id=v.id,
            expires_in_days=1,
        )
    if verticals:
        await db.commit()


async def check_buffer_expiry(db: AsyncSession) -> None:
    """Notify on expiring buffers; drop events for fully expired requests."""
    now = datetime.now(timezone.utc)
    grace_cutoff = now - timedelta(hours=1)

    # Notify requests whose buffer expires within 1 hour (not yet notified)
    expiring = await db.execute(
        select(PendingServiceRequest).where(
            PendingServiceRequest.status == PendingRequestStatus.PENDING,
            PendingServiceRequest.buffer_expires_at <= now + timedelta(hours=1),
            PendingServiceRequest.buffer_expires_at > now,
            PendingServiceRequest.notified_expiry == False,
        )
    )
    for req in expiring.scalars().all():
        await create_notification(
            db, req.org_id, NotificationType.BUFFER_EXPIRING,
            f"Buffer expiring: {req.service_name}",
            f"Buffered data for '{req.service_name}' expires at "
            f"{req.buffer_expires_at.strftime('%H:%M UTC')}. Approve or reject the service request now.",
            vertical_id=req.vertical_id,
            expires_in_days=1,
        )
        req.notified_expiry = True

    # Drop events for requests that expired over 1 hour ago; notify org
    expired = await db.execute(
        select(PendingServiceRequest).where(
            PendingServiceRequest.status == PendingRequestStatus.PENDING,
            PendingServiceRequest.buffer_expires_at <= grace_cutoff,
        )
    )
    for req in expired.scalars().all():
        await db.execute(
            delete(BufferedEvent).where(BufferedEvent.pending_request_id == req.id)
        )
        await create_notification(
            db, req.org_id, NotificationType.BUFFER_DROPPED,
            f"Buffer dropped: {req.service_name}",
            f"Buffered data for '{req.service_name}' was discarded after the approval window expired. "
            "New data from this service will create a fresh request.",
            vertical_id=req.vertical_id,
            expires_in_days=3,
        )
        req.status = PendingRequestStatus.REJECTED

    await db.commit()


async def clean_notifications(db: AsyncSession) -> None:
    """Delete expired notifications."""
    now = datetime.now(timezone.utc)
    result = await db.execute(
        delete(Notification).where(Notification.expires_at <= now)
    )
    deleted = result.rowcount
    if deleted:
        logger.info("Cleaned %d expired notifications", deleted)
        await db.commit()
