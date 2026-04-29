"""add_token_type_to_services_and_org_tokens_table

Revision ID: 7adf57bd32b8
Revises: 003
Create Date: 2026-04-18 14:41:20.422500

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = '7adf57bd32b8'
down_revision: Union[str, None] = '003'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'org_tokens',
        sa.Column('id', sa.UUID(), nullable=False),
        sa.Column('org_id', sa.UUID(), nullable=False),
        sa.Column('token_hash', sa.String(length=255), nullable=False),
        sa.Column('label', sa.String(length=100), nullable=False),
        sa.Column('revoked', sa.Boolean(), nullable=False, server_default='false'),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.text('now()')),
        sa.Column('last_used_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['org_id'], ['organizations.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('org_id'),
        sa.UniqueConstraint('token_hash'),
    )

    op.add_column('services', sa.Column(
        'token_type', sa.String(length=20), nullable=False, server_default='manual'
    ))

    op.alter_column('services', 'ingest_token_hash',
                    existing_type=sa.VARCHAR(length=255),
                    nullable=True)


def downgrade() -> None:
    op.alter_column('services', 'ingest_token_hash',
                    existing_type=sa.VARCHAR(length=255),
                    nullable=False)
    op.drop_column('services', 'token_type')
    op.drop_table('org_tokens')
