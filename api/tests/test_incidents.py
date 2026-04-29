"""
Tests for /v1/incidents endpoints.

Covers:
- List incidents (pagination, filters: status, severity, service_id, vertical_id)
- Get incident detail (404 for wrong org)
- Update incident status state machine
  - OPEN → INVESTIGATING → RESOLVED (sets resolved_at + mttr_minutes)
  - RESOLVED → FALSE_POSITIVE
- Submit feedback (CONFIRMED, DISMISSED, FIXED, SNOOZED)
- EMA baseline update triggered on feedback
- Manually re-trigger RCA
- Org scoping: can't see incidents from another org
"""
from unittest.mock import AsyncMock, patch
from datetime import datetime, timezone, timedelta

import pytest
from sqlalchemy import select

from tests.conftest import create_incident, create_service, create_vertical, make_auth_headers


# ── List Incidents ─────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_list_incidents_empty(client, owner):
    resp = await client.get("/v1/incidents", headers=make_auth_headers(owner["user"]))
    assert resp.status_code == 200
    data = resp.json()
    assert data["total"] == 0
    assert data["incidents"] == []


@pytest.mark.asyncio
async def test_list_incidents_returns_own_org(client, db, owner):
    v = await create_vertical(db, owner["org"].id, "inc-vert")
    svc, _ = await create_service(db, owner["org"].id, v.id, "inc-svc")
    await create_incident(db, svc.id, status="OPEN")
    await create_incident(db, svc.id, status="RESOLVED")

    resp = await client.get("/v1/incidents", headers=make_auth_headers(owner["user"]))
    assert resp.status_code == 200
    assert resp.json()["total"] == 2


@pytest.mark.asyncio
async def test_list_incidents_filter_by_status(client, db, owner):
    v = await create_vertical(db, owner["org"].id, "filter-vert")
    svc, _ = await create_service(db, owner["org"].id, v.id, "filter-svc")
    await create_incident(db, svc.id, status="OPEN")
    await create_incident(db, svc.id, status="RESOLVED")

    resp = await client.get("/v1/incidents?status=OPEN", headers=make_auth_headers(owner["user"]))
    data = resp.json()
    assert data["total"] == 1
    assert all(i["status"] == "OPEN" for i in data["incidents"])


@pytest.mark.asyncio
async def test_list_incidents_filter_by_severity(client, db, owner):
    v = await create_vertical(db, owner["org"].id, "sev-vert")
    svc, _ = await create_service(db, owner["org"].id, v.id, "sev-svc")
    await create_incident(db, svc.id, severity="P1")
    await create_incident(db, svc.id, severity="P3")

    resp = await client.get("/v1/incidents?severity=P1", headers=make_auth_headers(owner["user"]))
    data = resp.json()
    assert data["total"] == 1
    assert data["incidents"][0]["severity"] == "P1"


@pytest.mark.asyncio
async def test_list_incidents_filter_by_service_id(client, db, owner):
    v = await create_vertical(db, owner["org"].id, "svc-filter-vert")
    svc1, _ = await create_service(db, owner["org"].id, v.id, "svc-filter-1")
    svc2, _ = await create_service(db, owner["org"].id, v.id, "svc-filter-2")
    await create_incident(db, svc1.id)
    await create_incident(db, svc2.id)

    resp = await client.get(f"/v1/incidents?service_id={svc1.id}", headers=make_auth_headers(owner["user"]))
    data = resp.json()
    assert data["total"] == 1
    assert data["incidents"][0]["service_id"] == str(svc1.id)


@pytest.mark.asyncio
async def test_list_incidents_filter_by_vertical_id(client, db, owner):
    v1 = await create_vertical(db, owner["org"].id, "vf-vert-1")
    v2 = await create_vertical(db, owner["org"].id, "vf-vert-2")
    svc1, _ = await create_service(db, owner["org"].id, v1.id, "vf-svc-1")
    svc2, _ = await create_service(db, owner["org"].id, v2.id, "vf-svc-2")
    await create_incident(db, svc1.id)
    await create_incident(db, svc2.id)

    resp = await client.get(f"/v1/incidents?vertical_id={v1.id}", headers=make_auth_headers(owner["user"]))
    data = resp.json()
    assert data["total"] == 1


@pytest.mark.asyncio
async def test_list_incidents_pagination(client, db, owner):
    v = await create_vertical(db, owner["org"].id, "page-vert")
    svc, _ = await create_service(db, owner["org"].id, v.id, "page-svc")
    for _ in range(5):
        await create_incident(db, svc.id)

    resp = await client.get("/v1/incidents?limit=2&offset=0", headers=make_auth_headers(owner["user"]))
    assert len(resp.json()["incidents"]) == 2
    assert resp.json()["total"] == 5


@pytest.mark.asyncio
async def test_list_incidents_other_org_not_visible(client, db, owner):
    from tests.conftest import _create_user_and_org
    from app.models.org import UserRole
    other_user, other_org, _ = await _create_user_and_org(
        db, email="other_inc@other.com", role=UserRole.OWNER, org_name="OtherIncOrg"
    )
    other_v = await create_vertical(db, other_org.id, "other-vert")
    other_svc, _ = await create_service(db, other_org.id, other_v.id, "other-svc")
    await create_incident(db, other_svc.id)

    resp = await client.get("/v1/incidents", headers=make_auth_headers(owner["user"]))
    assert resp.json()["total"] == 0


# ── Get Incident ───────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_get_incident_success(client, db, owner):
    v = await create_vertical(db, owner["org"].id, "get-vert")
    svc, _ = await create_service(db, owner["org"].id, v.id, "get-svc")
    inc = await create_incident(db, svc.id)

    resp = await client.get(f"/v1/incidents/{inc.id}", headers=make_auth_headers(owner["user"]))
    assert resp.status_code == 200
    data = resp.json()
    assert data["id"] == str(inc.id)
    assert data["service_name"] == "get-svc"


@pytest.mark.asyncio
async def test_get_incident_wrong_org_returns_404(client, db, owner):
    from tests.conftest import _create_user_and_org
    from app.models.org import UserRole
    other_user, other_org, _ = await _create_user_and_org(
        db, email="other_get@other.com", role=UserRole.OWNER, org_name="OtherGetOrg"
    )
    other_v = await create_vertical(db, other_org.id, "og-vert")
    other_svc, _ = await create_service(db, other_org.id, other_v.id, "og-svc")
    other_inc = await create_incident(db, other_svc.id)

    resp = await client.get(f"/v1/incidents/{other_inc.id}", headers=make_auth_headers(owner["user"]))
    assert resp.status_code == 404


# ── Status State Machine ───────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_update_status_open_to_investigating(client, db, owner):
    v = await create_vertical(db, owner["org"].id, "sm-vert")
    svc, _ = await create_service(db, owner["org"].id, v.id, "sm-svc")
    inc = await create_incident(db, svc.id, status="OPEN")

    resp = await client.patch(
        f"/v1/incidents/{inc.id}/status",
        json={"status": "INVESTIGATING"},
        headers=make_auth_headers(owner["user"]),
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "INVESTIGATING"


@pytest.mark.asyncio
async def test_update_status_to_resolved_sets_resolved_at_and_mttr(client, db, owner):
    from datetime import datetime, timezone, timedelta
    from app.models.observability import Incident

    v = await create_vertical(db, owner["org"].id, "res-vert")
    svc, _ = await create_service(db, owner["org"].id, v.id, "res-svc")
    inc = await create_incident(db, svc.id, status="OPEN")

    # Backdate opened_at to compute MTTR
    inc.opened_at = datetime.now(timezone.utc) - timedelta(minutes=30)
    await db.commit()

    resp = await client.patch(
        f"/v1/incidents/{inc.id}/status",
        json={"status": "RESOLVED"},
        headers=make_auth_headers(owner["user"]),
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "RESOLVED"
    assert data["resolved_at"] is not None
    assert data["mttr_minutes"] is not None
    assert data["mttr_minutes"] >= 30


@pytest.mark.asyncio
async def test_update_status_to_false_positive(client, db, owner):
    v = await create_vertical(db, owner["org"].id, "fp-vert")
    svc, _ = await create_service(db, owner["org"].id, v.id, "fp-svc")
    inc = await create_incident(db, svc.id)

    resp = await client.patch(
        f"/v1/incidents/{inc.id}/status",
        json={"status": "FALSE_POSITIVE"},
        headers=make_auth_headers(owner["user"]),
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "FALSE_POSITIVE"


@pytest.mark.asyncio
async def test_update_status_not_found_returns_404(client, owner):
    import uuid
    fake_id = uuid.uuid4()
    resp = await client.patch(
        f"/v1/incidents/{fake_id}/status",
        json={"status": "RESOLVED"},
        headers=make_auth_headers(owner["user"]),
    )
    assert resp.status_code == 404


# ── Feedback ───────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_submit_feedback_confirmed(client, db, owner):
    v = await create_vertical(db, owner["org"].id, "fb-vert")
    svc, _ = await create_service(db, owner["org"].id, v.id, "fb-svc")
    inc = await create_incident(db, svc.id)

    with patch("app.api.incidents.apply_ema_update", new_callable=AsyncMock):
        resp = await client.post(
            f"/v1/incidents/{inc.id}/feedback",
            json={"action": "CONFIRMED", "actual_root_cause": "DB connection pool exhausted"},
            headers=make_auth_headers(owner["user"]),
        )
    assert resp.status_code == 201
    data = resp.json()
    assert data["action"] == "CONFIRMED"
    assert "id" in data


@pytest.mark.asyncio
async def test_submit_feedback_dismissed(client, db, owner):
    v = await create_vertical(db, owner["org"].id, "dis-vert")
    svc, _ = await create_service(db, owner["org"].id, v.id, "dis-svc")
    inc = await create_incident(db, svc.id)

    with patch("app.api.incidents.apply_ema_update", new_callable=AsyncMock):
        resp = await client.post(
            f"/v1/incidents/{inc.id}/feedback",
            json={"action": "DISMISSED"},
            headers=make_auth_headers(owner["user"]),
        )
    assert resp.status_code == 201
    assert resp.json()["action"] == "DISMISSED"


@pytest.mark.asyncio
async def test_submit_feedback_creates_feedback_event_in_db(client, db, owner):
    from app.models.observability import FeedbackEvent
    v = await create_vertical(db, owner["org"].id, "fbe-vert")
    svc, _ = await create_service(db, owner["org"].id, v.id, "fbe-svc")
    inc = await create_incident(db, svc.id)

    with patch("app.api.incidents.apply_ema_update", new_callable=AsyncMock):
        await client.post(
            f"/v1/incidents/{inc.id}/feedback",
            json={"action": "FIXED"},
            headers=make_auth_headers(owner["user"]),
        )

    events_r = await db.execute(
        select(FeedbackEvent).where(FeedbackEvent.incident_id == inc.id)
    )
    events = events_r.scalars().all()
    assert len(events) == 1
    assert events[0].action.value == "FIXED"


@pytest.mark.asyncio
async def test_submit_feedback_calls_ema_update(client, db, owner):
    v = await create_vertical(db, owner["org"].id, "ema-vert")
    svc, _ = await create_service(db, owner["org"].id, v.id, "ema-svc")
    inc = await create_incident(db, svc.id)

    with patch("app.api.incidents.apply_ema_update", new_callable=AsyncMock) as mock_ema:
        await client.post(
            f"/v1/incidents/{inc.id}/feedback",
            json={"action": "CONFIRMED"},
            headers=make_auth_headers(owner["user"]),
        )
    assert mock_ema.called


@pytest.mark.asyncio
async def test_submit_feedback_wrong_org_returns_404(client, db, owner):
    from tests.conftest import _create_user_and_org
    from app.models.org import UserRole
    other_user, other_org, _ = await _create_user_and_org(
        db, email="other_fb@other.com", role=UserRole.OWNER, org_name="OtherFbOrg"
    )
    other_v = await create_vertical(db, other_org.id, "ob-vert")
    other_svc, _ = await create_service(db, other_org.id, other_v.id, "ob-svc")
    other_inc = await create_incident(db, other_svc.id)

    resp = await client.post(
        f"/v1/incidents/{other_inc.id}/feedback",
        json={"action": "CONFIRMED"},
        headers=make_auth_headers(owner["user"]),
    )
    assert resp.status_code == 404


# ── Manual RCA Trigger ─────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_trigger_rca_returns_202(client, db, owner):
    v = await create_vertical(db, owner["org"].id, "rca-vert")
    svc, _ = await create_service(db, owner["org"].id, v.id, "rca-svc")
    inc = await create_incident(db, svc.id)

    with patch("app.api.incidents.asyncio") as mock_asyncio:
        mock_asyncio.ensure_future = lambda coro: coro.close()
        resp = await client.post(
            f"/v1/incidents/{inc.id}/analyze",
            headers=make_auth_headers(owner["user"]),
        )
    assert resp.status_code == 202
    assert resp.json()["status"] == "rca_queued"


@pytest.mark.asyncio
async def test_trigger_rca_not_found_returns_404(client, owner):
    import uuid
    resp = await client.post(
        f"/v1/incidents/{uuid.uuid4()}/analyze",
        headers=make_auth_headers(owner["user"]),
    )
    assert resp.status_code == 404
