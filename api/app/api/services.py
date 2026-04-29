import uuid
import hashlib
import secrets
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func
from typing import List, Optional
from datetime import datetime, timedelta, timezone
from cryptography.fernet import Fernet
import base64

from app.database import get_db
from app.models.org import User, AlertChannel, OrgQuota, Plan, UserRole
from app.models.service import Service, Vertical, OrgToken, VerticalMember
from app.api.members import check_vertical_access, _ORG_FULL_ACCESS
from app.models.observability import Incident, IncidentStatus, Baseline
from app.middleware.auth import get_current_user
from app.schemas.service import (
    ServiceCreate, ServiceUpdate, ServiceResponse, ServiceWithToken,
    VerticalCreate, VerticalUpdate, VerticalResponse,
)
from app.config import settings
from app.services.encryption import encrypt_key, decrypt_key
from pydantic import BaseModel

router = APIRouter(prefix="/v1", tags=["services"])

_ADMIN_ROLES = {UserRole.OWNER, UserRole.ADMIN}
_OWNER_ONLY = {UserRole.OWNER}


def _require_role(user: User, allowed: set, action: str = "perform this action") -> None:
    if user.role not in allowed:
        raise HTTPException(
            status_code=403,
            detail=f"Your role ({user.role}) cannot {action}. Required: {', '.join(r.value for r in allowed)}.",
        )


async def _get_quota(org_id, db: AsyncSession) -> tuple[OrgQuota, Plan]:
    result = await db.execute(
        select(OrgQuota, Plan)
        .join(Plan, OrgQuota.plan_id == Plan.id)
        .where(OrgQuota.org_id == org_id)
    )
    row = result.one_or_none()
    if not row:
        raise HTTPException(status_code=500, detail="Org quota record missing. Contact support.")
    return row[0], row[1]


# ── Verticals ──────────────────────────────────────────────────────────────

@router.get("/verticals")
async def list_verticals(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if current_user.role in _ORG_FULL_ACCESS:
        result = await db.execute(
            select(Vertical).where(Vertical.org_id == current_user.org_id, Vertical.is_deleted == False)
        )
        verticals = result.scalars().all()
    else:
        # Only verticals this user is explicitly assigned to
        result = await db.execute(
            select(Vertical)
            .join(VerticalMember, VerticalMember.vertical_id == Vertical.id)
            .where(
                Vertical.org_id == current_user.org_id,
                Vertical.is_deleted == False,
                VerticalMember.user_id == current_user.id,
            )
        )
        verticals = result.scalars().all()
    out = []
    for v in verticals:
        count_r = await db.execute(
            select(func.count()).select_from(Service).where(Service.vertical_id == v.id)
        )
        out.append(VerticalResponse(
            id=v.id, org_id=v.org_id, name=v.name,
            description=v.description, timezone=v.timezone, created_at=v.created_at,
            service_count=count_r.scalar_one(),
        ))
    return {"verticals": out}


@router.post("/verticals", status_code=201)
async def create_vertical(
    body: VerticalCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    _require_role(current_user, _ADMIN_ROLES, "create verticals")

    name = body.name.strip() if body.name else ""
    if not name:
        raise HTTPException(status_code=422, detail="Vertical name cannot be empty.")
    if len(name) > 255:
        raise HTTPException(status_code=422, detail="Vertical name must be 255 characters or fewer.")

    _, plan = await _get_quota(current_user.org_id, db)
    count_r = await db.execute(
        select(func.count()).select_from(Vertical).where(
            Vertical.org_id == current_user.org_id, Vertical.is_deleted == False
        )
    )
    current_count = count_r.scalar_one()
    if not current_user.is_super_admin and current_count >= plan.vertical_limit:
        raise HTTPException(
            status_code=403,
            detail=f"Vertical limit reached ({current_count}/{plan.vertical_limit} on {plan.name} plan). "
                   "Upgrade to PRO for unlimited verticals.",
        )

    # Prevent duplicate vertical names within the org
    dup = await db.execute(
        select(Vertical).where(Vertical.org_id == current_user.org_id, Vertical.name == name)
    )
    if dup.scalar_one_or_none():
        raise HTTPException(status_code=409, detail=f"A vertical named '{name}' already exists.")

    v = Vertical(org_id=current_user.org_id, name=name, description=body.description,
                 timezone=body.timezone or "UTC")
    db.add(v)
    await db.commit()
    await db.refresh(v)
    data = VerticalResponse(id=v.id, org_id=v.org_id, name=v.name,
                            description=v.description, timezone=v.timezone, created_at=v.created_at)
    return {"data": data}


@router.patch("/verticals/{vertical_id}", response_model=VerticalResponse)
async def update_vertical(
    vertical_id: uuid.UUID,
    body: VerticalUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    _require_role(current_user, _ADMIN_ROLES, "update verticals")
    r = await db.execute(
        select(Vertical).where(Vertical.id == vertical_id, Vertical.org_id == current_user.org_id)
    )
    v = r.scalar_one_or_none()
    if not v:
        raise HTTPException(status_code=404, detail="Vertical not found")

    if body.name is not None:
        name = body.name.strip()
        if not name:
            raise HTTPException(status_code=422, detail="Vertical name cannot be empty.")
        v.name = name
    if body.description is not None:
        v.description = body.description
    if body.timezone is not None:
        import zoneinfo
        try:
            zoneinfo.ZoneInfo(body.timezone)
        except (zoneinfo.ZoneInfoNotFoundError, KeyError):
            raise HTTPException(status_code=422, detail=f"Unknown timezone: {body.timezone}")
        v.timezone = body.timezone

    await db.commit()
    await db.refresh(v)
    return VerticalResponse(id=v.id, org_id=v.org_id, name=v.name,
                            description=v.description, timezone=v.timezone, created_at=v.created_at)


# ── Services ───────────────────────────────────────────────────────────────

async def _enrich_service(service: Service, db: AsyncSession) -> ServiceResponse:
    open_r = await db.execute(
        select(func.count()).where(
            Incident.service_id == service.id,
            Incident.status.in_([IncidentStatus.OPEN, IncidentStatus.INVESTIGATING]),
        )
    )
    open_count = open_r.scalar_one()
    status_str = "critical" if open_count > 0 else "healthy"
    return ServiceResponse(
        id=service.id, org_id=service.org_id, vertical_id=service.vertical_id,
        name=service.name, description=service.description,
        environment=service.environment, sensitivity=service.sensitivity,
        otel_endpoint=service.otel_endpoint, created_at=service.created_at,
        last_seen_at=service.last_seen_at,
        open_incident_count=open_count, status=status_str,
    )


@router.get("/services")
async def list_services(
    vertical_id: Optional[uuid.UUID] = None,
    environment: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if vertical_id:
        await check_vertical_access(vertical_id, current_user, db)
    stmt = select(Service).where(Service.org_id == current_user.org_id)
    if vertical_id:
        stmt = stmt.where(Service.vertical_id == vertical_id)
    if environment:
        stmt = stmt.where(Service.environment == environment)
    result = await db.execute(stmt)
    services = result.scalars().all()
    enriched = [await _enrich_service(s, db) for s in services]
    return {"services": enriched, "total": len(enriched)}


@router.post("/services", status_code=201)
async def create_service(
    body: ServiceCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    _require_role(current_user, _ADMIN_ROLES, "create services")

    name = body.name.strip() if body.name else ""
    if not name:
        raise HTTPException(status_code=422, detail="Service name cannot be empty.")
    if len(name) > 255:
        raise HTTPException(status_code=422, detail="Service name must be 255 characters or fewer.")

    _, plan = await _get_quota(current_user.org_id, db)
    count_r = await db.execute(
        select(func.count()).select_from(Service).where(Service.org_id == current_user.org_id)
    )
    current_count = count_r.scalar_one()
    if not current_user.is_super_admin and current_count >= plan.service_limit_per_vertical:
        raise HTTPException(
            status_code=403,
            detail=f"Service limit reached ({current_count}/{plan.service_limit_per_vertical} on {plan.name} plan). "
                   "Upgrade to PRO or delete an unused service.",
        )

    # Prevent duplicate service names within the org
    dup = await db.execute(
        select(Service).where(Service.org_id == current_user.org_id, Service.name == name)
    )
    if dup.scalar_one_or_none():
        raise HTTPException(status_code=409, detail=f"A service named '{name}' already exists in your org.")

    # Validate vertical belongs to same org
    if body.vertical_id:
        v_check = await db.execute(
            select(Vertical).where(Vertical.id == body.vertical_id, Vertical.org_id == current_user.org_id)
        )
        if not v_check.scalar_one_or_none():
            raise HTTPException(status_code=404, detail="Vertical not found or does not belong to your org.")

    service = Service(
        org_id=current_user.org_id,
        vertical_id=body.vertical_id,
        name=name,
        description=body.description,
        environment=body.environment,
        sensitivity=body.sensitivity,
        token_type="manual",
    )
    db.add(service)
    await db.commit()
    await db.refresh(service)
    base = await _enrich_service(service, db)
    # No per-service token anymore — org token is used. Return otel_config hint pointing to org token docs.
    result = ServiceWithToken(
        **base.model_dump(),
        ingest_token="",
        otel_config_yaml="# Use your org-level collector token. See GET /v1/org/token for your token and config.",
    )
    return {"data": result}


@router.get("/services/{service_id}", response_model=ServiceResponse)
async def get_service(
    service_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(Service).where(Service.id == service_id, Service.org_id == current_user.org_id)
    )
    service = result.scalar_one_or_none()
    if not service:
        raise HTTPException(status_code=404, detail="Service not found")
    return await _enrich_service(service, db)


@router.patch("/services/{service_id}", response_model=ServiceResponse)
async def update_service(
    service_id: uuid.UUID,
    body: ServiceUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(Service).where(Service.id == service_id, Service.org_id == current_user.org_id)
    )
    service = result.scalar_one_or_none()
    if not service:
        raise HTTPException(status_code=404, detail="Service not found")
    for field, val in body.model_dump(exclude_unset=True).items():
        setattr(service, field, val)
    await db.commit()
    await db.refresh(service)
    return await _enrich_service(service, db)


@router.delete("/services/{service_id}", status_code=204)
async def delete_service(
    service_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    _require_role(current_user, _OWNER_ONLY, "delete services")
    result = await db.execute(
        select(Service).where(Service.id == service_id, Service.org_id == current_user.org_id)
    )
    service = result.scalar_one_or_none()
    if not service:
        raise HTTPException(status_code=404, detail="Service not found")
    await db.delete(service)
    await db.commit()


# ── Org token ─────────────────────────────────────────────────────────────

def _build_otel_yaml(raw_token: str, platform_url: str = "https://your-platform.com") -> str:
    return f"""# ============================================================
# Org-level OTel Collector config — generated by ObsAI
#
# HOW IT WORKS:
#   - All your services share this one collector + token.
#   - Each service MUST set resource.service.name in its OTel SDK:
#       Python:  Resource({{"service.name": "payment-api"}})
#       Node:    resourceAttributes: {{"service.name": "payment-api"}}
#   - DB receivers use X-Service-Name header to identify themselves.
#
# NEVER commit this file to git — it contains your secret token.
# If exposed, rotate it immediately via the dashboard.
# ============================================================

receivers:
  otlp:
    protocols:
      http:
        endpoint: 0.0.0.0:4318      # your app SDK sends here
        cors:
          allowed_origins: ["*"]

  # ── PostgreSQL metrics (remove if unused) ─────────────────
  postgresql:
    endpoint: ${{POSTGRES_HOST}}:${{POSTGRES_PORT}}
    username: ${{POSTGRES_USER}}
    password: ${{POSTGRES_PASSWORD}}
    databases: [${{POSTGRES_DB}}]
    collection_interval: 30s
    tls:
      insecure: true

  # ── Redis metrics (remove if unused) ──────────────────────
  redis:
    endpoint: ${{REDIS_HOST}}:${{REDIS_PORT}}
    collection_interval: 30s

processors:
  # Adds service.name = "postgresql" to all postgresql receiver metrics
  resource/postgresql:
    attributes:
      - action: upsert
        key: service.name
        value: postgresql

  resource/redis:
    attributes:
      - action: upsert
        key: service.name
        value: redis

exporters:
  otlphttp/obs:
    endpoint: {platform_url}/ingest
    headers:
      Authorization: Bearer {raw_token}
    retry_on_failure:
      enabled: true
      max_elapsed_time: 60s

service:
  pipelines:
    traces:
      receivers: [otlp]
      processors: []
      exporters: [otlphttp/obs]
    metrics:
      receivers: [otlp, postgresql, redis]
      processors: [resource/postgresql, resource/redis]
      exporters: [otlphttp/obs]
    logs:
      receivers: [otlp]
      processors: []
      exporters: [otlphttp/obs]
"""


class OrgTokenResponse(BaseModel):
    id: uuid.UUID
    label: str
    token_hint: str        # last 4 chars only, never the full token
    revoked: bool
    created_at: datetime
    last_used_at: Optional[datetime]


class OrgTokenCreateResponse(OrgTokenResponse):
    token: str             # raw token — shown ONCE, never again
    otel_config_yaml: str


class OrgTokenCreateRequest(BaseModel):
    label: str = "default"


@router.post("/org/token", status_code=201, response_model=OrgTokenCreateResponse)
async def create_org_token(
    body: OrgTokenCreateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    _require_role(current_user, _ADMIN_ROLES, "create org tokens")

    label = body.label.strip() if body.label else ""
    if not label:
        raise HTTPException(status_code=422, detail="Token label cannot be empty.")
    if len(label) > 100:
        raise HTTPException(status_code=422, detail="Token label must be 100 characters or fewer.")

    # One org token max — check if one already exists (even revoked)
    existing = await db.execute(select(OrgToken).where(OrgToken.org_id == current_user.org_id))
    existing_token = existing.scalar_one_or_none()
    if existing_token and not existing_token.revoked:
        raise HTTPException(
            status_code=409,
            detail="Your org already has an active token. Rotate it instead of creating a new one, "
                   "or revoke it first via DELETE /v1/org/token.",
        )

    raw_token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(raw_token.encode()).hexdigest()
    token_encrypted = encrypt_key(raw_token)

    if existing_token:
        existing_token.token_hash = token_hash
        existing_token.token_encrypted = token_encrypted
        existing_token.label = label
        existing_token.revoked = False
        existing_token.created_at = datetime.now(timezone.utc)
        existing_token.last_used_at = None
        org_token = existing_token
    else:
        org_token = OrgToken(
            org_id=current_user.org_id,
            token_hash=token_hash,
            token_encrypted=token_encrypted,
            label=label,
        )
        db.add(org_token)

    await db.commit()
    await db.refresh(org_token)

    return OrgTokenCreateResponse(
        id=org_token.id,
        label=org_token.label,
        token_hint=raw_token[-4:],
        token=raw_token,
        revoked=org_token.revoked,
        created_at=org_token.created_at,
        last_used_at=org_token.last_used_at,
        otel_config_yaml=_build_otel_yaml(raw_token),
    )


@router.get("/org/token", response_model=OrgTokenResponse)
async def get_org_token(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    _require_role(current_user, _ADMIN_ROLES, "view org token")
    result = await db.execute(select(OrgToken).where(OrgToken.org_id == current_user.org_id))
    org_token = result.scalar_one_or_none()
    if not org_token:
        raise HTTPException(
            status_code=404,
            detail="No org token exists yet. Create one via POST /v1/org/token.",
        )
    return OrgTokenResponse(
        id=org_token.id,
        label=org_token.label,
        token_hint=org_token.token_hash[-4:],
        revoked=org_token.revoked,
        created_at=org_token.created_at,
        last_used_at=org_token.last_used_at,
    )


@router.post("/org/token/rotate", response_model=OrgTokenCreateResponse)
async def rotate_org_token(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Atomically replaces the org token. Old token is immediately invalid.
    User must update their collector config with the new token.
    """
    _require_role(current_user, _ADMIN_ROLES, "rotate org token")
    result = await db.execute(select(OrgToken).where(OrgToken.org_id == current_user.org_id))
    org_token = result.scalar_one_or_none()
    if not org_token:
        raise HTTPException(
            status_code=404,
            detail="No org token to rotate. Create one first via POST /v1/org/token.",
        )
    if org_token.revoked:
        raise HTTPException(
            status_code=409,
            detail="Token is already revoked. Create a new one via POST /v1/org/token.",
        )

    raw_token = secrets.token_urlsafe(32)
    org_token.token_hash = hashlib.sha256(raw_token.encode()).hexdigest()
    org_token.token_encrypted = encrypt_key(raw_token)
    org_token.last_used_at = None
    await db.commit()
    await db.refresh(org_token)

    return OrgTokenCreateResponse(
        id=org_token.id,
        label=org_token.label,
        token_hint=raw_token[-4:],
        token=raw_token,
        revoked=org_token.revoked,
        created_at=org_token.created_at,
        last_used_at=org_token.last_used_at,
        otel_config_yaml=_build_otel_yaml(raw_token),
    )


@router.delete("/org/token", status_code=200)
async def revoke_org_token(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Soft-revokes the org token. Data collection stops immediately.
    All auto-created services are preserved — no data is lost.
    """
    _require_role(current_user, _OWNER_ONLY, "revoke org token")
    result = await db.execute(select(OrgToken).where(OrgToken.org_id == current_user.org_id))
    org_token = result.scalar_one_or_none()
    if not org_token:
        raise HTTPException(status_code=404, detail="No org token found.")
    if org_token.revoked:
        raise HTTPException(status_code=409, detail="Token is already revoked.")

    org_token.revoked = True
    await db.commit()
    return {
        "status": "revoked",
        "warning": "Data collection has stopped. Your services and historical data are preserved. "
                   "Create a new token via POST /v1/org/token to resume collection.",
    }


# ── Reveal org token (OWNER only, returns decrypted value) ────────────────

@router.get("/org/token/reveal")
async def reveal_org_token(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    _require_role(current_user, _OWNER_ONLY, "reveal org token")
    result = await db.execute(select(OrgToken).where(OrgToken.org_id == current_user.org_id))
    org_token = result.scalar_one_or_none()
    if not org_token:
        raise HTTPException(status_code=404, detail="No org token found.")
    if org_token.revoked:
        raise HTTPException(status_code=409, detail="Token is revoked. Create a new one first.")
    if not org_token.token_encrypted:
        raise HTTPException(
            status_code=409,
            detail="Token was created before encrypted storage was added. Rotate it to get a revealable token.",
        )
    raw_token = decrypt_key(org_token.token_encrypted)
    return {"token": raw_token, "otel_config_yaml": _build_otel_yaml(raw_token)}


# ── Vertical soft delete / reactivate ─────────────────────────────────────

@router.delete("/verticals/{vertical_id}", status_code=200)
async def delete_vertical(
    vertical_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    _require_role(current_user, _ADMIN_ROLES, "delete verticals")
    await check_vertical_access(vertical_id, current_user, db)
    result = await db.execute(
        select(Vertical).where(Vertical.id == vertical_id, Vertical.org_id == current_user.org_id)
    )
    vertical = result.scalar_one_or_none()
    if not vertical or vertical.is_deleted:
        raise HTTPException(status_code=404, detail="Vertical not found.")

    # Count services and incidents for the warning message
    svc_count_r = await db.execute(
        select(func.count()).select_from(Service).where(Service.vertical_id == vertical_id)
    )
    svc_count = svc_count_r.scalar_one()

    _, plan = await _get_quota(current_user.org_id, db)
    grace_days = plan.soft_delete_grace_days

    now = datetime.now(timezone.utc)
    vertical.is_deleted = True
    vertical.deleted_at = now
    vertical.hard_delete_at = now + timedelta(days=grace_days)
    await db.commit()

    from app.services.notification_service import create_notification
    from app.models.org import NotificationType
    await create_notification(
        db, current_user.org_id, NotificationType.VERTICAL_DELETING,
        f"Vertical '{vertical.name}' scheduled for deletion",
        f"'{vertical.name}' and its {svc_count} service(s) will be permanently deleted in {grace_days} days. "
        "Reactivate it before then to cancel.",
        vertical_id=vertical_id,
        expires_in_days=grace_days + 1,
    )
    await db.commit()

    return {
        "status": "soft_deleted",
        "hard_delete_at": vertical.hard_delete_at.isoformat(),
        "warning": f"'{vertical.name}' and its {svc_count} service(s) will be permanently deleted in {grace_days} days. "
                   "Reactivate via POST /v1/verticals/{id}/reactivate to cancel.",
    }


@router.post("/verticals/{vertical_id}/reactivate", status_code=200)
async def reactivate_vertical(
    vertical_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    _require_role(current_user, _ADMIN_ROLES, "reactivate verticals")
    result = await db.execute(
        select(Vertical).where(Vertical.id == vertical_id, Vertical.org_id == current_user.org_id)
    )
    vertical = result.scalar_one_or_none()
    if not vertical:
        raise HTTPException(status_code=404, detail="Vertical not found.")
    if not vertical.is_deleted:
        raise HTTPException(status_code=409, detail="Vertical is not deleted.")

    vertical.is_deleted = False
    vertical.deleted_at = None
    vertical.hard_delete_at = None
    await db.commit()
    return {"status": "reactivated", "vertical_id": str(vertical_id)}


# ── Rotate ingest token ────────────────────────────────────────────────────

class RotateTokenResponse(BaseModel):
    ingest_token: str
    ingest_token_hint: str


@router.post("/services/{service_id}/rotate-token", response_model=RotateTokenResponse)
async def rotate_token(
    service_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(Service).where(Service.id == service_id, Service.org_id == current_user.org_id)
    )
    service = result.scalar_one_or_none()
    if not service:
        raise HTTPException(status_code=404, detail="Service not found")
    raw_token = secrets.token_urlsafe(32)
    service.ingest_token_hash = hashlib.sha256(raw_token.encode()).hexdigest()
    await db.commit()
    return RotateTokenResponse(ingest_token=raw_token, ingest_token_hint=raw_token[-4:])


# ── Test ping ─────────────────────────────────────────────────────────────

class PingResponse(BaseModel):
    ok: bool
    message: str
    received_at: Optional[str] = None


@router.post("/services/{service_id}/test-ping", response_model=PingResponse)
async def test_ping(
    service_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Write a synthetic log entry so the user can verify the pipeline is wired up."""
    from app.models.observability import LogEntry
    from app.models.service import Service as SvcModel
    from sqlalchemy import update as sa_update

    result = await db.execute(
        select(Service).where(Service.id == service_id, Service.org_id == current_user.org_id)
    )
    service = result.scalar_one_or_none()
    if not service:
        raise HTTPException(status_code=404, detail="Service not found")

    now = datetime.now(timezone.utc)
    entry = LogEntry(
        service_id=service.id,
        level="INFO",
        message="ObsAI test ping — connection verified ✓",
        timestamp=now,
        attributes={"source": "test-ping", "triggered_by": str(current_user.id)},
    )
    db.add(entry)
    await db.execute(
        sa_update(Service).where(Service.id == service.id).values(last_seen_at=now)
    )
    await db.commit()
    return PingResponse(ok=True, message="Test event written successfully.", received_at=now.isoformat())


@router.get("/services/{service_id}/connection-status", response_model=PingResponse)
async def connection_status(
    service_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Return whether this service has ever sent real data (last_seen_at is set)."""
    result = await db.execute(
        select(Service).where(Service.id == service_id, Service.org_id == current_user.org_id)
    )
    service = result.scalar_one_or_none()
    if not service:
        raise HTTPException(status_code=404, detail="Service not found")

    if service.last_seen_at:
        return PingResponse(
            ok=True,
            message="Data received from this service.",
            received_at=service.last_seen_at.isoformat(),
        )
    return PingResponse(ok=False, message="No data received yet.")


# ── Org LLM config ────────────────────────────────────────────────────────

class LLMConfigRequest(BaseModel):
    llm_provider: str
    api_key: str


class LLMConfigResponse(BaseModel):
    provider: str
    key_hint: str
    configured_at: str


def _encrypt_key(api_key: str) -> str:
    """AES-256 via Fernet (settings.credential_encryption_key must be a valid Fernet key)."""
    try:
        key = settings.credential_encryption_key
        # Pad/trim to ensure valid Fernet key (32 bytes -> base64url)
        key_bytes = key.encode()[:32].ljust(32, b"0")
        fernet_key = base64.urlsafe_b64encode(key_bytes)
        return Fernet(fernet_key).encrypt(api_key.encode()).decode()
    except Exception:
        # Fallback: store as-is if encryption key not configured properly
        return api_key


@router.put("/org/llm-config", response_model=LLMConfigResponse)
async def configure_llm(
    body: LLMConfigRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    # Upsert into alert_channels with type "llm_config"
    result = await db.execute(
        select(AlertChannel).where(
            AlertChannel.org_id == current_user.org_id,
            AlertChannel.channel_type == "llm_config",
        )
    )
    channel = result.scalar_one_or_none()
    encrypted = _encrypt_key(body.api_key)
    config_data = {"provider": body.llm_provider, "encrypted_key": encrypted}
    if channel:
        channel.config = config_data
    else:
        channel = AlertChannel(
            org_id=current_user.org_id,
            channel_type="llm_config",
            config=config_data,
        )
        db.add(channel)
    await db.commit()
    return LLMConfigResponse(
        provider=body.llm_provider,
        key_hint=body.api_key[-4:],
        configured_at=datetime.utcnow().isoformat(),
    )


# ── Org Slack webhook ─────────────────────────────────────────────────────

class SlackWebhookRequest(BaseModel):
    webhook_url: str


@router.put("/org/slack-webhook", status_code=200)
async def configure_slack(
    body: SlackWebhookRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(AlertChannel).where(
            AlertChannel.org_id == current_user.org_id,
            AlertChannel.channel_type == "slack",
        )
    )
    channel = result.scalar_one_or_none()
    if channel:
        channel.config = {"webhook_url": body.webhook_url}
    else:
        channel = AlertChannel(
            org_id=current_user.org_id,
            channel_type="slack",
            config={"webhook_url": body.webhook_url},
        )
        db.add(channel)
    await db.commit()
    return {"status": "ok"}


# ── Baselines ─────────────────────────────────────────────────────────────

class BaselineResponse(BaseModel):
    id: uuid.UUID
    service_id: uuid.UUID
    metric_name: str
    weekday: int
    hour: int
    minute_bucket: int
    p50: float
    p95: float
    std_dev: float
    sample_count: int
    last_updated: Optional[datetime]

    model_config = {"from_attributes": True}


class OrgUserOut(BaseModel):
    id: uuid.UUID
    email: str
    name: str
    role: str

    class Config:
        from_attributes = True


@router.get("/org/users", response_model=List[OrgUserOut])
async def list_org_users(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    _require_role(current_user, _ADMIN_ROLES, "list org users")
    result = await db.execute(
        select(User).where(User.org_id == current_user.org_id).order_by(User.name)
    )
    users = result.scalars().all()
    return [OrgUserOut(id=u.id, email=u.email, name=u.name, role=u.role.value) for u in users]




@router.get("/baselines", response_model=List[BaselineResponse])
async def list_baselines(
    service_id: Optional[uuid.UUID] = None,
    vertical_id: Optional[uuid.UUID] = None,
    metric_name: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    stmt = (
        select(Baseline)
        .join(Service, Baseline.service_id == Service.id)
        .where(Service.org_id == current_user.org_id)
        .order_by(Baseline.weekday, Baseline.hour, Baseline.minute_bucket)
    )
    if vertical_id:
        stmt = stmt.where(Service.vertical_id == vertical_id)
    if service_id:
        stmt = stmt.where(Baseline.service_id == service_id)
    if metric_name:
        stmt = stmt.where(Baseline.metric_name == metric_name)
    result = await db.execute(stmt)
    return result.scalars().all()
