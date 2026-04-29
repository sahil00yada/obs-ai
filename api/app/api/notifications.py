import uuid
from datetime import datetime, timezone
from typing import Optional
from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, and_, or_
from pydantic import BaseModel

from app.database import get_db
from app.models.org import User, Notification, NotificationRead
from app.middleware.auth import get_current_user

router = APIRouter(prefix="/v1/notifications", tags=["notifications"])


class NotificationOut(BaseModel):
    id: uuid.UUID
    org_id: uuid.UUID
    vertical_id: Optional[uuid.UUID]
    title: str
    message: str
    notification_type: str
    created_at: datetime
    expires_at: datetime
    is_read: bool

    class Config:
        from_attributes = True


@router.get("", response_model=list[NotificationOut])
async def list_notifications(
    vertical_id: Optional[uuid.UUID] = Query(None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    now = datetime.now(timezone.utc)

    # Filter: not expired, belongs to org, and scoped to selected vertical OR org-level
    scope_filter = or_(
        Notification.vertical_id == None,
        Notification.vertical_id == vertical_id,
    ) if vertical_id else Notification.vertical_id == None

    stmt = (
        select(Notification)
        .where(
            Notification.org_id == current_user.org_id,
            Notification.expires_at > now,
            scope_filter,
        )
        .order_by(Notification.created_at.desc())
    )
    result = await db.execute(stmt)
    notifications = result.scalars().all()

    # Fetch which ones this user has read
    read_ids_r = await db.execute(
        select(NotificationRead.notification_id).where(
            NotificationRead.user_id == current_user.id,
            NotificationRead.notification_id.in_([n.id for n in notifications]),
        )
    )
    read_ids = set(read_ids_r.scalars().all())

    return [
        NotificationOut(
            id=n.id,
            org_id=n.org_id,
            vertical_id=n.vertical_id,
            title=n.title,
            message=n.message,
            notification_type=n.notification_type.value,
            created_at=n.created_at,
            expires_at=n.expires_at,
            is_read=n.id in read_ids,
        )
        for n in notifications
    ]


@router.post("/{notification_id}/read", status_code=204)
async def mark_read(
    notification_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    existing = await db.execute(
        select(NotificationRead).where(
            NotificationRead.notification_id == notification_id,
            NotificationRead.user_id == current_user.id,
        )
    )
    if not existing.scalar_one_or_none():
        db.add(NotificationRead(notification_id=notification_id, user_id=current_user.id))
        await db.commit()


@router.post("/read-all", status_code=204)
async def mark_all_read(
    vertical_id: Optional[uuid.UUID] = Query(None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    now = datetime.now(timezone.utc)
    scope_filter = or_(
        Notification.vertical_id == None,
        Notification.vertical_id == vertical_id,
    ) if vertical_id else Notification.vertical_id == None

    stmt = select(Notification.id).where(
        Notification.org_id == current_user.org_id,
        Notification.expires_at > now,
        scope_filter,
    )
    result = await db.execute(stmt)
    notif_ids = result.scalars().all()

    already_read_r = await db.execute(
        select(NotificationRead.notification_id).where(
            NotificationRead.user_id == current_user.id,
            NotificationRead.notification_id.in_(notif_ids),
        )
    )
    already_read = set(already_read_r.scalars().all())

    for nid in notif_ids:
        if nid not in already_read:
            db.add(NotificationRead(notification_id=nid, user_id=current_user.id))

    await db.commit()
