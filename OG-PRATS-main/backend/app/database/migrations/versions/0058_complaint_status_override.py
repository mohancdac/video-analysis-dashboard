"""Manual complaint-level status override.

An Admin can now set a complaint's overall status directly, WITHOUT
touching any Work Item. The derived status stays in `complaints.status`
and keeps being recomputed from the Work Items, so clearing the override
returns the complaint to whatever its Work Items actually say.

    display status = manual_status_override  (if set)
                     else status             (derived)

This also UNIFIES the administrative statuses added in 0057. Those were
written straight into `complaints.status`, which meant "the Admin decided
this" lived in two different places depending on which value it was. They
move into the override column here, so there is exactly one field holding
an explicit decision and `status` is purely derived again.

Data-safe: no Work Item, report, assignment or duplicate relationship is
touched, and no complaint loses its state -- not_applicable/skipped rows
keep the same displayed status, just stored in the column that means
"a person chose this".

Revision ID: 0058_complaint_override
Revises: 0057_complaint_admin_status
Create Date: 2026-09-17 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID as PGUUID

revision: str = "0058_complaint_override"
down_revision: str | None = "0057_complaint_admin_status"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_OVERRIDE_VALUES = "'completed', 'not_available', 'not_applicable', 'skipped'"


def upgrade() -> None:
    op.add_column("complaints", sa.Column("manual_status_override", sa.String(30), nullable=True))
    # Who and when, so an override is auditable without a separate table.
    op.add_column(
        "complaints",
        sa.Column("manual_status_set_by_user_id", PGUUID(as_uuid=True), nullable=True),
    )
    op.add_column(
        "complaints",
        sa.Column("manual_status_set_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_foreign_key(
        "fk_complaints_manual_status_set_by_user_id", "complaints", "users",
        ["manual_status_set_by_user_id"], ["id"], ondelete="SET NULL",
    )
    op.create_check_constraint(
        "complaints_manual_status_override_valid", "complaints",
        f"manual_status_override IS NULL OR manual_status_override IN ({_OVERRIDE_VALUES})",
    )

    # Move 0057's administrative statuses into the override column. Their
    # displayed status is unchanged; `status` returns to a derivable value
    # and is recomputed by the application on the complaint's next write.
    op.execute(
        "UPDATE complaints SET manual_status_override = status, status = 'pending' "
        "WHERE status IN ('not_applicable', 'skipped')"
    )


def downgrade() -> None:
    # Put the administrative statuses back where 0057 kept them, so the
    # earlier revision still finds what it expects.
    op.execute(
        "UPDATE complaints SET status = manual_status_override "
        "WHERE manual_status_override IN ('not_applicable', 'skipped')"
    )
    op.drop_constraint("complaints_manual_status_override_valid", "complaints", type_="check")
    op.drop_constraint("fk_complaints_manual_status_set_by_user_id", "complaints", type_="foreignkey")
    op.drop_column("complaints", "manual_status_set_at")
    op.drop_column("complaints", "manual_status_set_by_user_id")
    op.drop_column("complaints", "manual_status_override")
