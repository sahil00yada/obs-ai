from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func
from datetime import datetime, timezone, timedelta
from pydantic import BaseModel
from typing import List, Optional
import uuid

from app.database import get_db
from app.models.org import User
from app.models.service import Service
from app.models.observability import (
    Incident, IncidentStatus, LogEntry, FeedbackEvent, FeedbackAction,
)
from app.middleware.auth import get_current_user
from app.models.service import Vertical

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])


class KpisResponse(BaseModel):
    active_services: int
    open_incidents: int
    total_incidents_7d: int
    avg_mttr_minutes: Optional[float]
    root_cause_accuracy: Optional[float]  # 0–100


class HourlyPoint(BaseModel):
    hour: str          # "HH:MM"
    error_rate: float
    incident_count: int


class ServiceHealth(BaseModel):
    service_id: str
    service_name: str
    environment: str
    status: str        # healthy / degraded / critical
    open_incidents: int
    error_rate: float
    last_seen_at: Optional[datetime]


class IncidentSummary(BaseModel):
    id: str
    service_id: str
    service_name: Optional[str]
    status: str
    severity: str
    llm_summary: Optional[str]
    opened_at: datetime
    resolved_at: Optional[datetime]
    mttr_minutes: Optional[float]


class DashboardResponse(BaseModel):
    kpis: KpisResponse
    hourly_chart: List[HourlyPoint]
    service_health: List[ServiceHealth]
    recent_incidents: List[IncidentSummary]


@router.get("", response_model=DashboardResponse)
async def get_dashboard(
    vertical_id: Optional[uuid.UUID] = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    now = datetime.now(timezone.utc)
    seven_days_ago = now - timedelta(days=7)
    one_day_ago = now - timedelta(hours=24)

    # ── Services (scoped to vertical if provided) ─────────────────────────────

    svc_stmt = select(Service).where(Service.org_id == current_user.org_id)
    if vertical_id:
        svc_stmt = svc_stmt.where(Service.vertical_id == vertical_id)
    svc_r = await db.execute(svc_stmt)
    all_services = svc_r.scalars().all()
    active_services = len(all_services)

    # All subsequent queries are scoped to these service IDs — no need to re-join org
    service_ids = [s.id for s in all_services]

    if not service_ids:
        # Return empty dashboard for a vertical with no services yet
        return DashboardResponse(
            kpis=KpisResponse(
                active_services=0, open_incidents=0, total_incidents_7d=0,
                avg_mttr_minutes=None, root_cause_accuracy=None,
            ),
            hourly_chart=[],
            service_health=[],
            recent_incidents=[],
        )

    open_r = await db.execute(
        select(func.count())
        .select_from(Incident)
        .where(
            Incident.service_id.in_(service_ids),
            Incident.status.in_([IncidentStatus.OPEN, IncidentStatus.INVESTIGATING]),
        )
    )
    open_incidents = open_r.scalar_one()

    total_r = await db.execute(
        select(func.count())
        .select_from(Incident)
        .where(Incident.service_id.in_(service_ids), Incident.opened_at >= seven_days_ago)
    )
    total_7d = total_r.scalar_one()

    mttr_r = await db.execute(
        select(func.avg(Incident.mttr_minutes))
        .select_from(Incident)
        .where(
            Incident.service_id.in_(service_ids),
            Incident.mttr_minutes.is_not(None),
            Incident.opened_at >= seven_days_ago,
        )
    )
    avg_mttr = mttr_r.scalar_one()

    confirmed_r = await db.execute(
        select(func.count())
        .select_from(FeedbackEvent)
        .join(Incident, FeedbackEvent.incident_id == Incident.id)
        .where(Incident.service_id.in_(service_ids), FeedbackEvent.action == FeedbackAction.CONFIRMED)
    )
    total_fb_r = await db.execute(
        select(func.count())
        .select_from(FeedbackEvent)
        .join(Incident, FeedbackEvent.incident_id == Incident.id)
        .where(
            Incident.service_id.in_(service_ids),
            FeedbackEvent.action.in_([FeedbackAction.CONFIRMED, FeedbackAction.DISMISSED]),
        )
    )
    confirmed = confirmed_r.scalar_one()
    total_fb = total_fb_r.scalar_one()
    accuracy = round((confirmed / total_fb) * 100, 1) if total_fb > 0 else None

    # ── Hourly chart (last 24h) ────────────────────────────────────────────

    hourly_chart: List[HourlyPoint] = []
    for h in range(23, -1, -1):
        h_start = now - timedelta(hours=h + 1)
        h_end = now - timedelta(hours=h)

        err_r = await db.execute(
            select(func.count())
            .select_from(LogEntry)
            .where(
                LogEntry.service_id.in_(service_ids),
                LogEntry.level.in_(["error", "ERROR", "critical", "CRITICAL"]),
                LogEntry.timestamp >= h_start,
                LogEntry.timestamp < h_end,
            )
        )
        total_log_r = await db.execute(
            select(func.count())
            .select_from(LogEntry)
            .where(
                LogEntry.service_id.in_(service_ids),
                LogEntry.timestamp >= h_start,
                LogEntry.timestamp < h_end,
            )
        )
        inc_r = await db.execute(
            select(func.count())
            .select_from(Incident)
            .where(
                Incident.service_id.in_(service_ids),
                Incident.opened_at >= h_start,
                Incident.opened_at < h_end,
            )
        )
        err_count = err_r.scalar_one()
        total_log = total_log_r.scalar_one()
        error_rate = round(err_count / total_log * 100, 2) if total_log > 0 else 0.0
        hourly_chart.append(HourlyPoint(
            hour=h_start.strftime("%H:%M"),
            error_rate=error_rate,
            incident_count=inc_r.scalar_one(),
        ))

    # ── Service health ────────────────────────────────────────────────────

    service_health: List[ServiceHealth] = []
    for svc in all_services:
        open_inc_r = await db.execute(
            select(func.count()).where(
                Incident.service_id == svc.id,
                Incident.status.in_([IncidentStatus.OPEN, IncidentStatus.INVESTIGATING]),
            )
        )
        open_count = open_inc_r.scalar_one()
        status = "critical" if open_count > 0 else "healthy"

        err_r = await db.execute(
            select(func.count())
            .select_from(LogEntry)
            .where(
                LogEntry.service_id == svc.id,
                LogEntry.level.in_(["error", "ERROR", "critical", "CRITICAL"]),
                LogEntry.timestamp >= one_day_ago,
            )
        )
        total_log_r = await db.execute(
            select(func.count())
            .select_from(LogEntry)
            .where(LogEntry.service_id == svc.id, LogEntry.timestamp >= one_day_ago)
        )
        err_count = err_r.scalar_one()
        total_log = total_log_r.scalar_one()
        error_rate = round(err_count / total_log * 100, 2) if total_log > 0 else 0.0

        service_health.append(ServiceHealth(
            service_id=str(svc.id),
            service_name=svc.name,
            environment=svc.environment,
            status=status,
            open_incidents=open_count,
            error_rate=error_rate,
            last_seen_at=svc.last_seen_at,
        ))

    # ── Recent incidents ──────────────────────────────────────────────────

    recent_r = await db.execute(
        select(Incident)
        .where(Incident.service_id.in_(service_ids))
        .order_by(Incident.opened_at.desc())
        .limit(10)
    )
    recent_rows = recent_r.scalars().all()
    svc_name_map = {svc.id: svc.name for svc in all_services}

    recent_incidents = [
        IncidentSummary(
            id=str(inc.id),
            service_id=str(inc.service_id),
            service_name=svc_name_map.get(inc.service_id),
            status=inc.status.value,
            severity=inc.severity.value if hasattr(inc.severity, "value") else str(inc.severity),
            llm_summary=inc.llm_summary,
            opened_at=inc.opened_at,
            resolved_at=inc.resolved_at,
            mttr_minutes=inc.mttr_minutes,
        )
        for inc in recent_rows
    ]

    return DashboardResponse(
        kpis=KpisResponse(
            active_services=active_services,
            open_incidents=open_incidents,
            total_incidents_7d=total_7d,
            avg_mttr_minutes=float(avg_mttr) if avg_mttr else None,
            root_cause_accuracy=accuracy,
        ),
        hourly_chart=hourly_chart,
        service_health=service_health,
        recent_incidents=recent_incidents,
    )
