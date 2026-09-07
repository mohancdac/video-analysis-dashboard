"""Improve website availability detection:
  - widen availability_status (new value 'needs_manual_verification' is 25 chars)
  - remap old blocked/timeout/connection_error/unknown -> needs_manual_verification,
    old dns_failure -> confirmed_offline (any real historical data)
  - add availability_remarks (Admin-only), investigation_result / investigation_remarks
    (the assigned Analyst's own manual verification, independent of availability_status)

Revision ID: 0014_availability_v2
Revises: 0013_complaint_deleted_by
Create Date: 2026-08-11 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0014_availability_v2"
down_revision: str | None = "0013_complaint_deleted_by"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.alter_column("investigation_targets", "availability_status", type_=sa.String(length=40))

    op.add_column("investigation_targets", sa.Column("availability_remarks", sa.Text(), nullable=True))
    op.add_column("investigation_targets", sa.Column("investigation_result", sa.String(length=40), nullable=True))
    op.add_column("investigation_targets", sa.Column("investigation_remarks", sa.Text(), nullable=True))

    # Remap any already-imported rows from the old, overly-aggressive vocabulary.
    op.execute(
        "UPDATE investigation_targets SET availability_status = 'needs_manual_verification' "
        "WHERE availability_status IN ('blocked', 'timeout', 'connection_error', 'unknown')"
    )
    op.execute(
        "UPDATE investigation_targets SET availability_status = 'confirmed_offline' "
        "WHERE availability_status = 'dns_failure'"
    )


def downgrade() -> None:
    op.execute(
        "UPDATE investigation_targets SET availability_status = 'unknown' "
        "WHERE availability_status = 'needs_manual_verification'"
    )
    op.execute(
        "UPDATE investigation_targets SET availability_status = 'dns_failure' "
        "WHERE availability_status = 'confirmed_offline'"
    )
    op.drop_column("investigation_targets", "investigation_remarks")
    op.drop_column("investigation_targets", "investigation_result")
    op.drop_column("investigation_targets", "availability_remarks")
    op.alter_column("investigation_targets", "availability_status", type_=sa.String(length=20))
