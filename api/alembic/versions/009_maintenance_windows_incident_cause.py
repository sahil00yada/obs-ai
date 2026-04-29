"""Add maintenance_windows table and incident_cause enum

Revision ID: 009
Revises: 008
Create Date: 2026-04-27 00:00:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = '009'
down_revision: Union[str, None] = '008'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Add incident_cause enum and column to incidents
    op.execute("CREATE TYPE incident_cause AS ENUM ('ANOMALY', 'NO_DATA', 'ERROR_RATE')")
    op.add_column(
        'incidents',
        sa.Column(
            'cause',
            sa.Enum('ANOMALY', 'NO_DATA', 'ERROR_RATE', name='incident_cause'),
            nullable=False,
            server_default='ANOMALY',
        ),
    )

    # 2. Create maintenance_windows table
    op.create_table(
        'maintenance_windows',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            'org_id',
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey('organizations.id', ondelete='CASCADE'),
            nullable=False,
        ),
        sa.Column(
            'service_id',
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey('services.id', ondelete='CASCADE'),
            nullable=True,
        ),
        sa.Column('name', sa.String(255), nullable=False),
        sa.Column('starts_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('ends_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('recurrence', sa.String(100), nullable=True),
        sa.Column('is_active', sa.Boolean, nullable=False, server_default='true'),
        sa.Column(
            'created_by',
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey('users.id', ondelete='SET NULL'),
            nullable=True,
        ),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index('ix_maintenance_windows_org_id', 'maintenance_windows', ['org_id'])
    op.create_index('ix_maintenance_windows_service_id', 'maintenance_windows', ['service_id'])
    op.create_index('ix_maintenance_windows_time', 'maintenance_windows', ['starts_at', 'ends_at'])


def downgrade() -> None:
    op.drop_index('ix_maintenance_windows_time', 'maintenance_windows')
    op.drop_index('ix_maintenance_windows_service_id', 'maintenance_windows')
    op.drop_index('ix_maintenance_windows_org_id', 'maintenance_windows')
    op.drop_table('maintenance_windows')
    op.drop_column('incidents', 'cause')
    op.execute('DROP TYPE incident_cause')
