import hashlib
import secrets
import uuid
import bcrypt
from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.database import get_db
from app.models.org import Organization, User, OrgQuota, Plan, UserRole, PasswordResetToken
from app.models.service import OrgToken
from app.middleware.auth import create_access_token
from app.schemas.auth import RegisterRequest, LoginRequest, TokenResponse
from app.services.encryption import encrypt_key
from app.services.email import send_password_reset_email
from app.config import settings

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _hash(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def _verify(password: str, hashed: str) -> bool:
    return bcrypt.checkpw(password.encode(), hashed.encode())


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
async def register(body: RegisterRequest, db: AsyncSession = Depends(get_db)):
    existing = await db.execute(select(User).where(User.email == body.email))
    if existing.scalar_one_or_none():
        raise HTTPException(status_code=400, detail="Email already registered")

    org = Organization(name=body.org_name)
    db.add(org)
    await db.flush()

    user = User(
        org_id=org.id,
        email=body.email,
        name=body.name,
        password_hash=_hash(body.password),
        role=UserRole.OWNER,
    )
    db.add(user)

    # Assign FREE plan quota
    free_plan = await db.execute(select(Plan).where(Plan.name == 'FREE'))
    free_plan_row = free_plan.scalar_one_or_none()
    if not free_plan_row:
        raise HTTPException(status_code=500, detail="FREE plan not seeded. Contact support.")

    quota = OrgQuota(org_id=org.id, plan_id=free_plan_row.id)
    db.add(quota)

    # Auto-generate org token
    raw_token = secrets.token_urlsafe(32)
    org_token = OrgToken(
        org_id=org.id,
        token_hash=hashlib.sha256(raw_token.encode()).hexdigest(),
        token_encrypted=encrypt_key(raw_token),
        label="default",
    )
    db.add(org_token)

    await db.commit()
    await db.refresh(user)

    token = create_access_token(user.id, org.id)
    return TokenResponse(
        access_token=token,
        user_id=user.id,
        org_id=org.id,
        name=user.name,
        role=user.role,
    )


@router.post("/login", response_model=TokenResponse)
async def login(body: LoginRequest, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(User).where(User.email == body.email))
    user = result.scalar_one_or_none()
    if not user or not _verify(body.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid credentials")

    token = create_access_token(user.id, user.org_id)
    return TokenResponse(
        access_token=token,
        user_id=user.id,
        org_id=user.org_id,
        name=user.name,
        role=user.role,
    )


class ForgotPasswordRequest(BaseModel):
    email: str


class ResetPasswordRequest(BaseModel):
    token: str
    new_password: str


def _token_hash(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


@router.post("/forgot-password", status_code=200)
async def forgot_password(body: ForgotPasswordRequest, db: AsyncSession = Depends(get_db)):
    # Always return 200 to avoid email enumeration
    result = await db.execute(select(User).where(User.email == body.email))
    user = result.scalar_one_or_none()
    if not user:
        return {"message": "If that email exists, a reset link has been sent."}

    raw_token = secrets.token_urlsafe(32)
    prt = PasswordResetToken(
        user_id=user.id,
        token_hash=_token_hash(raw_token),
        expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
    )
    db.add(prt)
    await db.commit()

    reset_url = f"{settings.app_base_url}/reset-password?token={raw_token}"
    try:
        await send_password_reset_email(user.email, reset_url)
    except Exception:
        pass  # logged inside; don't expose SMTP errors to caller

    return {"message": "If that email exists, a reset link has been sent."}


@router.post("/reset-password", status_code=200)
async def reset_password(body: ResetPasswordRequest, db: AsyncSession = Depends(get_db)):
    if len(body.new_password) < 8:
        raise HTTPException(status_code=422, detail="Password must be at least 8 characters.")

    result = await db.execute(
        select(PasswordResetToken).where(
            PasswordResetToken.token_hash == _token_hash(body.token),
            PasswordResetToken.used_at.is_(None),
            PasswordResetToken.expires_at > datetime.now(timezone.utc),
        )
    )
    prt = result.scalar_one_or_none()
    if not prt:
        raise HTTPException(status_code=400, detail="Invalid or expired reset link.")

    user_r = await db.execute(select(User).where(User.id == prt.user_id))
    user = user_r.scalar_one()
    user.password_hash = _hash(body.new_password)
    prt.used_at = datetime.now(timezone.utc)
    await db.commit()

    return {"message": "Password updated. You can now sign in."}
