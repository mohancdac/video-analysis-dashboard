"""Add complaints.reference_link — a reference-only link to the original
complaint PDF/document (not used in any status logic).

Revision ID: 0009_complaint_reference_link
Revises: 0008_optional_user_fields
Create Date: 2026-08-06 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0009_complaint_ref_link"
down_revision: str | None = "0008_optional_user_fields"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("complaints", sa.Column("reference_link", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("complaints", "reference_link")
