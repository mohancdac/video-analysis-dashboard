"""Complaint <-> Work Item <-> Report relationship correction.

Adds explicit, per-Work-Item duplicate/original tracking:
  - investigation_classification: original/duplicate/previously_not_available/
    new_investigation/pending_mapping
  - duplicate_of_target_id: self-referential FK, always resolved to the
    ultimate original (never chained)
  - classification_source: 'auto' or 'admin' — protects Admin corrections
    from being overwritten by a later automatic classification run

Revision ID: 0024_work_item_classification
Revises: 0023_work_item_reports
Create Date: 2026-08-21 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0024_work_item_classification"
down_revision: str | None = "0023_work_item_reports"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "investigation_targets", sa.Column("investigation_classification", sa.String(length=30), nullable=True)
    )
    op.add_column(
        "investigation_targets", sa.Column("duplicate_of_target_id", postgresql.UUID(as_uuid=True), nullable=True)
    )
    op.add_column(
        "investigation_targets",
        sa.Column("classification_source", sa.String(length=10), server_default="auto", nullable=False),
    )
    op.create_check_constraint(
        "investigation_targets_classification_valid",
        "investigation_targets",
        "investigation_classification IN ('original', 'duplicate', 'previously_not_available', "
        "'new_investigation', 'pending_mapping') OR investigation_classification IS NULL",
    )
    op.create_check_constraint(
        "investigation_targets_classification_source_valid",
        "investigation_targets",
        "classification_source IN ('auto', 'admin')",
    )
    op.create_foreign_key(
        "fk_investigation_targets_duplicate_of_target_id",
        "investigation_targets", "investigation_targets",
        ["duplicate_of_target_id"], ["id"], ondelete="SET NULL",
    )
    op.create_index(
        "ix_investigation_targets_duplicate_of_target_id", "investigation_targets", ["duplicate_of_target_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_investigation_targets_duplicate_of_target_id", table_name="investigation_targets")
    op.drop_constraint("fk_investigation_targets_duplicate_of_target_id", "investigation_targets", type_="foreignkey")
    op.drop_constraint("investigation_targets_classification_source_valid", "investigation_targets", type_="check")
    op.drop_constraint("investigation_targets_classification_valid", "investigation_targets", type_="check")
    op.drop_column("investigation_targets", "classification_source")
    op.drop_column("investigation_targets", "duplicate_of_target_id")
    op.drop_column("investigation_targets", "investigation_classification")
