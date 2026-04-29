import uuid
from datetime import datetime
from typing import List, Optional
from sqlalchemy import String, Boolean, DateTime, ForeignKey, Enum as SAEnum, JSON, Integer, Text, Index
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.dialects.postgresql import UUID
from app.database import Base
import enum


class UserRole(str, enum.Enum):
    OWNER = "OWNER"
    ADMIN = "ADMIN"
    MEMBER = "MEMBER"
    VIEWER = "VIEWER"


class OrgPlan(str, enum.Enum):
    FREE = "FREE"
    PRO = "PRO"


class NotificationType(str, enum.Enum):
    SERVICE_REQUEST = "SERVICE_REQUEST"
    NAMESPACE_MISMATCH = "NAMESPACE_MISMATCH"
    MISSING_FIELDS = "MISSING_FIELDS"
    BUFFER_EXPIRING = "BUFFER_EXPIRING"
    BUFFER_DROPPED = "BUFFER_DROPPED"
    VERTICAL_DELETING = "VERTICAL_DELETING"
    SENSITIVITY_CHANGE_REQUEST = "SENSITIVITY_CHANGE_REQUEST"


class Plan(Base):
    """
    Central plan definition. Update one row to change limits for all orgs on that plan.
    OrgQuota references this — no per-org refactoring needed when limits change.
    """
    __tablename__ = "plans"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(50), nullable=False, unique=True)  # FREE, PRO, ENTERPRISE
    vertical_limit: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    service_limit_per_vertical: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    notification_retention_days: Mapped[int] = mapped_column(Integer, nullable=False, default=7)
    buffer_retention_hours: Mapped[int] = mapped_column(Integer, nullable=False, default=24)
    soft_delete_grace_days: Mapped[int] = mapped_column(Integer, nullable=False, default=2)
    max_pending_requests_per_vertical: Mapped[int] = mapped_column(Integer, nullable=False, default=20)

    quotas: Mapped[List["OrgQuota"]] = relationship("OrgQuota", back_populates="plan_ref")


class Organization(Base):
    __tablename__ = "organizations"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    plan: Mapped[OrgPlan] = mapped_column(SAEnum(OrgPlan), default=OrgPlan.FREE)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)

    users: Mapped[List["User"]] = relationship("User", back_populates="organization", cascade="all, delete-orphan")
    verticals: Mapped[List["Vertical"]] = relationship("Vertical", back_populates="organization", cascade="all, delete-orphan")
    services: Mapped[List["Service"]] = relationship("Service", back_populates="organization", cascade="all, delete-orphan")
    quota: Mapped["OrgQuota"] = relationship("OrgQuota", back_populates="organization", uselist=False, cascade="all, delete-orphan")
    alert_channels: Mapped[List["AlertChannel"]] = relationship("AlertChannel", back_populates="organization", cascade="all, delete-orphan")
    org_tokens: Mapped[List["OrgToken"]] = relationship("OrgToken", back_populates="organization", cascade="all, delete-orphan")
    notifications: Mapped[List["Notification"]] = relationship("Notification", back_populates="organization", cascade="all, delete-orphan")


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"))
    email: Mapped[str] = mapped_column(String(255), nullable=False, unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[UserRole] = mapped_column(SAEnum(UserRole), default=UserRole.MEMBER)
    is_super_admin: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)

    organization: Mapped["Organization"] = relationship("Organization", back_populates="users")
    feedback_events: Mapped[List["FeedbackEvent"]] = relationship("FeedbackEvent", back_populates="user")
    notification_reads: Mapped[List["NotificationRead"]] = relationship("NotificationRead", back_populates="user", cascade="all, delete-orphan")


class OrgQuota(Base):
    __tablename__ = "org_quotas"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), unique=True)
    plan_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("plans.id"), nullable=False)

    organization: Mapped["Organization"] = relationship("Organization", back_populates="quota")
    plan_ref: Mapped["Plan"] = relationship("Plan", back_populates="quotas")


class AlertChannel(Base):
    __tablename__ = "alert_channels"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"))
    channel_type: Mapped[str] = mapped_column(String(50), nullable=False)
    config: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)

    organization: Mapped["Organization"] = relationship("Organization", back_populates="alert_channels")


class Notification(Base):
    """
    Extensible notification model.
    vertical_id=None → org-level (visible to all OWNER/ADMIN).
    vertical_id set  → vertical-scoped (visible to members of that vertical).
    Frontend filters by selectedVertical OR null.
    """
    __tablename__ = "notifications"
    __table_args__ = (
        Index("ix_notifications_org_created", "org_id", "created_at"),
        Index("ix_notifications_vertical", "vertical_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"))
    vertical_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True), ForeignKey("verticals.id", ondelete="CASCADE"), nullable=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    notification_type: Mapped[NotificationType] = mapped_column(SAEnum(NotificationType), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    organization: Mapped["Organization"] = relationship("Organization", back_populates="notifications")
    reads: Mapped[List["NotificationRead"]] = relationship("NotificationRead", back_populates="notification", cascade="all, delete-orphan")


class NotificationRead(Base):
    __tablename__ = "notification_reads"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    notification_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("notifications.id", ondelete="CASCADE"))
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"))
    read_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)

    notification: Mapped["Notification"] = relationship("Notification", back_populates="reads")
    user: Mapped["User"] = relationship("User", back_populates="notification_reads")


class PasswordResetToken(Base):
    __tablename__ = "password_reset_tokens"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"))
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    used_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)

    user: Mapped["User"] = relationship("User")
