"""
Tests for /ingest endpoint (OTel data ingestion pipeline).

Covers:
- Valid ingest with known service → accepted + pushed to Redis stream
- Missing auth header → 401
- Revoked org token → 401
- Missing required OTel fields → 400 + MISSING_FIELDS notification
- Invalid sensitivity value → 400
- Namespace mismatch (no matching vertical) → buffered + NAMESPACE_MISMATCH notification
- Unknown service (valid namespace) → creates PendingServiceRequest + buffers event
- Known service → updates last_seen_at
- Sensitivity change request for existing service
- Gzip-compressed payload handling
- Service already has pending request → additional events buffered to same request
- Pending request quota enforcement
"""
import gzip
import hashlib
import json
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import select

from tests.conftest import (
    build_otel_payload,
    create_service,
    create_vertical,
    make_auth_headers,
)


def _bearer(raw_token: str) -> dict:
    return {"Authorization": f"Bearer {raw_token}"}


# ── Auth enforcement ───────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_ingest_missing_auth_returns_401(client):
    resp = await client.post("/ingest", json=build_otel_payload("svc", "ns"))
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_ingest_invalid_token_returns_401(client):
    resp = await client.post(
        "/ingest",
        json=build_otel_payload("svc", "ns"),
        headers={"Authorization": "Bearer notarealtoken"},
    )
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_ingest_revoked_token_returns_401(client, db, owner):
    from app.models.service import OrgToken
    # Revoke the org token
    token_r = await db.execute(select(OrgToken).where(OrgToken.org_id == owner["org"].id))
    token = token_r.scalar_one()
    token.revoked = True
    await db.commit()

    resp = await client.post(
        "/ingest",
        json=build_otel_payload("svc", "ns"),
        headers=_bearer(owner["token"]),
    )
    assert resp.status_code == 401
    assert "revoked" in resp.json()["detail"].lower()


@pytest.mark.asyncio
async def test_ingest_bearer_scheme_required(client, owner):
    resp = await client.post(
        "/ingest",
        json=build_otel_payload("svc", "ns"),
        headers={"Authorization": owner["token"]},  # no "Bearer " prefix
    )
    assert resp.status_code == 401


# ── Field validation ───────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_ingest_missing_service_name_returns_400(client, owner):
    payload = {
        "resourceSpans": [{
            "resource": {
                "attributes": [
                    {"key": "service.namespace", "value": {"stringValue": "backend"}},
                    {"key": "service.sensitivity", "value": {"stringValue": "MEDIUM"}},
                ]
            },
            "scopeSpans": [],
        }]
    }
    resp = await client.post("/ingest", json=payload, headers=_bearer(owner["token"]))
    assert resp.status_code == 400
    assert "service.name" in resp.json()["detail"]


@pytest.mark.asyncio
async def test_ingest_invalid_sensitivity_returns_400(client, db, owner):
    v = await create_vertical(db, owner["org"].id, "backend")
    resp = await client.post(
        "/ingest",
        json=build_otel_payload("my-svc", "backend", sensitivity="EXTREME"),
        headers=_bearer(owner["token"]),
    )
    assert resp.status_code == 400
    assert "sensitivity" in resp.json()["detail"].lower()


@pytest.mark.asyncio
async def test_ingest_invalid_json_returns_400(client, owner):
    resp = await client.post(
        "/ingest",
        content=b"not json at all",
        headers={**_bearer(owner["token"]), "Content-Type": "application/json"},
    )
    assert resp.status_code == 400


# ── Namespace mismatch ────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_ingest_namespace_mismatch_returns_buffered(client, db, owner):
    # No vertical named "unknown-ns" exists
    resp = await client.post(
        "/ingest",
        json=build_otel_payload("my-svc", "unknown-ns"),
        headers=_bearer(owner["token"]),
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "buffered"
    assert "namespace" in resp.json()["message"].lower()


@pytest.mark.asyncio
async def test_ingest_namespace_mismatch_creates_notification(client, db, owner):
    from app.models.org import Notification, NotificationType
    resp = await client.post(
        "/ingest",
        json=build_otel_payload("svc", "nonexistent-vertical"),
        headers=_bearer(owner["token"]),
    )
    assert resp.status_code == 200
    notif_r = await db.execute(
        select(Notification).where(
            Notification.org_id == owner["org"].id,
            Notification.notification_type == NotificationType.NAMESPACE_MISMATCH,
        )
    )
    assert notif_r.scalar_one_or_none() is not None


@pytest.mark.asyncio
async def test_ingest_namespace_is_case_sensitive(client, db, owner):
    """Vertical 'Backend' should NOT match namespace 'backend'."""
    await create_vertical(db, owner["org"].id, "Backend")
    resp = await client.post(
        "/ingest",
        json=build_otel_payload("svc", "backend"),  # lowercase
        headers=_bearer(owner["token"]),
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "buffered"


# ── Unknown service → pending request ─────────────────────────────────────────

@pytest.mark.asyncio
async def test_ingest_unknown_service_creates_pending_request(client, db, owner):
    from app.models.service import PendingServiceRequest, PendingRequestStatus
    await create_vertical(db, owner["org"].id, "payments")

    resp = await client.post(
        "/ingest",
        json=build_otel_payload("checkout-svc", "payments"),
        headers=_bearer(owner["token"]),
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "buffered"

    req_r = await db.execute(
        select(PendingServiceRequest).where(
            PendingServiceRequest.service_name == "checkout-svc",
            PendingServiceRequest.status == PendingRequestStatus.PENDING,
        )
    )
    req = req_r.scalar_one_or_none()
    assert req is not None


@pytest.mark.asyncio
async def test_ingest_unknown_service_buffers_event(client, db, owner):
    from app.models.service import PendingServiceRequest, BufferedEvent
    await create_vertical(db, owner["org"].id, "auth")

    await client.post(
        "/ingest",
        json=build_otel_payload("auth-svc", "auth"),
        headers=_bearer(owner["token"]),
    )

    req_r = await db.execute(
        select(PendingServiceRequest).where(PendingServiceRequest.service_name == "auth-svc")
    )
    req = req_r.scalar_one()

    events_r = await db.execute(
        select(BufferedEvent).where(BufferedEvent.pending_request_id == req.id)
    )
    events = events_r.scalars().all()
    assert len(events) == 1


@pytest.mark.asyncio
async def test_ingest_additional_events_buffer_to_existing_request(client, db, owner):
    from app.models.service import PendingServiceRequest, BufferedEvent
    await create_vertical(db, owner["org"].id, "orders")

    payload = build_otel_payload("order-svc", "orders")
    await client.post("/ingest", json=payload, headers=_bearer(owner["token"]))
    await client.post("/ingest", json=payload, headers=_bearer(owner["token"]))
    await client.post("/ingest", json=payload, headers=_bearer(owner["token"]))

    req_r = await db.execute(
        select(PendingServiceRequest).where(PendingServiceRequest.service_name == "order-svc")
    )
    req = req_r.scalar_one()

    events_r = await db.execute(
        select(BufferedEvent).where(BufferedEvent.pending_request_id == req.id)
    )
    events = events_r.scalars().all()
    assert len(events) == 3


# ── Known service → accepted ──────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_ingest_known_service_accepted(client, db, owner, redis_mock):
    v = await create_vertical(db, owner["org"].id, "infra")
    svc, _ = await create_service(db, owner["org"].id, v.id, "db-service")

    resp = await client.post(
        "/ingest",
        json=build_otel_payload("db-service", "infra"),
        headers=_bearer(owner["token"]),
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "accepted"
    assert data["service_name"] == "db-service"


@pytest.mark.asyncio
async def test_ingest_known_service_updates_last_seen_at(client, db, owner):
    from app.models.service import Service
    v = await create_vertical(db, owner["org"].id, "frontend")
    svc, _ = await create_service(db, owner["org"].id, v.id, "web-app")

    assert svc.last_seen_at is None

    await client.post(
        "/ingest",
        json=build_otel_payload("web-app", "frontend"),
        headers=_bearer(owner["token"]),
    )

    await db.refresh(svc)
    assert svc.last_seen_at is not None


@pytest.mark.asyncio
async def test_ingest_known_service_pushes_to_redis_stream(client, db, owner, redis_mock):
    from app.config import settings
    v = await create_vertical(db, owner["org"].id, "streaming")
    await create_service(db, owner["org"].id, v.id, "kafka-consumer")

    await client.post(
        "/ingest",
        json=build_otel_payload("kafka-consumer", "streaming"),
        headers=_bearer(owner["token"]),
    )

    stream_len = await redis_mock.xlen(settings.ingest_stream_key)
    assert stream_len >= 1


# ── Gzip payload ──────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_ingest_accepts_gzip_payload(client, db, owner, redis_mock):
    v = await create_vertical(db, owner["org"].id, "gzip-vertical")
    await create_service(db, owner["org"].id, v.id, "gzip-svc")

    raw = json.dumps(build_otel_payload("gzip-svc", "gzip-vertical")).encode()
    compressed = gzip.compress(raw)

    resp = await client.post(
        "/ingest",
        content=compressed,
        headers={**_bearer(owner["token"]), "Content-Type": "application/json"},
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "accepted"


# ── Sensitivity change request ────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_ingest_sensitivity_change_creates_pending_request(client, db, owner):
    from app.models.service import PendingServiceRequest
    v = await create_vertical(db, owner["org"].id, "ml")
    # Service created as MEDIUM
    await create_service(db, owner["org"].id, v.id, "model-server", sensitivity="MEDIUM")

    # Ingest with HIGH sensitivity — should flag a change request
    resp = await client.post(
        "/ingest",
        json=build_otel_payload("model-server", "ml", sensitivity="HIGH"),
        headers=_bearer(owner["token"]),
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "accepted"

    req_r = await db.execute(
        select(PendingServiceRequest).where(
            PendingServiceRequest.service_name == "model-server"
        )
    )
    req = req_r.scalar_one_or_none()
    assert req is not None


# ── Pending request quota ─────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_ingest_pending_request_quota_enforced(client, db, owner):
    """FREE plan has max 20 pending requests per vertical. Exceed it → 429."""
    from app.models.service import PendingServiceRequest
    from datetime import timedelta, timezone
    from datetime import datetime as dt

    v = await create_vertical(db, owner["org"].id, "quota-test")
    # Manually create 20 PENDING requests to hit the limit
    for i in range(20):
        req = PendingServiceRequest(
            vertical_id=v.id,
            org_id=owner["org"].id,
            service_name=f"svc-{i}",
            service_namespace="quota-test",
            service_sensitivity="MEDIUM",
            buffer_expires_at=dt.now(timezone.utc) + timedelta(hours=24),
        )
        db.add(req)
    await db.commit()

    resp = await client.post(
        "/ingest",
        json=build_otel_payload("svc-overflow", "quota-test"),
        headers=_bearer(owner["token"]),
    )
    assert resp.status_code == 429
