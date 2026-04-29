"""Pending service request management: list, approve, reject."""
import uuid
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.middleware.auth import get_current_user
from app.models.org import NotificationType, User, UserRole
from app.api.members import check_vertical_access, require_vertical_manager
from app.models.service import (
    BufferedEvent,
    PendingRequestStatus,
    PendingServiceRequest,
    Service,
    ServiceSensitivity,
    Vertical,
)
from app.services.notification_service import create_notification

router = APIRouter(prefix="/v1/verticals/{vertical_id}/service-requests", tags=["service-requests"])



class PendingRequestOut(BaseModel):
    id: uuid.UUID
    vertical_id: uuid.UUID
    service_name: str
    service_namespace: str
    service_sensitivity: str
    service_description: Optional[str]
    status: str
    buffered_event_count: int
    buffer_expires_at: datetime
    created_at: datetime

    class Config:
        from_attributes = True


class ApproveBody(BaseModel):
    override_sensitivity: Optional[str] = None
    override_description: Optional[str] = None


async def _get_vertical(vertical_id: uuid.UUID, org_id: uuid.UUID, db: AsyncSession) -> Vertical:
    r = await db.execute(
        select(Vertical).where(Vertical.id == vertical_id, Vertical.org_id == org_id, Vertical.is_deleted == False)
    )
    v = r.scalar_one_or_none()
    if not v:
        raise HTTPException(status_code=404, detail="Vertical not found.")
    return v


@router.get("", response_model=list[PendingRequestOut])
async def list_pending_requests(
    vertical_id: uuid.UUID,
    status: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await _get_vertical(vertical_id, current_user.org_id, db)
    await require_vertical_manager(vertical_id, current_user, db)

    stmt = select(PendingServiceRequest).where(PendingServiceRequest.vertical_id == vertical_id)
    if status:
        try:
            stmt = stmt.where(PendingServiceRequest.status == PendingRequestStatus[status.upper()])
        except KeyError:
            raise HTTPException(status_code=422, detail=f"Invalid status '{status}'. Use PENDING, APPROVED, or REJECTED.")
    result = await db.execute(stmt.order_by(PendingServiceRequest.created_at.desc()))
    requests = result.scalars().all()

    out = []
    for req in requests:
        count_r = await db.execute(
            select(func.count()).select_from(BufferedEvent).where(BufferedEvent.pending_request_id == req.id)
        )
        out.append(PendingRequestOut(
            id=req.id,
            vertical_id=req.vertical_id,
            service_name=req.service_name,
            service_namespace=req.service_namespace,
            service_sensitivity=req.service_sensitivity,
            service_description=req.service_description,
            status=req.status.value,
            buffered_event_count=count_r.scalar_one(),
            buffer_expires_at=req.buffer_expires_at,
            created_at=req.created_at,
        ))
    return out


@router.post("/{request_id}/approve", status_code=200)
async def approve_request(
    vertical_id: uuid.UUID,
    request_id: uuid.UUID,
    body: ApproveBody,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await _get_vertical(vertical_id, current_user.org_id, db)
    await require_vertical_manager(vertical_id, current_user, db)

    req_r = await db.execute(
        select(PendingServiceRequest).where(
            PendingServiceRequest.id == request_id,
            PendingServiceRequest.vertical_id == vertical_id,
            PendingServiceRequest.status == PendingRequestStatus.PENDING,
        )
    )
    req = req_r.scalar_one_or_none()
    if not req:
        raise HTTPException(status_code=404, detail="Pending request not found or already resolved.")

    # Validate overrides
    sensitivity_value = body.override_sensitivity or req.service_sensitivity
    if sensitivity_value.upper() not in {"LOW", "MEDIUM", "HIGH"}:
        raise HTTPException(status_code=422, detail="override_sensitivity must be LOW, MEDIUM, or HIGH.")

    service = Service(
        org_id=current_user.org_id,
        vertical_id=vertical_id,
        name=req.service_name,
        description=body.override_description or req.service_description,
        sensitivity=ServiceSensitivity[sensitivity_value.upper()],
        environment="prod",
        token_type="auto",
    )
    db.add(service)
    await db.flush()

    # Replay buffered events into the Redis stream
    from app.config import settings
    from app.database import get_redis
    import json

    redis = get_redis()
    buffered_r = await db.execute(
        select(BufferedEvent)
        .where(BufferedEvent.pending_request_id == req.id)
        .order_by(BufferedEvent.received_at.asc())
    )
    buffered_events = buffered_r.scalars().all()

    if redis:
        for event in buffered_events:
            await redis.xadd(
                settings.ingest_stream_key,
                {
                    "service_id": str(service.id),
                    "org_id": str(service.org_id),
                    "payload": json.dumps(event.payload),
                    "received_at": event.received_at.isoformat(),
                },
                maxlen=100_000,
            )

    # Delete buffered events and mark approved
    for event in buffered_events:
        await db.delete(event)

    req.status = PendingRequestStatus.APPROVED
    req.approved_by = current_user.id
    req.override_sensitivity = body.override_sensitivity
    req.override_description = body.override_description
    req.updated_at = datetime.now(timezone.utc)

    await db.commit()
    return {
        "status": "approved",
        "service_id": str(service.id),
        "replayed_events": len(buffered_events),
    }


@router.post("/{request_id}/reject", status_code=200)
async def reject_request(
    vertical_id: uuid.UUID,
    request_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await _get_vertical(vertical_id, current_user.org_id, db)
    await require_vertical_manager(vertical_id, current_user, db)

    req_r = await db.execute(
        select(PendingServiceRequest).where(
            PendingServiceRequest.id == request_id,
            PendingServiceRequest.vertical_id == vertical_id,
            PendingServiceRequest.status == PendingRequestStatus.PENDING,
        )
    )
    req = req_r.scalar_one_or_none()
    if not req:
        raise HTTPException(status_code=404, detail="Pending request not found or already resolved.")

    buffered_r = await db.execute(
        select(BufferedEvent).where(BufferedEvent.pending_request_id == req.id)
    )
    for event in buffered_r.scalars().all():
        await db.delete(event)

    req.status = PendingRequestStatus.REJECTED
    req.updated_at = datetime.now(timezone.utc)
    await db.commit()

    return {"status": "rejected", "service_name": req.service_name}
