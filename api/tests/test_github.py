"""
Tests for /v1/verticals/{id}/integrations and /v1/commit-reviews endpoints.

Covers:
- POST integration: connect repo (PAT stored encrypted)
- GET integrations: list for a vertical
- DELETE integration
- POST sync: manual re-sync (mocked GitHub API)
- GET commit-reviews: list (filter by severity, repo, branch)
- GET commit-reviews/{id}: detail
- POST commit-reviews/{id}/re-review: re-run LLM (mocked)
- Auth and org scoping
"""
from unittest.mock import AsyncMock, patch, MagicMock

import pytest
from sqlalchemy import select

from app.models.service import VerticalIntegration, CommitReview
from tests.conftest import create_vertical, make_auth_headers


async def _create_integration(db, vertical_id, org_id=None) -> VerticalIntegration:
    from app.services.encryption import encrypt_key
    vi = VerticalIntegration(
        vertical_id=vertical_id,
        repo_full_name="acme/backend",
        branch="main",
        access_token_encrypted=encrypt_key("ghp_testtoken"),
    )
    db.add(vi)
    await db.commit()
    await db.refresh(vi)
    return vi


async def _create_commit_review(
    db, integration_id, vertical_id, severity: str = "INFO"
) -> CommitReview:
    cr = CommitReview(
        integration_id=integration_id,
        vertical_id=vertical_id,
        commit_sha="abc123def456",
        commit_message="feat: add new endpoint",
        author="alice",
        branch="main",
        repo_full_name="acme/backend",
        files_changed=3,
        lines_added=50,
        lines_deleted=10,
        summary="Added new API endpoint",
        findings=[{"type": "INFO", "message": "Minor style issue"}],
        severity=severity,
        confidence=0.85,
    )
    db.add(cr)
    await db.commit()
    await db.refresh(cr)
    return cr


# ── GitHub Integrations ────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_connect_integration_success(client, db, owner):
    v = await create_vertical(db, owner["org"].id, "git-vert")

    with patch("app.api.github.asyncio") as mock_asyncio:
        mock_asyncio.create_task = lambda coro: coro.close()
        resp = await client.post(
            f"/v1/verticals/{v.id}/integrations",
            json={
                "repo_full_name": "acme/backend",
                "branch": "main",
                "access_token": "ghp_testtoken123",
            },
            headers=make_auth_headers(owner["user"]),
        )
    assert resp.status_code == 201
    data = resp.json()
    assert data["repo_full_name"] == "acme/backend"


@pytest.mark.asyncio
async def test_connect_integration_stores_encrypted_token(client, db, owner):
    from app.services.encryption import decrypt_key
    v = await create_vertical(db, owner["org"].id, "git-enc-vert")

    with patch("app.api.github.asyncio") as mock_asyncio:
        mock_asyncio.create_task = lambda coro: coro.close()
        await client.post(
            f"/v1/verticals/{v.id}/integrations",
            json={"repo_full_name": "acme/api", "branch": "main", "access_token": "ghp_secrettoken"},
            headers=make_auth_headers(owner["user"]),
        )

    vi_r = await db.execute(
        select(VerticalIntegration).where(VerticalIntegration.vertical_id == v.id)
    )
    vi = vi_r.scalar_one()
    # Token should be encrypted (not stored as plaintext)
    assert vi.access_token_encrypted != "ghp_secrettoken"
    assert decrypt_key(vi.access_token_encrypted) == "ghp_secrettoken"


@pytest.mark.asyncio
async def test_list_integrations(client, db, owner):
    v = await create_vertical(db, owner["org"].id, "list-git-vert")
    await _create_integration(db, v.id)

    resp = await client.get(
        f"/v1/verticals/{v.id}/integrations",
        headers=make_auth_headers(owner["user"]),
    )
    assert resp.status_code == 200
    assert len(resp.json()) == 1


@pytest.mark.asyncio
async def test_delete_integration(client, db, owner):
    v = await create_vertical(db, owner["org"].id, "del-git-vert")
    vi = await _create_integration(db, v.id)

    resp = await client.delete(
        f"/v1/verticals/{v.id}/integrations/{vi.id}",
        headers=make_auth_headers(owner["user"]),
    )
    assert resp.status_code == 200

    # Should be gone
    vi_r = await db.execute(
        select(VerticalIntegration).where(VerticalIntegration.id == vi.id)
    )
    assert vi_r.scalar_one_or_none() is None


@pytest.mark.asyncio
async def test_duplicate_integration_returns_error(client, db, owner):
    v = await create_vertical(db, owner["org"].id, "dup-git-vert")
    await _create_integration(db, v.id)

    with patch("app.api.github.asyncio") as mock_asyncio:
        mock_asyncio.create_task = lambda coro: coro.close()
        resp = await client.post(
            f"/v1/verticals/{v.id}/integrations",
            json={"repo_full_name": "acme/backend", "branch": "main", "access_token": "ghp_t"},
            headers=make_auth_headers(owner["user"]),
        )
    assert resp.status_code in (400, 409)


@pytest.mark.asyncio
async def test_manual_sync(client, db, owner):
    v = await create_vertical(db, owner["org"].id, "sync-vert")
    vi = await _create_integration(db, v.id)

    with patch("app.api.github.poll_integration", new_callable=AsyncMock), \
         patch("app.api.github.asyncio") as mock_asyncio:
        mock_asyncio.create_task = lambda coro: coro.close() or MagicMock()
        resp = await client.post(
            f"/v1/verticals/{v.id}/integrations/{vi.id}/sync",
            headers=make_auth_headers(owner["user"]),
        )
    assert resp.status_code == 200


# ── Commit Reviews ─────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_list_commit_reviews_empty(client, owner):
    resp = await client.get("/v1/commit-reviews", headers=make_auth_headers(owner["user"]))
    assert resp.status_code == 200
    assert isinstance(resp.json(), list)


@pytest.mark.asyncio
async def test_list_commit_reviews_returns_reviews(client, db, owner):
    v = await create_vertical(db, owner["org"].id, "cr-list-vert")
    vi = await _create_integration(db, v.id)
    await _create_commit_review(db, vi.id, v.id, severity="WARNING")

    resp = await client.get("/v1/commit-reviews", headers=make_auth_headers(owner["user"]))
    assert resp.status_code == 200
    assert len(resp.json()) >= 1


@pytest.mark.asyncio
async def test_list_commit_reviews_filter_by_severity(client, db, owner):
    v = await create_vertical(db, owner["org"].id, "cr-sev-vert")
    vi = await _create_integration(db, v.id)
    await _create_commit_review(db, vi.id, v.id, severity="CRITICAL")
    await _create_commit_review(db, vi.id, v.id, severity="INFO")

    resp = await client.get(
        "/v1/commit-reviews?severity=CRITICAL",
        headers=make_auth_headers(owner["user"]),
    )
    assert all(r["severity"] == "CRITICAL" for r in resp.json())


@pytest.mark.asyncio
async def test_get_commit_review_detail(client, db, owner):
    v = await create_vertical(db, owner["org"].id, "cr-detail-vert")
    vi = await _create_integration(db, v.id)
    cr = await _create_commit_review(db, vi.id, v.id)

    resp = await client.get(
        f"/v1/commit-reviews/{cr.id}",
        headers=make_auth_headers(owner["user"]),
    )
    assert resp.status_code == 200
    assert resp.json()["commit_sha"] == "abc123def456"


@pytest.mark.asyncio
async def test_get_commit_review_wrong_org_returns_404(client, db, owner):
    from tests.conftest import _create_user_and_org
    from app.models.org import UserRole
    other_user, other_org, _ = await _create_user_and_org(
        db, email="other_cr@other.com", role=UserRole.OWNER, org_name="OtherCROrg"
    )
    other_v = await create_vertical(db, other_org.id, "other-cr-vert")
    other_vi = await _create_integration(db, other_v.id)
    other_cr = await _create_commit_review(db, other_vi.id, other_v.id)

    resp = await client.get(
        f"/v1/commit-reviews/{other_cr.id}",
        headers=make_auth_headers(owner["user"]),
    )
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_re_review_commit(client, db, owner):
    v = await create_vertical(db, owner["org"].id, "rr-vert")
    vi = await _create_integration(db, v.id)
    cr = await _create_commit_review(db, vi.id, v.id)

    with patch("app.api.github.review_commit_diff", new_callable=AsyncMock) as mock_review:
        mock_review.return_value = {
            "summary": "Updated review",
            "severity": "INFO",
            "confidence": 0.9,
            "findings": [],
        }
        with patch("app.api.github.asyncio") as mock_asyncio:
            mock_asyncio.create_task = lambda coro: coro.close() or MagicMock()
            resp = await client.post(
                f"/v1/commit-reviews/{cr.id}/re-review",
                headers=make_auth_headers(owner["user"]),
            )
    assert resp.status_code == 200
