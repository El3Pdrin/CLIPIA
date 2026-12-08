"""producao em lote

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-07 21:00:00
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = '0012'
down_revision: str | None = '0011'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        'youtube_batch_jobs',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('user_id', sa.Uuid(), nullable=False),
        sa.Column('name', sa.String(length=120), nullable=False),
        sa.Column('channel_id', sa.Uuid(), nullable=True),
        sa.Column('config', sa.JSON(), nullable=False),
        sa.Column('status', sa.String(length=16), nullable=False),
        sa.Column('strategy', sa.String(length=10), nullable=False),
        sa.Column('started_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("status in ('draft', 'running', 'paused', 'completed', 'cancelled')", name='ck_yt_batch_status'),
        sa.ForeignKeyConstraint(['channel_id'], ['youtube_channels.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    with op.batch_alter_table('youtube_batch_jobs', schema=None) as batch_op:
        batch_op.create_index('ix_yt_batches_user', ['user_id', 'created_at'], unique=False)

    op.create_table(
        'youtube_batch_items',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('batch_id', sa.Uuid(), nullable=False),
        sa.Column('user_id', sa.Uuid(), nullable=False),
        sa.Column('position', sa.Integer(), nullable=False),
        sa.Column('theme', sa.String(length=500), nullable=False),
        sa.Column('idea_id', sa.Uuid(), nullable=True),
        sa.Column('project_id', sa.Uuid(), nullable=True),
        sa.Column('job_id', sa.Uuid(), nullable=True),
        sa.Column('status', sa.String(length=24), nullable=False),
        sa.Column('attempts', sa.Integer(), nullable=False),
        sa.Column('error_message', sa.Text(), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("status in ('pending', 'running', 'completed', 'failed', 'cancelled', 'insufficient_balance')",
                           name='ck_yt_batch_item_status'),
        sa.ForeignKeyConstraint(['batch_id'], ['youtube_batch_jobs.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['idea_id'], ['youtube_ideas.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['project_id'], ['video_projects.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    with op.batch_alter_table('youtube_batch_items', schema=None) as batch_op:
        batch_op.create_index('ix_yt_batch_items_batch', ['batch_id', 'position'], unique=False)


def downgrade() -> None:
    with op.batch_alter_table('youtube_batch_items', schema=None) as batch_op:
        batch_op.drop_index('ix_yt_batch_items_batch')
    op.drop_table('youtube_batch_items')
    with op.batch_alter_table('youtube_batch_jobs', schema=None) as batch_op:
        batch_op.drop_index('ix_yt_batches_user')
    op.drop_table('youtube_batch_jobs')
