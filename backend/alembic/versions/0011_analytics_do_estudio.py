"""analytics do estudio

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-07 20:00:00
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = '0011'
down_revision: str | None = '0010'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table('youtube_channels', schema=None) as batch_op:
        batch_op.add_column(sa.Column('analytics_synced_at', sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(sa.Column('analytics_status', sa.String(length=20), nullable=True))
        batch_op.add_column(sa.Column('analytics_error', sa.Text(), nullable=True))
        batch_op.add_column(sa.Column('revenue_available', sa.Boolean(), server_default='0', nullable=False))

    op.create_table(
        'youtube_analytics_snapshots',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('channel_id', sa.Uuid(), nullable=False),
        sa.Column('user_id', sa.Uuid(), nullable=False),
        sa.Column('day', sa.Date(), nullable=False),
        sa.Column('views', sa.BigInteger(), nullable=False),
        sa.Column('minutes_watched', sa.BigInteger(), nullable=False),
        sa.Column('average_view_duration', sa.Float(), nullable=True),
        sa.Column('subscribers_gained', sa.Integer(), nullable=False),
        sa.Column('subscribers_lost', sa.Integer(), nullable=False),
        sa.Column('likes', sa.Integer(), nullable=True),
        sa.Column('estimated_revenue', sa.Float(), nullable=True),
        sa.Column('fetched_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['channel_id'], ['youtube_channels.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('channel_id', 'day', name='uq_yt_snapshot_day'),
    )
    with op.batch_alter_table('youtube_analytics_snapshots', schema=None) as batch_op:
        batch_op.create_index('ix_yt_snapshots_user_day', ['user_id', 'day'], unique=False)

    op.create_table(
        'youtube_video_metrics',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('channel_id', sa.Uuid(), nullable=False),
        sa.Column('user_id', sa.Uuid(), nullable=False),
        sa.Column('youtube_video_id', sa.String(length=32), nullable=False),
        sa.Column('period', sa.String(length=10), nullable=False),
        sa.Column('title', sa.String(length=200), nullable=False),
        sa.Column('thumbnail_url', sa.String(length=500), nullable=True),
        sa.Column('published_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('views', sa.BigInteger(), nullable=True),
        sa.Column('minutes_watched', sa.BigInteger(), nullable=True),
        sa.Column('average_view_duration', sa.Float(), nullable=True),
        sa.Column('average_view_percentage', sa.Float(), nullable=True),
        sa.Column('likes', sa.Integer(), nullable=True),
        sa.Column('comments', sa.Integer(), nullable=True),
        sa.Column('subscribers_gained', sa.Integer(), nullable=True),
        sa.Column('estimated_revenue', sa.Float(), nullable=True),
        sa.Column('fetched_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['channel_id'], ['youtube_channels.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('channel_id', 'youtube_video_id', 'period', name='uq_yt_video_metric'),
    )
    with op.batch_alter_table('youtube_video_metrics', schema=None) as batch_op:
        batch_op.create_index('ix_yt_video_metrics_channel_period', ['channel_id', 'period'], unique=False)


def downgrade() -> None:
    with op.batch_alter_table('youtube_video_metrics', schema=None) as batch_op:
        batch_op.drop_index('ix_yt_video_metrics_channel_period')
    op.drop_table('youtube_video_metrics')
    with op.batch_alter_table('youtube_analytics_snapshots', schema=None) as batch_op:
        batch_op.drop_index('ix_yt_snapshots_user_day')
    op.drop_table('youtube_analytics_snapshots')
    with op.batch_alter_table('youtube_channels', schema=None) as batch_op:
        batch_op.drop_column('revenue_available')
        batch_op.drop_column('analytics_error')
        batch_op.drop_column('analytics_status')
        batch_op.drop_column('analytics_synced_at')
