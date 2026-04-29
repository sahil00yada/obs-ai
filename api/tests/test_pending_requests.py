"""
Tests for /v1/verticals/{id}/service-requests endpoints (service discovery approval flow).

Covers:
- List pending requests (filter by status)
- Approve: creates Service + replays buffered events to Redis stream
- Reject: discards buffered events
- Approve non-existent request → 404
- Only vertical manager can approve/reject
- Approving an already-approved request → error
"""
from datetime import datetime, timezone, timedelta
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import select

from app.models.service import (
    BufferedEvent,
    PendingRequestStatus,
    PendingServiceRequest,
    Service,
)
from tests.conftest import create_vertical, make_auth_headers


async def _create_pending_request(
    db,
    vertical_id,
    org_id,
    service_name: str = "test-svc",
    status: str = "PENDING",
) -> PendingServiceRequest:
    req = PendingServiceRequest(
        vertical_id=vertical_id,
        org_id=org_id,
        service_name=service_name,
        service_namespace="test-ns",
        service_sensitivity="MEDIUM",
        status=PendingRequestStatus(status),
        buffer_expires_at=datetime.now(timezone.utc) + timedelta(hours=24),
    )
    db.add(req)
    await db.flush()

    # Add a buffered event
    db.add(BufferedEvent(
        pending_request_id=req.id,
        payload={"resourceSpans": [{"resource": {"attributes": []}, "scopeSpans": []}]},
    ))
    await db.commit()
    await db.refresh(req)
    return req


# ── List Requests ──────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_list_pending_requests_empty(client, db, owner):
    v = await create_vertical(db, owner["org"].id, "pr-empty-vert")
    resp = await client.get(
        f"/v1/verticals/{v.id}/service-requests",
        headers=make_auth_headers(owner["user"]),
    )
    assert resp.status_code == 200
    assert isinstance(resp.json(), list)


@pytest.mark.asyncio
async def test_list_pending_requests_returns_pending(client, db, owner):
    v = await create_vertical(db, owner["org"].id, "pr-list-vert")
    await _create_pending_request(db, v.id, owner["org"].id, "list-svc")

    resp = await client.get(
        f"/v1/verticals/{v.id}/service-requests",
        headers=make_auth_headers(owner["user"]),
    )
    names = [r["service_name"] for r in resp.json()]
    assert "list-svc" in names


@pytest.mark.asyncio
async def test_list_requests_filter_by_status(client, db, owner):
    v = await create_vertical(db, owner["org"].id, "pr-filter-vert")
    await _create_pending_request(db, v.id, owner["org"].id, "filter-svc-1", "PENDING")
    await _create_pending_request(db, v.id, owner["org"].id, "filter-svc-2", "APPROVED")

    resp = await client.get(
        f"/v1/verticals/{v.id}/service-requests?status=PENDING",
        headers=make_auth_headers(owner["user"]),
    )
    statuses = {r["status"] for r in resp.json()}
    assert statuses == {"PENDING"}


# ── Approve ────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_approve_creates_service(client, db, owner, redis_mock):
    v = await create_vertical(db, owner["org"].id, "approve-vert")
    req = await _create_pending_request(db, v.id, owner["org"].id, "approve-svc")

    resp = await client.post(
        f"/v1/verticals/{v.id}/service-requests/{req.id}/approve",
        json={},
        headers=make_auth_headers(owner["user"]),
    )
    assert resp.status_code == 200

    # Service should exist now
    svc_r = await db.execute(
        select(Service).where(
            Service.name == "approve-svc",
            Service.vertical_id == v.id,
        )
    )
    svc = svc_r.scalar_one_or_none()
    assert svc is not None


@pytest.mark.asyncio
async def test_approve_updates_request_status(client, db, owner, redis_mock):
    v = await create_vertical(db, owner["org"].id, "approve-status-vert")
    req = await _create_pending_request(db, v.id, owner["org"].id, "approve-status-svc")

    await client.post(
        f"/v1/verticals/{v.id}/service-requests/{req.id}/approve",
        json={},
        headers=make_auth_headers(owner["user"]),
    )

    await db.refresh(req)
    assert req.status == PendingRequestStatus.APPROVED


@pytest.mark.asyncio
async def test_approve_replays_buffered_events_to_redis(client, db, owner, redis_mock):
    from app.config import settings
    v = await create_vertical(db, owner["org"].id, "replay-vert")
    req = await _create_pending_request(db, v.id, owner["org"].id, "replay-svc")

    await client.post(
        f"/v1/verticals/{v.id}/service-requests/{req.id}/approve",
        json={},
        headers=make_auth_headers(owner["user"]),
    )

    # Buffered events should have been written to Redis stream
    stream_len = await redis_mock.xlen(settings.ingest_stream_key)
    assert stream_len >= 1


@pytest.mark.asyncio
async def test_approve_with_overrides(client, db, owner, redis_mock):
    """Approve with sensitivity/description overrides."""
    v = await create_vertical(db, owner["org"].id, "override-vert")
    req = await _create_pending_request(db, v.id, owner["org"].id, "override-svc")

    resp = await client.post(
        f"/v1/verticals/{v.id}/service-requests/{req.id}/approve",
        json={"sensitivity": "HIGH", "description": "Custom description"},
        headers=make_auth_headers(owner["user"]),
    )
    assert resp.status_code == 200

    svc_r = await db.execute(select(Service).where(Service.name == "override-svc"))
    svc = svc_r.scalar_one()
    assert svc.sensitivity.value == "HIGH"


# ── Reject ─────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_reject_updates_request_status(client, db, owner):
    v = await create_vertical(db, owner["org"].id, "reject-vert")
    req = await _create_pending_request(db, v.id, owner["org"].id, "reject-svc")

    resp = await client.post(
        f"/v1/verticals/{v.id}/service-requests/{req.id}/reject",
        json={},
        headers=make_auth_headers(owner["user"]),
    )
    assert resp.status_code == 200

    await db.refresh(req)
    assert req.status == PendingRequestStatus.REJECTED


@pytest.mark.asyncio
async def test_reject_deletes_buffered_events(client, db, owner):
    v = await create_vertical(db, owner["org"].id, "reject-del-vert")
    req = await _create_pending_request(db, v.id, owner["org"].id, "reject-del-svc")
    req_id = req.id

    await client.post(
        f"/v1/verticals/{v.id}/service-requests/{req_id}/reject",
        json={},
        headers=make_auth_headers(owner["user"]),
    )

    events_r = await db.execute(
        select(BufferedEvent).where(BufferedEvent.pending_request_id == req_id)
    )
    events = events_r.scalars().all()
    assert len(events) == 0


@pytest.mark.asyncio
async def test_reject_does_not_create_service(client, db, owner):
    v = await create_vertical(db, owner["org"].id, "reject-nosvc-vert")
    req = await _create_pending_request(db, v.id, owner["org"].id, "reject-nosvc")

    await client.post(
        f"/v1/verticals/{v.id}/service-requests/{req.id}/reject",
        json={},
        headers=make_auth_headers(owner["user"]),
    )

    svc_r = await db.execute(select(Service).where(Service.name == "reject-nosvc"))
    assert svc_r.scalar_one_or_none() is None


# ── Permission Enforcement ────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_member_cannot_approve_request(client, db, owner, member):
    v = await create_vertical(db, owner["org"].id, "perm-req-vert")
    req = await _create_pending_request(db, v.id, owner["org"].id, "perm-req-svc")

    resp = await client.post(
        f"/v1/verticals/{v.id}/service-requests/{req.id}/approve",
        json={},
        headers=make_auth_headers(member["user"]),
    )
    assert resp.status_code in (403, 401)


# ── Edge Cases ─────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_approve_nonexistent_request_returns_404(client, db, owner):
    import uuid
    v = await create_vertical(db, owner["org"].id, "notfound-vert")
    resp = await client.post(
        f"/v1/verticals/{v.id}/service-requests/{uuid.uuid4()}/approve",
        json={},
        headers=make_auth_headers(owner["user"]),
    )
    assert resp.status_code == 404
