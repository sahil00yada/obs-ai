"""Initial schema with pgvector

Revision ID: 001
Revises:
Create Date: 2026-04-15

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Enable pgvector extension
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.execute("CREATE EXTENSION IF NOT EXISTS \"uuid-ossp\"")

    # organizations
    op.create_table(
        "organizations",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("uuid_generate_v4()")),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("plan", sa.Enum("FREE", "PRO", name="orgplan"), nullable=False, server_default="FREE"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()")),
    )

    # users
    op.create_table(
        "users",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("uuid_generate_v4()")),
        sa.Column("org_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("email", sa.String(255), nullable=False, unique=True),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("role", sa.Enum("OWNER", "ADMIN", "MEMBER", "VIEWER", name="userrole"), nullable=False, server_default="MEMBER"),
        sa.Column("is_super_admin", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()")),
    )
    op.create_index("ix_users_email", "users", ["email"], unique=True)

    # org_quotas
    op.create_table(
        "org_quotas",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("uuid_generate_v4()")),
        sa.Column("org_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, unique=True),
        sa.Column("plan", sa.Enum("FREE", "PRO", name="orgplan"), nullable=False, server_default="FREE"),
        sa.Column("service_limit", sa.Integer(), nullable=False, server_default="3"),
        sa.Column("vertical_limit", sa.Integer(), nullable=False, server_default="1"),
    )

    # alert_channels
    op.create_table(
        "alert_channels",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("uuid_generate_v4()")),
        sa.Column("org_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("channel_type", sa.String(50), nullable=False),
        sa.Column("config", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()")),
    )

    # verticals
    op.create_table(
        "verticals",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("uuid_generate_v4()")),
        sa.Column("org_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("description", sa.String(500), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()")),
    )

    # services
    op.create_table(
        "services",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("uuid_generate_v4()")),
        sa.Column("org_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("vertical_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("verticals.id", ondelete="SET NULL"), nullable=True),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("environment", sa.String(50), nullable=False, server_default="prod"),
        sa.Column("sensitivity", sa.Enum("LOW", "MEDIUM", "HIGH", name="servicesensitivity"), nullable=False, server_default="MEDIUM"),
        sa.Column("otel_endpoint", sa.String(500), nullable=True),
        sa.Column("ingest_token_hash", sa.String(255), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()")),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True),
    )

    # baselines
    op.create_table(
        "baselines",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("uuid_generate_v4()")),
        sa.Column("service_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("services.id", ondelete="CASCADE"), nullable=False),
        sa.Column("metric_name", sa.String(255), nullable=False),
        sa.Column("weekday", sa.SmallInteger(), nullable=False),
        sa.Column("hour", sa.SmallInteger(), nullable=False),
        sa.Column("minute_bucket", sa.SmallInteger(), nullable=False),
        sa.Column("p50", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("p95", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("std_dev", sa.Float(), nullable=False, server_default="1.0"),
        sa.Column("sample_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_updated", sa.DateTime(timezone=True), server_default=sa.text("now()")),
    )
    op.create_index("ix_baselines_service_metric_time", "baselines", ["service_id", "metric_name", "weekday", "hour", "minute_bucket"], unique=True)

    # incidents (before anomaly_events due to FK)
    op.create_table(
        "incidents",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("uuid_generate_v4()")),
        sa.Column("service_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("services.id", ondelete="CASCADE"), nullable=False),
        sa.Column("anomaly_event_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("status", sa.Enum("OPEN", "INVESTIGATING", "RESOLVED", "FALSE_POSITIVE", name="incidentstatus"), nullable=False, server_default="OPEN"),
        sa.Column("severity", sa.Enum("P1", "P2", "P3", "P4", name="incidentseverity"), nullable=False, server_default="P3"),
        sa.Column("llm_summary", sa.Text(), nullable=True),
        sa.Column("ranked_causes", postgresql.JSONB(), nullable=True),
        sa.Column("correlated_signals", postgresql.JSONB(), nullable=True),
        sa.Column("code_context", postgresql.JSONB(), nullable=True),
        sa.Column("opened_at", sa.DateTime(timezone=True), server_default=sa.text("now()")),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("resolved_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("mttr_minutes", sa.Integer(), nullable=True),
    )
    # Add vector column after extension is enabled
    op.execute("ALTER TABLE incidents ADD COLUMN embedding vector(1536)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_incidents_embedding ON incidents USING ivfflat (embedding vector_cosine_ops) WITH (lists = 100)")
    op.create_index("ix_incidents_service_opened", "incidents", ["service_id", "opened_at"])

    # anomaly_events
    op.create_table(
        "anomaly_events",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("uuid_generate_v4()")),
        sa.Column("service_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("services.id", ondelete="CASCADE"), nullable=False),
        sa.Column("metric_name", sa.String(255), nullable=False),
        sa.Column("z_score", sa.Float(), nullable=False),
        sa.Column("observed_value", sa.Float(), nullable=False),
        sa.Column("expected_value", sa.Float(), nullable=False),
        sa.Column("detected_at", sa.DateTime(timezone=True), server_default=sa.text("now()")),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("escalated", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("incident_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("incidents.id", ondelete="SET NULL"), nullable=True),
    )
    op.create_index("ix_anomaly_events_service_detected", "anomaly_events", ["service_id", "detected_at"])

    # feedback_events
    op.create_table(
        "feedback_events",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("uuid_generate_v4()")),
        sa.Column("incident_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("incidents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("action", sa.Enum("CONFIRMED", "DISMISSED", "FIXED", "SNOOZED", name="feedbackaction"), nullable=False),
        sa.Column("actual_root_cause", sa.Text(), nullable=True),
        sa.Column("confidence", sa.Float(), nullable=False, server_default="1.0"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()")),
    )

    # deploy_events
    op.create_table(
        "deploy_events",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("uuid_generate_v4()")),
        sa.Column("service_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("services.id", ondelete="CASCADE"), nullable=False),
        sa.Column("event_type", sa.Enum("PR_MERGED", "DEPLOYED", "ROLLBACK", name="deployeventtype"), nullable=False),
        sa.Column("commit_sha", sa.String(40), nullable=True),
        sa.Column("pr_number", sa.Integer(), nullable=True),
        sa.Column("diff_summary", sa.Text(), nullable=True),
        sa.Column("author", sa.String(255), nullable=True),
        sa.Column("branch", sa.String(255), nullable=True),
        sa.Column("event_at", sa.DateTime(timezone=True), server_default=sa.text("now()")),
    )
    op.execute("ALTER TABLE deploy_events ADD COLUMN IF NOT EXISTS diff_embedding vector(1536)")
    op.create_index("ix_deploy_events_service_time", "deploy_events", ["service_id", "event_at"])

    # commit_reviews
    op.create_table(
        "commit_reviews",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("uuid_generate_v4()")),
        sa.Column("service_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("services.id", ondelete="CASCADE"), nullable=True),
        sa.Column("org_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("commit_sha", sa.String(40), nullable=False),
        sa.Column("commit_message", sa.Text(), nullable=True),
        sa.Column("author", sa.String(255), nullable=True),
        sa.Column("findings", postgresql.JSONB(), nullable=True),
        sa.Column("severity", sa.Enum("critical", "warning", "info", "clean", name="commitseverity"), nullable=False, server_default="clean"),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), server_default=sa.text("now()")),
    )

    # metric_windows
    op.create_table(
        "metric_windows",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("uuid_generate_v4()")),
        sa.Column("service_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("services.id", ondelete="CASCADE"), nullable=False),
        sa.Column("metric_name", sa.String(255), nullable=False),
        sa.Column("window_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("p50", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("p95", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("std_dev", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("error_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("total_count", sa.Integer(), nullable=False, server_default="0"),
    )
    op.create_index("ix_metric_windows_service_name_time", "metric_windows", ["service_id", "metric_name", "window_start"])

    # log_entries
    op.create_table(
        "log_entries",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("uuid_generate_v4()")),
        sa.Column("service_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("services.id", ondelete="CASCADE"), nullable=False),
        sa.Column("org_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("level", sa.String(20), nullable=False, server_default="info"),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("timestamp", sa.DateTime(timezone=True), server_default=sa.text("now()")),
        sa.Column("meta", postgresql.JSONB(), nullable=True),
    )
    op.create_index("ix_log_entries_service_time", "log_entries", ["service_id", "timestamp"])


def downgrade() -> None:
    op.drop_table("log_entries")
    op.drop_table("metric_windows")
    op.drop_table("commit_reviews")
    op.drop_table("deploy_events")
    op.drop_table("feedback_events")
    op.drop_table("anomaly_events")
    op.drop_table("incidents")
    op.drop_table("baselines")
    op.drop_table("services")
    op.drop_table("verticals")
    op.drop_table("alert_channels")
    op.drop_table("org_quotas")
    op.drop_table("users")
    op.drop_table("organizations")
    op.execute("DROP TYPE IF EXISTS commitseverity")
    op.execute("DROP TYPE IF EXISTS deployeventtype")
    op.execute("DROP TYPE IF EXISTS feedbackaction")
    op.execute("DROP TYPE IF EXISTS incidentseverity")
    op.execute("DROP TYPE IF EXISTS incidentstatus")
    op.execute("DROP TYPE IF EXISTS servicesensitivity")
    op.execute("DROP TYPE IF EXISTS userrole")
    op.execute("DROP TYPE IF EXISTS orgplan")
