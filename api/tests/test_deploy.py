"""
Tests for deploy event endpoints.

Covers:
- POST /ingest/deploy: records a deploy event (auth via service ingest token)
- GET /v1/services/{id}/deploys: lists deploy events for a service
- Invalid service token → 401
- Deploy event types: DEPLOYED, PR_MERGED, ROLLBACK
"""
import hashlib
import secrets

import pytest
from sqlalchemy import select

from app.models.observability import DeployEvent, DeployEventType
from tests.conftest import create_service, create_vertical, make_auth_headers


def _deploy_headers(raw_token: str) -> dict:
    return {"Authorization": f"Bearer {raw_token}"}


# ── POST /ingest/deploy ────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_record_deploy_event_deployed(client, db, owner):
    v = await create_vertical(db, owner["org"].id, "deploy-vert")
    svc, raw_token = await create_service(db, owner["org"].id, v.id, "deploy-svc")

    resp = await client.post(
        "/ingest/deploy",
        json={
            "event_type": "DEPLOYED",
            "commit_sha": "abc123",
            "version": "v1.2.3",
            "author": "alice",
            "branch": "main",
        },
        headers=_deploy_headers(raw_token),
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["event_type"] == "DEPLOYED"


@pytest.mark.asyncio
async def test_record_deploy_event_pr_merged(client, db, owner):
    v = await create_vertical(db, owner["org"].id, "pr-vert")
    svc, raw_token = await create_service(db, owner["org"].id, v.id, "pr-svc")

    resp = await client.post(
        "/ingest/deploy",
        json={"event_type": "PR_MERGED", "commit_sha": "def456", "pr_number": 42},
        headers=_deploy_headers(raw_token),
    )
    assert resp.status_code == 201
    assert resp.json()["event_type"] == "PR_MERGED"


@pytest.mark.asyncio
async def test_record_deploy_event_rollback(client, db, owner):
    v = await create_vertical(db, owner["org"].id, "rb-vert")
    svc, raw_token = await create_service(db, owner["org"].id, v.id, "rb-svc")

    resp = await client.post(
        "/ingest/deploy",
        json={"event_type": "ROLLBACK", "version": "v1.1.0"},
        headers=_deploy_headers(raw_token),
    )
    assert resp.status_code == 201


@pytest.mark.asyncio
async def test_deploy_event_saved_to_db(client, db, owner):
    v = await create_vertical(db, owner["org"].id, "db-deploy-vert")
    svc, raw_token = await create_service(db, owner["org"].id, v.id, "db-deploy-svc")

    await client.post(
        "/ingest/deploy",
        json={"event_type": "DEPLOYED", "commit_sha": "sha999", "version": "v2.0.0"},
        headers=_deploy_headers(raw_token),
    )

    events_r = await db.execute(
        select(DeployEvent).where(DeployEvent.service_id == svc.id)
    )
    events = events_r.scalars().all()
    assert len(events) == 1
    assert events[0].commit_sha == "sha999"


@pytest.mark.asyncio
async def test_deploy_invalid_token_returns_401(client):
    resp = await client.post(
        "/ingest/deploy",
        json={"event_type": "DEPLOYED"},
        headers={"Authorization": "Bearer invalid-token"},
    )
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_deploy_missing_auth_returns_401(client):
    resp = await client.post("/ingest/deploy", json={"event_type": "DEPLOYED"})
    assert resp.status_code == 401


# ── GET /v1/services/{id}/deploys ─────────────────────────────────────────────

@pytest.mark.asyncio
async def test_list_deploy_events_empty(client, db, owner):
    v = await create_vertical(db, owner["org"].id, "list-deploy-vert")
    svc, _ = await create_service(db, owner["org"].id, v.id, "list-deploy-svc")

    resp = await client.get(
        f"/v1/services/{svc.id}/deploys",
        headers=make_auth_headers(owner["user"]),
    )
    assert resp.status_code == 200
    assert isinstance(resp.json(), list)
    assert len(resp.json()) == 0


@pytest.mark.asyncio
async def test_list_deploy_events_returns_events(client, db, owner):
    v = await create_vertical(db, owner["org"].id, "list-dep2-vert")
    svc, raw_token = await create_service(db, owner["org"].id, v.id, "list-dep2-svc")

    await client.post(
        "/ingest/deploy",
        json={"event_type": "DEPLOYED", "version": "v1.0"},
        headers=_deploy_headers(raw_token),
    )
    await client.post(
        "/ingest/deploy",
        json={"event_type": "PR_MERGED", "commit_sha": "abc"},
        headers=_deploy_headers(raw_token),
    )

    resp = await client.get(
        f"/v1/services/{svc.id}/deploys",
        headers=make_auth_headers(owner["user"]),
    )
    assert resp.status_code == 200
    assert len(resp.json()) == 2


@pytest.mark.asyncio
async def test_list_deploy_events_wrong_org_returns_404(client, db, owner):
    from tests.conftest import _create_user_and_org
    from app.models.org import UserRole
    other_user, other_org, _ = await _create_user_and_org(
        db, email="other_dep@other.com", role=UserRole.OWNER, org_name="OtherDepOrg"
    )
    other_v = await create_vertical(db, other_org.id, "other-dep-vert")
    other_svc, _ = await create_service(db, other_org.id, other_v.id, "other-dep-svc")

    resp = await client.get(
        f"/v1/services/{other_svc.id}/deploys",
        headers=make_auth_headers(owner["user"]),
    )
    assert resp.status_code == 404
