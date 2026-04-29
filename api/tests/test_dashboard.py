"""
Tests for /api/dashboard and /api/stats endpoints.

Covers:
- GET /api/dashboard: KPIs, hourly chart, service health, recent incidents
- GET /api/dashboard?vertical_id= : scoped to a vertical
- GET /api/stats: per-service stats including open incident count, error rate, 7d total
- Auth required on both endpoints
"""
from datetime import datetime, timezone, timedelta

import pytest
from sqlalchemy import select

from app.models.observability import Incident, IncidentStatus, IncidentSeverity, LogEntry
from tests.conftest import create_incident, create_service, create_vertical, make_auth_headers


# ── /api/stats ─────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_get_stats_requires_auth(client):
    resp = await client.get("/api/stats")
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_get_stats_empty(client, owner):
    resp = await client.get("/api/stats", headers=make_auth_headers(owner["user"]))
    assert resp.status_code == 200
    assert isinstance(resp.json(), list)


@pytest.mark.asyncio
async def test_get_stats_returns_per_service_data(client, db, owner):
    v = await create_vertical(db, owner["org"].id, "stats-vert")
    svc, _ = await create_service(db, owner["org"].id, v.id, "stats-svc")

    resp = await client.get("/api/stats", headers=make_auth_headers(owner["user"]))
    assert resp.status_code == 200
    stats = resp.json()
    svc_stats = next((s for s in stats if s["service_name"] == "stats-svc"), None)
    assert svc_stats is not None
    assert "open_incidents" in svc_stats
    assert "error_rate_1h" in svc_stats
    assert "total_incidents_7d" in svc_stats


@pytest.mark.asyncio
async def test_get_stats_counts_open_incidents(client, db, owner):
    v = await create_vertical(db, owner["org"].id, "oi-vert")
    svc, _ = await create_service(db, owner["org"].id, v.id, "oi-svc")
    await create_incident(db, svc.id, status="OPEN")
    await create_incident(db, svc.id, status="OPEN")
    await create_incident(db, svc.id, status="RESOLVED")

    resp = await client.get("/api/stats", headers=make_auth_headers(owner["user"]))
    svc_stats = next(s for s in resp.json() if s["service_name"] == "oi-svc")
    assert svc_stats["open_incidents"] == 2


@pytest.mark.asyncio
async def test_get_stats_error_rate_calculation(client, db, owner):
    v = await create_vertical(db, owner["org"].id, "er-vert")
    svc, _ = await create_service(db, owner["org"].id, v.id, "er-svc")

    now = datetime.now(timezone.utc)
    # 2 error logs + 8 info logs in last hour = 20% error rate
    for _ in range(2):
        db.add(LogEntry(
            service_id=svc.id, org_id=owner["org"].id,
            level="ERROR", message="error", timestamp=now,
        ))
    for _ in range(8):
        db.add(LogEntry(
            service_id=svc.id, org_id=owner["org"].id,
            level="INFO", message="info", timestamp=now,
        ))
    await db.commit()

    resp = await client.get("/api/stats", headers=make_auth_headers(owner["user"]))
    svc_stats = next(s for s in resp.json() if s["service_name"] == "er-svc")
    assert abs(svc_stats["error_rate_1h"] - 20.0) < 0.1


@pytest.mark.asyncio
async def test_get_stats_status_healthy_when_no_incidents(client, db, owner):
    v = await create_vertical(db, owner["org"].id, "health-vert")
    svc, _ = await create_service(db, owner["org"].id, v.id, "healthy-svc")

    resp = await client.get("/api/stats", headers=make_auth_headers(owner["user"]))
    svc_stats = next(s for s in resp.json() if s["service_name"] == "healthy-svc")
    assert svc_stats["status"] == "healthy"


@pytest.mark.asyncio
async def test_get_stats_status_critical_with_open_incident(client, db, owner):
    v = await create_vertical(db, owner["org"].id, "crit-vert")
    svc, _ = await create_service(db, owner["org"].id, v.id, "crit-svc")
    await create_incident(db, svc.id, status="OPEN")

    resp = await client.get("/api/stats", headers=make_auth_headers(owner["user"]))
    svc_stats = next(s for s in resp.json() if s["service_name"] == "crit-svc")
    assert svc_stats["status"] == "critical"


# ── /api/dashboard ─────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_get_dashboard_requires_auth(client):
    resp = await client.get("/api/dashboard")
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_get_dashboard_success(client, owner):
    resp = await client.get("/api/dashboard", headers=make_auth_headers(owner["user"]))
    assert resp.status_code == 200
    data = resp.json()
    # Should have KPI fields
    assert "total_services" in data
    assert "open_incidents" in data
    assert "recent_incidents" in data


@pytest.mark.asyncio
async def test_get_dashboard_vertical_scoped(client, db, owner):
    v1 = await create_vertical(db, owner["org"].id, "dash-vert-1")
    v2 = await create_vertical(db, owner["org"].id, "dash-vert-2")
    svc1, _ = await create_service(db, owner["org"].id, v1.id, "dash-svc-1")
    svc2, _ = await create_service(db, owner["org"].id, v2.id, "dash-svc-2")

    resp = await client.get(
        f"/api/dashboard?vertical_id={v1.id}",
        headers=make_auth_headers(owner["user"]),
    )
    assert resp.status_code == 200
    data = resp.json()
    # total_services should reflect only v1
    assert data["total_services"] == 1


@pytest.mark.asyncio
async def test_get_dashboard_counts_open_incidents(client, db, owner):
    v = await create_vertical(db, owner["org"].id, "dash-inc-vert")
    svc, _ = await create_service(db, owner["org"].id, v.id, "dash-inc-svc")
    await create_incident(db, svc.id, status="OPEN")
    await create_incident(db, svc.id, status="INVESTIGATING")
    await create_incident(db, svc.id, status="RESOLVED")

    resp = await client.get("/api/dashboard", headers=make_auth_headers(owner["user"]))
    assert resp.json()["open_incidents"] == 2


@pytest.mark.asyncio
async def test_dashboard_returns_hourly_chart(client, owner):
    resp = await client.get("/api/dashboard", headers=make_auth_headers(owner["user"]))
    assert resp.status_code == 200
    data = resp.json()
    assert "hourly_chart" in data
    assert isinstance(data["hourly_chart"], list)
