"""
Tests for /v1/superadmin/* endpoints.

Covers:
- List plans
- List orgs with stats
- Change org plan
- List users in any org
- Promote/demote super admin
- Change user org role
- Non-super-admin access denied
"""
import pytest
from sqlalchemy import select

from app.models.org import Plan, Organization, User, UserRole
from tests.conftest import make_auth_headers


# ── Access Control ─────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_regular_owner_cannot_access_superadmin(client, owner):
    resp = await client.get("/v1/superadmin/plans", headers=make_auth_headers(owner["user"]))
    assert resp.status_code in (403, 401)


@pytest.mark.asyncio
async def test_super_admin_can_access_superadmin(client, super_admin):
    resp = await client.get("/v1/superadmin/plans", headers=make_auth_headers(super_admin["user"]))
    assert resp.status_code == 200


# ── List Plans ─────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_list_plans(client, super_admin):
    resp = await client.get("/v1/superadmin/plans", headers=make_auth_headers(super_admin["user"]))
    assert resp.status_code == 200
    plans = resp.json()
    plan_names = [p["name"] for p in plans]
    assert "FREE" in plan_names
    assert "PRO" in plan_names


# ── List Orgs ──────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_list_orgs(client, super_admin, owner):
    resp = await client.get("/v1/superadmin/orgs", headers=make_auth_headers(super_admin["user"]))
    assert resp.status_code == 200
    orgs = resp.json()
    org_names = [o["name"] for o in orgs]
    assert "TestOrg" in org_names


# ── Change Org Plan ────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_change_org_plan_to_pro(client, db, super_admin, owner):
    resp = await client.patch(
        f"/v1/superadmin/orgs/{owner['org'].id}/plan",
        json={"plan_name": "PRO"},
        headers=make_auth_headers(super_admin["user"]),
    )
    assert resp.status_code == 200

    # Verify in DB
    from app.models.org import OrgQuota
    quota_r = await db.execute(
        select(OrgQuota).where(OrgQuota.org_id == owner["org"].id)
    )
    quota = quota_r.scalar_one()
    plan_r = await db.execute(select(Plan).where(Plan.id == quota.plan_id))
    plan = plan_r.scalar_one()
    assert plan.name == "PRO"


@pytest.mark.asyncio
async def test_change_org_plan_invalid_plan_returns_404(client, super_admin, owner):
    resp = await client.patch(
        f"/v1/superadmin/orgs/{owner['org'].id}/plan",
        json={"plan_name": "ENTERPRISE"},
        headers=make_auth_headers(super_admin["user"]),
    )
    assert resp.status_code == 404


# ── List Users in Any Org ──────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_list_users_in_any_org(client, super_admin, owner, admin):
    resp = await client.get(
        f"/v1/superadmin/orgs/{owner['org'].id}/users",
        headers=make_auth_headers(super_admin["user"]),
    )
    assert resp.status_code == 200
    emails = [u["email"] for u in resp.json()]
    assert "owner@test.com" in emails
    assert "admin@test.com" in emails


# ── Promote Super Admin ────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_promote_user_to_super_admin(client, db, super_admin, owner):
    resp = await client.patch(
        f"/v1/superadmin/users/{owner['user'].id}/promote",
        json={"is_super_admin": True},
        headers=make_auth_headers(super_admin["user"]),
    )
    assert resp.status_code == 200

    await db.refresh(owner["user"])
    assert owner["user"].is_super_admin is True


@pytest.mark.asyncio
async def test_demote_user_from_super_admin(client, db, super_admin, owner):
    # First promote
    owner["user"].is_super_admin = True
    await db.commit()

    resp = await client.patch(
        f"/v1/superadmin/users/{owner['user'].id}/promote",
        json={"is_super_admin": False},
        headers=make_auth_headers(super_admin["user"]),
    )
    assert resp.status_code == 200

    await db.refresh(owner["user"])
    assert owner["user"].is_super_admin is False


# ── Change User Role ───────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_change_user_role(client, db, super_admin, member):
    resp = await client.patch(
        f"/v1/superadmin/users/{member['user'].id}/role",
        json={"role": "ADMIN"},
        headers=make_auth_headers(super_admin["user"]),
    )
    assert resp.status_code == 200

    await db.refresh(member["user"])
    assert member["user"].role == UserRole.ADMIN
