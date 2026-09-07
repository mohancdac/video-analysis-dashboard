


"""Bug fix: drop the obsolete DB-level constraint that required
not_available_reason whenever status = 'not_available'. Under the
simplified Website Status workflow, a reason is only mandatory when
Website Status = 'Other' — Not Available needs no reason at all. The old
constraint (from 0005) still enforced the pre-simplification rule and was
silently rejecting valid "Not Available, no reason" saves with a raw
CheckViolation (surfaced to the user as a generic 500).

Revision ID: 0017_drop_na_reason_check
Revises: 0016_website_status
Create Date: 2026-08-14 00:00:00
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0017_drop_na_reason_check"
down_revision: str | None = "0016_website_status"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_constraint(
        "investigation_targets_not_available_requires_reason", "investigation_targets", type_="check"
    )


def downgrade() -> None:
    op.create_check_constraint(
        "investigation_targets_not_available_requires_reason",
        "investigation_targets",
        "status <> 'not_available' OR not_available_reason IS NOT NULL",
    )