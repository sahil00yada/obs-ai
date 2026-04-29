"""
Tests for /v1/notifications endpoints.

Covers:
- List notifications (org-scoped, vertical-scoped, excludes expired)
- Mark one notification as read
- Mark all notifications as read
- Notification read state is per-user
"""
from datetime import datetime, timezone, timedelta

import pytest
from sqlalchemy import select

from app.models.org import Notification, NotificationType, NotificationRead
from tests.conftest import create_vertical, make_auth_headers


async def _create_notification(
    db,
    org_id,
    title: str = "Test notif",
    notif_type=NotificationType.SERVICE_REQUEST,
    expires_in_hours: int = 24,
    vertical_id=None,
) -> Notification:
    n = Notification(
        org_id=org_id,
        vertical_id=vertical_id,
        title=title,
        message="Test message",
        notification_type=notif_type,
        expires_at=datetime.now(timezone.utc) + timedelta(hours=expires_in_hours),
    )
    db.add(n)
    await db.commit()
    await db.refresh(n)
    return n


# ── List Notifications ─────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_list_notifications_empty(client, owner):
    resp = await client.get("/v1/notifications", headers=make_auth_headers(owner["user"]))
    assert resp.status_code == 200
    assert isinstance(resp.json(), list)


@pytest.mark.asyncio
async def test_list_notifications_returns_non_expired(client, db, owner):
    await _create_notification(db, owner["org"].id, "Active Notif")
    resp = await client.get("/v1/notifications", headers=make_auth_headers(owner["user"]))
    assert resp.status_code == 200
    titles = [n["title"] for n in resp.json()]
    assert "Active Notif" in titles


@pytest.mark.asyncio
async def test_list_notifications_excludes_expired(client, db, owner):
    await _create_notification(db, owner["org"].id, "Expired Notif", expires_in_hours=-1)
    resp = await client.get("/v1/notifications", headers=make_auth_headers(owner["user"]))
    titles = [n["title"] for n in resp.json()]
    assert "Expired Notif" not in titles


@pytest.mark.asyncio
async def test_list_notifications_org_scoped(client, db, owner):
    from tests.conftest import _create_user_and_org
    from app.models.org import UserRole
    other_user, other_org, _ = await _create_user_and_org(
        db, email="other_notif@other.com", role=UserRole.OWNER, org_name="OtherNotifOrg"
    )
    await _create_notification(db, other_org.id, "Other Org Notif")
    await _create_notification(db, owner["org"].id, "My Org Notif")

    resp = await client.get("/v1/notifications", headers=make_auth_headers(owner["user"]))
    titles = [n["title"] for n in resp.json()]
    assert "My Org Notif" in titles
    assert "Other Org Notif" not in titles


@pytest.mark.asyncio
async def test_list_notifications_vertical_filter(client, db, owner):
    v = await create_vertical(db, owner["org"].id, "notif-vert")
    other_v = await create_vertical(db, owner["org"].id, "other-notif-vert")
    await _create_notification(db, owner["org"].id, "Vert Notif", vertical_id=v.id)
    await _create_notification(db, owner["org"].id, "Other Vert Notif", vertical_id=other_v.id)

    resp = await client.get(
        f"/v1/notifications?vertical_id={v.id}",
        headers=make_auth_headers(owner["user"]),
    )
    titles = [n["title"] for n in resp.json()]
    assert "Vert Notif" in titles
    # Other vertical's notifications shouldn't appear when filtering
    assert "Other Vert Notif" not in titles


# ── Mark as Read ──────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_mark_notification_read(client, db, owner):
    n = await _create_notification(db, owner["org"].id, "Read Me")
    resp = await client.post(
        f"/v1/notifications/{n.id}/read",
        headers=make_auth_headers(owner["user"]),
    )
    assert resp.status_code == 200

    # Verify read record in DB
    read_r = await db.execute(
        select(NotificationRead).where(
            NotificationRead.notification_id == n.id,
            NotificationRead.user_id == owner["user"].id,
        )
    )
    assert read_r.scalar_one_or_none() is not None


@pytest.mark.asyncio
async def test_mark_read_is_idempotent(client, db, owner):
    """Calling read twice should not error."""
    n = await _create_notification(db, owner["org"].id, "Double Read")
    await client.post(f"/v1/notifications/{n.id}/read", headers=make_auth_headers(owner["user"]))
    resp = await client.post(f"/v1/notifications/{n.id}/read", headers=make_auth_headers(owner["user"]))
    assert resp.status_code == 200


@pytest.mark.asyncio
async def test_mark_all_read(client, db, owner):
    await _create_notification(db, owner["org"].id, "Notif 1")
    await _create_notification(db, owner["org"].id, "Notif 2")
    await _create_notification(db, owner["org"].id, "Notif 3")

    resp = await client.post("/v1/notifications/read-all", headers=make_auth_headers(owner["user"]))
    assert resp.status_code == 200

    # All should now be read
    reads_r = await db.execute(
        select(NotificationRead).where(NotificationRead.user_id == owner["user"].id)
    )
    reads = reads_r.scalars().all()
    assert len(reads) >= 3


@pytest.mark.asyncio
async def test_read_state_is_per_user(client, db, owner, admin):
    """Marking read for owner should not affect admin's unread count."""
    n = await _create_notification(db, owner["org"].id, "Per User Notif")
    await client.post(f"/v1/notifications/{n.id}/read", headers=make_auth_headers(owner["user"]))

    # Admin's read state should not have a record
    read_r = await db.execute(
        select(NotificationRead).where(
            NotificationRead.notification_id == n.id,
            NotificationRead.user_id == admin["user"].id,
        )
    )
    assert read_r.scalar_one_or_none() is None
