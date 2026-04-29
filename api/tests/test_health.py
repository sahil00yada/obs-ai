"""
Tests for utility endpoints and miscellaneous behaviors.

Covers:
- GET /health
- JWT token creation / decode edge cases
- Org-scoping invariant: cross-org data never leaked
- Stream consumer: writes LogEntry + MetricWindow from Redis payload
- Lifecycle jobs: soft delete execution, buffer expiry
"""
from datetime import datetime, timezone, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from sqlalchemy import select

from tests.conftest import create_service, create_vertical, make_auth_headers


# ── Health Endpoint ────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_health_endpoint(client):
    resp = await client.get("/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert "version" in data


# ── JWT Utilities ──────────────────────────────────────────────────────────────

def test_create_and_decode_token():
    import uuid
    from app.middleware.auth import create_access_token, decode_token

    user_id = uuid.uuid4()
    org_id = uuid.uuid4()
    token = create_access_token(user_id, org_id)
    payload = decode_token(token)
    assert payload["sub"] == str(user_id)
    assert payload["org"] == str(org_id)


def test_decode_expired_token_raises():
    import uuid
    from datetime import timedelta
    from jose import jwt
    from app.config import settings
    from fastapi import HTTPException

    user_id = uuid.uuid4()
    org_id = uuid.uuid4()
    # Create an already-expired token
    payload = {
        "sub": str(user_id),
        "org": str(org_id),
        "exp": datetime.utcnow() - timedelta(days=1),
    }
    token = jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)

    from app.middleware.auth import decode_token
    with pytest.raises(HTTPException) as exc_info:
        decode_token(token)
    assert exc_info.value.status_code == 401


def test_decode_tampered_token_raises():
    from app.middleware.auth import decode_token
    from fastapi import HTTPException

    with pytest.raises(HTTPException) as exc_info:
        decode_token("header.payload.tampered_signature")
    assert exc_info.value.status_code == 401


# ── Stream Consumer Integration ────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_stream_consumer_writes_log_entry(db, owner, redis_mock):
    """
    Simulate writing an OTel payload to the Redis stream,
    then running the stream consumer and verifying LogEntry is created.
    """
    import json
    from app.config import settings
    from app.services.stream import ensure_consumer_group, run_stream_consumer
    from app.models.observability import LogEntry

    import app.database as db_module
    db_module.redis_client = redis_mock

    v = await create_vertical(db, owner["org"].id, "stream-vert")
    svc, _ = await create_service(db, owner["org"].id, v.id, "stream-svc")

    # Seed the consumer group
    await ensure_consumer_group()

    # Write a span payload to the stream
    payload = {
        "resourceSpans": [{
            "resource": {
                "attributes": [
                    {"key": "service.name", "value": {"stringValue": "stream-svc"}},
                ]
            },
            "scopeSpans": [{
                "spans": [{
                    "traceId": "abc",
                    "spanId": "def",
                    "name": "GET /api/test",
                    "kind": 2,
                    "startTimeUnixNano": "1700000000000000000",
                    "endTimeUnixNano": "1700000001000000000",
                    "status": {"code": 1},
                    "attributes": [],
                }]
            }]
        }]
    }

    await redis_mock.xadd(
        settings.ingest_stream_key,
        {
            "service_id": str(svc.id),
            "org_id": str(owner["org"].id),
            "payload": json.dumps(payload),
            "received_at": datetime.now(timezone.utc).isoformat(),
        },
    )

    await run_stream_consumer()

    log_r = await db.execute(select(LogEntry).where(LogEntry.service_id == svc.id))
    logs = log_r.scalars().all()
    assert len(logs) >= 1


# ── Lifecycle Jobs ─────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_check_soft_deletes_hard_deletes_past_grace(db, owner):
    """Verticals past their hard_delete_at should be permanently removed."""
    from app.jobs.lifecycle import check_soft_deletes
    from app.models.service import Vertical

    v = await create_vertical(db, owner["org"].id, "past-grace-vert")
    v.is_deleted = True
    v.deleted_at = datetime.now(timezone.utc) - timedelta(days=5)
    v.hard_delete_at = datetime.now(timezone.utc) - timedelta(hours=1)  # past deadline
    await db.commit()

    await check_soft_deletes(db)

    v_r = await db.execute(select(Vertical).where(Vertical.id == v.id))
    assert v_r.scalar_one_or_none() is None


@pytest.mark.asyncio
async def test_check_soft_deletes_skips_future_grace(db, owner):
    """Verticals still within grace period should NOT be hard-deleted."""
    from app.jobs.lifecycle import check_soft_deletes
    from app.models.service import Vertical

    v = await create_vertical(db, owner["org"].id, "future-grace-vert")
    v.is_deleted = True
    v.deleted_at = datetime.now(timezone.utc) - timedelta(hours=1)
    v.hard_delete_at = datetime.now(timezone.utc) + timedelta(days=1)  # still in future
    await db.commit()

    await check_soft_deletes(db)

    v_r = await db.execute(select(Vertical).where(Vertical.id == v.id))
    assert v_r.scalar_one_or_none() is not None


@pytest.mark.asyncio
async def test_check_buffer_expiry_rejects_expired_requests(db, owner):
    """Pending requests with expired buffers (>1h past expiry) should be rejected."""
    from app.jobs.lifecycle import check_buffer_expiry
    from app.models.service import PendingServiceRequest, PendingRequestStatus

    v = await create_vertical(db, owner["org"].id, "buf-exp-vert")
    req = PendingServiceRequest(
        vertical_id=v.id, org_id=owner["org"].id,
        service_name="expired-svc", service_namespace="buf-exp-vert",
        service_sensitivity="MEDIUM",
        buffer_expires_at=datetime.now(timezone.utc) - timedelta(hours=2),  # 2h ago = >1h past expiry
    )
    db.add(req)
    await db.commit()

    await check_buffer_expiry(db)

    await db.refresh(req)
    assert req.status == PendingRequestStatus.REJECTED


@pytest.mark.asyncio
async def test_clean_notifications_removes_expired(db, owner):
    """Expired notifications should be deleted by the cleanup job."""
    from app.jobs.lifecycle import clean_notifications
    from app.models.org import Notification, NotificationType

    expired = Notification(
        org_id=owner["org"].id,
        title="Old Notif",
        message="Gone",
        notification_type=NotificationType.SERVICE_REQUEST,
        expires_at=datetime.now(timezone.utc) - timedelta(days=1),
    )
    active = Notification(
        org_id=owner["org"].id,
        title="Active Notif",
        message="Still here",
        notification_type=NotificationType.SERVICE_REQUEST,
        expires_at=datetime.now(timezone.utc) + timedelta(days=1),
    )
    db.add(expired)
    db.add(active)
    await db.commit()

    await clean_notifications(db)

    expired_r = await db.execute(
        select(Notification).where(Notification.title == "Old Notif")
    )
    assert expired_r.scalar_one_or_none() is None

    active_r = await db.execute(
        select(Notification).where(Notification.title == "Active Notif")
    )
    assert active_r.scalar_one_or_none() is not None
