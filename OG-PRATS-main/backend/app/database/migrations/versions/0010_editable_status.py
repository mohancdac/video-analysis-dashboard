"""Operational workflow update:
  - complaints.received_date is now nullable (only complaint_number is required)
  - complaints.status gains 'closed' and is now set directly by Admins,
    independent of investigation-target statuses

Revision ID: 0010_editable_status
Revises: 0009_complaint_ref_link
Create Date: 2026-08-07 00:00:00
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0010_editable_status"
down_revision: str | None = "0009_complaint_ref_link"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.alter_column("complaints", "received_date", nullable=True)

    op.drop_constraint("complaints_status_valid", "complaints", type_="check")
    op.create_check_constraint(
        "complaints_status_valid",
        "complaints",
        "status IN ('pending', 'in_progress', 'partially_completed', 'completed', 'closed')",
    )


def downgrade() -> None:
    op.execute("UPDATE complaints SET status = 'completed' WHERE status = 'closed'")
    op.drop_constraint("complaints_status_valid", "complaints", type_="check")
    op.create_check_constraint(
        "complaints_status_valid",
        "complaints",
        "status IN ('pending', 'in_progress', 'partially_completed', 'completed')",
    )
    op.execute("UPDATE complaints SET received_date = CURRENT_DATE WHERE received_date IS NULL")
    op.alter_column("complaints", "received_date", nullable=False)
