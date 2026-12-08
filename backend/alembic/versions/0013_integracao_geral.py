"""integracao geral: publicacoes do Estudio YouTube na Comunidade

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-07 22:30:00
"""
import uuid
from collections.abc import Sequence
from datetime import datetime, timezone

import sqlalchemy as sa
from alembic import op


revision: str = '0013'
down_revision: str | None = '0012'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

categories = sa.table(
    'community_categories',
    sa.column('id', sa.Uuid), sa.column('slug', sa.String), sa.column('name', sa.String),
    sa.column('sort', sa.Integer), sa.column('active', sa.Boolean),
    sa.column('created_at', sa.DateTime(timezone=True)),
)


def upgrade() -> None:
    with op.batch_alter_table('community_posts', schema=None) as batch_op:
        batch_op.drop_constraint('ck_post_kind', type_='check')
        batch_op.create_check_constraint('ck_post_kind', "kind in ('clips','stories','youtube')")
    conn = op.get_bind()
    # Só acrescenta a categoria em bases já semeadas; bases vazias recebem a lista padrão na primeira leitura.
    has_any = conn.execute(sa.select(sa.func.count()).select_from(categories)).scalar()
    exists = conn.execute(sa.select(categories.c.slug).where(categories.c.slug == 'youtube')).first()
    if has_any and not exists:
        top = conn.execute(sa.select(sa.func.max(categories.c.sort))).scalar() or 0
        now = datetime.now(timezone.utc)
        op.bulk_insert(categories, [{'id': uuid.uuid4(), 'slug': 'youtube', 'name': 'Vídeos para YouTube', 'sort': top + 1,
                                     'active': True, 'created_at': now}])


def downgrade() -> None:
    conn = op.get_bind()
    conn.execute(sa.text("DELETE FROM community_posts WHERE kind = 'youtube'"))
    with op.batch_alter_table('community_posts', schema=None) as batch_op:
        batch_op.drop_constraint('ck_post_kind', type_='check')
        batch_op.create_check_constraint('ck_post_kind', "kind in ('clips','stories')")
