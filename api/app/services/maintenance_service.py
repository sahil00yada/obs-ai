"""
Service layer for maintenance-window business logic.

Keeps all database interactions and domain rules out of the API layer.
The API router delegates every operation to these functions and is
responsible only for parsing HTTP input and formatting the response.
"""
from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone
from typing import List, Optional

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.observability import MaintenanceWindow
from app.models.org import User, UserRole
from app.models.service import Service
from app.schemas.maintenance import MaintenanceWindowCreate, MaintenanceWindowUpdate

_ORG_FULL_ACCESS = {UserRole.OWNER, UserRole.ADMIN}

logger = logging.getLogger(__name__)

_CLASS = "MaintenanceService"


async def authorize_window_write(
    user: User,
    service_id: Optional[uuid.UUID],
    org_id: uuid.UUID,
    db: AsyncSession,
) -> None:
    """Enforce write access for maintenance windows.

    Org OWNER/ADMIN may create, update, or delete any window (including org-wide ones).
    Vertical ADMIN may manage windows scoped to services within their vertical.
    All other roles are rejected with 403.

    Args:
        user: The authenticated user attempting the write.
        service_id: The service targeted by the window, or ``None`` for org-wide.
        org_id: Organisation that owns the window.
        db: Active async database session.

    Raises:
        HTTPException: 403 when the user lacks sufficient privilege.
        HTTPException: 404 when *service_id* references an unknown service.
    """
    if user.role in _ORG_FULL_ACCESS:
        return

    if service_id is None:
        raise HTTPException(
            status_code=403,
            detail="Org admin role required to manage org-wide maintenance windows.",
        )

    svc_r = await db.execute(
        select(Service).where(Service.id == service_id, Service.org_id == org_id)
    )
    svc = svc_r.scalar_one_or_none()
    if not svc:
        raise HTTPException(status_code=404, detail="Service not found.")

    if svc.vertical_id is None:
        raise HTTPException(
            status_code=403,
            detail="Service is not assigned to a vertical — only org admins can manage its maintenance windows.",
        )

    from app.api.members import require_vertical_manager
    await require_vertical_manager(svc.vertical_id, user, db)


async def list_windows(org_id: uuid.UUID, db: AsyncSession) -> List[MaintenanceWindow]:
    """Return all maintenance windows that belong to *org_id*, ordered by start time.

    Args:
        org_id: The organisation whose windows are fetched.
        db: Active async database session.

    Returns:
        Ordered list of :class:`MaintenanceWindow` ORM objects.
    """
    logger.info("%s - list_windows : fetching windows for org_id : %s", _CLASS, org_id)
    result = await db.execute(
        select(MaintenanceWindow)
        .where(MaintenanceWindow.org_id == org_id)
        .order_by(MaintenanceWindow.starts_at)
    )
    return result.scalars().all()


async def create_window(
    org_id: uuid.UUID,
    created_by: uuid.UUID,
    payload: MaintenanceWindowCreate,
    db: AsyncSession,
) -> MaintenanceWindow:
    """Persist a new maintenance window and return the created record.

    Args:
        org_id: Organisation that owns the window.
        created_by: ID of the user creating the window.
        payload: Validated creation schema.
        db: Active async database session.

    Returns:
        The freshly created :class:`MaintenanceWindow` ORM object.
    """
    logger.info(
        "%s - create_window : message : creating window '%s' for org_id : %s",
        _CLASS, payload.name, org_id,
    )
    window = MaintenanceWindow(
        org_id=org_id,
        service_id=payload.service_id,
        name=payload.name,
        starts_at=payload.starts_at,
        ends_at=payload.ends_at,
        recurrence=payload.recurrence,
        is_active=True,
        created_by=created_by,
        created_at=datetime.now(timezone.utc),
    )
    db.add(window)
    await db.commit()
    await db.refresh(window)
    logger.info(
        "%s - create_window : message : window created for org_id : %s, window_id : %s",
        _CLASS, org_id, window.id,
    )
    return window


async def get_window_for_org(
    window_id: uuid.UUID,
    org_id: uuid.UUID,
    db: AsyncSession,
) -> Optional[MaintenanceWindow]:
    """Fetch a single maintenance window that belongs to the given org.

    Returns ``None`` when the window does not exist or belongs to a different org,
    preventing cross-tenant data leakage.

    Args:
        window_id: Primary key of the target window.
        org_id: Organisation that must own the window.
        db: Active async database session.
    """
    result = await db.execute(
        select(MaintenanceWindow).where(
            MaintenanceWindow.id == window_id,
            MaintenanceWindow.org_id == org_id,
        )
    )
    return result.scalar_one_or_none()


async def update_window(
    window: MaintenanceWindow,
    payload: MaintenanceWindowUpdate,
    db: AsyncSession,
) -> MaintenanceWindow:
    """Apply a partial update to *window* and persist the changes.

    Only fields explicitly set in *payload* are written; ``None`` values are
    treated as "leave unchanged" so clients can patch individual fields.

    Args:
        window: The ORM object to mutate (already fetched and tenant-verified).
        payload: Partial-update schema — only non-None fields are applied.
        db: Active async database session.

    Returns:
        The updated :class:`MaintenanceWindow` ORM object.
    """
    logger.info(
        "%s - update_window : message : updating window_id : %s for org_id : %s",
        _CLASS, window.id, window.org_id,
    )
    if payload.name is not None:
        window.name = payload.name
    if payload.starts_at is not None:
        window.starts_at = payload.starts_at
    if payload.ends_at is not None:
        window.ends_at = payload.ends_at
    if payload.recurrence is not None:
        window.recurrence = payload.recurrence
    if payload.is_active is not None:
        window.is_active = payload.is_active

    await db.commit()
    await db.refresh(window)
    return window


async def delete_window(window: MaintenanceWindow, db: AsyncSession) -> None:
    """Permanently remove *window* from the database.

    Args:
        window: The ORM object to delete (already fetched and tenant-verified).
        db: Active async database session.
    """
    logger.info(
        "%s - delete_window : message : deleting window_id : %s for org_id : %s",
        _CLASS, window.id, window.org_id,
    )
    await db.delete(window)
    await db.commit()
