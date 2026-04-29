"""
GitHub integration service.

Polls connected repos for new commits, fetches diffs, and queues them for LLM review.
Called by the APScheduler job every 10 minutes.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone, timedelta
from typing import Optional

import httpx

logger = logging.getLogger(__name__)

GITHUB_API = "https://api.github.com"
# Maximum diff size to send to LLM (characters). Large diffs are truncated.
MAX_DIFF_CHARS = 12_000


async def _gh_get(path: str, token: str, params: dict | None = None) -> dict | list | None:
    """Authenticated GET against the GitHub REST API."""
    async with httpx.AsyncClient(timeout=15) as client:
        resp = await client.get(
            f"{GITHUB_API}{path}",
            params=params,
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/vnd.github.v3+json",
                "X-GitHub-Api-Version": "2022-11-28",
            },
        )
    if resp.status_code == 200:
        return resp.json()
    logger.warning("GitHub API %s returned %d", path, resp.status_code)
    return None


async def fetch_commits_since(
    repo_full_name: str,
    branch: str,
    token: str,
    since: datetime,
) -> list[dict]:
    """Return commits on `branch` that were pushed after `since`."""
    data = await _gh_get(
        f"/repos/{repo_full_name}/commits",
        token,
        params={"sha": branch, "since": since.isoformat(), "per_page": 30},
    )
    return data if isinstance(data, list) else []


async def fetch_commit_detail(repo_full_name: str, sha: str, token: str) -> dict | None:
    """Return full commit object including files/diff stats."""
    return await _gh_get(f"/repos/{repo_full_name}/commits/{sha}", token)


def _extract_diff(commit_detail: dict) -> str:
    """Build a readable diff string from the commit detail files list."""
    lines: list[str] = []
    for f in commit_detail.get("files", []):
        filename = f.get("filename", "")
        status = f.get("status", "")
        additions = f.get("additions", 0)
        deletions = f.get("deletions", 0)
        patch = f.get("patch", "")
        lines.append(f"--- {filename} ({status}, +{additions}/-{deletions}) ---")
        if patch:
            lines.append(patch[:3000])   # cap per-file patch
    return "\n".join(lines)[:MAX_DIFF_CHARS]


async def poll_integration(integration_id: str) -> int:
    """
    Fetch new commits for one VerticalIntegration row, run LLM review on each,
    and persist CommitReview rows.

    Returns the number of commits reviewed.
    """
    from app.database import AsyncSessionLocal
    from app.models.service import VerticalIntegration, CommitReview, Vertical
    from app.services.encryption import decrypt_key
    from app.core.commit_reviewer import review_commit_diff
    from sqlalchemy import select
    from sqlalchemy.exc import IntegrityError

    async with AsyncSessionLocal() as db:
        result = await db.execute(
            select(VerticalIntegration).where(VerticalIntegration.id == integration_id)
        )
        integration = result.scalar_one_or_none()
        if not integration:
            return 0

        vertical_r = await db.execute(select(Vertical).where(Vertical.id == integration.vertical_id))
        vertical = vertical_r.scalar_one_or_none()
        org_id = vertical.org_id if vertical else None

        token = decrypt_key(integration.access_token_encrypted)
        since = integration.last_synced_at or (datetime.now(timezone.utc) - timedelta(days=7))

        commits = await fetch_commits_since(
            integration.repo_full_name, integration.branch, token, since
        )
        logger.info(
            "Integration %s: %d new commits on %s/%s",
            integration_id, len(commits), integration.repo_full_name, integration.branch
        )

        reviewed = 0
        for commit in commits:
            sha = commit.get("sha", "")
            if not sha:
                continue

            try:
                # Skip if already reviewed
                existing = await db.execute(
                    select(CommitReview).where(
                        CommitReview.integration_id == integration.id,
                        CommitReview.commit_sha == sha,
                    )
                )
                if existing.scalar_one_or_none():
                    continue

                detail = await fetch_commit_detail(integration.repo_full_name, sha, token)
                if not detail:
                    continue

                diff_text = _extract_diff(detail)
                stats = detail.get("stats", {})
                files = detail.get("files", [])
                commit_info = detail.get("commit", {})
                message = commit_info.get("message", "")
                author = commit_info.get("author", {}).get("name", "unknown")
                commit_url = detail.get("html_url", "")

                # LLM review (always returns a result — falls back gracefully)
                review = await review_commit_diff(
                    sha=sha,
                    message=message,
                    author=author,
                    repo=integration.repo_full_name,
                    branch=integration.branch,
                    diff=diff_text,
                    files_changed=len(files),
                    org_id=org_id,
                )

                row = CommitReview(
                    integration_id=integration.id,
                    vertical_id=integration.vertical_id,
                    commit_sha=sha[:40],
                    commit_message=message[:500] if message else None,
                    author=author,
                    branch=integration.branch,
                    repo_full_name=integration.repo_full_name,
                    commit_url=commit_url,
                    files_changed=len(files),
                    lines_added=stats.get("additions", 0),
                    lines_deleted=stats.get("deletions", 0),
                    summary=review.get("summary"),
                    findings=review.get("findings", []),
                    severity=review.get("severity", "INFO"),
                    confidence=review.get("confidence"),
                )
                db.add(row)
                try:
                    await db.commit()
                    reviewed += 1
                except IntegrityError:
                    await db.rollback()   # duplicate SHA race

            except Exception as exc:
                logger.exception("Failed to process commit %s: %s", sha, exc)
                await db.rollback()
                continue

        # Always update last_synced_at so next poll knows where to resume
        integration.last_synced_at = datetime.now(timezone.utc)
        await db.commit()

    return reviewed


async def run_github_poller():
    """APScheduler entry point — polls every active integration."""
    from app.database import AsyncSessionLocal
    from app.models.service import VerticalIntegration
    from sqlalchemy import select

    async with AsyncSessionLocal() as db:
        result = await db.execute(select(VerticalIntegration))
        integrations = result.scalars().all()
        ids = [str(i.id) for i in integrations]

    total = 0
    for iid in ids:
        try:
            total += await poll_integration(iid)
        except Exception as exc:
            logger.exception("Poller failed for integration %s: %s", iid, exc)

    if total:
        logger.info("GitHub poller: reviewed %d new commits across %d integrations", total, len(ids))
