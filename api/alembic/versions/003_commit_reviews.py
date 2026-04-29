"""Add vertical_integrations and commit_reviews tables

Revision ID: 003
Revises: 002
Create Date: 2026-04-17
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID, JSONB

revision = '003'
down_revision = '002'
branch_labels = None
depends_on = None


def upgrade():
    # ── vertical_integrations ─────────────────────────────────────────────────
    # One row per (vertical, repo, branch) combo. A vertical can have many.
    op.create_table(
        'vertical_integrations',
        sa.Column('id', UUID(as_uuid=True), primary_key=True, server_default=sa.text('gen_random_uuid()')),
        sa.Column('vertical_id', UUID(as_uuid=True), sa.ForeignKey('verticals.id', ondelete='CASCADE'), nullable=False),
        sa.Column('repo_full_name', sa.String(255), nullable=False),   # "owner/repo"
        sa.Column('branch', sa.String(255), nullable=False, server_default='main'),
        sa.Column('access_token_encrypted', sa.Text, nullable=False),  # AES-256 via Fernet
        sa.Column('last_synced_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    )
    op.create_index('ix_vertical_integrations_vertical_id', 'vertical_integrations', ['vertical_id'])
    # Prevent duplicate (vertical, repo, branch) combos
    op.create_unique_constraint(
        'uq_vertical_integration_repo_branch',
        'vertical_integrations',
        ['vertical_id', 'repo_full_name', 'branch'],
    )

    # ── commit_reviews ────────────────────────────────────────────────────────
    op.create_table(
        'commit_reviews',
        sa.Column('id', UUID(as_uuid=True), primary_key=True, server_default=sa.text('gen_random_uuid()')),
        sa.Column('integration_id', UUID(as_uuid=True), sa.ForeignKey('vertical_integrations.id', ondelete='CASCADE'), nullable=False),
        sa.Column('vertical_id', UUID(as_uuid=True), sa.ForeignKey('verticals.id', ondelete='CASCADE'), nullable=False),
        sa.Column('commit_sha', sa.String(40), nullable=False),
        sa.Column('commit_message', sa.Text, nullable=True),
        sa.Column('author', sa.String(255), nullable=True),
        sa.Column('branch', sa.String(255), nullable=True),
        sa.Column('repo_full_name', sa.String(255), nullable=True),
        sa.Column('commit_url', sa.String(500), nullable=True),
        sa.Column('pr_number', sa.Integer, nullable=True),
        sa.Column('files_changed', sa.Integer, nullable=False, server_default='0'),
        sa.Column('lines_added', sa.Integer, nullable=False, server_default='0'),
        sa.Column('lines_deleted', sa.Integer, nullable=False, server_default='0'),
        sa.Column('summary', sa.Text, nullable=True),
        sa.Column('findings', JSONB, nullable=True),       # list of finding objects
        sa.Column('severity', sa.String(20), nullable=False, server_default='INFO'),  # CRITICAL|WARNING|INFO|CLEAN
        sa.Column('confidence', sa.Float, nullable=True),
        sa.Column('reviewed_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    )
    op.create_index('ix_commit_reviews_vertical_id', 'commit_reviews', ['vertical_id'])
    op.create_index('ix_commit_reviews_integration_id', 'commit_reviews', ['integration_id'])
    op.create_index('ix_commit_reviews_severity', 'commit_reviews', ['severity'])
    # Prevent reviewing the same commit+integration twice
    op.create_unique_constraint(
        'uq_commit_review_integration_sha',
        'commit_reviews',
        ['integration_id', 'commit_sha'],
    )


def downgrade():
    op.drop_table('commit_reviews')
    op.drop_table('vertical_integrations')
