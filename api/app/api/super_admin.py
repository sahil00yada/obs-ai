"""Super admin endpoints — only accessible to users with is_super_admin=True."""
import uuid
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.middleware.auth import get_current_user
from app.models.org import Organization, OrgQuota, Plan, User, UserRole
from app.models.service import Service, Vertical

router = APIRouter(prefix="/v1/superadmin", tags=["super-admin"])


def _require_super_admin(user: User) -> None:
    if not user.is_super_admin:
        raise HTTPException(status_code=403, detail="Super admin access required.")


# ── Schemas ───────────────────────────────────────────────────────────────────

class PlanOut(BaseModel):
    id: uuid.UUID
    name: str
    vertical_limit: int
    service_limit_per_vertical: int
    notification_retention_days: int
    buffer_retention_hours: int
    soft_delete_grace_days: int
    max_pending_requests_per_vertical: int

    class Config:
        from_attributes = True


class OrgOut(BaseModel):
    id: uuid.UUID
    name: str
    plan_name: str
    plan_id: uuid.UUID
    user_count: int
    vertical_count: int
    service_count: int
    created_at: datetime


class UpdatePlanBody(BaseModel):
    plan_id: uuid.UUID


class PromoteUserBody(BaseModel):
    is_super_admin: bool


class UpdateOrgRoleBody(BaseModel):
    role: UserRole


class OrgUserOut(BaseModel):
    id: uuid.UUID
    email: str
    name: str
    role: str
    is_super_admin: bool
    created_at: datetime


# ── Endpoints ─────────────────────────────────────────────────────────────────

@router.get("/plans", response_model=list[PlanOut])
async def list_plans(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    _require_super_admin(current_user)
    result = await db.execute(select(Plan).order_by(Plan.name))
    return result.scalars().all()


@router.get("/orgs", response_model=list[OrgOut])
async def list_orgs(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    _require_super_admin(current_user)

    orgs_r = await db.execute(
        select(Organization, OrgQuota, Plan)
        .join(OrgQuota, OrgQuota.org_id == Organization.id)
        .join(Plan, Plan.id == OrgQuota.plan_id)
        .order_by(Organization.created_at.desc())
    )
    rows = orgs_r.all()

    out = []
    for org, quota, plan in rows:
        user_count_r = await db.execute(
            select(func.count()).select_from(User).where(User.org_id == org.id)
        )
        vertical_count_r = await db.execute(
            select(func.count()).select_from(Vertical).where(
                Vertical.org_id == org.id, Vertical.is_deleted == False
            )
        )
        service_count_r = await db.execute(
            select(func.count()).select_from(Service).where(Service.org_id == org.id)
        )
        out.append(OrgOut(
            id=org.id,
            name=org.name,
            plan_name=plan.name,
            plan_id=plan.id,
            user_count=user_count_r.scalar_one(),
            vertical_count=vertical_count_r.scalar_one(),
            service_count=service_count_r.scalar_one(),
            created_at=org.created_at,
        ))
    return out


@router.patch("/orgs/{org_id}/plan", status_code=200)
async def update_org_plan(
    org_id: uuid.UUID,
    body: UpdatePlanBody,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    _require_super_admin(current_user)

    plan_r = await db.execute(select(Plan).where(Plan.id == body.plan_id))
    plan = plan_r.scalar_one_or_none()
    if not plan:
        raise HTTPException(status_code=404, detail="Plan not found.")

    quota_r = await db.execute(select(OrgQuota).where(OrgQuota.org_id == org_id))
    quota = quota_r.scalar_one_or_none()
    if not quota:
        raise HTTPException(status_code=404, detail="Org not found.")

    quota.plan_id = body.plan_id
    await db.commit()
    return {"status": "updated", "plan": plan.name}


@router.get("/orgs/{org_id}/users", response_model=list[OrgUserOut])
async def list_org_users(
    org_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    _require_super_admin(current_user)
    result = await db.execute(
        select(User).where(User.org_id == org_id).order_by(User.name)
    )
    users = result.scalars().all()
    return [
        OrgUserOut(
            id=u.id, email=u.email, name=u.name, role=u.role.value,
            is_super_admin=u.is_super_admin, created_at=u.created_at,
        )
        for u in users
    ]


@router.patch("/users/{user_id}/promote", status_code=200)
async def promote_user(
    user_id: uuid.UUID,
    body: PromoteUserBody,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    _require_super_admin(current_user)

    user_r = await db.execute(select(User).where(User.id == user_id))
    user = user_r.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")

    user.is_super_admin = body.is_super_admin
    await db.commit()
    return {"status": "updated", "user_id": str(user_id), "is_super_admin": body.is_super_admin}


@router.patch("/users/{user_id}/role", status_code=200)
async def update_user_role(
    user_id: uuid.UUID,
    body: UpdateOrgRoleBody,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    _require_super_admin(current_user)

    user_r = await db.execute(select(User).where(User.id == user_id))
    user = user_r.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")

    user.role = body.role
    await db.commit()
    return {"status": "updated", "user_id": str(user_id), "role": body.role.value}
