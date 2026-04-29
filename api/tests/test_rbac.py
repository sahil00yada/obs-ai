"""
Tests for Role-Based Access Control (RBAC).

Covers every org-level role (OWNER, ADMIN, MEMBER, VIEWER) against protected
endpoints, verifying the correct allow/deny behavior.

Key RBAC rules:
- OWNER  : all operations including hard-deletes, token reveal, super admin
- ADMIN  : create/edit verticals, services, tokens, members; cannot hard-delete services, reveal token
- MEMBER : read-only for verticals/services they're explicitly assigned to; cannot create
- VIEWER : read-only (same as MEMBER but cannot take actions)
"""
import pytest
from tests.conftest import create_service, create_vertical, make_auth_headers


# ── Vertical creation ─────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_owner_can_create_vertical(client, owner):
    resp = await client.post(
        "/v1/verticals",
        json={"name": "rbac-vert-owner"},
        headers=make_auth_headers(owner["user"]),
    )
    assert resp.status_code == 201


@pytest.mark.asyncio
async def test_admin_can_create_vertical(client, admin):
    resp = await client.post(
        "/v1/verticals",
        json={"name": "rbac-vert-admin"},
        headers=make_auth_headers(admin["user"]),
    )
    assert resp.status_code == 201


@pytest.mark.asyncio
async def test_member_cannot_create_vertical(client, member):
    resp = await client.post(
        "/v1/verticals",
        json={"name": "rbac-vert-member"},
        headers=make_auth_headers(member["user"]),
    )
    assert resp.status_code in (403, 401)


@pytest.mark.asyncio
async def test_viewer_cannot_create_vertical(client, viewer):
    resp = await client.post(
        "/v1/verticals",
        json={"name": "rbac-vert-viewer"},
        headers=make_auth_headers(viewer["user"]),
    )
    assert resp.status_code in (403, 401)


# ── Service creation ──────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_owner_can_create_service(client, db, owner):
    v = await create_vertical(db, owner["org"].id, "svc-rbac-vert")
    resp = await client.post(
        "/v1/services",
        json={"vertical_id": str(v.id), "name": "owner-svc", "environment": "prod", "sensitivity": "MEDIUM"},
        headers=make_auth_headers(owner["user"]),
    )
    assert resp.status_code == 201


@pytest.mark.asyncio
async def test_member_cannot_create_service(client, db, member, owner):
    v = await create_vertical(db, owner["org"].id, "member-svc-vert")
    resp = await client.post(
        "/v1/services",
        json={"vertical_id": str(v.id), "name": "member-svc", "environment": "prod", "sensitivity": "MEDIUM"},
        headers=make_auth_headers(member["user"]),
    )
    assert resp.status_code in (403, 401)


# ── Token reveal (OWNER only) ─────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_owner_can_reveal_org_token(client, owner):
    resp = await client.get("/v1/org/token/reveal", headers=make_auth_headers(owner["user"]))
    assert resp.status_code == 200


@pytest.mark.asyncio
async def test_admin_cannot_reveal_org_token(client, admin):
    resp = await client.get("/v1/org/token/reveal", headers=make_auth_headers(admin["user"]))
    assert resp.status_code in (403, 401)


@pytest.mark.asyncio
async def test_member_cannot_reveal_org_token(client, member):
    resp = await client.get("/v1/org/token/reveal", headers=make_auth_headers(member["user"]))
    assert resp.status_code in (403, 401)


# ── Service hard-delete (OWNER only) ──────────────────────────────────────────

@pytest.mark.asyncio
async def test_owner_can_hard_delete_service(client, db, owner):
    v = await create_vertical(db, owner["org"].id, "del-svc-vert")
    svc, _ = await create_service(db, owner["org"].id, v.id, "del-svc")
    resp = await client.delete(f"/v1/services/{svc.id}", headers=make_auth_headers(owner["user"]))
    assert resp.status_code == 200


@pytest.mark.asyncio
async def test_admin_cannot_hard_delete_service(client, db, admin, owner):
    v = await create_vertical(db, owner["org"].id, "admin-del-vert")
    svc, _ = await create_service(db, owner["org"].id, v.id, "admin-del-svc")
    resp = await client.delete(f"/v1/services/{svc.id}", headers=make_auth_headers(admin["user"]))
    assert resp.status_code in (403, 401)


# ── Org users list (ADMIN+ only) ──────────────────────────────────────────────

@pytest.mark.asyncio
async def test_owner_can_list_org_users(client, owner):
    resp = await client.get("/v1/org/users", headers=make_auth_headers(owner["user"]))
    assert resp.status_code == 200


@pytest.mark.asyncio
async def test_admin_can_list_org_users(client, admin):
    resp = await client.get("/v1/org/users", headers=make_auth_headers(admin["user"]))
    assert resp.status_code == 200


@pytest.mark.asyncio
async def test_member_cannot_list_org_users(client, member):
    resp = await client.get("/v1/org/users", headers=make_auth_headers(member["user"]))
    assert resp.status_code in (403, 401)


# ── Org token management (ADMIN+) ─────────────────────────────────────────────

@pytest.mark.asyncio
async def test_admin_can_get_org_token_metadata(client, admin):
    resp = await client.get("/v1/org/token", headers=make_auth_headers(admin["user"]))
    assert resp.status_code == 200


@pytest.mark.asyncio
async def test_member_cannot_get_org_token_metadata(client, member):
    resp = await client.get("/v1/org/token", headers=make_auth_headers(member["user"]))
    assert resp.status_code in (403, 401)


# ── Invite (ADMIN+) ───────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_member_cannot_invite_users(client, member):
    resp = await client.post(
        "/v1/org/invite",
        json={"email": "new@test.com", "name": "New User", "role": "MEMBER"},
        headers=make_auth_headers(member["user"]),
    )
    assert resp.status_code in (403, 401)


# ── Super admin endpoints ──────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_owner_cannot_access_super_admin(client, owner):
    resp = await client.get("/v1/superadmin/plans", headers=make_auth_headers(owner["user"]))
    assert resp.status_code in (403, 401)


@pytest.mark.asyncio
async def test_super_admin_can_access_super_admin_endpoints(client, super_admin):
    resp = await client.get("/v1/superadmin/plans", headers=make_auth_headers(super_admin["user"]))
    assert resp.status_code == 200


# ── MEMBER/VIEWER vertical access (must have VerticalMember row) ──────────────

@pytest.mark.asyncio
async def test_member_can_read_assigned_vertical(client, db, owner, member):
    """A MEMBER with a VerticalMember row can see the vertical in their list."""
    from app.models.service import VerticalMember, VerticalMemberRole
    v = await create_vertical(db, owner["org"].id, "assigned-vert")

    # Explicitly assign the member
    vm = VerticalMember(
        vertical_id=v.id,
        user_id=member["user"].id,
        role=VerticalMemberRole.MEMBER,
    )
    db.add(vm)
    await db.commit()

    resp = await client.get("/v1/verticals", headers=make_auth_headers(member["user"]))
    assert resp.status_code == 200
    ids = [v_item["id"] for v_item in resp.json()]
    assert str(v.id) in ids


@pytest.mark.asyncio
async def test_member_cannot_see_unassigned_vertical(client, db, owner, member):
    """A MEMBER without a VerticalMember row should NOT see the vertical."""
    await create_vertical(db, owner["org"].id, "unassigned-vert")
    resp = await client.get("/v1/verticals", headers=make_auth_headers(member["user"]))
    # Member list should be empty (no VerticalMember rows)
    assert resp.status_code == 200
    assert len(resp.json()) == 0
