"""
Vertical IAM — member management endpoints.

Access rules:
  - Org OWNER / ADMIN  → can manage members of any vertical
  - Vertical ADMIN      → can manage members of their own vertical only
  - Others             → 403
"""
import uuid
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.middleware.auth import get_current_user
from app.models.org import User, UserRole
from app.models.service import Vertical, VerticalMember, VerticalMemberRole

router = APIRouter(prefix="/v1/verticals/{vertical_id}/members", tags=["members"])

# ── Shared access helpers (imported by other routers too) ─────────────────────

_ORG_FULL_ACCESS = {UserRole.OWNER, UserRole.ADMIN}


async def get_vertical_or_404(
    vertical_id: uuid.UUID,
    org_id: uuid.UUID,
    db: AsyncSession,
) -> Vertical:
    r = await db.execute(
        select(Vertical).where(
            Vertical.id == vertical_id,
            Vertical.org_id == org_id,
            Vertical.is_deleted == False,
        )
    )
    v = r.scalar_one_or_none()
    if not v:
        raise HTTPException(status_code=404, detail="Vertical not found.")
    return v


async def check_vertical_access(
    vertical_id: uuid.UUID,
    user: User,
    db: AsyncSession,
) -> Optional[VerticalMember]:
    """
    Returns None for org OWNER/ADMIN (full access, no membership row needed).
    Returns VerticalMember for users who have an explicit grant.
    Raises 403 if no access.
    """
    if user.role in _ORG_FULL_ACCESS:
        return None

    r = await db.execute(
        select(VerticalMember).where(
            VerticalMember.vertical_id == vertical_id,
            VerticalMember.user_id == user.id,
        )
    )
    membership = r.scalar_one_or_none()
    if not membership:
        raise HTTPException(
            status_code=403,
            detail="You don't have access to this vertical.",
        )
    return membership


async def require_vertical_manager(
    vertical_id: uuid.UUID,
    user: User,
    db: AsyncSession,
) -> None:
    """Org OWNER/ADMIN or vertical ADMIN can manage members."""
    if user.role in _ORG_FULL_ACCESS:
        return
    membership = await check_vertical_access(vertical_id, user, db)
    if not membership or membership.role != VerticalMemberRole.ADMIN:
        raise HTTPException(
            status_code=403,
            detail="Vertical admin role required to manage members.",
        )


# ── Schemas ───────────────────────────────────────────────────────────────────

class MemberOut(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID
    email: str
    name: str
    role: str
    assigned_at: datetime

    class Config:
        from_attributes = True


class AddMemberBody(BaseModel):
    user_id: uuid.UUID
    role: VerticalMemberRole = VerticalMemberRole.MEMBER


class UpdateRoleBody(BaseModel):
    role: VerticalMemberRole


# ── Endpoints ─────────────────────────────────────────────────────────────────

@router.get("", response_model=list[MemberOut])
async def list_members(
    vertical_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await get_vertical_or_404(vertical_id, current_user.org_id, db)
    await check_vertical_access(vertical_id, current_user, db)

    r = await db.execute(
        select(VerticalMember, User)
        .join(User, VerticalMember.user_id == User.id)
        .where(VerticalMember.vertical_id == vertical_id)
        .order_by(VerticalMember.assigned_at.asc())
    )
    return [
        MemberOut(
            id=m.id,
            user_id=m.user_id,
            email=u.email,
            name=u.name,
            role=m.role.value,
            assigned_at=m.assigned_at,
        )
        for m, u in r.all()
    ]


@router.post("", status_code=201, response_model=MemberOut)
async def add_member(
    vertical_id: uuid.UUID,
    body: AddMemberBody,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await get_vertical_or_404(vertical_id, current_user.org_id, db)
    await require_vertical_manager(vertical_id, current_user, db)

    # Target user must be in the same org
    target_r = await db.execute(
        select(User).where(User.id == body.user_id, User.org_id == current_user.org_id)
    )
    target = target_r.scalar_one_or_none()
    if not target:
        raise HTTPException(status_code=404, detail="User not found in your org.")

    # Org OWNER/ADMIN don't need a membership row — they already have full access
    if target.role in _ORG_FULL_ACCESS:
        raise HTTPException(
            status_code=409,
            detail=f"{target.name} is an org-level {target.role.value} and already has access to all verticals.",
        )

    # Check duplicate
    existing = await db.execute(
        select(VerticalMember).where(
            VerticalMember.vertical_id == vertical_id,
            VerticalMember.user_id == body.user_id,
        )
    )
    if existing.scalar_one_or_none():
        raise HTTPException(status_code=409, detail="User is already a member of this vertical.")

    member = VerticalMember(
        vertical_id=vertical_id,
        user_id=body.user_id,
        role=body.role,
        assigned_by=current_user.id,
    )
    db.add(member)
    await db.commit()
    await db.refresh(member)

    return MemberOut(
        id=member.id,
        user_id=member.user_id,
        email=target.email,
        name=target.name,
        role=member.role.value,
        assigned_at=member.assigned_at,
    )


@router.patch("/{user_id}", response_model=MemberOut)
async def update_member_role(
    vertical_id: uuid.UUID,
    user_id: uuid.UUID,
    body: UpdateRoleBody,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await get_vertical_or_404(vertical_id, current_user.org_id, db)
    await require_vertical_manager(vertical_id, current_user, db)

    r = await db.execute(
        select(VerticalMember, User)
        .join(User, VerticalMember.user_id == User.id)
        .where(VerticalMember.vertical_id == vertical_id, VerticalMember.user_id == user_id)
    )
    row = r.one_or_none()
    if not row:
        raise HTTPException(status_code=404, detail="Member not found.")

    member, target = row
    member.role = body.role
    await db.commit()

    return MemberOut(
        id=member.id,
        user_id=member.user_id,
        email=target.email,
        name=target.name,
        role=member.role.value,
        assigned_at=member.assigned_at,
    )


@router.delete("/{user_id}", status_code=204)
async def remove_member(
    vertical_id: uuid.UUID,
    user_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await get_vertical_or_404(vertical_id, current_user.org_id, db)
    await require_vertical_manager(vertical_id, current_user, db)

    r = await db.execute(
        select(VerticalMember).where(
            VerticalMember.vertical_id == vertical_id,
            VerticalMember.user_id == user_id,
        )
    )
    member = r.scalar_one_or_none()
    if not member:
        raise HTTPException(status_code=404, detail="Member not found.")

    await db.delete(member)
    await db.commit()
