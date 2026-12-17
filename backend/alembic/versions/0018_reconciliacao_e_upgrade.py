"""reconciliação com backoff e fila manual (P6) e upgrade idempotente com um único pendente por assinatura (P10)

Revision ID: 0018
Revises: 0017
Create Date: 2026-12-16 12:00:00

Somente acréscimos (colunas que aceitam nulo ou têm padrão, índices). Nenhum dado existente é alterado.
Antes do índice único parcial, confere se há mais de um upgrade pendente na mesma assinatura: se houver, a migration
é ABORTADA com mensagem clara e nada é alterado (decisão D5). A correção desses registros é manual.
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = '0018'
down_revision: str | None = '0017'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PENDING = sa.text("status = 'pending'")


def _abort_if_duplicate_pending() -> None:
    dup = op.get_bind().execute(sa.text(
        "SELECT subscription_id, COUNT(*) FROM subscription_changes WHERE status = 'pending' "
        "GROUP BY subscription_id HAVING COUNT(*) > 1")).all()
    if dup:
        ids = ", ".join(str(r[0]) for r in dup[:20])
        raise RuntimeError(
            f"Migration 0018 abortada: {len(dup)} assinatura(s) com mais de um upgrade pendente ({ids}). "
            "Nada foi alterado. Revise esses upgrades no painel (mantenha um único 'pending' por assinatura) "
            "e rode a migration de novo.")


def upgrade() -> None:
    _abort_if_duplicate_pending()  # antes de qualquer alteração
    for table, prefix in (("payments", "payment"), ("subscriptions", "subscription")):
        with op.batch_alter_table(table) as b:
            b.add_column(sa.Column("reconcile_attempts", sa.Integer(), nullable=False, server_default="0"))
            b.add_column(sa.Column("next_reconcile_at", sa.DateTime(timezone=True)))
            b.add_column(sa.Column("reconcile_state", sa.String(16)))
            b.create_check_constraint(f"ck_{prefix}_reconcile_state",
                                      "reconcile_state is null or reconcile_state in ('manual','done')")
        op.create_index(f"ix_{table}_reconcile", table, ["provider", "status", "next_reconcile_at"])
    with op.batch_alter_table("subscription_changes") as b:
        b.add_column(sa.Column("idempotency_key", sa.String(100)))
        b.create_unique_constraint("uq_sub_change_idem", ["subscription_id", "idempotency_key"])
    # fora do batch_alter_table: índice único parcial (PostgreSQL e SQLite >= 3.8)
    op.create_index("uq_sub_change_one_pending", "subscription_changes", ["subscription_id"], unique=True,
                    postgresql_where=PENDING, sqlite_where=PENDING)


def downgrade() -> None:
    op.drop_index("uq_sub_change_one_pending", table_name="subscription_changes")
    with op.batch_alter_table("subscription_changes") as b:
        b.drop_constraint("uq_sub_change_idem", type_="unique")
        b.drop_column("idempotency_key")
    for table, prefix in (("payments", "payment"), ("subscriptions", "subscription")):
        op.drop_index(f"ix_{table}_reconcile", table_name=table)
        with op.batch_alter_table(table) as b:
            b.drop_constraint(f"ck_{prefix}_reconcile_state", type_="check")
            b.drop_column("reconcile_state")
            b.drop_column("next_reconcile_at")
            b.drop_column("reconcile_attempts")
