"""permissões por plano: upgrade proporcional, downgrade por data e vencimento das cobranças

Revision ID: 0016
Revises: 0015
Create Date: 2026-12-13 12:00:00

Somente acréscimos (a restrição de créditos do pagamento passa a aceitar 0 apenas no upgrade).
Assinaturas, pagamentos e créditos existentes não são alterados.
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = '0016'
down_revision: str | None = '0015'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("payments") as b:
        b.add_column(sa.Column("due_date", sa.Date()))
        b.drop_constraint("ck_payment_positive", type_="check")
        b.create_check_constraint("ck_payment_positive",
                                  "amount_cents > 0 and (credits > 0 or (method = 'upgrade' and credits >= 0))")
    with op.batch_alter_table("subscriptions") as b:
        b.add_column(sa.Column("pending_plan_effective_at", sa.DateTime(timezone=True)))
    op.create_table(
        "subscription_changes",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("subscription_id", sa.Uuid(), sa.ForeignKey("subscriptions.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("from_plan_id", sa.String(32), nullable=False),
        sa.Column("to_plan_id", sa.String(32), nullable=False),
        sa.Column("billing_cycle", sa.String(8), nullable=False),
        sa.Column("from_amount_cents", sa.Integer(), nullable=False),
        sa.Column("from_monthly_credits", sa.Integer(), nullable=False),
        sa.Column("to_amount_cents", sa.Integer(), nullable=False),
        sa.Column("to_monthly_credits", sa.Integer(), nullable=False),
        sa.Column("amount_cents", sa.Integer(), nullable=False),
        sa.Column("credits_now", sa.Integer(), nullable=False),
        sa.Column("monthly_credit_diff", sa.Integer(), nullable=False),
        sa.Column("schedule", sa.JSON(), nullable=False),
        sa.Column("period_end", sa.DateTime(timezone=True), nullable=False),
        sa.Column("payment_id", sa.Uuid(), sa.ForeignKey("payments.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("provider_synced", sa.Boolean(), nullable=False),
        sa.Column("applied_at", sa.DateTime(timezone=True)),
        sa.Column("events", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("payment_id", name="uq_subscription_changes_payment"),
        sa.CheckConstraint("status in ('pending','applied','canceled','stale','reverted')", name="ck_sub_change_status"),
        sa.CheckConstraint("kind in ('upgrade')", name="ck_sub_change_kind"),
        sa.CheckConstraint("amount_cents > 0 and credits_now >= 0 and monthly_credit_diff >= 0", name="ck_sub_change_values"),
    )
    op.create_index("ix_subscription_changes_subscription_id", "subscription_changes", ["subscription_id"])
    op.create_index("ix_subscription_changes_user_id", "subscription_changes", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_subscription_changes_user_id", table_name="subscription_changes")
    op.drop_index("ix_subscription_changes_subscription_id", table_name="subscription_changes")
    op.drop_table("subscription_changes")
    with op.batch_alter_table("subscriptions") as b:
        b.drop_column("pending_plan_effective_at")
    with op.batch_alter_table("payments") as b:
        b.drop_constraint("ck_payment_positive", type_="check")
        b.create_check_constraint("ck_payment_positive", "amount_cents > 0 and credits > 0")
        b.drop_column("due_date")
