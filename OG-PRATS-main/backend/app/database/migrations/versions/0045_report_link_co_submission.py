"""Add report_links.co_submitted_with_report_link_id.

Lets multiple Work Items on the same complaint share ONE Submit Report
submission, chosen via "Link Work Items" at submit time -- before there's
even a report_document_id to group on (that only appears once an Admin
downloads and ingests it via Daily Reports). Each selected Work Item
still gets its own report_links row (so its existing per-target
Report/status fields keep working unchanged), but this new column marks
it as riding along with another row's submission rather than being an
independent one -- Daily Reports and Complaint Details use it to show
one report, not N, and Download/Ingest only ever act on the primary row.

Purely additive; existing rows all get NULL (an ordinary, independent
submission), which is exactly correct for every row that already exists.

Revision ID: 0045_report_link_co_submission
Revises: 0044_reverif_check_detail
Create Date: 2026-09-02 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0045_report_link_co_submission"
down_revision: str | None = "0044_reverif_check_detail"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "report_links",
        sa.Column(
            "co_submitted_with_report_link_id", postgresql.UUID(as_uuid=True),
            sa.ForeignKey("report_links.id", ondelete="SET NULL"), nullable=True,
        ),
    )
    op.create_index(
        "ix_report_links_co_submitted_with_report_link_id",
        "report_links", ["co_submitted_with_report_link_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_report_links_co_submitted_with_report_link_id", table_name="report_links")
    op.drop_column("report_links", "co_submitted_with_report_link_id")
