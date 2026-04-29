"""
Generic deploy event ingestion.

Any CI/CD system (GitHub Actions, GitLab CI, Jenkins, CircleCI, etc.)
can push a deploy event here using the service's ingest token.

POST /ingest/deploy
Authorization: Bearer <ingest_token>

Body is intentionally open — only event_type is required.
All other fields are optional metadata to aid incident correlation.
"""
import hashlib
from datetime import datetime, timezone
from typing import Optional, List
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Header
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from pydantic import BaseModel

from app.database import get_db
from app.models.service import Service
from app.models.observability import DeployEvent, DeployEventType

router = APIRouter(tags=["deploy"])


class DeployEventCreate(BaseModel):
    """
    Generic deploy event. Fields are CI/CD-agnostic.
    The caller decides what metadata to include — we store whatever is sent.
    """
    event_type: str = "DEPLOYED"           # DEPLOYED | ROLLBACK | PR_MERGED
    commit_sha: Optional[str] = None       # Git commit hash (any length)
    version: Optional[str] = None          # Semantic version, image tag, etc.
    author: Optional[str] = None           # Who triggered the deploy
    branch: Optional[str] = None           # Source branch
    pr_number: Optional[int] = None        # PR number if applicable
    diff_summary: Optional[str] = None     # Human-readable summary of changes
    metadata: Optional[dict] = None        # Any extra key/value pairs


class DeployEventResponse(BaseModel):
    id: UUID
    service_id: UUID
    event_type: str
    commit_sha: Optional[str]
    version: Optional[str]
    author: Optional[str]
    branch: Optional[str]
    pr_number: Optional[int]
    diff_summary: Optional[str]
    event_at: datetime

    model_config = {"from_attributes": True}


class DeployEventListResponse(BaseModel):
    events: List[DeployEventResponse]
    total: int


@router.post("/ingest/deploy", response_model=DeployEventResponse, status_code=201)
async def record_deploy(
    body: DeployEventCreate,
    db: AsyncSession = Depends(get_db),
    authorization: Optional[str] = Header(default=None),
):
    """
    Push a deploy event for any service.
    Authenticated via the service's ingest token (same token used for metrics/logs).
    """
    token = None
    if authorization and authorization.startswith("Bearer "):
        token = authorization[7:]
    if not token:
        raise HTTPException(status_code=401, detail="Bearer token required")

    token_hash = hashlib.sha256(token.encode()).hexdigest()
    result = await db.execute(select(Service).where(Service.ingest_token_hash == token_hash))
    service = result.scalar_one_or_none()
    if not service:
        raise HTTPException(status_code=401, detail="Invalid ingest token")

    try:
        event_type = DeployEventType(body.event_type.upper())
    except ValueError:
        event_type = DeployEventType.DEPLOYED

    deploy = DeployEvent(
        service_id=service.id,
        event_type=event_type,
        commit_sha=body.commit_sha,
        pr_number=body.pr_number,
        diff_summary=body.diff_summary,
        author=body.author,
        branch=body.branch,
        event_at=datetime.now(timezone.utc),
    )
    db.add(deploy)

    # Touch service last_seen_at
    service.last_seen_at = datetime.now(timezone.utc)

    await db.commit()
    await db.refresh(deploy)
    return deploy


@router.get("/v1/services/{service_id}/deploys", response_model=DeployEventListResponse)
async def list_deploys(
    service_id: UUID,
    limit: int = 50,
    offset: int = 0,
    db: AsyncSession = Depends(get_db),
):
    """List deploy history for a service (used by incident detail page for correlation)."""
    from sqlalchemy import func
    from app.middleware.auth import get_current_user
    from fastapi import Depends as FDepends

    total_r = await db.execute(
        select(func.count()).where(DeployEvent.service_id == service_id)
    )
    total = total_r.scalar_one()

    events_r = await db.execute(
        select(DeployEvent)
        .where(DeployEvent.service_id == service_id)
        .order_by(DeployEvent.event_at.desc())
        .limit(limit)
        .offset(offset)
    )
    events = events_r.scalars().all()
    return DeployEventListResponse(events=events, total=total)
