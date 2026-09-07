"""Add re-verification scheduling metadata and check history.

Purely additive -- no existing table is modified. A sibling table rather
than new columns on investigation_targets, so the existing model's shape
and every query against it stays exactly as it was.

reindicator_reverification: one row per Work Item currently under
automated monitoring (created only when a Work Item first becomes Not
Available and monitoring is enabled for it).

reverification_checks: append-only history of every check performed,
automated or manual -- never overwritten, per the explicit requirement
to preserve the full lifecycle.

Revision ID: 0034_reverification
Revises: 0033_notifications
Create Date: 2026-08-19 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0034_reverification"
down_revision: str | None = "0033_notifications"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "indicator_reverification",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "target_id", postgresql.UUID(as_uuid=True),
            sa.ForeignKey("investigation_targets.id", ondelete="CASCADE"), nullable=False, unique=True,
        ),
        sa.Column("recheck_enabled", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("check_interval_hours", sa.Integer(), nullable=False, server_default="24"),
        sa.Column("last_checked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("next_check_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_available_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_reverification_due", "indicator_reverification", ["recheck_enabled", "next_check_at"])

    op.create_table(
        "reverification_checks",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "target_id", postgresql.UUID(as_uuid=True),
            sa.ForeignKey("investigation_targets.id", ondelete="CASCADE"), nullable=False,
        ),
        sa.Column("checked_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("checker_type", sa.String(length=20), nullable=False),  # 'website' | 'telegram'
        sa.Column("previous_status", sa.String(length=20), nullable=True),
        sa.Column("new_status", sa.String(length=20), nullable=False),  # 'available' | 'not_available' | 'unknown'
        sa.Column("verdict_detail", sa.Text(), nullable=True),
        sa.Column("http_status", sa.Integer(), nullable=True),
        sa.Column("final_url", sa.Text(), nullable=True),
        sa.Column("elapsed_ms", sa.Integer(), nullable=True),
        sa.Column("triggered_by", sa.String(length=20), nullable=False, server_default="scheduled"),  # 'scheduled' | 'manual'
        sa.Column(
            "triggered_by_user_id", postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True,
        ),
    )
    op.create_index("ix_reverification_checks_target_id", "reverification_checks", ["target_id"])
    op.create_index("ix_reverification_checks_checked_at", "reverification_checks", ["checked_at"])


def downgrade() -> None:
    op.drop_index("ix_reverification_checks_checked_at", table_name="reverification_checks")
    op.drop_index("ix_reverification_checks_target_id", table_name="reverification_checks")
    op.drop_table("reverification_checks")
    op.drop_index("ix_reverification_due", table_name="indicator_reverification")
    op.drop_table("indicator_reverification")
