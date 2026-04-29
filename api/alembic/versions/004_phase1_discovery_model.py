"""phase1_discovery_model

Revision ID: 004
Revises: 7adf57bd32b8
Create Date: 2026-04-17 00:00:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision: str = '004'
down_revision: Union[str, None] = '7adf57bd32b8'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # ── plans ─────────────────────────────────────────────────────────────────
    op.create_table(
        'plans',
        sa.Column('id', sa.UUID(), nullable=False),
        sa.Column('name', sa.String(length=50), nullable=False),
        sa.Column('vertical_limit', sa.Integer(), nullable=False, server_default='3'),
        sa.Column('service_limit_per_vertical', sa.Integer(), nullable=False, server_default='3'),
        sa.Column('notification_retention_days', sa.Integer(), nullable=False, server_default='7'),
        sa.Column('buffer_retention_hours', sa.Integer(), nullable=False, server_default='24'),
        sa.Column('soft_delete_grace_days', sa.Integer(), nullable=False, server_default='2'),
        sa.Column('max_pending_requests_per_vertical', sa.Integer(), nullable=False, server_default='20'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('name'),
    )

    # Seed FREE and PRO plans
    op.execute("""
        INSERT INTO plans (id, name, vertical_limit, service_limit_per_vertical,
            notification_retention_days, buffer_retention_hours,
            soft_delete_grace_days, max_pending_requests_per_vertical)
        VALUES
            (gen_random_uuid(), 'FREE', 3, 3, 7, 24, 2, 20),
            (gen_random_uuid(), 'PRO', 2147483647, 2147483647, 30, 168, 7, 200)
    """)

    # ── org_quotas: add plan_id, drop old inline limit columns ───────────────
    op.add_column('org_quotas', sa.Column('plan_id', sa.UUID(), nullable=True))

    # Point existing quotas to the FREE plan
    op.execute("""
        UPDATE org_quotas SET plan_id = (SELECT id FROM plans WHERE name = 'FREE')
    """)

    op.alter_column('org_quotas', 'plan_id', nullable=False)
    op.create_foreign_key('fk_org_quotas_plan_id', 'org_quotas', 'plans', ['plan_id'], ['id'])

    # Drop old inline limit columns that may exist from earlier schema versions
    from sqlalchemy import inspect as sa_inspect, text
    bind = op.get_bind()
    inspector = sa_inspect(bind)
    existing_cols = {c['name'] for c in inspector.get_columns('org_quotas')}
    for col in ('service_limit', 'vertical_limit', 'max_services', 'max_verticals', 'plan'):
        if col in existing_cols:
            op.drop_column('org_quotas', col)

    # ── org_tokens: add token_encrypted ──────────────────────────────────────
    op.add_column('org_tokens', sa.Column('token_encrypted', sa.Text(), nullable=True))
    # Make nullable temporarily; existing rows (if any) will have NULL
    # New rows will always have it set by application code

    # ── verticals: add soft delete fields ────────────────────────────────────
    op.add_column('verticals', sa.Column('is_deleted', sa.Boolean(), nullable=False, server_default='false'))
    op.add_column('verticals', sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('verticals', sa.Column('hard_delete_at', sa.DateTime(timezone=True), nullable=True))

    # ── pending_service_requests ──────────────────────────────────────────────
    op.create_table(
        'pending_service_requests',
        sa.Column('id', sa.UUID(), nullable=False),
        sa.Column('vertical_id', sa.UUID(), nullable=False),
        sa.Column('org_id', sa.UUID(), nullable=False),
        sa.Column('service_name', sa.String(length=255), nullable=False),
        sa.Column('service_namespace', sa.String(length=255), nullable=False),
        sa.Column('service_sensitivity', sa.String(length=20), nullable=False),
        sa.Column('service_description', sa.Text(), nullable=True),
        sa.Column('status', sa.Enum('PENDING', 'APPROVED', 'REJECTED', name='pendingrequeststatus'), nullable=False, server_default='PENDING'),
        sa.Column('override_sensitivity', sa.String(length=20), nullable=True),
        sa.Column('override_description', sa.Text(), nullable=True),
        sa.Column('buffer_expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('notified_expiry', sa.Boolean(), nullable=False, server_default='false'),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.text('now()')),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.text('now()')),
        sa.Column('approved_by', sa.UUID(), nullable=True),
        sa.ForeignKeyConstraint(['vertical_id'], ['verticals.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['org_id'], ['organizations.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['approved_by'], ['users.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('vertical_id', 'service_name', 'status', name='uq_pending_request_vertical_name_status'),
    )
    op.create_index('ix_pending_requests_vertical_status', 'pending_service_requests', ['vertical_id', 'status'])

    # ── buffered_events ───────────────────────────────────────────────────────
    op.create_table(
        'buffered_events',
        sa.Column('id', sa.UUID(), nullable=False),
        sa.Column('pending_request_id', sa.UUID(), nullable=False),
        sa.Column('payload', JSONB(), nullable=False),
        sa.Column('received_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.text('now()')),
        sa.ForeignKeyConstraint(['pending_request_id'], ['pending_service_requests.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )

    # ── notifications ─────────────────────────────────────────────────────────
    op.create_table(
        'notifications',
        sa.Column('id', sa.UUID(), nullable=False),
        sa.Column('org_id', sa.UUID(), nullable=False),
        sa.Column('vertical_id', sa.UUID(), nullable=True),
        sa.Column('title', sa.String(length=255), nullable=False),
        sa.Column('message', sa.Text(), nullable=False),
        sa.Column('notification_type', sa.Enum(
            'SERVICE_REQUEST', 'NAMESPACE_MISMATCH', 'MISSING_FIELDS',
            'BUFFER_EXPIRING', 'BUFFER_DROPPED', 'VERTICAL_DELETING',
            'SENSITIVITY_CHANGE_REQUEST',
            name='notificationtype'
        ), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.text('now()')),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['org_id'], ['organizations.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['vertical_id'], ['verticals.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_notifications_org_created', 'notifications', ['org_id', 'created_at'])
    op.create_index('ix_notifications_vertical', 'notifications', ['vertical_id'])

    # ── notification_reads ────────────────────────────────────────────────────
    op.create_table(
        'notification_reads',
        sa.Column('id', sa.UUID(), nullable=False),
        sa.Column('notification_id', sa.UUID(), nullable=False),
        sa.Column('user_id', sa.UUID(), nullable=False),
        sa.Column('read_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.text('now()')),
        sa.ForeignKeyConstraint(['notification_id'], ['notifications.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('notification_id', 'user_id', name='uq_notification_read'),
    )


def downgrade() -> None:
    op.drop_table('notification_reads')
    op.drop_index('ix_notifications_vertical', 'notifications')
    op.drop_index('ix_notifications_org_created', 'notifications')
    op.drop_table('notifications')
    op.drop_table('buffered_events')
    op.drop_index('ix_pending_requests_vertical_status', 'pending_service_requests')
    op.drop_table('pending_service_requests')

    op.drop_column('verticals', 'hard_delete_at')
    op.drop_column('verticals', 'deleted_at')
    op.drop_column('verticals', 'is_deleted')

    op.drop_column('org_tokens', 'token_encrypted')

    op.drop_constraint('fk_org_quotas_plan_id', 'org_quotas', type_='foreignkey')
    op.drop_column('org_quotas', 'plan_id')

    op.drop_table('plans')

    op.execute("DROP TYPE IF EXISTS pendingrequeststatus")
    op.execute("DROP TYPE IF EXISTS notificationtype")
