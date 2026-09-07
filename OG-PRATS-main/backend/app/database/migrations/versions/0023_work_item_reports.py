"""Work Item -> Report references, plus quarantine of invalid spreadsheet
artifacts created by the earlier importer ('s.no', 'status', headers, ...).

The cleanup is deliberately NON-DESTRUCTIVE at this stage: invalid
indicators are MARKED (coverage_status = 'invalid_artifact'), not deleted,
so nothing legitimate can be lost and the marking is reversible. Actual
deletion is a separate, explicit, dry-runnable step
(`cleanup_invalid_indicators.py`).

Revision ID: 0023_work_item_reports
Revises: 0022_report_consumer_role
Create Date: 2026-08-20 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0023_work_item_reports"
down_revision: str | None = "0022_report_consumer_role"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Normalized values that are spreadsheet metadata, never investigation
# targets. Matched case-insensitively against indicators.normalized_value.
INVALID_ARTIFACT_VALUES = (
    "s.no", "sl.no", "sr.no", "sno.no", "no.no", "ref.no", "doc.no", "acc.no",
    "i.https", "t.me", "telegram.me",
    "status", "remarks", "effective status", "total count", "file name",
    "game name", "game name(s)", "platform", "platform(s)", "communication mode",
    "date of complaint", "complaint #", "duplicate complaint #",
    "game:status", "game:remarks", "game:effectivestatus", "game:totalcount",
    "game:sno", "game:platform", "game:filename",
)


def upgrade() -> None:
    op.create_table(
        "work_item_reports",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("investigation_target_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("report_document_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("attachment_type", sa.String(length=20), server_default="existing", nullable=False),
        sa.Column("attached_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("attachment_type IN ('existing', 'new')", name="work_item_reports_type_valid"),
        sa.ForeignKeyConstraint(
            ["investigation_target_id"], ["investigation_targets.id"],
            name="fk_work_item_reports_target_id_investigation_targets", ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["report_document_id"], ["report_intelligence_documents.id"],
            name="fk_work_item_reports_report_id_ri_documents", ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["attached_by_user_id"], ["users.id"],
            name="fk_work_item_reports_attached_by_user_id_users", ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_work_item_reports"),
        sa.UniqueConstraint(
            "investigation_target_id", "report_document_id", name="uq_work_item_reports_target_document"
        ),
    )
    op.create_index("ix_work_item_reports_report_id", "work_item_reports", ["report_document_id"])

    # The 0019 CHECK constraint doesn't allow 'invalid_artifact', so widen it
    # BEFORE the UPDATE — otherwise this migration fails on a live database.
    op.drop_constraint("indicators_coverage_status_valid", "indicators", type_="check")
    op.create_check_constraint(
        "indicators_coverage_status_valid",
        "indicators",
        "coverage_status IN ('new_investigation', 'reused', 'related_report_found', "
        "'needs_reverification', 'pending_mapping', 'linked', 'invalid_artifact')",
    )

    # Quarantine (do not delete) invalid spreadsheet artifacts.
    values = ", ".join(f"'{value}'" for value in INVALID_ARTIFACT_VALUES)
    op.execute(
        sa.text(
            f"""
            UPDATE indicators
            SET coverage_status = 'invalid_artifact'
            WHERE lower(normalized_value) IN ({values})
            """
        )
    )


def downgrade() -> None:
    op.execute(sa.text("UPDATE indicators SET coverage_status = 'pending_mapping' WHERE coverage_status = 'invalid_artifact'"))
    op.drop_constraint("indicators_coverage_status_valid", "indicators", type_="check")
    op.create_check_constraint(
        "indicators_coverage_status_valid",
        "indicators",
        "coverage_status IN ('new_investigation', 'reused', 'related_report_found', "
        "'needs_reverification', 'pending_mapping', 'linked')",
    )
    op.drop_index("ix_work_item_reports_report_id", table_name="work_item_reports")
    op.drop_table("work_item_reports")
