"""Add the complaint operations workflow: priority/remarks on complaints,
a new automatic status vocabulary, and the investigation_targets /
report_links tables.

Revision ID: 0005_complaint_operations
Revises: 0004_report_intelligence_iocs
Create Date: 2026-08-03 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0005_complaint_operations"
down_revision: str | None = "0004_report_intelligence_iocs"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add complaint-operations columns/tables on top of the Phase 1 foundation."""

    # --- complaints: new fields, nullable creator (no auth module yet), --- #
    # --- and a replaced status vocabulary driven by investigation targets --- #
    op.add_column(
        "complaints",
        sa.Column("priority", sa.String(length=20), server_default=sa.text("'medium'"), nullable=False),
    )
    op.add_column("complaints", sa.Column("remarks", sa.Text(), nullable=True))
    op.create_check_constraint(
        "complaints_priority_valid", "complaints", "priority IN ('low', 'medium', 'high')"
    )

    op.drop_constraint("complaints_status_valid", "complaints", type_="check")
    op.execute("ALTER TABLE complaints ALTER COLUMN status SET DEFAULT 'pending'")
    op.execute("UPDATE complaints SET status = 'pending' WHERE status IN ('active')")
    op.execute("UPDATE complaints SET status = 'completed' WHERE status IN ('closed', 'archived')")
    op.create_check_constraint(
        "complaints_status_valid",
        "complaints",
        "status IN ('pending', 'in_progress', 'partially_completed', 'completed')",
    )

    op.alter_column("complaints", "created_by_user_id", nullable=True)

    # --- investigation_targets --- #
    op.create_table(
        "investigation_targets",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("complaint_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("platform", sa.String(length=20), nullable=False),
        sa.Column("target_name", sa.Text(), nullable=False),
        sa.Column("target_url", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=20), server_default=sa.text("'pending'"), nullable=False),
        sa.Column("is_not_available", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("not_available_reason", sa.Text(), nullable=True),
        sa.Column("remarks", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("btrim(target_name) <> ''", name="investigation_targets_name_not_blank"),
        sa.CheckConstraint(
            "platform IN ('website', 'telegram', 'android', 'ios')",
            name="investigation_targets_platform_valid",
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'completed', 'not_available')",
            name="investigation_targets_status_valid",
        ),
        sa.CheckConstraint(
            "status <> 'not_available' OR not_available_reason IS NOT NULL",
            name="investigation_targets_not_available_requires_reason",
        ),
        sa.ForeignKeyConstraint(
            ["complaint_id"], ["complaints.id"], name="fk_investigation_targets_complaint_id_complaints",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_investigation_targets"),
    )
    op.create_index(
        "ix_investigation_targets_complaint_active", "investigation_targets", ["complaint_id"],
        postgresql_where=sa.text("deleted_at IS NULL"),
    )
    op.create_index(
        "ix_investigation_targets_platform_active", "investigation_targets", ["platform"],
        postgresql_where=sa.text("deleted_at IS NULL"),
    )
    op.create_index(
        "ix_investigation_targets_status_active", "investigation_targets", ["status"],
        postgresql_where=sa.text("deleted_at IS NULL"),
    )

    # --- report_links (one per investigation target) --- #
    op.create_table(
        "report_links",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("investigation_target_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("google_doc_url", sa.Text(), nullable=False),
        sa.Column("submission_date", sa.Date(), nullable=True),
        sa.Column("remarks", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("btrim(google_doc_url) <> ''", name="report_links_url_not_blank"),
        sa.ForeignKeyConstraint(
            ["investigation_target_id"], ["investigation_targets.id"],
            name="fk_report_links_investigation_target_id_investigation_targets",
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint(
            "investigation_target_id", name="uq_report_links_investigation_target_id"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_report_links"),
    )


def downgrade() -> None:
    """Reverse the complaint-operations additions in dependency order."""

    op.drop_table("report_links")
    op.drop_table("investigation_targets")

    op.alter_column("complaints", "created_by_user_id", nullable=False)
    op.drop_constraint("complaints_status_valid", "complaints", type_="check")
    op.execute("UPDATE complaints SET status = 'active' WHERE status IN ('pending', 'in_progress', 'partially_completed')")
    op.execute("UPDATE complaints SET status = 'closed' WHERE status = 'completed'")
    op.execute("ALTER TABLE complaints ALTER COLUMN status SET DEFAULT 'active'")
    op.create_check_constraint(
        "complaints_status_valid", "complaints", "status IN ('active', 'closed', 'archived')"
    )
    op.drop_constraint("complaints_priority_valid", "complaints", type_="check")
    op.drop_column("complaints", "remarks")
    op.drop_column("complaints", "priority")
