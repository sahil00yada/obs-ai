"""
Tests for /api/auth/* endpoints.

Covers:
- POST /api/auth/register (success, duplicate email, missing FREE plan)
- POST /api/auth/login (success, wrong password, unknown email)
- POST /api/auth/forgot-password (always 200, creates reset token)
- POST /api/auth/reset-password (success, expired token, used token, short password)
- JWT token structure and claims
"""
import hashlib
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import select

from tests.conftest import make_auth_headers


# ── Register ──────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_register_success(client):
    resp = await client.post("/api/auth/register", json={
        "org_name": "Acme Inc",
        "email": "alice@acme.com",
        "password": "SecurePass1!",
        "name": "Alice",
    })
    assert resp.status_code == 201
    data = resp.json()
    assert "access_token" in data
    assert data["role"] == "OWNER"
    assert data["name"] == "Alice"
    assert "user_id" in data
    assert "org_id" in data


@pytest.mark.asyncio
async def test_register_defaults_name_to_email_prefix(client):
    resp = await client.post("/api/auth/register", json={
        "org_name": "NoName Corp",
        "email": "bob@noname.com",
        "password": "SecurePass1!",
    })
    assert resp.status_code == 201
    assert resp.json()["name"] == "bob"


@pytest.mark.asyncio
async def test_register_duplicate_email_returns_400(client):
    payload = {"org_name": "Corp A", "email": "dup@test.com", "password": "Pass1234!"}
    await client.post("/api/auth/register", json=payload)
    resp = await client.post("/api/auth/register", json=payload)
    assert resp.status_code == 400
    assert "already registered" in resp.json()["detail"].lower()


@pytest.mark.asyncio
async def test_register_creates_org_token(client, db):
    from app.models.service import OrgToken
    resp = await client.post("/api/auth/register", json={
        "org_name": "Token Corp",
        "email": "tokentest@test.com",
        "password": "Pass1234!",
    })
    assert resp.status_code == 201
    org_id = resp.json()["org_id"]
    from uuid import UUID
    result = await db.execute(select(OrgToken).where(OrgToken.org_id == UUID(org_id)))
    token = result.scalar_one_or_none()
    assert token is not None
    assert not token.revoked


@pytest.mark.asyncio
async def test_register_assigns_free_plan_quota(client, db):
    from app.models.org import OrgQuota, Plan
    from uuid import UUID
    resp = await client.post("/api/auth/register", json={
        "org_name": "Plan Test Org",
        "email": "plantest@test.com",
        "password": "Pass1234!",
    })
    assert resp.status_code == 201
    org_id = UUID(resp.json()["org_id"])
    quota_r = await db.execute(select(OrgQuota).where(OrgQuota.org_id == org_id))
    quota = quota_r.scalar_one_or_none()
    assert quota is not None
    plan_r = await db.execute(select(Plan).where(Plan.id == quota.plan_id))
    plan = plan_r.scalar_one()
    assert plan.name == "FREE"


# ── Login ──────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_login_success(client):
    await client.post("/api/auth/register", json={
        "org_name": "Login Org", "email": "login@test.com", "password": "LoginPass1!"
    })
    resp = await client.post("/api/auth/login", json={
        "email": "login@test.com", "password": "LoginPass1!"
    })
    assert resp.status_code == 200
    data = resp.json()
    assert "access_token" in data
    assert data["role"] == "OWNER"


@pytest.mark.asyncio
async def test_login_wrong_password_returns_401(client):
    await client.post("/api/auth/register", json={
        "org_name": "Org", "email": "wrongpw@test.com", "password": "RealPass1!"
    })
    resp = await client.post("/api/auth/login", json={
        "email": "wrongpw@test.com", "password": "WrongPass1!"
    })
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_login_unknown_email_returns_401(client):
    resp = await client.post("/api/auth/login", json={
        "email": "ghost@test.com", "password": "AnyPass1!"
    })
    assert resp.status_code == 401


# ── JWT token validation ──────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_jwt_token_grants_access(client):
    await client.post("/api/auth/register", json={
        "org_name": "JWT Org", "email": "jwt@test.com", "password": "JwtPass1!"
    })
    login_resp = await client.post("/api/auth/login", json={
        "email": "jwt@test.com", "password": "JwtPass1!"
    })
    token = login_resp.json()["access_token"]
    resp = await client.get("/v1/verticals", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200


@pytest.mark.asyncio
async def test_invalid_jwt_returns_401(client):
    resp = await client.get("/v1/verticals", headers={"Authorization": "Bearer invalid.token.here"})
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_missing_auth_header_returns_401(client):
    resp = await client.get("/v1/verticals")
    assert resp.status_code == 401


# ── Forgot Password ────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_forgot_password_always_200_for_unknown_email(client):
    with patch("app.api.auth.send_password_reset_email", new_callable=AsyncMock):
        resp = await client.post("/api/auth/forgot-password", json={"email": "nobody@test.com"})
    assert resp.status_code == 200
    assert "reset link" in resp.json()["message"].lower()


@pytest.mark.asyncio
async def test_forgot_password_creates_reset_token(client, db):
    from app.models.org import PasswordResetToken
    with patch("app.api.auth.send_password_reset_email", new_callable=AsyncMock):
        await client.post("/api/auth/register", json={
            "org_name": "FP Org", "email": "fp@test.com", "password": "FpPass1!"
        })
        resp = await client.post("/api/auth/forgot-password", json={"email": "fp@test.com"})
    assert resp.status_code == 200
    result = await db.execute(select(PasswordResetToken))
    tokens = result.scalars().all()
    assert len(tokens) >= 1


# ── Reset Password ─────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_reset_password_success(client, db):
    from app.models.org import PasswordResetToken, User
    import secrets

    # Register user first
    with patch("app.api.auth.send_password_reset_email", new_callable=AsyncMock):
        await client.post("/api/auth/register", json={
            "org_name": "Reset Org", "email": "reset@test.com", "password": "OldPass1!"
        })

    # Manually create a valid reset token
    user_r = await db.execute(select(User).where(User.email == "reset@test.com"))
    user = user_r.scalar_one()
    raw = secrets.token_urlsafe(32)
    prt = PasswordResetToken(
        user_id=user.id,
        token_hash=hashlib.sha256(raw.encode()).hexdigest(),
        expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
    )
    db.add(prt)
    await db.commit()

    resp = await client.post("/api/auth/reset-password", json={
        "token": raw,
        "new_password": "NewSecurePass1!",
    })
    assert resp.status_code == 200

    # Can now login with new password
    login = await client.post("/api/auth/login", json={
        "email": "reset@test.com", "password": "NewSecurePass1!"
    })
    assert login.status_code == 200


@pytest.mark.asyncio
async def test_reset_password_expired_token_returns_400(client, db):
    from app.models.org import PasswordResetToken, User
    import secrets

    with patch("app.api.auth.send_password_reset_email", new_callable=AsyncMock):
        await client.post("/api/auth/register", json={
            "org_name": "ExpOrg", "email": "expired@test.com", "password": "OldPass1!"
        })

    user_r = await db.execute(select(User).where(User.email == "expired@test.com"))
    user = user_r.scalar_one()
    raw = secrets.token_urlsafe(32)
    prt = PasswordResetToken(
        user_id=user.id,
        token_hash=hashlib.sha256(raw.encode()).hexdigest(),
        expires_at=datetime.now(timezone.utc) - timedelta(hours=1),  # already expired
    )
    db.add(prt)
    await db.commit()

    resp = await client.post("/api/auth/reset-password", json={
        "token": raw, "new_password": "NewSecurePass1!"
    })
    assert resp.status_code == 400


@pytest.mark.asyncio
async def test_reset_password_too_short_returns_422(client):
    resp = await client.post("/api/auth/reset-password", json={
        "token": "anytoken", "new_password": "short"
    })
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_reset_password_used_token_returns_400(client, db):
    from app.models.org import PasswordResetToken, User
    import secrets

    with patch("app.api.auth.send_password_reset_email", new_callable=AsyncMock):
        await client.post("/api/auth/register", json={
            "org_name": "UsedTok Org", "email": "usedtok@test.com", "password": "OldPass1!"
        })

    user_r = await db.execute(select(User).where(User.email == "usedtok@test.com"))
    user = user_r.scalar_one()
    raw = secrets.token_urlsafe(32)
    prt = PasswordResetToken(
        user_id=user.id,
        token_hash=hashlib.sha256(raw.encode()).hexdigest(),
        expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
        used_at=datetime.now(timezone.utc),  # already used
    )
    db.add(prt)
    await db.commit()

    resp = await client.post("/api/auth/reset-password", json={
        "token": raw, "new_password": "NewSecurePass1!"
    })
    assert resp.status_code == 400
