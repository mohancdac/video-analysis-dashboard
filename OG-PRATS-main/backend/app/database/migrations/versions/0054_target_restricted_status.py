"""Widen investigation_targets.status to allow 'restricted'.

"Restricted / Explicit" marks a Work Item whose target carries adult/18+
or explicit content and must be kept out of the investigation workflow.

`status` is a derived column guarded by a CHECK constraint, so the
constraint has to be widened before the application can ever write the
new value -- otherwise every attempt fails at the database. `status` is
derived from `website_status`, which carries no CHECK constraint of its
own, so nothing else here needs changing.

Deliberately data-free in both directions: no existing row is touched, no
Pending/Completed/Not Available record is reinterpreted. Only new, manual
analyst decisions produce 'restricted'.

Revision ID: 0054_target_restricted_status
Revises: 0053_external_report_attempts
Create Date: 2026-09-16 00:00:00
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0054_target_restricted_status"
down_revision: str | None = "0053_external_report_attempts"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_constraint("investigation_targets_status_valid", "investigation_targets", type_="check")
    op.create_check_constraint(
        "investigation_targets_status_valid", "investigation_targets",
        "status IN ('pending', 'in_progress', 'completed', 'not_available', 'restricted')",
    )


def downgrade() -> None:
    # A restricted Work Item reverts to Pending, and its Website Status is
    # cleared with it: leaving website_status='restricted' behind would
    # have the application immediately re-derive a status the narrowed
    # constraint no longer permits, failing on the next write to that row.
    op.execute(
        "UPDATE investigation_targets SET status = 'pending', website_status = NULL "
        "WHERE status = 'restricted'"
    )
    op.drop_constraint("investigation_targets_status_valid", "investigation_targets", type_="check")
    op.create_check_constraint(
        "investigation_targets_status_valid", "investigation_targets",
        "status IN ('pending', 'in_progress', 'completed', 'not_available')",
    )
