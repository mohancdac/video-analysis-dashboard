"""Allow the administrative complaint statuses Not Applicable and Skipped.

complaints.status is guarded by a CHECK constraint, so the constraint has
to accept the new values before the application can write them.

    not_applicable   no applicable link/target to investigate at all
    skipped          a real complaint, deliberately not processed

Both are set explicitly by an Admin/M-Admin and are never derived.
"not_available" is untouched and keeps its existing meaning and behaviour.

Data-free in both directions: no existing complaint is reclassified.

Revision ID: 0057_complaint_admin_statuses
Revises: 0056_ri_entities
Create Date: 2026-09-17 00:00:00
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0057_complaint_admin_status"
down_revision: str | None = "0056_ri_entities"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_BASE = "'pending', 'in_progress', 'partially_completed', 'completed', 'closed', 'not_available'"


def upgrade() -> None:
    op.drop_constraint("complaints_status_valid", "complaints", type_="check")
    op.create_check_constraint(
        "complaints_status_valid", "complaints",
        f"status IN ({_BASE}, 'not_applicable', 'skipped')",
    )


def downgrade() -> None:
    # Reverts to Pending: these complaints have no Work Items to derive a
    # status from, so Pending is the only value the narrowed constraint
    # accepts that the application can also recompute consistently.
    op.execute(
        "UPDATE complaints SET status = 'pending' "
        "WHERE status IN ('not_applicable', 'skipped')"
    )
    op.drop_constraint("complaints_status_valid", "complaints", type_="check")
    op.create_check_constraint("complaints_status_valid", "complaints", f"status IN ({_BASE})")
