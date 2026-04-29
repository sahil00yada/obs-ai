"""
Maintenance-window API router.

Responsibilities of this module:
  - Parse and validate HTTP request input.
  - Delegate all business logic to :mod:`app.services.maintenance_service`.
  - Return responses through the centralised envelope in :mod:`app.utils.response`.

No database queries or domain rules live here.
"""
from __future__ import annotations

import logging
import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.middleware.auth import get_current_user
from app.schemas.maintenance import (
    MaintenanceWindowCreate,
    MaintenanceWindowResponse,
    MaintenanceWindowUpdate,
)
from app.services import maintenance_service
from app.utils.response import error, raise_not_found, success

router = APIRouter(prefix="/v1/maintenance", tags=["maintenance"])
logger = logging.getLogger(__name__)

_CLASS = "MaintenanceRouter"


@router.get("")
async def list_maintenance_windows(
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """List all maintenance windows for the authenticated user's organisation."""
    logger.info(
        "%s - list_maintenance_windows : message : listing windows for org_id : %s",
        _CLASS, current_user.org_id,
    )
    windows = await maintenance_service.list_windows(current_user.org_id, db)
    data = [MaintenanceWindowResponse.model_validate(w).model_dump(mode="json") for w in windows]
    return success(data=data, message="Maintenance windows retrieved")


@router.post("", status_code=201)
async def create_maintenance_window(
    body: MaintenanceWindowCreate,
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Create a new maintenance window.

    Pass ``service_id=null`` to create an org-wide window that suppresses
    alerts across all services during the scheduled period.
    """
    logger.info(
        "%s - create_maintenance_window : message : creating window '%s' for org_id : %s",
        _CLASS, body.name, current_user.org_id,
    )
    await maintenance_service.authorize_window_write(current_user, body.service_id, current_user.org_id, db)
    window = await maintenance_service.create_window(
        org_id=current_user.org_id,
        created_by=current_user.id,
        payload=body,
        db=db,
    )
    return success(
        data=MaintenanceWindowResponse.model_validate(window).model_dump(mode="json"),
        message="Maintenance window created",
        status_code=201,
    )


@router.patch("/{window_id}")
async def update_maintenance_window(
    window_id: uuid.UUID,
    body: MaintenanceWindowUpdate,
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Partially update a maintenance window.

    Only fields present in the request body are applied; omitted fields are
    left unchanged. Idempotent — repeated calls with the same payload produce
    the same result.
    """
    logger.info(
        "%s - update_maintenance_window : message : updating window_id : %s for org_id : %s",
        _CLASS, window_id, current_user.org_id,
    )
    window = await maintenance_service.get_window_for_org(window_id, current_user.org_id, db)
    if not window:
        raise_not_found("Maintenance window")

    await maintenance_service.authorize_window_write(current_user, window.service_id, current_user.org_id, db)
    updated = await maintenance_service.update_window(window, body, db)
    return success(
        data=MaintenanceWindowResponse.model_validate(updated).model_dump(mode="json"),
        message="Maintenance window updated",
    )


@router.delete("/{window_id}", status_code=204)
async def delete_maintenance_window(
    window_id: uuid.UUID,
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Permanently delete a maintenance window.

    Idempotent — deleting a non-existent window returns 404 rather than
    silently succeeding, so callers can detect double-delete bugs.
    """
    logger.info(
        "%s - delete_maintenance_window : message : deleting window_id : %s for org_id : %s",
        _CLASS, window_id, current_user.org_id,
    )
    window = await maintenance_service.get_window_for_org(window_id, current_user.org_id, db)
    if not window:
        raise_not_found("Maintenance window")

    await maintenance_service.authorize_window_write(current_user, window.service_id, current_user.org_id, db)
    await maintenance_service.delete_window(window, db)
