"""Fix: complaints.status CHECK constraint never allowed 'not_available'.

`derive_complaint_status` (resolution_service.py) has returned the value
'not_available' as a valid complaint status for several rounds — but the
database-level CHECK constraint on complaints.status was never updated to
permit it, since it predates that change. Confirmed by a real production
error (psycopg.errors.CheckViolation on ck_complaints_complaints_status_valid)
the first time recalculate_all_complaint_statuses() tried to write it.

Revision ID: 0025_complaint_status_not_available
Revises: 0024_work_item_classification
Create Date: 2026-08-11 00:00:00
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0025_complaint_not_available"
down_revision: str | None = "0024_work_item_classification"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_constraint("complaints_status_valid", "complaints", type_="check")
    op.create_check_constraint(
        "complaints_status_valid",
        "complaints",
        "status IN ('pending', 'in_progress', 'partially_completed', 'completed', 'closed', 'not_available')",
    )


def downgrade() -> None:
    op.execute("UPDATE complaints SET status = 'pending' WHERE status = 'not_available'")
    op.drop_constraint("complaints_status_valid", "complaints", type_="check")
    op.create_check_constraint(
        "complaints_status_valid",
        "complaints",
        "status IN ('pending', 'in_progress', 'partially_completed', 'completed', 'closed')",
    )