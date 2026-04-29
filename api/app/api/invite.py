"""User invitation flow with email + optional phone OTP verification."""
import hashlib
import random
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional

import bcrypt
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, EmailStr
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db
from app.middleware.auth import get_current_user
from app.models.invite import PendingInvite
from app.models.org import Organization, OrgQuota, Plan, User, UserRole
from app.models.service import VerticalMember, VerticalMemberRole
from app.api.services import _require_role, _ADMIN_ROLES
from app.services.messaging import send_email, send_sms, invite_email_html

router = APIRouter(prefix="/v1/org", tags=["invite"])

_OTP_TTL_MINUTES = 30


def _generate_otp() -> str:
    return f"{random.SystemRandom().randint(0, 999999):06d}"


def _hash_otp(otp: str) -> str:
    return hashlib.sha256(otp.encode()).hexdigest()


# ── Schemas ───────────────────────────────────────────────────────────────────

class InviteBody(BaseModel):
    email: EmailStr
    phone: Optional[str] = None
    name: str
    role: UserRole = UserRole.MEMBER
    vertical_id: Optional[uuid.UUID] = None


class InviteOut(BaseModel):
    invite_token: str
    email_sent: bool
    sms_sent: bool
    phone_required: bool


class VerifyOTPBody(BaseModel):
    invite_token: str
    email_otp: str
    phone_otp: Optional[str] = None
    password: str


class AcceptedOut(BaseModel):
    message: str
    email: str


# ── Endpoints ─────────────────────────────────────────────────────────────────

@router.post("/invite", response_model=InviteOut, status_code=201)
async def invite_user(
    body: InviteBody,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    _require_role(current_user, _ADMIN_ROLES, "invite users")

    # Check no active user with that email
    existing_user = await db.execute(select(User).where(User.email == body.email))
    if existing_user.scalar_one_or_none():
        raise HTTPException(status_code=409, detail="A user with this email already exists.")

    # Delete any stale pending invite for same email+org
    stale = await db.execute(
        select(PendingInvite).where(
            PendingInvite.org_id == current_user.org_id,
            PendingInvite.email == body.email,
        )
    )
    for s in stale.scalars().all():
        await db.delete(s)

    email_otp = _generate_otp()
    phone_otp = _generate_otp() if body.phone else None
    invite_token = secrets.token_urlsafe(32)

    org_r = await db.execute(select(Organization).where(Organization.id == current_user.org_id))
    org = org_r.scalar_one()

    invite = PendingInvite(
        org_id=current_user.org_id,
        created_by=current_user.id,
        email=body.email,
        phone=body.phone,
        name=body.name,
        role=body.role.value,
        vertical_id=body.vertical_id,
        invite_token=invite_token,
        email_otp_hash=_hash_otp(email_otp),
        phone_otp_hash=_hash_otp(phone_otp) if phone_otp else None,
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=_OTP_TTL_MINUTES),
    )
    db.add(invite)
    await db.flush()

    accept_url = f"{settings.app_base_url}/accept-invite?token={invite_token}"

    email_sent = await send_email(
        to=body.email,
        subject=f"You've been invited to {org.name} on ObsAI",
        html=invite_email_html(body.name, email_otp, accept_url, org.name),
    )

    sms_sent = False
    if body.phone and phone_otp:
        sms_sent = await send_sms(
            to=body.phone,
            body=f"ObsAI verification code: {phone_otp}. Expires in {_OTP_TTL_MINUTES} minutes.",
        )

    await db.commit()

    return InviteOut(
        invite_token=invite_token,
        email_sent=email_sent,
        sms_sent=sms_sent,
        phone_required=bool(body.phone),
    )


@router.post("/invite/verify", response_model=AcceptedOut)
async def verify_and_accept_invite(
    body: VerifyOTPBody,
    db: AsyncSession = Depends(get_db),
):
    invite_r = await db.execute(
        select(PendingInvite).where(PendingInvite.invite_token == body.invite_token)
    )
    invite = invite_r.scalar_one_or_none()

    if not invite:
        raise HTTPException(status_code=404, detail="Invite not found or already used.")

    if invite.expires_at.replace(tzinfo=timezone.utc) < datetime.now(timezone.utc):
        await db.delete(invite)
        await db.commit()
        raise HTTPException(status_code=410, detail="Invite has expired. Ask your admin to re-send.")

    # Verify email OTP
    if _hash_otp(body.email_otp) != invite.email_otp_hash:
        raise HTTPException(status_code=422, detail="Invalid email verification code.")

    # Verify phone OTP if phone was provided
    if invite.phone_otp_hash:
        if not body.phone_otp:
            raise HTTPException(status_code=422, detail="Phone verification code is required.")
        if _hash_otp(body.phone_otp) != invite.phone_otp_hash:
            raise HTTPException(status_code=422, detail="Invalid phone verification code.")

    # Check email not already taken (race condition guard)
    existing = await db.execute(select(User).where(User.email == invite.email))
    if existing.scalar_one_or_none():
        raise HTTPException(status_code=409, detail="An account with this email already exists.")

    password_hash = bcrypt.hashpw(body.password.encode(), bcrypt.gensalt()).decode()

    new_user = User(
        org_id=invite.org_id,
        email=invite.email,
        name=invite.name,
        password_hash=password_hash,
        role=UserRole(invite.role),
    )
    db.add(new_user)
    await db.flush()  # get new_user.id

    if invite.vertical_id:
        db.add(VerticalMember(
            vertical_id=invite.vertical_id,
            user_id=new_user.id,
            role=VerticalMemberRole.MEMBER,
            assigned_by=invite.created_by,
        ))

    await db.delete(invite)
    await db.commit()

    return AcceptedOut(
        message="Account created successfully. You can now log in.",
        email=invite.email,
    )
