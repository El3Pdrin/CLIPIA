"""asaas: clientes no gateway, eventos de webhook (idempotência) e link do boleto

Revision ID: 0015
Revises: 0014
Create Date: 2026-12-08 12:00:00

Somente acréscimos: pagamentos e assinaturas do Mercado Pago permanecem intactos (histórico).
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = '0015'
down_revision: str | None = '0014'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "billing_customers",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("provider", sa.String(24), nullable=False),
        sa.Column("provider_customer_id", sa.String(64), nullable=False),
        sa.Column("document_last4", sa.String(4)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("user_id", "provider", name="uq_billing_customer_user"),
    )
    op.create_index("ix_billing_customers_user_id", "billing_customers", ["user_id"])
    op.create_table(
        "webhook_events",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("provider", sa.String(24), nullable=False),
        sa.Column("event_id", sa.String(100), nullable=False),
        sa.Column("event", sa.String(64), nullable=False),
        sa.Column("resource_id", sa.String(64)),
        sa.Column("result", sa.String(32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("provider", "event_id", name="uq_webhook_event"),
    )
    op.create_index("ix_webhook_events_resource_id", "webhook_events", ["resource_id"])
    with op.batch_alter_table("payments") as b:
        b.add_column(sa.Column("bank_slip_url", sa.Text()))


def downgrade() -> None:
    with op.batch_alter_table("payments") as b:
        b.drop_column("bank_slip_url")
    op.drop_index("ix_webhook_events_resource_id", table_name="webhook_events")
    op.drop_table("webhook_events")
    op.drop_index("ix_billing_customers_user_id", table_name="billing_customers")
    op.drop_table("billing_customers")
