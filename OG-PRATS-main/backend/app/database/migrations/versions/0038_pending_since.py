"""Add pending_since to investigation_targets and backfill existing rows.

Additive column only. Backfill applies ONLY to currently-pending rows,
using the best available existing signal -- never fabricated precision:
  - assigned_at, if the target is (or was) assigned
  - else created_at

Completed/Not Available/Duplicate rows are never touched -- this feature
adds visibility for active items only, exactly as specified.

Revision ID: 0038_pending_since
Revises: 0037_website_status_available
Create Date: 2026-08-24 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0038_pending_since"
down_revision: str | None = "0037_website_status_available"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "investigation_targets",
        sa.Column("pending_since", sa.DateTime(timezone=True), nullable=True),
    )
    op.execute(
        sa.text(
            """
            UPDATE investigation_targets
            SET pending_since = COALESCE(assigned_at, created_at)
            WHERE status = 'pending' AND deleted_at IS NULL
            """
        )
    )


def downgrade() -> None:
    op.drop_column("investigation_targets", "pending_since")
