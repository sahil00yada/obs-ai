"""
Tests for /v1/org/invite endpoints.

Covers:
- POST /v1/org/invite: creates PendingInvite, sends email (mocked)
- POST /v1/org/invite/verify: verifies OTPs, creates user
- Wrong email OTP → 400
- Expired invite → 400
- Phone OTP optional
- Only ADMIN+ can invite
"""
import hashlib
import secrets
from datetime import datetime, timezone, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from sqlalchemy import select

from app.models.invite import PendingInvite
from tests.conftest import make_auth_headers


# ── Send Invite ────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_invite_success(client, owner):
    with patch("app.api.invite.send_email", new_callable=AsyncMock), \
         patch("app.api.invite.send_sms", new_callable=AsyncMock):
        resp = await client.post(
            "/v1/org/invite",
            json={
                "email": "newuser@example.com",
                "name": "New User",
                "role": "MEMBER",
            },
            headers=make_auth_headers(owner["user"]),
        )
    assert resp.status_code == 201
    data = resp.json()
    assert "invite_token" in data


@pytest.mark.asyncio
async def test_invite_creates_pending_invite_in_db(client, db, owner):
    with patch("app.api.invite.send_email", new_callable=AsyncMock), \
         patch("app.api.invite.send_sms", new_callable=AsyncMock):
        await client.post(
            "/v1/org/invite",
            json={"email": "dbcheck@example.com", "name": "DB Check", "role": "MEMBER"},
            headers=make_auth_headers(owner["user"]),
        )

    result = await db.execute(
        select(PendingInvite).where(PendingInvite.email == "dbcheck@example.com")
    )
    invite = result.scalar_one_or_none()
    assert invite is not None
    assert invite.org_id == owner["org"].id


@pytest.mark.asyncio
async def test_invite_requires_admin(client, member):
    resp = await client.post(
        "/v1/org/invite",
        json={"email": "new@example.com", "name": "New", "role": "MEMBER"},
        headers=make_auth_headers(member["user"]),
    )
    assert resp.status_code in (403, 401)


@pytest.mark.asyncio
async def test_invite_sends_email(client, owner):
    with patch("app.api.invite.send_email", new_callable=AsyncMock) as mock_send, \
         patch("app.api.invite.send_sms", new_callable=AsyncMock):
        await client.post(
            "/v1/org/invite",
            json={"email": "email_check@example.com", "name": "Email Check", "role": "MEMBER"},
            headers=make_auth_headers(owner["user"]),
        )
    assert mock_send.called


# ── Verify Invite ──────────────────────────────────────────────────────────────

async def _create_pending_invite(db, org_id, email: str = "verify@example.com") -> tuple:
    """Creates a PendingInvite with known OTPs. Returns (invite, email_otp)."""
    email_otp = "123456"
    invite = PendingInvite(
        org_id=org_id,
        created_by=None,
        email=email,
        name="Verify User",
        role="MEMBER",
        invite_token=secrets.token_urlsafe(32),
        email_otp_hash=hashlib.sha256(email_otp.encode()).hexdigest(),
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=30),
    )
    db.add(invite)
    await db.commit()
    await db.refresh(invite)
    return invite, email_otp


@pytest.mark.asyncio
async def test_verify_invite_success(client, db, owner):
    invite, email_otp = await _create_pending_invite(db, owner["org"].id)
    resp = await client.post(
        "/v1/org/invite/verify",
        json={
            "invite_token": invite.invite_token,
            "email_otp": email_otp,
            "password": "NewUserPass1!",
        },
    )
    assert resp.status_code == 201
    data = resp.json()
    assert "access_token" in data


@pytest.mark.asyncio
async def test_verify_invite_creates_user_in_db(client, db, owner):
    from app.models.org import User
    invite, email_otp = await _create_pending_invite(db, owner["org"].id, "newusr@example.com")
    await client.post(
        "/v1/org/invite/verify",
        json={
            "invite_token": invite.invite_token,
            "email_otp": email_otp,
            "password": "NewUserPass1!",
        },
    )
    result = await db.execute(select(User).where(User.email == "newusr@example.com"))
    user = result.scalar_one_or_none()
    assert user is not None
    assert str(user.org_id) == str(owner["org"].id)


@pytest.mark.asyncio
async def test_verify_invite_wrong_email_otp_returns_400(client, db, owner):
    invite, _ = await _create_pending_invite(db, owner["org"].id, "wrongotp@example.com")
    resp = await client.post(
        "/v1/org/invite/verify",
        json={
            "invite_token": invite.invite_token,
            "email_otp": "000000",  # wrong OTP
            "password": "NewUserPass1!",
        },
    )
    assert resp.status_code == 400


@pytest.mark.asyncio
async def test_verify_invite_expired_returns_400(client, db, owner):
    email_otp = "654321"
    invite = PendingInvite(
        org_id=owner["org"].id,
        email="expired_inv@example.com",
        name="Expired",
        role="MEMBER",
        invite_token=secrets.token_urlsafe(32),
        email_otp_hash=hashlib.sha256(email_otp.encode()).hexdigest(),
        expires_at=datetime.now(timezone.utc) - timedelta(minutes=1),  # already expired
    )
    db.add(invite)
    await db.commit()

    resp = await client.post(
        "/v1/org/invite/verify",
        json={
            "invite_token": invite.invite_token,
            "email_otp": email_otp,
            "password": "NewUserPass1!",
        },
    )
    assert resp.status_code == 400


@pytest.mark.asyncio
async def test_verify_invite_invalid_token_returns_404_or_400(client):
    resp = await client.post(
        "/v1/org/invite/verify",
        json={
            "invite_token": "nonexistenttoken",
            "email_otp": "123456",
            "password": "NewUserPass1!",
        },
    )
    assert resp.status_code in (400, 404)


@pytest.mark.asyncio
async def test_verify_invite_deletes_pending_invite(client, db, owner):
    invite, email_otp = await _create_pending_invite(db, owner["org"].id, "cleanup@example.com")
    await client.post(
        "/v1/org/invite/verify",
        json={
            "invite_token": invite.invite_token,
            "email_otp": email_otp,
            "password": "NewUserPass1!",
        },
    )

    result = await db.execute(
        select(PendingInvite).where(PendingInvite.invite_token == invite.invite_token)
    )
    assert result.scalar_one_or_none() is None
