"""Store the website availability check result (reachable/blocked/timeout/
dns_failure/connection_error/unknown/not_checked) from Bulk Import.

Revision ID: 0012_target_availability
Revises: 0011_bulk_import_fields
Create Date: 2026-08-09 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0012_target_availability"
down_revision: str | None = "0011_bulk_import_fields"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("investigation_targets", sa.Column("availability_status", sa.String(length=20), nullable=True))


def downgrade() -> None:
    op.drop_column("investigation_targets", "availability_status")
