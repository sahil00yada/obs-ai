import uuid
from datetime import datetime
from typing import Optional, List
from sqlalchemy import String, Float, Boolean, DateTime, ForeignKey, Enum as SAEnum, Integer, Text, Index, or_
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.dialects.postgresql import UUID, JSONB
from pgvector.sqlalchemy import Vector
from app.database import Base
import enum


class IncidentStatus(str, enum.Enum):
    OPEN = "OPEN"
    INVESTIGATING = "INVESTIGATING"
    RESOLVED = "RESOLVED"
    FALSE_POSITIVE = "FALSE_POSITIVE"


class IncidentSeverity(str, enum.Enum):
    P1 = "P1"
    P2 = "P2"
    P3 = "P3"
    P4 = "P4"


class IncidentCause(str, enum.Enum):
    ANOMALY = "ANOMALY"       # Z-score breach from detector
    NO_DATA = "NO_DATA"       # Service stopped sending telemetry
    ERROR_RATE = "ERROR_RATE" # Stream consumer error-rate threshold


class FeedbackAction(str, enum.Enum):
    CONFIRMED = "CONFIRMED"
    DISMISSED = "DISMISSED"
    FIXED = "FIXED"
    SNOOZED = "SNOOZED"


class DeployEventType(str, enum.Enum):
    PR_MERGED = "PR_MERGED"
    DEPLOYED = "DEPLOYED"
    ROLLBACK = "ROLLBACK"


class Baseline(Base):
    __tablename__ = "baselines"
    __table_args__ = (
        Index("ix_baselines_service_metric_time", "service_id", "metric_name", "weekday", "hour", "minute_bucket", unique=True),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    service_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("services.id", ondelete="CASCADE"))
    metric_name: Mapped[str] = mapped_column(String(255), nullable=False)
    weekday: Mapped[int] = mapped_column(Integer, nullable=False)       # 0=Monday … 6=Sunday
    hour: Mapped[int] = mapped_column(Integer, nullable=False)           # 0–23
    minute_bucket: Mapped[int] = mapped_column(Integer, nullable=False)  # 0,5,10,…,55
    p50: Mapped[float] = mapped_column(Float, default=0.0)
    p95: Mapped[float] = mapped_column(Float, default=0.0)
    std_dev: Mapped[float] = mapped_column(Float, default=1.0)
    sample_count: Mapped[int] = mapped_column(Integer, default=0)
    last_updated: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)

    service: Mapped["Service"] = relationship("Service", back_populates="baselines")


class AnomalyEvent(Base):
    __tablename__ = "anomaly_events"
    __table_args__ = (
        Index("ix_anomaly_events_service_detected", "service_id", "detected_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    service_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("services.id", ondelete="CASCADE"))
    metric_name: Mapped[str] = mapped_column(String(255), nullable=False)
    z_score: Mapped[float] = mapped_column(Float, nullable=False)
    observed_value: Mapped[float] = mapped_column(Float, nullable=False)
    expected_value: Mapped[float] = mapped_column(Float, nullable=False)
    detected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)
    resolved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    escalated: Mapped[bool] = mapped_column(Boolean, default=False)
    incident_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True), ForeignKey("incidents.id", ondelete="SET NULL"), nullable=True)

    service: Mapped["Service"] = relationship("Service", back_populates="anomaly_events")
    incident: Mapped[Optional["Incident"]] = relationship("Incident", back_populates="anomaly_event", foreign_keys=[incident_id])


class Incident(Base):
    __tablename__ = "incidents"
    __table_args__ = (
        Index("ix_incidents_service_opened", "service_id", "opened_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    service_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("services.id", ondelete="CASCADE"))
    anomaly_event_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True), nullable=True)
    status: Mapped[IncidentStatus] = mapped_column(SAEnum(IncidentStatus), default=IncidentStatus.OPEN)
    severity: Mapped[IncidentSeverity] = mapped_column(SAEnum(IncidentSeverity), default=IncidentSeverity.P3)
    cause: Mapped[IncidentCause] = mapped_column(SAEnum(IncidentCause, name="incident_cause"), default=IncidentCause.ANOMALY)
    llm_summary: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    ranked_causes: Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True)
    correlated_signals: Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True)
    code_context: Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True)
    embedding: Mapped[Optional[List[float]]] = mapped_column(Vector(1536), nullable=True)
    opened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)
    resolved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    resolved_by: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True), nullable=True)
    mttr_minutes: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    service: Mapped["Service"] = relationship("Service", back_populates="incidents")
    anomaly_event: Mapped[Optional["AnomalyEvent"]] = relationship("AnomalyEvent", back_populates="incident", foreign_keys="AnomalyEvent.incident_id")
    feedback_events: Mapped[List["FeedbackEvent"]] = relationship("FeedbackEvent", back_populates="incident", cascade="all, delete-orphan")


class FeedbackEvent(Base):
    __tablename__ = "feedback_events"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    incident_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("incidents.id", ondelete="CASCADE"))
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"))
    action: Mapped[FeedbackAction] = mapped_column(SAEnum(FeedbackAction), nullable=False)
    actual_root_cause: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    confidence: Mapped[float] = mapped_column(Float, default=1.0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)

    incident: Mapped["Incident"] = relationship("Incident", back_populates="feedback_events")
    user: Mapped["User"] = relationship("User", back_populates="feedback_events")


class DeployEvent(Base):
    __tablename__ = "deploy_events"
    __table_args__ = (
        Index("ix_deploy_events_service_time", "service_id", "event_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    service_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("services.id", ondelete="CASCADE"))
    event_type: Mapped[DeployEventType] = mapped_column(SAEnum(DeployEventType), nullable=False)
    commit_sha: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    version: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    pr_number: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    diff_summary: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    diff_embedding: Mapped[Optional[List[float]]] = mapped_column(Vector(1536), nullable=True)
    author: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    branch: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    event_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)

    service: Mapped["Service"] = relationship("Service", back_populates="deploy_events")


class MetricWindow(Base):
    __tablename__ = "metric_windows"
    __table_args__ = (
        Index("ix_metric_windows_service_name_time", "service_id", "metric_name", "window_start"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    service_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("services.id", ondelete="CASCADE"))
    metric_name: Mapped[str] = mapped_column(String(255), nullable=False)
    window_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    p50: Mapped[float] = mapped_column(Float, default=0.0)
    p95: Mapped[float] = mapped_column(Float, default=0.0)
    std_dev: Mapped[float] = mapped_column(Float, default=0.0)
    error_count: Mapped[int] = mapped_column(Integer, default=0)
    total_count: Mapped[int] = mapped_column(Integer, default=0)

    service: Mapped["Service"] = relationship("Service", back_populates="metric_windows")


class LogEntry(Base):
    __tablename__ = "log_entries"
    __table_args__ = (
        Index("ix_log_entries_service_time", "service_id", "timestamp"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    service_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("services.id", ondelete="CASCADE"))
    org_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"))
    level: Mapped[str] = mapped_column(String(20), default="info")
    message: Mapped[str] = mapped_column(Text, nullable=False)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)
    meta: Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True)

    service: Mapped["Service"] = relationship("Service", back_populates="log_entries")


class MaintenanceWindow(Base):
    __tablename__ = "maintenance_windows"
    __table_args__ = (
        Index("ix_maintenance_windows_org_id", "org_id"),
        Index("ix_maintenance_windows_service_id", "service_id"),
        Index("ix_maintenance_windows_time", "starts_at", "ends_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)
    # None = applies to ALL services in the org
    service_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True), ForeignKey("services.id", ondelete="CASCADE"), nullable=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    # "weekly" | "daily" | null for one-off windows
    recurrence: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_by: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.utcnow())
