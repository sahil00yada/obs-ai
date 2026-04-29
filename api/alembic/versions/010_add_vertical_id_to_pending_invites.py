"""add vertical_id to pending_invites

Revision ID: 010
Revises: 7adf57bd32b8
Create Date: 2026-04-30 00:00:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

revision: str = '010'
down_revision: Union[str, tuple] = ('009', '7adf57bd32b8')
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        'pending_invites',
        sa.Column('vertical_id', UUID(as_uuid=True), sa.ForeignKey('verticals.id', ondelete='SET NULL'), nullable=True)
    )


def downgrade() -> None:
    op.drop_column('pending_invites', 'vertical_id')
