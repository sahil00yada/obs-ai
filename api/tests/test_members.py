"""
Tests for /v1/verticals/{id}/members endpoints.

Covers:
- List members of a vertical
- Add a member with a role
- Update a member's role
- Remove a member
- Uniqueness constraint (can't add same user twice)
- Vertical manager permission enforcement
"""
import pytest
from sqlalchemy import select
from app.models.service import VerticalMember, VerticalMemberRole
from tests.conftest import create_vertical, make_auth_headers


# ── List Members ───────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_list_members_empty(client, db, owner):
    v = await create_vertical(db, owner["org"].id, "mem-list-vert")
    resp = await client.get(
        f"/v1/verticals/{v.id}/members",
        headers=make_auth_headers(owner["user"]),
    )
    assert resp.status_code == 200
    assert isinstance(resp.json(), list)


@pytest.mark.asyncio
async def test_list_members_returns_assigned_members(client, db, owner, member):
    v = await create_vertical(db, owner["org"].id, "mem-vert")
    vm = VerticalMember(
        vertical_id=v.id, user_id=member["user"].id, role=VerticalMemberRole.MEMBER
    )
    db.add(vm)
    await db.commit()

    resp = await client.get(
        f"/v1/verticals/{v.id}/members",
        headers=make_auth_headers(owner["user"]),
    )
    assert resp.status_code == 200
    user_ids = [m["user_id"] for m in resp.json()]
    assert str(member["user"].id) in user_ids


# ── Add Member ─────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_add_member_success(client, db, owner, member):
    v = await create_vertical(db, owner["org"].id, "add-mem-vert")
    resp = await client.post(
        f"/v1/verticals/{v.id}/members",
        json={"user_id": str(member["user"].id), "role": "MEMBER"},
        headers=make_auth_headers(owner["user"]),
    )
    assert resp.status_code == 201


@pytest.mark.asyncio
async def test_add_member_persists_to_db(client, db, owner, member):
    v = await create_vertical(db, owner["org"].id, "persist-mem-vert")
    await client.post(
        f"/v1/verticals/{v.id}/members",
        json={"user_id": str(member["user"].id), "role": "VIEWER"},
        headers=make_auth_headers(owner["user"]),
    )

    result = await db.execute(
        select(VerticalMember).where(
            VerticalMember.vertical_id == v.id,
            VerticalMember.user_id == member["user"].id,
        )
    )
    vm = result.scalar_one_or_none()
    assert vm is not None
    assert vm.role == VerticalMemberRole.VIEWER


@pytest.mark.asyncio
async def test_add_member_viewer_role(client, db, owner, viewer):
    v = await create_vertical(db, owner["org"].id, "viewer-mem-vert")
    resp = await client.post(
        f"/v1/verticals/{v.id}/members",
        json={"user_id": str(viewer["user"].id), "role": "VIEWER"},
        headers=make_auth_headers(owner["user"]),
    )
    assert resp.status_code == 201


@pytest.mark.asyncio
async def test_add_member_requires_vertical_manager(client, db, owner, member, viewer):
    """Regular MEMBER cannot add members."""
    v = await create_vertical(db, owner["org"].id, "perm-mem-vert")
    resp = await client.post(
        f"/v1/verticals/{v.id}/members",
        json={"user_id": str(viewer["user"].id), "role": "VIEWER"},
        headers=make_auth_headers(member["user"]),
    )
    assert resp.status_code in (403, 401)


@pytest.mark.asyncio
async def test_add_member_duplicate_returns_error(client, db, owner, member):
    v = await create_vertical(db, owner["org"].id, "dup-mem-vert")
    await client.post(
        f"/v1/verticals/{v.id}/members",
        json={"user_id": str(member["user"].id), "role": "MEMBER"},
        headers=make_auth_headers(owner["user"]),
    )
    # Adding same user again
    resp = await client.post(
        f"/v1/verticals/{v.id}/members",
        json={"user_id": str(member["user"].id), "role": "MEMBER"},
        headers=make_auth_headers(owner["user"]),
    )
    assert resp.status_code in (400, 409, 422)


# ── Update Member Role ─────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_update_member_role(client, db, owner, member):
    v = await create_vertical(db, owner["org"].id, "upd-mem-vert")
    vm = VerticalMember(
        vertical_id=v.id, user_id=member["user"].id, role=VerticalMemberRole.MEMBER
    )
    db.add(vm)
    await db.commit()

    resp = await client.patch(
        f"/v1/verticals/{v.id}/members/{member['user'].id}",
        json={"role": "ADMIN"},
        headers=make_auth_headers(owner["user"]),
    )
    assert resp.status_code == 200

    await db.refresh(vm)
    assert vm.role == VerticalMemberRole.ADMIN


# ── Remove Member ──────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_remove_member_success(client, db, owner, member):
    v = await create_vertical(db, owner["org"].id, "rm-mem-vert")
    vm = VerticalMember(
        vertical_id=v.id, user_id=member["user"].id, role=VerticalMemberRole.MEMBER
    )
    db.add(vm)
    await db.commit()

    resp = await client.delete(
        f"/v1/verticals/{v.id}/members/{member['user'].id}",
        headers=make_auth_headers(owner["user"]),
    )
    assert resp.status_code == 200

    result = await db.execute(
        select(VerticalMember).where(
            VerticalMember.vertical_id == v.id,
            VerticalMember.user_id == member["user"].id,
        )
    )
    assert result.scalar_one_or_none() is None


@pytest.mark.asyncio
async def test_remove_nonexistent_member_returns_404(client, db, owner, member):
    import uuid
    v = await create_vertical(db, owner["org"].id, "rm-none-vert")
    resp = await client.delete(
        f"/v1/verticals/{v.id}/members/{member['user'].id}",
        headers=make_auth_headers(owner["user"]),
    )
    assert resp.status_code == 404
