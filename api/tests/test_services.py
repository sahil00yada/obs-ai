"""
Tests for /v1/verticals and /v1/services endpoints.

Covers:
- Vertical CRUD: create, list, get, update, delete (soft), reactivate
- Vertical plan quota enforcement (max 3 for FREE plan)
- Soft-delete state machine
- Service CRUD: create, list, get, update, hard-delete
- Service plan quota enforcement (max 3 per vertical for FREE plan)
- Org token management: create, get, rotate, revoke, reveal
- Service token rotation
- Service test-ping + connection-status
- Service baselines listing
- LLM config + Slack webhook upsert
"""
import pytest
from sqlalchemy import select

from tests.conftest import (
    create_service,
    create_vertical,
    make_auth_headers,
)


# ═══════════════════════════════════════════════════════════════════════════════
# Vertical CRUD
# ═══════════════════════════════════════════════════════════════════════════════

@pytest.mark.asyncio
async def test_create_vertical_success(client, owner):
    resp = await client.post(
        "/v1/verticals",
        json={"name": "payments", "description": "Payment services"},
        headers=make_auth_headers(owner["user"]),
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["name"] == "payments"
    assert "id" in data


@pytest.mark.asyncio
async def test_create_vertical_requires_auth(client):
    resp = await client.post("/v1/verticals", json={"name": "payments"})
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_list_verticals_returns_own_org_only(client, db, owner):
    await create_vertical(db, owner["org"].id, "v1")
    await create_vertical(db, owner["org"].id, "v2")
    resp = await client.get("/v1/verticals", headers=make_auth_headers(owner["user"]))
    assert resp.status_code == 200
    names = [v["name"] for v in resp.json()]
    assert "v1" in names
    assert "v2" in names


@pytest.mark.asyncio
async def test_update_vertical_success(client, db, owner):
    v = await create_vertical(db, owner["org"].id, "old-name")
    resp = await client.patch(
        f"/v1/verticals/{v.id}",
        json={"name": "new-name", "description": "Updated"},
        headers=make_auth_headers(owner["user"]),
    )
    assert resp.status_code == 200
    assert resp.json()["name"] == "new-name"


@pytest.mark.asyncio
async def test_update_vertical_wrong_org_returns_404(client, db, owner):
    """Updating a vertical from another org should 404."""
    from tests.conftest import _create_user_and_org
    from app.models.org import UserRole
    other_user, other_org, _ = await _create_user_and_org(
        db, email="other@other.com", role=UserRole.OWNER, org_name="OtherOrg"
    )
    other_v = await create_vertical(db, other_org.id, "other-vert")

    resp = await client.patch(
        f"/v1/verticals/{other_v.id}",
        json={"name": "hacked"},
        headers=make_auth_headers(owner["user"]),
    )
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_soft_delete_vertical(client, db, owner):
    v = await create_vertical(db, owner["org"].id, "to-delete")
    resp = await client.delete(
        f"/v1/verticals/{v.id}",
        headers=make_auth_headers(owner["user"]),
    )
    assert resp.status_code == 200
    await db.refresh(v)
    assert v.is_deleted is True
    assert v.deleted_at is not None
    assert v.hard_delete_at is not None


@pytest.mark.asyncio
async def test_reactivate_soft_deleted_vertical(client, db, owner):
    v = await create_vertical(db, owner["org"].id, "reactivate-me")
    await client.delete(f"/v1/verticals/{v.id}", headers=make_auth_headers(owner["user"]))
    resp = await client.post(
        f"/v1/verticals/{v.id}/reactivate",
        headers=make_auth_headers(owner["user"]),
    )
    assert resp.status_code == 200
    await db.refresh(v)
    assert v.is_deleted is False


@pytest.mark.asyncio
async def test_vertical_plan_quota_enforced(client, owner):
    """FREE plan allows max 3 verticals."""
    headers = make_auth_headers(owner["user"])
    for i in range(3):
        r = await client.post("/v1/verticals", json={"name": f"vert-{i}"}, headers=headers)
        assert r.status_code == 201

    # 4th should fail
    r = await client.post("/v1/verticals", json={"name": "vert-4"}, headers=headers)
    assert r.status_code in (400, 429)


@pytest.mark.asyncio
async def test_deleted_vertical_not_in_list(client, db, owner):
    v = await create_vertical(db, owner["org"].id, "ghost-vert")
    await client.delete(f"/v1/verticals/{v.id}", headers=make_auth_headers(owner["user"]))
    resp = await client.get("/v1/verticals", headers=make_auth_headers(owner["user"]))
    ids = [v["id"] for v in resp.json()]
    assert str(v.id) not in ids


# ═══════════════════════════════════════════════════════════════════════════════
# Service CRUD
# ═══════════════════════════════════════════════════════════════════════════════

@pytest.mark.asyncio
async def test_create_service_success(client, db, owner):
    v = await create_vertical(db, owner["org"].id, "infra")
    resp = await client.post(
        "/v1/services",
        json={
            "vertical_id": str(v.id),
            "name": "api-gateway",
            "environment": "prod",
            "sensitivity": "HIGH",
        },
        headers=make_auth_headers(owner["user"]),
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["name"] == "api-gateway"
    assert data["sensitivity"] == "HIGH"


@pytest.mark.asyncio
async def test_list_services_filter_by_vertical(client, db, owner):
    v1 = await create_vertical(db, owner["org"].id, "svc-vert-1")
    v2 = await create_vertical(db, owner["org"].id, "svc-vert-2")
    await create_service(db, owner["org"].id, v1.id, "svc-in-v1")
    await create_service(db, owner["org"].id, v2.id, "svc-in-v2")

    resp = await client.get(
        f"/v1/services?vertical_id={v1.id}",
        headers=make_auth_headers(owner["user"]),
    )
    names = [s["name"] for s in resp.json()]
    assert "svc-in-v1" in names
    assert "svc-in-v2" not in names


@pytest.mark.asyncio
async def test_get_service_detail(client, db, owner):
    v = await create_vertical(db, owner["org"].id, "detail-vert")
    svc, _ = await create_service(db, owner["org"].id, v.id, "detail-svc")

    resp = await client.get(f"/v1/services/{svc.id}", headers=make_auth_headers(owner["user"]))
    assert resp.status_code == 200
    assert resp.json()["name"] == "detail-svc"


@pytest.mark.asyncio
async def test_get_service_wrong_org_returns_404(client, db, owner):
    from tests.conftest import _create_user_and_org
    from app.models.org import UserRole
    other_user, other_org, _ = await _create_user_and_org(
        db, email="other2@other.com", role=UserRole.OWNER, org_name="OtherOrg2"
    )
    other_v = await create_vertical(db, other_org.id, "foreign-vert")
    other_svc, _ = await create_service(db, other_org.id, other_v.id, "foreign-svc")

    resp = await client.get(f"/v1/services/{other_svc.id}", headers=make_auth_headers(owner["user"]))
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_update_service_success(client, db, owner):
    v = await create_vertical(db, owner["org"].id, "update-vert")
    svc, _ = await create_service(db, owner["org"].id, v.id, "update-svc")

    resp = await client.patch(
        f"/v1/services/{svc.id}",
        json={"sensitivity": "HIGH", "description": "Updated description"},
        headers=make_auth_headers(owner["user"]),
    )
    assert resp.status_code == 200
    assert resp.json()["sensitivity"] == "HIGH"


@pytest.mark.asyncio
async def test_delete_service_success(client, db, owner):
    v = await create_vertical(db, owner["org"].id, "del-vert")
    svc, _ = await create_service(db, owner["org"].id, v.id, "del-svc")

    resp = await client.delete(
        f"/v1/services/{svc.id}",
        headers=make_auth_headers(owner["user"]),
    )
    assert resp.status_code == 200

    # Service should no longer appear
    list_resp = await client.get("/v1/services", headers=make_auth_headers(owner["user"]))
    ids = [s["id"] for s in list_resp.json()]
    assert str(svc.id) not in ids


@pytest.mark.asyncio
async def test_service_plan_quota_enforced(client, db, owner):
    """FREE plan allows max 3 services per vertical."""
    v = await create_vertical(db, owner["org"].id, "quota-vert")
    headers = make_auth_headers(owner["user"])
    for i in range(3):
        r = await client.post(
            "/v1/services",
            json={"vertical_id": str(v.id), "name": f"svc-{i}", "environment": "prod", "sensitivity": "MEDIUM"},
            headers=headers,
        )
        assert r.status_code == 201

    r = await client.post(
        "/v1/services",
        json={"vertical_id": str(v.id), "name": "svc-overflow", "environment": "prod", "sensitivity": "MEDIUM"},
        headers=headers,
    )
    assert r.status_code in (400, 429)


# ═══════════════════════════════════════════════════════════════════════════════
# Service Token Operations
# ═══════════════════════════════════════════════════════════════════════════════

@pytest.mark.asyncio
async def test_rotate_service_token(client, db, owner):
    v = await create_vertical(db, owner["org"].id, "tok-vert")
    svc, old_token_raw = await create_service(db, owner["org"].id, v.id, "tok-svc")

    resp = await client.post(
        f"/v1/services/{svc.id}/rotate-token",
        headers=make_auth_headers(owner["user"]),
    )
    assert resp.status_code == 200
    new_token = resp.json().get("ingest_token")
    assert new_token is not None
    assert new_token != old_token_raw


@pytest.mark.asyncio
async def test_service_connection_status_no_data(client, db, owner):
    v = await create_vertical(db, owner["org"].id, "conn-vert")
    svc, _ = await create_service(db, owner["org"].id, v.id, "conn-svc")

    resp = await client.get(
        f"/v1/services/{svc.id}/connection-status",
        headers=make_auth_headers(owner["user"]),
    )
    assert resp.status_code == 200
    assert resp.json()["connected"] is False


@pytest.mark.asyncio
async def test_service_test_ping_creates_log_entry(client, db, owner):
    from app.models.observability import LogEntry
    v = await create_vertical(db, owner["org"].id, "ping-vert")
    svc, _ = await create_service(db, owner["org"].id, v.id, "ping-svc")

    resp = await client.post(
        f"/v1/services/{svc.id}/test-ping",
        headers=make_auth_headers(owner["user"]),
    )
    assert resp.status_code == 200

    logs_r = await db.execute(
        select(LogEntry).where(LogEntry.service_id == svc.id)
    )
    logs = logs_r.scalars().all()
    assert len(logs) >= 1


# ═══════════════════════════════════════════════════════════════════════════════
# Org Token Management
# ═══════════════════════════════════════════════════════════════════════════════

@pytest.mark.asyncio
async def test_get_org_token_metadata(client, owner):
    resp = await client.get("/v1/org/token", headers=make_auth_headers(owner["user"]))
    assert resp.status_code == 200
    data = resp.json()
    assert "label" in data
    assert "token_hint" in data


@pytest.mark.asyncio
async def test_rotate_org_token(client, owner):
    resp = await client.post("/v1/org/token/rotate", headers=make_auth_headers(owner["user"]))
    assert resp.status_code == 200
    assert "token" in resp.json()


@pytest.mark.asyncio
async def test_reveal_org_token_owner_only(client, owner, member):
    # OWNER can reveal
    resp = await client.get("/v1/org/token/reveal", headers=make_auth_headers(owner["user"]))
    assert resp.status_code == 200

    # MEMBER cannot reveal
    resp = await client.get("/v1/org/token/reveal", headers=make_auth_headers(member["user"]))
    assert resp.status_code in (403, 401)


@pytest.mark.asyncio
async def test_revoke_org_token(client, owner):
    resp = await client.delete("/v1/org/token", headers=make_auth_headers(owner["user"]))
    assert resp.status_code == 200

    # Token should now be revoked — re-fetching metadata should reflect revoked state
    meta = await client.get("/v1/org/token", headers=make_auth_headers(owner["user"]))
    assert meta.status_code in (200, 404)  # either missing or marked revoked


# ═══════════════════════════════════════════════════════════════════════════════
# Org Config
# ═══════════════════════════════════════════════════════════════════════════════

@pytest.mark.asyncio
async def test_upsert_llm_config(client, owner):
    resp = await client.put(
        "/v1/org/llm-config",
        json={"provider": "openai", "api_key": "sk-test-key"},
        headers=make_auth_headers(owner["user"]),
    )
    assert resp.status_code == 200


@pytest.mark.asyncio
async def test_upsert_slack_webhook(client, owner):
    resp = await client.put(
        "/v1/org/slack-webhook",
        json={"webhook_url": "https://hooks.slack.com/services/T000/B000/XXXX"},
        headers=make_auth_headers(owner["user"]),
    )
    assert resp.status_code == 200


@pytest.mark.asyncio
async def test_list_org_users(client, owner, admin):
    resp = await client.get("/v1/org/users", headers=make_auth_headers(owner["user"]))
    assert resp.status_code == 200
    emails = [u["email"] for u in resp.json()]
    assert "owner@test.com" in emails
    assert "admin@test.com" in emails


# ═══════════════════════════════════════════════════════════════════════════════
# Baselines
# ═══════════════════════════════════════════════════════════════════════════════

@pytest.mark.asyncio
async def test_list_baselines_empty(client, owner):
    resp = await client.get("/v1/baselines", headers=make_auth_headers(owner["user"]))
    assert resp.status_code == 200
    assert isinstance(resp.json(), list)


@pytest.mark.asyncio
async def test_list_baselines_filter_by_service(client, db, owner):
    from app.models.observability import Baseline
    v = await create_vertical(db, owner["org"].id, "baseline-vert")
    svc, _ = await create_service(db, owner["org"].id, v.id, "baseline-svc")

    b = Baseline(
        service_id=svc.id,
        metric_name="error_rate",
        weekday=0, hour=12, minute_bucket=0,
        p50=10.0, p95=20.0, std_dev=2.0,
    )
    db.add(b)
    await db.commit()

    resp = await client.get(
        f"/v1/baselines?service_id={svc.id}",
        headers=make_auth_headers(owner["user"]),
    )
    assert resp.status_code == 200
    items = resp.json()
    assert len(items) == 1
    assert items[0]["metric_name"] == "error_rate"
