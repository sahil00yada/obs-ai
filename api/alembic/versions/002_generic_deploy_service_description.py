"""Generic deploy events, service description, drop commit_reviews

Revision ID: 002
Revises: 001
Create Date: 2026-04-17

Changes:
- Drop commit_reviews table (replaced by generic push model)
- Add services.description column
- Add deploy_events.version column
- Widen deploy_events.commit_sha from varchar(40) to varchar(255)
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "002"
down_revision: Union[str, None] = "001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Drop commit_reviews (no longer needed — pull model removed)
    op.drop_table("commit_reviews")
    op.execute("DROP TYPE IF EXISTS commitseverity")

    # Add description to services
    op.add_column("services", sa.Column("description", sa.Text(), nullable=True))

    # Add version to deploy_events + widen commit_sha
    op.add_column("deploy_events", sa.Column("version", sa.String(255), nullable=True))
    op.alter_column("deploy_events", "commit_sha", type_=sa.String(255))


def downgrade() -> None:
    op.drop_column("services", "description")
    op.drop_column("deploy_events", "version")
    op.alter_column("deploy_events", "commit_sha", type_=sa.String(40))

    # Recreate commit_reviews (basic structure)
    op.create_table(
        "commit_reviews",
        sa.Column("id", sa.Column("id", sa.Text(), primary_key=True)),
        sa.Column("org_id", sa.Text(), nullable=False),
        sa.Column("commit_sha", sa.String(40), nullable=False),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), server_default=sa.text("now()")),
    )
