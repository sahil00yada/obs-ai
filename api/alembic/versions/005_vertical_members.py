"""vertical_members IAM table

Revision ID: 005
Revises: 004
Create Date: 2026-04-19 00:00:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = '005'
down_revision: Union[str, None] = '004'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'vertical_members',
        sa.Column('id', sa.UUID(), nullable=False),
        sa.Column('vertical_id', sa.UUID(), nullable=False),
        sa.Column('user_id', sa.UUID(), nullable=False),
        sa.Column('role', sa.Enum('ADMIN', 'MEMBER', 'VIEWER', name='verticalmemberrole'), nullable=False, server_default='MEMBER'),
        sa.Column('assigned_by', sa.UUID(), nullable=True),
        sa.Column('assigned_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.text('now()')),
        sa.ForeignKeyConstraint(['vertical_id'], ['verticals.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['assigned_by'], ['users.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('vertical_id', 'user_id', name='uq_vertical_member'),
    )
    op.create_index('ix_vertical_members_user', 'vertical_members', ['user_id'])
    op.create_index('ix_vertical_members_vertical', 'vertical_members', ['vertical_id'])


def downgrade() -> None:
    op.drop_index('ix_vertical_members_vertical', 'vertical_members')
    op.drop_index('ix_vertical_members_user', 'vertical_members')
    op.drop_table('vertical_members')
    op.execute("DROP TYPE IF EXISTS verticalmemberrole")
