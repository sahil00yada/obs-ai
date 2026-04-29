"""
Incident API router.

Delegates all domain logic to the service layer or core modules.
Each endpoint is responsible only for parsing HTTP input and returning
a standardised response envelope.
"""
from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone
from typing import List, Optional

import asyncio
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select, func, tuple_
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.middleware.auth import get_current_user
from app.models.observability import Incident, FeedbackEvent, IncidentStatus, FeedbackAction
from app.models.org import User
from app.models.service import Service
from app.schemas.incident import (
    IncidentResponse, IncidentListItem, IncidentStatusUpdate,
    FeedbackRequest, FeedbackResponse, RankedCause,
)
from app.core.baseline import apply_ema_update

router = APIRouter(prefix="/v1/incidents", tags=["incidents"])
logger = logging.getLogger(__name__)

_CLASS = "IncidentRouter"


@router.get("")
async def list_incidents(
    status: Optional[IncidentStatus] = None,
    severity: Optional[str] = None,
    service_id: Optional[uuid.UUID] = None,
    vertical_id: Optional[uuid.UUID] = None,
    limit: int = Query(50, le=200),
    offset: int = 0,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """List incidents for the authenticated user's organisation.

    Supports filtering by status, severity, service, and vertical.
    Service names are resolved via a single JOIN — no N+1 queries.
    """
    logger.info(
        "%s - list_incidents : message : listing incidents for org_id : %s",
        _CLASS, current_user.org_id,
    )
    base = (
        select(Incident, Service.name.label("service_name"))
        .join(Service, Incident.service_id == Service.id)
        .where(Service.org_id == current_user.org_id)
    )
    if vertical_id:
        base = base.where(Service.vertical_id == vertical_id)
    if status:
        base = base.where(Incident.status == status)
    if severity:
        base = base.where(Incident.severity == severity)
    if service_id:
        base = base.where(Incident.service_id == service_id)

    total_r = await db.execute(select(func.count()).select_from(base.subquery()))
    total = total_r.scalar_one()

    result = await db.execute(
        base.order_by(Incident.opened_at.desc()).limit(limit).offset(offset)
    )
    rows = result.all()  # each row is (Incident, service_name)

    out = []
    for inc, sname in rows:
        top_cause = confidence = None
        causes = inc.ranked_causes if isinstance(inc.ranked_causes, list) else []
        if causes:
            top_cause = causes[0].get("cause")
            confidence = causes[0].get("confidence")
        out.append(IncidentListItem(
            id=inc.id,
            service_id=inc.service_id,
            service_name=sname or "",
            status=inc.status,
            severity=inc.severity,
            llm_summary=inc.llm_summary,
            top_cause=top_cause,
            confidence=confidence,
            opened_at=inc.opened_at,
            resolved_at=inc.resolved_at,
            mttr_minutes=inc.mttr_minutes,
        ))
    return {"incidents": out, "total": total}


@router.get("/{incident_id}", response_model=IncidentResponse)
async def get_incident(
    incident_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Fetch the full detail of a single incident, including RCA and correlated signals."""
    logger.info(
        "%s - get_incident : message : fetching incident_id : %s for org_id : %s",
        _CLASS, incident_id, current_user.org_id,
    )
    result = await db.execute(
        select(Incident, Service.name.label("service_name"))
        .join(Service, Incident.service_id == Service.id)
        .where(Incident.id == incident_id, Service.org_id == current_user.org_id)
    )
    row = result.one_or_none()
    if not row:
        raise HTTPException(status_code=404, detail="Incident not found")

    inc, sname = row
    return IncidentResponse(
        id=inc.id,
        service_id=inc.service_id,
        service_name=sname or "",
        status=inc.status,
        severity=inc.severity,
        llm_summary=inc.llm_summary,
        ranked_causes=inc.ranked_causes,
        correlated_signals=inc.correlated_signals,
        code_context=inc.code_context,
        opened_at=inc.opened_at,
        resolved_at=inc.resolved_at,
        mttr_minutes=inc.mttr_minutes,
    )


@router.patch("/{incident_id}/status", response_model=IncidentResponse)
async def update_status(
    incident_id: uuid.UUID,
    body: IncidentStatusUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Update the lifecycle status of an incident.

    When status transitions to RESOLVED, ``resolved_at`` and ``mttr_minutes``
    are set automatically. Idempotent — resolving an already-resolved incident
    does not overwrite ``resolved_at``.
    """
    logger.info(
        "%s - update_status : message : updating incident_id : %s to status=%s for org_id : %s",
        _CLASS, incident_id, body.status, current_user.org_id,
    )
    result = await db.execute(
        select(Incident, Service.name.label("service_name"))
        .join(Service, Incident.service_id == Service.id)
        .where(Incident.id == incident_id, Service.org_id == current_user.org_id)
    )
    row = result.one_or_none()
    if not row:
        raise HTTPException(status_code=404, detail="Incident not found")

    inc, sname = row
    inc.status = body.status
    if body.status == IncidentStatus.RESOLVED and not inc.resolved_at:
        inc.resolved_at = datetime.now(timezone.utc)
        opened = inc.opened_at if inc.opened_at.tzinfo else inc.opened_at.replace(tzinfo=timezone.utc)
        inc.mttr_minutes = int((inc.resolved_at - opened).total_seconds() / 60)

    await db.commit()
    await db.refresh(inc)
    return IncidentResponse(
        id=inc.id,
        service_id=inc.service_id,
        service_name=sname or "",
        status=inc.status,
        severity=inc.severity,
        llm_summary=inc.llm_summary,
        ranked_causes=inc.ranked_causes,
        correlated_signals=inc.correlated_signals,
        code_context=inc.code_context,
        opened_at=inc.opened_at,
        resolved_at=inc.resolved_at,
        mttr_minutes=inc.mttr_minutes,
    )


@router.post("/{incident_id}/feedback", response_model=FeedbackResponse, status_code=201)
async def submit_feedback(
    incident_id: uuid.UUID,
    body: FeedbackRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Submit engineer feedback on an incident.

    Feedback is persisted and also triggers an EMA update on the triggering
    metric's baseline, improving future detection accuracy.
    """
    logger.info(
        "%s - submit_feedback : message : feedback action=%s for incident_id : %s, user_id : %s",
        _CLASS, body.action, incident_id, current_user.id,
    )
    result = await db.execute(
        select(Incident)
        .join(Service, Incident.service_id == Service.id)
        .where(Incident.id == incident_id, Service.org_id == current_user.org_id)
    )
    inc = result.scalar_one_or_none()
    if not inc:
        raise HTTPException(status_code=404, detail="Incident not found")

    fb = FeedbackEvent(
        incident_id=incident_id,
        user_id=current_user.id,
        action=body.action,
        actual_root_cause=body.actual_root_cause,
        confidence=1.0,
    )
    db.add(fb)
    await apply_ema_update(inc, body.action, db)
    await db.commit()
    await db.refresh(fb)
    return FeedbackResponse(id=fb.id, incident_id=fb.incident_id, action=fb.action, created_at=fb.created_at)


@router.post("/{incident_id}/analyze", status_code=202)
async def trigger_rca(
    incident_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Manually trigger (or re-trigger) RCA for an incident.

    Returns 202 immediately; analysis runs in the background.
    Idempotent — repeated calls enqueue another RCA pass, allowing engineers
    to refresh the analysis after new context arrives.
    """
    logger.info(
        "%s - trigger_rca : message : RCA queued for incident_id : %s by user_id : %s",
        _CLASS, incident_id, current_user.id,
    )
    result = await db.execute(
        select(Incident)
        .join(Service, Incident.service_id == Service.id)
        .where(Incident.id == incident_id, Service.org_id == current_user.org_id)
    )
    inc = result.scalar_one_or_none()
    if not inc:
        raise HTTPException(status_code=404, detail="Incident not found")

    inc.llm_summary = (inc.llm_summary or "") + " RCA in progress…"
    await db.commit()

    from app.core.rca_analyzer import run_rca
    asyncio.ensure_future(run_rca(str(incident_id), []))

    return {"status": "rca_queued", "incident_id": str(incident_id)}
