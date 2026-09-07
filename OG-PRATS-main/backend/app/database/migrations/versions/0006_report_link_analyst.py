"""Add analyst_name to report_links (surfaced by the Complaint Intelligence panel).

Revision ID: 0006_report_link_analyst
Revises: 0005_complaint_operations
Create Date: 2026-08-04 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006_report_link_analyst"
down_revision: str | None = "0005_complaint_operations"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("report_links", sa.Column("analyst_name", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("report_links", "analyst_name")
