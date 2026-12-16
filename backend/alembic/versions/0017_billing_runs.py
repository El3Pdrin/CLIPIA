"""monitoramento da reconciliação financeira: registro das execuções do worker billing

Revision ID: 0017
Revises: 0016
Create Date: 2026-12-15 12:00:00

Somente acréscimo (tabela nova). Nenhum dado existente é alterado.
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = '0017'
down_revision: str | None = '0016'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "billing_runs",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("task", sa.String(48), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.Column("duration_ms", sa.Integer()),
        sa.Column("processed", sa.Integer(), nullable=False),
        sa.Column("errors", sa.Integer(), nullable=False),
        sa.Column("reason", sa.String(300)),
        sa.Column("worker", sa.String(120)),
        sa.Column("details", sa.JSON(), nullable=False),
        sa.CheckConstraint("status in ('running','success','partial','failed','interrupted')", name="ck_billing_run_status"),
    )
    op.create_index("ix_billing_runs_started_at", "billing_runs", ["started_at"])
    op.create_index("ix_billing_runs_status_started", "billing_runs", ["status", "started_at"])


def downgrade() -> None:
    op.drop_index("ix_billing_runs_status_started", table_name="billing_runs")
    op.drop_index("ix_billing_runs_started_at", table_name="billing_runs")
    op.drop_table("billing_runs")
