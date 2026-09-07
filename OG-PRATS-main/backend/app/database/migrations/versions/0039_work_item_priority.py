"""Add priority to investigation_targets -- a Work Item's own priority,
deliberately separate from Complaint.priority. Changing one must never
affect the other.

New column with a server default of 'medium', so every existing row gets
Medium automatically with no data to overwrite or migrate.

Revision ID: 0039_work_item_priority
Revises: 0038_pending_since
Create Date: 2026-08-24 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0039_work_item_priority"
down_revision: str | None = "0038_pending_since"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "investigation_targets",
        sa.Column("priority", sa.String(length=20), nullable=False, server_default="medium"),
    )


def downgrade() -> None:
    op.drop_column("investigation_targets", "priority")
