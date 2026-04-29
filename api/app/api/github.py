"""
GitHub integration API.

Endpoints:
  POST   /v1/verticals/{vertical_id}/integrations        — connect a repo+branch
  GET    /v1/verticals/{vertical_id}/integrations        — list integrations for a vertical
  DELETE /v1/verticals/{vertical_id}/integrations/{id}  — disconnect
  POST   /v1/verticals/{vertical_id}/integrations/{id}/sync  — manual sync now

  GET    /v1/commit-reviews          — list reviews (vertical_id required)
  GET    /v1/commit-reviews/{id}     — single review detail
  POST   /v1/commit-reviews/{id}/re-review  — re-run LLM on existing review
"""
import uuid
from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.middleware.auth import get_current_user
from app.models.org import User
from app.models.service import Vertical, VerticalIntegration, CommitReview
from app.services.encryption import encrypt_key, decrypt_key

router = APIRouter(tags=["github"])


# ── Schemas ───────────────────────────────────────────────────────────────────

class IntegrationCreate(BaseModel):
    repo_full_name: str       # "owner/repo"
    branch: str = "main"
    access_token: str         # GitHub PAT — stored encrypted


class IntegrationResponse(BaseModel):
    id: str
    vertical_id: str
    repo_full_name: str
    branch: str
    last_synced_at: Optional[datetime]
    created_at: datetime

    class Config:
        from_attributes = True


class FindingItem(BaseModel):
    category: str
    severity: str
    title: str
    description: str
    file_path: Optional[str]
    recommendation: str


class CommitReviewResponse(BaseModel):
    id: str
    integration_id: str
    vertical_id: str
    commit_sha: str
    commit_message: Optional[str]
    author: Optional[str]
    branch: Optional[str]
    repo_full_name: Optional[str]
    commit_url: Optional[str]
    pr_number: Optional[int]
    files_changed: int
    lines_added: int
    lines_deleted: int
    summary: Optional[str]
    findings: Optional[list]
    severity: str
    confidence: Optional[float]
    reviewed_at: datetime

    class Config:
        from_attributes = True


# ── Integration CRUD ──────────────────────────────────────────────────────────

async def _get_vertical(vertical_id: uuid.UUID, user: User, db: AsyncSession) -> Vertical:
    result = await db.execute(
        select(Vertical).where(Vertical.id == vertical_id, Vertical.org_id == user.org_id)
    )
    v = result.scalar_one_or_none()
    if not v:
        raise HTTPException(status_code=404, detail="Vertical not found")
    return v


@router.post("/v1/verticals/{vertical_id}/integrations", response_model=IntegrationResponse, status_code=201)
async def connect_repo(
    vertical_id: uuid.UUID,
    body: IntegrationCreate,
    background_tasks: BackgroundTasks,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await _get_vertical(vertical_id, current_user, db)

    # Check for duplicate
    existing = await db.execute(
        select(VerticalIntegration).where(
            VerticalIntegration.vertical_id == vertical_id,
            VerticalIntegration.repo_full_name == body.repo_full_name,
            VerticalIntegration.branch == body.branch,
        )
    )
    if existing.scalar_one_or_none():
        raise HTTPException(status_code=409, detail="This repo+branch is already connected to this vertical")

    integration = VerticalIntegration(
        vertical_id=vertical_id,
        repo_full_name=body.repo_full_name,
        branch=body.branch,
        access_token_encrypted=encrypt_key(body.access_token),
    )
    db.add(integration)
    await db.commit()
    await db.refresh(integration)

    # Kick off an immediate sync in the background
    background_tasks.add_task(_sync_integration, str(integration.id))

    return IntegrationResponse(
        id=str(integration.id),
        vertical_id=str(integration.vertical_id),
        repo_full_name=integration.repo_full_name,
        branch=integration.branch,
        last_synced_at=integration.last_synced_at,
        created_at=integration.created_at,
    )


@router.get("/v1/verticals/{vertical_id}/integrations", response_model=List[IntegrationResponse])
async def list_integrations(
    vertical_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await _get_vertical(vertical_id, current_user, db)
    result = await db.execute(
        select(VerticalIntegration).where(VerticalIntegration.vertical_id == vertical_id)
    )
    items = result.scalars().all()
    return [
        IntegrationResponse(
            id=str(i.id), vertical_id=str(i.vertical_id),
            repo_full_name=i.repo_full_name, branch=i.branch,
            last_synced_at=i.last_synced_at, created_at=i.created_at,
        )
        for i in items
    ]


@router.delete("/v1/verticals/{vertical_id}/integrations/{integration_id}", status_code=204)
async def disconnect_repo(
    vertical_id: uuid.UUID,
    integration_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await _get_vertical(vertical_id, current_user, db)
    result = await db.execute(
        select(VerticalIntegration).where(
            VerticalIntegration.id == integration_id,
            VerticalIntegration.vertical_id == vertical_id,
        )
    )
    integration = result.scalar_one_or_none()
    if not integration:
        raise HTTPException(status_code=404, detail="Integration not found")
    await db.delete(integration)
    await db.commit()


@router.post("/v1/verticals/{vertical_id}/integrations/{integration_id}/sync", status_code=202)
async def manual_sync(
    vertical_id: uuid.UUID,
    integration_id: uuid.UUID,
    background_tasks: BackgroundTasks,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await _get_vertical(vertical_id, current_user, db)
    result = await db.execute(
        select(VerticalIntegration).where(
            VerticalIntegration.id == integration_id,
            VerticalIntegration.vertical_id == vertical_id,
        )
    )
    if not result.scalar_one_or_none():
        raise HTTPException(status_code=404, detail="Integration not found")
    background_tasks.add_task(_sync_integration, str(integration_id))
    return {"status": "sync_queued"}


# ── Commit reviews ────────────────────────────────────────────────────────────

@router.get("/v1/commit-reviews", response_model=List[CommitReviewResponse])
async def list_commit_reviews(
    vertical_id: uuid.UUID,
    severity: Optional[str] = None,    # CRITICAL|WARNING|INFO|CLEAN
    repo_full_name: Optional[str] = None,
    branch: Optional[str] = None,
    limit: int = 50,
    offset: int = 0,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await _get_vertical(vertical_id, current_user, db)
    stmt = (
        select(CommitReview)
        .where(CommitReview.vertical_id == vertical_id)
        .order_by(CommitReview.reviewed_at.desc())
        .limit(limit)
        .offset(offset)
    )
    if severity:
        stmt = stmt.where(CommitReview.severity == severity.upper())
    if repo_full_name:
        stmt = stmt.where(CommitReview.repo_full_name == repo_full_name)
    if branch:
        stmt = stmt.where(CommitReview.branch == branch)

    result = await db.execute(stmt)
    reviews = result.scalars().all()
    return [_serialize(r) for r in reviews]


@router.get("/v1/commit-reviews/{review_id}", response_model=CommitReviewResponse)
async def get_commit_review(
    review_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(CommitReview)
        .join(Vertical, CommitReview.vertical_id == Vertical.id)
        .where(CommitReview.id == review_id, Vertical.org_id == current_user.org_id)
    )
    review = result.scalar_one_or_none()
    if not review:
        raise HTTPException(status_code=404, detail="Review not found")
    return _serialize(review)


@router.post("/v1/commit-reviews/{review_id}/re-review", response_model=CommitReviewResponse)
async def re_review_commit(
    review_id: uuid.UUID,
    background_tasks: BackgroundTasks,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(CommitReview)
        .join(Vertical, CommitReview.vertical_id == Vertical.id)
        .where(CommitReview.id == review_id, Vertical.org_id == current_user.org_id)
    )
    review = result.scalar_one_or_none()
    if not review:
        raise HTTPException(status_code=404, detail="Review not found")

    background_tasks.add_task(_re_review, str(review_id))
    return _serialize(review)


# ── Background helpers ────────────────────────────────────────────────────────

async def _sync_integration(integration_id: str):
    from app.services.github import poll_integration
    try:
        count = await poll_integration(integration_id)
        import logging
        logging.getLogger(__name__).info("Manual sync %s: %d commits reviewed", integration_id, count)
    except Exception as exc:
        import logging
        logging.getLogger(__name__).exception("Sync failed for %s: %s", integration_id, exc)


async def _re_review(review_id: str):
    from app.database import AsyncSessionLocal
    from app.models.service import CommitReview, VerticalIntegration, Vertical
    from app.services.encryption import decrypt_key
    from app.services.github import fetch_commit_detail, _extract_diff
    from app.core.commit_reviewer import review_commit_diff
    from sqlalchemy import select
    from datetime import datetime, timezone

    async with AsyncSessionLocal() as db:
        result = await db.execute(select(CommitReview).where(CommitReview.id == review_id))
        review = result.scalar_one_or_none()
        if not review:
            return

        int_result = await db.execute(
            select(VerticalIntegration).where(VerticalIntegration.id == review.integration_id)
        )
        integration = int_result.scalar_one_or_none()
        if not integration:
            return

        vertical_r = await db.execute(select(Vertical).where(Vertical.id == review.vertical_id))
        vertical = vertical_r.scalar_one_or_none()
        org_id = vertical.org_id if vertical else None

        token = decrypt_key(integration.access_token_encrypted)
        detail = await fetch_commit_detail(review.repo_full_name or integration.repo_full_name, review.commit_sha, token)
        if not detail:
            return

        diff_text = _extract_diff(detail)
        new_review = await review_commit_diff(
            sha=review.commit_sha,
            message=review.commit_message or "",
            author=review.author or "",
            repo=review.repo_full_name or integration.repo_full_name,
            branch=review.branch or integration.branch,
            diff=diff_text,
            files_changed=review.files_changed,
            org_id=org_id,
        )

        review.summary = new_review.get("summary")
        review.findings = new_review.get("findings", [])
        review.severity = new_review.get("severity", "INFO")
        review.confidence = new_review.get("confidence")
        review.reviewed_at = datetime.now(timezone.utc)
        await db.commit()


def _serialize(r: CommitReview) -> CommitReviewResponse:
    return CommitReviewResponse(
        id=str(r.id), integration_id=str(r.integration_id), vertical_id=str(r.vertical_id),
        commit_sha=r.commit_sha, commit_message=r.commit_message, author=r.author,
        branch=r.branch, repo_full_name=r.repo_full_name, commit_url=r.commit_url,
        pr_number=r.pr_number, files_changed=r.files_changed, lines_added=r.lines_added,
        lines_deleted=r.lines_deleted, summary=r.summary, findings=r.findings,
        severity=r.severity, confidence=r.confidence, reviewed_at=r.reviewed_at,
    )
