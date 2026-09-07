"""Rename the stored website_status value 'reachable' -> 'available'.

This is the stored value on investigation_targets.website_status, not just
a display label -- application code has already been updated to write and
compare against 'available' instead of 'reachable'. Without this
migration, every existing row still says 'reachable' and would silently
stop matching any comparison in the updated code (breaking status
derivation for all existing "Available" Work Items).

Only investigation_targets.website_status is touched. The separate,
read-only availability_status field (import-time automatic detection:
reachable/needs_manual_verification/confirmed_offline/not_checked) is a
different concept with its own vocabulary and is intentionally left
completely untouched -- it is never displayed as "Reachable" to the user
and the task this migration serves never asked for it to change.

Revision ID: 0037_website_status_available
Revises: 0036_m_admin_role
Create Date: 2026-08-24 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0037_website_status_available"
down_revision: str | None = "0036_m_admin_role"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        sa.text(
            "UPDATE investigation_targets SET website_status = 'available' WHERE website_status = 'reachable'"
        )
    )


def downgrade() -> None:
    op.execute(
        sa.text(
            "UPDATE investigation_targets SET website_status = 'reachable' WHERE website_status = 'available'"
        )
    )
