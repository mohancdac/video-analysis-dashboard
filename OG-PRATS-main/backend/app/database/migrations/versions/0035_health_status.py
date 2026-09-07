"""Add current_health_status to indicator_reverification.

This becomes the single 'Health Status' shown on a Work Item
(CHECKING/AVAILABLE/NOT_AVAILABLE/UNKNOWN), fed by both:
  - the new automatic initial check run right after Work Item creation
  - the existing manual "Mark Not Available" -> re-verification flow

Deliberately NOT reusing availability_status (documented as import-time-
only, never changes after) or website_status (the analyst's own manual
conclusion) -- this is a new, distinct concept the existing fields don't
cleanly represent, so a small additive column here is safer than
repurposing either existing field's meaning.

Revision ID: 0035_health_status
Revises: 0034_reverification
Create Date: 2026-08-20 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0035_health_status"
down_revision: str | None = "0034_reverification"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "indicator_reverification",
        sa.Column("current_health_status", sa.String(length=20), nullable=False, server_default="checking"),
    )
    op.add_column(
        "indicator_reverification",
        sa.Column("enrolled_via", sa.String(length=20), nullable=False, server_default="manual"),
    )
    # Backfill existing rows (all created via the manual "Mark Not Available"
    # flow so far) with the status their current recheck_enabled/last_checked_at
    # state already implies -- never guessed beyond what's already recorded.
    op.execute(
        "UPDATE indicator_reverification SET current_health_status = "
        "CASE WHEN recheck_enabled THEN 'not_available' "
        "WHEN last_available_at IS NOT NULL THEN 'available' "
        "ELSE 'checking' END"
    )


def downgrade() -> None:
    op.drop_column("indicator_reverification", "enrolled_via")
    op.drop_column("indicator_reverification", "current_health_status")
