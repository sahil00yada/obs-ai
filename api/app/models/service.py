import uuid
from datetime import datetime
from typing import List, Optional
from sqlalchemy import String, Text, DateTime, ForeignKey, Enum as SAEnum, Integer, Float, UniqueConstraint, Boolean
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.dialects.postgresql import UUID, JSONB
from app.database import Base
import enum


class ServiceSensitivity(str, enum.Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"


class VerticalMemberRole(str, enum.Enum):
    ADMIN = "ADMIN"
    MEMBER = "MEMBER"
    VIEWER = "VIEWER"


class ServiceEnvironment(str, enum.Enum):
    PROD = "prod"
    STAGING = "staging"
    DEV = "dev"


class PendingRequestStatus(str, enum.Enum):
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


class Vertical(Base):
    __tablename__ = "verticals"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(String(500))
    timezone: Mapped[str] = mapped_column(String(64), nullable=False, default="UTC")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)
    is_deleted: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    deleted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    hard_delete_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    organization: Mapped["Organization"] = relationship("Organization", back_populates="verticals")
    services: Mapped[List["Service"]] = relationship("Service", back_populates="vertical", cascade="all, delete-orphan")
    integrations: Mapped[List["VerticalIntegration"]] = relationship("VerticalIntegration", back_populates="vertical", cascade="all, delete-orphan")
    pending_requests: Mapped[List["PendingServiceRequest"]] = relationship("PendingServiceRequest", back_populates="vertical", cascade="all, delete-orphan")
    members: Mapped[List["VerticalMember"]] = relationship("VerticalMember", back_populates="vertical", cascade="all, delete-orphan")


class Service(Base):
    __tablename__ = "services"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"))
    vertical_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True), ForeignKey("verticals.id", ondelete="SET NULL"), nullable=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    environment: Mapped[str] = mapped_column(String(50), default="prod")
    sensitivity: Mapped[ServiceSensitivity] = mapped_column(SAEnum(ServiceSensitivity), default=ServiceSensitivity.MEDIUM)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    otel_endpoint: Mapped[Optional[str]] = mapped_column(String(500))
    ingest_token_hash: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    token_type: Mapped[str] = mapped_column(String(20), default="manual")  # "manual" | "auto"
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)
    last_seen_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    organization: Mapped["Organization"] = relationship("Organization", back_populates="services")
    vertical: Mapped[Optional["Vertical"]] = relationship("Vertical", back_populates="services")
    baselines: Mapped[List["Baseline"]] = relationship("Baseline", back_populates="service", cascade="all, delete-orphan")
    anomaly_events: Mapped[List["AnomalyEvent"]] = relationship("AnomalyEvent", back_populates="service", cascade="all, delete-orphan")
    incidents: Mapped[List["Incident"]] = relationship("Incident", back_populates="service", cascade="all, delete-orphan")
    deploy_events: Mapped[List["DeployEvent"]] = relationship("DeployEvent", back_populates="service", cascade="all, delete-orphan")
    metric_windows: Mapped[List["MetricWindow"]] = relationship("MetricWindow", back_populates="service", cascade="all, delete-orphan")
    log_entries: Mapped[List["LogEntry"]] = relationship("LogEntry", back_populates="service", cascade="all, delete-orphan")


# ── Org-level ingest token ────────────────────────────────────────────────────

class OrgToken(Base):
    """
    One per org. Used by the org-level OTel Collector.
    Services are auto-created from service.name in the payload.
    """
    __tablename__ = "org_tokens"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), unique=True)
    token_hash: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    token_encrypted: Mapped[str] = mapped_column(Text, nullable=False)
    label: Mapped[str] = mapped_column(String(100), nullable=False, default="default")
    revoked: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)
    last_used_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    organization: Mapped["Organization"] = relationship("Organization", back_populates="org_tokens")


# ── Vertical membership (IAM) ────────────────────────────────────────────────

class VerticalMember(Base):
    """
    Explicit vertical access grant.
    OWNER/ADMIN at the org level bypass this table entirely.
    MEMBER/VIEWER must have a row here to access a vertical.
    Vertical-level ADMIN can manage members of their own vertical.
    """
    __tablename__ = "vertical_members"
    __table_args__ = (
        UniqueConstraint("vertical_id", "user_id", name="uq_vertical_member"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    vertical_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("verticals.id", ondelete="CASCADE"), nullable=False)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    role: Mapped[VerticalMemberRole] = mapped_column(SAEnum(VerticalMemberRole), nullable=False, default=VerticalMemberRole.MEMBER)
    assigned_by: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    assigned_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)

    vertical: Mapped["Vertical"] = relationship("Vertical", back_populates="members")


# ── Service discovery models ──────────────────────────────────────────────────

class PendingServiceRequest(Base):
    """
    Created when OTel data arrives for an unknown service.
    Admin approves → Service row is created and buffered events are replayed.
    """
    __tablename__ = "pending_service_requests"
    __table_args__ = (
        UniqueConstraint("vertical_id", "service_name", "status", name="uq_pending_request_vertical_name_status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    vertical_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("verticals.id", ondelete="CASCADE"), nullable=False)
    org_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)
    service_name: Mapped[str] = mapped_column(String(255), nullable=False)
    service_namespace: Mapped[str] = mapped_column(String(255), nullable=False)
    service_sensitivity: Mapped[str] = mapped_column(String(20), nullable=False)
    service_description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    status: Mapped[PendingRequestStatus] = mapped_column(SAEnum(PendingRequestStatus), default=PendingRequestStatus.PENDING, nullable=False)
    override_sensitivity: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    override_description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    buffer_expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    notified_expiry: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow, onupdate=datetime.utcnow)
    approved_by: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

    vertical: Mapped["Vertical"] = relationship("Vertical", back_populates="pending_requests")
    buffered_events: Mapped[List["BufferedEvent"]] = relationship("BufferedEvent", back_populates="pending_request", cascade="all, delete-orphan")


class BufferedEvent(Base):
    """Raw OTel payloads held while a PendingServiceRequest awaits approval."""
    __tablename__ = "buffered_events"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    pending_request_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("pending_service_requests.id", ondelete="CASCADE"), nullable=False)
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)

    pending_request: Mapped["PendingServiceRequest"] = relationship("PendingServiceRequest", back_populates="buffered_events")


# ── GitHub integration models ─────────────────────────────────────────────────

class VerticalIntegration(Base):
    """One row per (vertical, repo, branch) — a vertical can have many."""
    __tablename__ = "vertical_integrations"
    __table_args__ = (
        UniqueConstraint("vertical_id", "repo_full_name", "branch", name="uq_vertical_integration_repo_branch"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    vertical_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("verticals.id", ondelete="CASCADE"), nullable=False)
    repo_full_name: Mapped[str] = mapped_column(String(255), nullable=False)   # "owner/repo"
    branch: Mapped[str] = mapped_column(String(255), nullable=False, default="main")
    access_token_encrypted: Mapped[str] = mapped_column(Text, nullable=False)
    last_synced_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)

    vertical: Mapped["Vertical"] = relationship("Vertical", back_populates="integrations")
    commit_reviews: Mapped[List["CommitReview"]] = relationship("CommitReview", back_populates="integration", cascade="all, delete-orphan")


class CommitReview(Base):
    """LLM analysis result for a single commit."""
    __tablename__ = "commit_reviews"
    __table_args__ = (
        UniqueConstraint("integration_id", "commit_sha", name="uq_commit_review_integration_sha"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    integration_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("vertical_integrations.id", ondelete="CASCADE"), nullable=False)
    vertical_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("verticals.id", ondelete="CASCADE"), nullable=False)
    commit_sha: Mapped[str] = mapped_column(String(40), nullable=False)
    commit_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    author: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    branch: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    repo_full_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    commit_url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    pr_number: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    files_changed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    lines_added: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    lines_deleted: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    summary: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    findings: Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True)
    severity: Mapped[str] = mapped_column(String(20), nullable=False, default="INFO")  # CRITICAL|WARNING|INFO|CLEAN
    confidence: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    reviewed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)

    integration: Mapped["VerticalIntegration"] = relationship("VerticalIntegration", back_populates="commit_reviews")
