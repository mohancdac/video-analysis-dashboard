"""Correct the operational workflow:
  - Investigation Result vocabulary update: working_normally -> working,
    website_unreachable -> website_offline, domain_parked removed (-> other)
  - (Previous Investigation search-scoping bug fixed in code only, no schema change)

Revision ID: 0015_investigation_result_v2
Revises: 0014_availability_v2
Create Date: 2026-08-12 00:00:00
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0015_investigation_result_v2"
down_revision: str | None = "0014_availability_v2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        "UPDATE investigation_targets SET investigation_result = 'working' "
        "WHERE investigation_result = 'working_normally'"
    )
    op.execute(
        "UPDATE investigation_targets SET investigation_result = 'website_offline' "
        "WHERE investigation_result = 'website_unreachable'"
    )
    op.execute(
        "UPDATE investigation_targets SET investigation_result = 'other' "
        "WHERE investigation_result = 'domain_parked'"
    )


def downgrade() -> None:
    op.execute(
        "UPDATE investigation_targets SET investigation_result = 'working_normally' "
        "WHERE investigation_result = 'working'"
    )
    op.execute(
        "UPDATE investigation_targets SET investigation_result = 'website_unreachable' "
        "WHERE investigation_result = 'website_offline'"
    )
    # 'domain_parked' cannot be reliably restored from 'other' — left as-is.
