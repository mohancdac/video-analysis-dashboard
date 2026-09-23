"""Create final_reports: merged final reports for parent Work Items.

Stored separately from the individual sub-work-item reports, which stay on
external_processing_jobs untouched. One row per generated version; a
partial unique index keeps exactly one latest version per parent.

Purely additive: a new table, no change to any existing table or row.

Revision ID: 0060_final_reports
Revises: 0059_discovered_link_parent
Create Date: 2026-09-22 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.dialects.postgresql import UUID as PGUUID

revision: str = "0060_final_reports"
down_revision: str | None = "0059_discovered_link_parent"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "final_reports",
        sa.Column("id", PGUUID(as_uuid=True), primary_key=True),
        sa.Column("parent_work_item_id", PGUUID(as_uuid=True), nullable=False),
        sa.Column("complaint_id", PGUUID(as_uuid=True), nullable=False),
        sa.Column("source_job_ids", ARRAY(PGUUID(as_uuid=True)), nullable=False),
        sa.Column("source_count", sa.Integer(), nullable=False),
        sa.Column("source_fingerprint", sa.String(64), nullable=False),
        sa.Column("storage_path", sa.Text(), nullable=False),
        sa.Column("file_name", sa.Text(), nullable=False),
        sa.Column("is_latest", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("generated_by_user_id", PGUUID(as_uuid=True), nullable=True),
        sa.Column("generated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["parent_work_item_id"], ["investigation_targets.id"],
                                name="fk_final_reports_parent", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["complaint_id"], ["complaints.id"],
                                name="fk_final_reports_complaint", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["generated_by_user_id"], ["users.id"],
                                name="fk_final_reports_generated_by", ondelete="SET NULL"),
    )
    op.create_index("ix_final_reports_parent_work_item_id", "final_reports", ["parent_work_item_id"])
    op.create_index(
        "uq_final_reports_one_latest_per_parent", "final_reports", ["parent_work_item_id"],
        unique=True, postgresql_where=sa.text("is_latest"),
    )


def downgrade() -> None:
    op.drop_index("uq_final_reports_one_latest_per_parent", table_name="final_reports")
    op.drop_index("ix_final_reports_parent_work_item_id", table_name="final_reports")
    op.drop_table("final_reports")
