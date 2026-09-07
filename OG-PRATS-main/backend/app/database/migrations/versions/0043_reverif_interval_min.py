"""Switch the re-verification check interval from whole hours to minutes
(needed for the new 30-minute option, which an Integer-hours column
cannot represent), and add a single-row settings table holding the
Admin-configurable global default interval.

Existing data is preserved exactly, just converted: every current
`check_interval_hours` value is multiplied by 60 into the new
`check_interval_minutes` column before the old column is dropped.

Revision ID: 0043_reverif_interval_min
Revises: 0042_reverification_interval_3h
Create Date: 2026-09-01 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0043_reverif_interval_min"
down_revision: str | None = "0042_reverification_interval_3h"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_DEFAULT_MINUTES = 180  # 3 hours -- matches the current default this replaces


def upgrade() -> None:
    op.add_column(
        "indicator_reverification",
        sa.Column("check_interval_minutes", sa.Integer(), nullable=False, server_default=str(_DEFAULT_MINUTES)),
    )
    connection = op.get_bind()
    connection.execute(sa.text("UPDATE indicator_reverification SET check_interval_minutes = check_interval_hours * 60"))
    op.drop_column("indicator_reverification", "check_interval_hours")

    op.create_table(
        "reverification_settings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("default_interval_minutes", sa.Integer(), nullable=False, server_default=str(_DEFAULT_MINUTES)),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_by_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
    )
    # Single-row table (id is always 1) -- seeded here so GET /reverification/settings
    # always has a row to read, never a special-cased "no settings yet" branch.
    connection.execute(
        sa.text("INSERT INTO reverification_settings (id, default_interval_minutes) VALUES (1, :minutes)"),
        {"minutes": _DEFAULT_MINUTES},
    )


def downgrade() -> None:
    op.drop_table("reverification_settings")
    op.add_column(
        "indicator_reverification",
        sa.Column("check_interval_hours", sa.Integer(), nullable=False, server_default="3"),
    )
    connection = op.get_bind()
    connection.execute(
        sa.text("UPDATE indicator_reverification SET check_interval_hours = GREATEST(1, ROUND(check_interval_minutes / 60.0))")
    )
    op.drop_column("indicator_reverification", "check_interval_minutes")
