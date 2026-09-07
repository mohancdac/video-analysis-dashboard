"""Bulk Import: source_urls + redirect_chain on investigation_targets, so a
grouped Work Item can record every original URL that redirected into it.

Revision ID: 0011_bulk_import_fields
Revises: 0010_editable_status
Create Date: 2026-08-08 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0011_bulk_import_fields"
down_revision: str | None = "0010_editable_status"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("investigation_targets", sa.Column("source_urls", sa.Text(), nullable=True))
    op.add_column("investigation_targets", sa.Column("redirect_chain", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("investigation_targets", "redirect_chain")
    op.drop_column("investigation_targets", "source_urls")
