"""publicacao do estudio

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-07 19:10:00
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = '0010'
down_revision: str | None = '0009'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table('youtube_publications', schema=None) as batch_op:
        batch_op.add_column(sa.Column('options', sa.JSON(), server_default='{}', nullable=False))
        batch_op.add_column(sa.Column('review', sa.JSON(), server_default='{}', nullable=False))
        batch_op.add_column(sa.Column('confirmed_fingerprint', sa.String(length=64), nullable=True))
        batch_op.add_column(sa.Column('thumbnail_status', sa.String(length=16), nullable=True))

    op.create_table(
        'youtube_upload_attempts',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('publication_id', sa.Uuid(), nullable=False),
        sa.Column('user_id', sa.Uuid(), nullable=False),
        sa.Column('action', sa.String(length=24), nullable=False),
        sa.Column('outcome', sa.String(length=12), nullable=False),
        sa.Column('http_status', sa.Integer(), nullable=True),
        sa.Column('quota_units', sa.Integer(), nullable=False),
        sa.Column('message', sa.Text(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['publication_id'], ['youtube_publications.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    with op.batch_alter_table('youtube_upload_attempts', schema=None) as batch_op:
        batch_op.create_index('ix_yt_attempts_publication', ['publication_id'], unique=False)
        batch_op.create_index('ix_yt_attempts_created', ['created_at'], unique=False)


def downgrade() -> None:
    with op.batch_alter_table('youtube_upload_attempts', schema=None) as batch_op:
        batch_op.drop_index('ix_yt_attempts_created')
        batch_op.drop_index('ix_yt_attempts_publication')
    op.drop_table('youtube_upload_attempts')
    with op.batch_alter_table('youtube_publications', schema=None) as batch_op:
        batch_op.drop_column('thumbnail_status')
        batch_op.drop_column('confirmed_fingerprint')
        batch_op.drop_column('review')
        batch_op.drop_column('options')
