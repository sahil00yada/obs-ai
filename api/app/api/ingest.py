import hashlib
import json
import re
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Header, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from fastapi import Depends

from app.config import settings
from app.database import get_db, get_redis
from app.middleware.auth import get_current_user
from app.models.org import NotificationType, OrgQuota, Plan
from app.models.service import (
    BufferedEvent,
    OrgToken,
    PendingRequestStatus,
    PendingServiceRequest,
    Service,
    Vertical,
)
from app.schemas.ingest import StatsResponse
from app.services.notification_service import create_notification

router = APIRouter(tags=["ingest"])

_VALID_SENSITIVITY = {"LOW", "MEDIUM", "HIGH"}


def _extract_attr(payload: dict, key: str) -> Optional[str]:
    """Pull a string value from OTel resource attributes by key."""
    for section in ("resourceMetrics", "resourceLogs", "resourceSpans"):
        for block in payload.get(section, []):
            for attr in block.get("resource", {}).get("attributes", []):
                if attr.get("key") == key:
                    v = attr.get("value", {})
                    s = v.get("stringValue", "").strip()
                    if s:
                        return s
    # Simple flat format
    flat = payload.get(key.replace(".", "_"), "")
    return str(flat).strip() or None


async def _resolve_service(
    token: Optional[str],
    payload: dict,
    db,
) -> tuple[Optional[Service], Optional[str]]:
    """
    Returns (service, None) for normal ingest, or (None, buffered_msg) when
    the event was buffered. Raises HTTPException for hard errors.
    """
    if not token:
        raise HTTPException(
            status_code=401,
            detail="Missing Authorization header. Set 'Authorization: Bearer <your-org-token>'.",
        )

    token_hash = hashlib.sha256(token.encode()).hexdigest()
    org_token_r = await db.execute(select(OrgToken).where(OrgToken.token_hash == token_hash))
    org_token = org_token_r.scalar_one_or_none()

    if not org_token:
        raise HTTPException(
            status_code=401,
            detail="Invalid token. Check your Authorization header matches the org token in Settings.",
        )
    if org_token.revoked:
        raise HTTPException(
            status_code=401,
            detail="Org token revoked. Generate a new one in Settings → Org Token.",
        )

    org_id = org_token.org_id

    # ── Step 1: Extract required OTel fields ──────────────────────────────────
    service_name = _extract_attr(payload, "service.name")
    service_namespace = _extract_attr(payload, "service.namespace")
    service_sensitivity = _extract_attr(payload, "service.sensitivity")

    missing = [f for f, v in [
        ("service.name", service_name),
        ("service.namespace", service_namespace),
        ("service.sensitivity", service_sensitivity),
    ] if not v]

    if missing:
        await create_notification(
            db, org_id, NotificationType.MISSING_FIELDS,
            "Ingest rejected: missing required fields",
            f"A payload was dropped because it's missing: {', '.join(missing)}. "
            "Add these to your OTel SDK resource attributes.",
            expires_in_days=3,
        )
        await db.commit()
        raise HTTPException(
            status_code=400,
            detail=f"Missing required OTel resource attributes: {', '.join(missing)}. "
                   "Set service.name, service.namespace, and service.sensitivity on your SDK Resource.",
        )

    # ── Step 2: Validate sensitivity ──────────────────────────────────────────
    sensitivity_upper = service_sensitivity.upper()
    if sensitivity_upper not in _VALID_SENSITIVITY:
        await create_notification(
            db, org_id, NotificationType.MISSING_FIELDS,
            f"Invalid sensitivity: {service_sensitivity}",
            f"Payload for '{service_name}' was dropped. "
            f"service.sensitivity must be LOW, MEDIUM, or HIGH (got '{service_sensitivity}').",
            expires_in_days=3,
        )
        await db.commit()
        raise HTTPException(
            status_code=400,
            detail=f"service.sensitivity must be LOW, MEDIUM, or HIGH. Got: '{service_sensitivity}'.",
        )

    # Track token activity
    await db.execute(
        update(OrgToken).where(OrgToken.id == org_token.id)
        .values(last_used_at=datetime.now(timezone.utc))
    )

    # ── Step 3: Match namespace to vertical (exact, case-sensitive) ───────────
    vertical_r = await db.execute(
        select(Vertical).where(
            Vertical.org_id == org_id,
            Vertical.name == service_namespace,
            Vertical.is_deleted == False,
        )
    )
    vertical = vertical_r.scalar_one_or_none()

    if not vertical:
        await create_notification(
            db, org_id, NotificationType.NAMESPACE_MISMATCH,
            f"Namespace mismatch: '{service_namespace}'",
            f"Payload for '{service_name}' was dropped. No vertical named '{service_namespace}' exists. "
            f"Vertical names are case-sensitive. Create a vertical matching this namespace exactly.",
            expires_in_days=7,
        )
        await db.commit()
        return None, f"No vertical matches namespace '{service_namespace}'. Create one in the dashboard."

    # ── Step 4: Check if service already exists ───────────────────────────────
    svc_r = await db.execute(
        select(Service).where(
            Service.org_id == org_id,
            Service.vertical_id == vertical.id,
            Service.name == service_name,
        )
    )
    service = svc_r.scalar_one_or_none()

    if service:
        # Check for sensitivity change request
        if service.sensitivity.value != sensitivity_upper:
            already_pending = await db.execute(
                select(PendingServiceRequest).where(
                    PendingServiceRequest.vertical_id == vertical.id,
                    PendingServiceRequest.service_name == service_name,
                    PendingServiceRequest.status == PendingRequestStatus.PENDING,
                )
            )
            if not already_pending.scalar_one_or_none():
                change_req = PendingServiceRequest(
                    vertical_id=vertical.id,
                    org_id=org_id,
                    service_name=service_name,
                    service_namespace=service_namespace,
                    service_sensitivity=sensitivity_upper,
                    buffer_expires_at=datetime.now(timezone.utc) + timedelta(hours=24),
                )
                db.add(change_req)
                await create_notification(
                    db, org_id, NotificationType.SENSITIVITY_CHANGE_REQUEST,
                    f"Sensitivity change: {service_name}",
                    f"'{service_name}' reported sensitivity '{sensitivity_upper}' but is approved as "
                    f"'{service.sensitivity.value}'. Review in Services → Change Requests.",
                    vertical_id=vertical.id,
                )
        return service, None

    # ── Step 5: Handle pending service requests ───────────────────────────────
    existing_req_r = await db.execute(
        select(PendingServiceRequest).where(
            PendingServiceRequest.vertical_id == vertical.id,
            PendingServiceRequest.service_name == service_name,
            PendingServiceRequest.status.in_([PendingRequestStatus.PENDING, PendingRequestStatus.REJECTED]),
        ).order_by(PendingServiceRequest.created_at.desc())
    )
    existing_req = existing_req_r.scalar_one_or_none()

    if existing_req and existing_req.status == PendingRequestStatus.PENDING:
        # Buffer the event
        db.add(BufferedEvent(pending_request_id=existing_req.id, payload=payload))
        await db.commit()
        return None, f"Service '{service_name}' awaiting approval. Event buffered."

    # Create a new pending request (rejected or first time)
    # Quota check
    quota_r = await db.execute(
        select(OrgQuota, Plan)
        .join(Plan, OrgQuota.plan_id == Plan.id)
        .where(OrgQuota.org_id == org_id)
    )
    quota_row = quota_r.one_or_none()
    if quota_row:
        _, plan = quota_row
        pending_count_r = await db.execute(
            select(func.count()).select_from(PendingServiceRequest).where(
                PendingServiceRequest.vertical_id == vertical.id,
                PendingServiceRequest.status == PendingRequestStatus.PENDING,
            )
        )
        pending_count = pending_count_r.scalar_one()
        if pending_count >= plan.max_pending_requests_per_vertical:
            await create_notification(
                db, org_id, NotificationType.SERVICE_REQUEST,
                "Pending request quota reached",
                f"Vertical '{vertical.name}' has reached the limit of {plan.max_pending_requests_per_vertical} "
                "pending service requests. Approve or reject existing requests before new ones can be queued.",
                vertical_id=vertical.id,
            )
            await db.commit()
            raise HTTPException(
                status_code=429,
                detail=f"Too many pending service requests for vertical '{vertical.name}'. "
                       "Approve or reject existing ones first.",
            )

    new_req = PendingServiceRequest(
        vertical_id=vertical.id,
        org_id=org_id,
        service_name=service_name,
        service_namespace=service_namespace,
        service_sensitivity=sensitivity_upper,
        service_description=_extract_attr(payload, "service.description"),
        buffer_expires_at=datetime.now(timezone.utc) + timedelta(hours=24),
    )
    db.add(new_req)
    await db.flush()

    db.add(BufferedEvent(pending_request_id=new_req.id, payload=payload))

    await create_notification(
        db, org_id, NotificationType.SERVICE_REQUEST,
        f"New service request: {service_name}",
        f"'{service_name}' (namespace: {service_namespace}, sensitivity: {sensitivity_upper}) "
        "wants to register. Review in Services → Service Requests.",
        vertical_id=vertical.id,
    )
    await db.commit()
    return None, f"New service '{service_name}' pending approval. Event buffered for 24 hours."


@router.post("/ingest")
async def ingest(
    request: Request,
    db: AsyncSession = Depends(get_db),
    authorization: Optional[str] = Header(default=None),
):
    import gzip, json as _json
    raw = await request.body()
    try:
        if raw[:2] == b'\x1f\x8b':
            raw = gzip.decompress(raw)
        body = _json.loads(raw)
    except Exception:
        raise HTTPException(status_code=400, detail="Request body must be valid JSON.")

    token = None
    if authorization and authorization.startswith("Bearer "):
        token = authorization[7:]
    elif authorization:
        raise HTTPException(
            status_code=401,
            detail="Authorization header must use Bearer scheme.",
        )

    service, buffered_msg = await _resolve_service(token, body, db)

    if buffered_msg:
        return {"status": "buffered", "message": buffered_msg}

    now = datetime.now(timezone.utc)

    redis = get_redis()
    if redis:
        await redis.xadd(
            settings.ingest_stream_key,
            {
                "service_id": str(service.id),
                "org_id": str(service.org_id),
                "payload": json.dumps(body),
                "received_at": now.isoformat(),
            },
            maxlen=100_000,
        )

    await db.execute(
        update(Service).where(Service.id == service.id).values(last_seen_at=now)
    )
    await db.commit()

    return {"status": "accepted", "service_id": str(service.id), "service_name": service.name}


@router.get("/api/stats")
async def get_stats(
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    from datetime import timedelta

    from sqlalchemy import func

    from app.models.observability import Incident, IncidentStatus, LogEntry

    result = await db.execute(select(Service).where(Service.org_id == current_user.org_id))
    services = result.scalars().all()

    stats = []
    now = datetime.now(timezone.utc)
    one_hour_ago = now - timedelta(hours=1)
    seven_days_ago = now - timedelta(days=7)

    for svc in services:
        open_r = await db.execute(
            select(func.count()).where(
                Incident.service_id == svc.id,
                Incident.status.in_([IncidentStatus.OPEN, IncidentStatus.INVESTIGATING]),
            )
        )
        total_r = await db.execute(
            select(func.count()).where(
                Incident.service_id == svc.id,
                Incident.opened_at >= seven_days_ago,
            )
        )
        err_r = await db.execute(
            select(func.count()).where(
                LogEntry.service_id == svc.id,
                LogEntry.level.in_(["error", "ERROR", "critical", "CRITICAL"]),
                LogEntry.timestamp >= one_hour_ago,
            )
        )
        total_log_r = await db.execute(
            select(func.count()).where(
                LogEntry.service_id == svc.id,
                LogEntry.timestamp >= one_hour_ago,
            )
        )
        err_count = err_r.scalar_one()
        total_log = total_log_r.scalar_one()
        error_rate = (err_count / total_log * 100) if total_log > 0 else 0.0
        open_count = open_r.scalar_one()

        stats.append(StatsResponse(
            service_id=str(svc.id),
            service_name=svc.name,
            open_incidents=open_count,
            total_incidents_7d=total_r.scalar_one(),
            error_rate_1h=round(error_rate, 2),
            last_seen_at=svc.last_seen_at,
            status="critical" if open_count > 0 else ("warning" if error_rate > 5 else "healthy"),
        ))
    return stats
