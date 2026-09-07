"""Seed the read-only `report_consumer` role for external Report
Intelligence API consumers (Telegram / Website / APK projects).

Additive only: inserts one row into the existing `roles` table. No RBAC
structure, table, or existing role is modified. A user holding this role
can reach ONLY the read-only Report Intelligence API endpoints — every
other route requires "admin" or "analyst", so this role grants no
complaint, assignment, user-management or administrative capability.

Revision ID: 0022_report_consumer_role
Revises: 0021_indicator_resolutions
Create Date: 2026-08-19 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0022_report_consumer_role"
down_revision: str | None = "0021_indicator_resolutions"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        sa.text(
            """
            INSERT INTO roles (code, name, description)
            SELECT 'report_consumer',
                   'Report Intelligence Consumer',
                   'Read-only access to the Report Intelligence API for external investigation modules.'
            WHERE NOT EXISTS (
                SELECT 1 FROM roles WHERE lower(code) = 'report_consumer' AND deleted_at IS NULL
            )
            """
        )
    )


def downgrade() -> None:
    op.execute(sa.text("DELETE FROM roles WHERE code = 'report_consumer'"))
