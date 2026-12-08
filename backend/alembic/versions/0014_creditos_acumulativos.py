"""creditos acumulativos: lotes de credito com origem/validade, ciclo anual e troca de plano

Revision ID: 0014
Revises: 0013
Create Date: 2026-12-08 10:00:00

Saldos existentes viram um lote "legacy" sem validade (nada é perdido nem alterado).
"""
import uuid
from collections.abc import Sequence
from datetime import datetime, timezone

import sqlalchemy as sa
from alembic import op


revision: str = '0014'
down_revision: str | None = '0013'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD_TX = "type in ('purchase','reserve','capture','release','refund','admin_adjust','chargeback')"
NEW_TX = ("type in ('purchase','reserve','capture','release','refund','admin_adjust','chargeback',"
          "'subscription','welcome','expire')")


def upgrade() -> None:
    op.create_table(
        'credit_lots',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('user_id', sa.Uuid(), nullable=False),
        sa.Column('wallet_id', sa.Uuid(), nullable=False),
        sa.Column('source', sa.String(length=16), nullable=False),
        sa.Column('amount', sa.Integer(), nullable=False),
        sa.Column('remaining', sa.Integer(), nullable=False),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('payment_id', sa.Uuid(), nullable=True),
        sa.Column('subscription_id', sa.Uuid(), nullable=True),
        sa.Column('cycle_key', sa.String(length=100), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("source in ('welcome','subscription','addon','admin','refund','legacy')", name='ck_lot_source'),
        sa.CheckConstraint('remaining >= 0 and remaining <= amount', name='ck_lot_remaining'),
        sa.CheckConstraint('amount > 0', name='ck_lot_amount_pos'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['wallet_id'], ['credit_wallets.id'], ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['payment_id'], ['payments.id'], ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['subscription_id'], ['subscriptions.id'], ondelete='RESTRICT'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('cycle_key'),
    )
    op.create_index('ix_credit_lots_user_id', 'credit_lots', ['user_id'])
    op.create_index('ix_credit_lots_expires_at', 'credit_lots', ['expires_at'])
    op.create_index('ix_credit_lots_payment_id', 'credit_lots', ['payment_id'])
    op.create_index('ix_credit_lots_subscription_id', 'credit_lots', ['subscription_id'])
    op.create_index('ix_lot_user_remaining', 'credit_lots', ['user_id', 'remaining'])

    with op.batch_alter_table('credit_transactions', schema=None) as b:
        b.drop_constraint('ck_tx_type', type_='check')
        b.create_check_constraint('ck_tx_type', NEW_TX)
    with op.batch_alter_table('credit_reservations', schema=None) as b:
        b.add_column(sa.Column('allocations', sa.JSON(), nullable=True))
        b.add_column(sa.Column('captured_amount', sa.Integer(), nullable=True))
    with op.batch_alter_table('payments', schema=None) as b:
        b.add_column(sa.Column('billing_cycle', sa.String(length=8), nullable=False, server_default='monthly'))
    with op.batch_alter_table('subscriptions', schema=None) as b:
        b.add_column(sa.Column('billing_cycle', sa.String(length=8), nullable=False, server_default='monthly'))
        b.add_column(sa.Column('pending_plan_id', sa.String(length=32), nullable=True))
        b.create_check_constraint('ck_subscription_cycle', "billing_cycle in ('monthly','annual')")

    # Saldo atual de cada carteira → lote "legacy" sem validade.
    conn = op.get_bind()
    wallets = conn.execute(sa.text("SELECT id, user_id, balance FROM credit_wallets WHERE balance > 0")).all()
    lots = sa.table('credit_lots', sa.column('id', sa.Uuid), sa.column('user_id', sa.Uuid), sa.column('wallet_id', sa.Uuid),
                    sa.column('source', sa.String), sa.column('amount', sa.Integer), sa.column('remaining', sa.Integer),
                    sa.column('cycle_key', sa.String), sa.column('created_at', sa.DateTime(timezone=True)))
    now = datetime.now(timezone.utc)
    rows = []
    for wid, uid_, bal in wallets:
        wid = wid if isinstance(wid, uuid.UUID) else uuid.UUID(str(wid))
        uid_ = uid_ if isinstance(uid_, uuid.UUID) else uuid.UUID(str(uid_))
        rows.append({'id': uuid.uuid4(), 'user_id': uid_, 'wallet_id': wid, 'source': 'legacy', 'amount': int(bal),
                     'remaining': int(bal), 'cycle_key': f'legacy:{wid}', 'created_at': now})
    if rows:
        op.bulk_insert(lots, rows)


def downgrade() -> None:
    with op.batch_alter_table('subscriptions', schema=None) as b:
        b.drop_constraint('ck_subscription_cycle', type_='check')
        b.drop_column('pending_plan_id')
        b.drop_column('billing_cycle')
    with op.batch_alter_table('payments', schema=None) as b:
        b.drop_column('billing_cycle')
    with op.batch_alter_table('credit_reservations', schema=None) as b:
        b.drop_column('captured_amount')
        b.drop_column('allocations')
    # Preserva o histórico: tipos novos são mapeados para os equivalentes antigos.
    op.execute("UPDATE credit_transactions SET type='purchase' WHERE type IN ('subscription','welcome')")
    op.execute("UPDATE credit_transactions SET type='admin_adjust' WHERE type='expire'")
    with op.batch_alter_table('credit_transactions', schema=None) as b:
        b.drop_constraint('ck_tx_type', type_='check')
        b.create_check_constraint('ck_tx_type', OLD_TX)
    op.drop_table('credit_lots')
