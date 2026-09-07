"""Two additive columns on reverification_checks, needed for the full
verification-history export:

- raw_verdict: the checker's own verdict (live/blocked/dead/unknown) --
  more detailed than `new_status` (available/not_available/unknown),
  which collapses "live" and "blocked" into the same "available" bucket.
  Currently that finer distinction only ever existed transiently in
  memory during a check and was never persisted.
- check_interval_minutes: a snapshot of whatever check interval was
  configured AT THE TIME of this specific check -- the interval on
  IndicatorReverification is a live, single current value that can
  change (via the Admin settings panel), so the history needs its own
  copy to answer "what interval was in effect when this check ran"
  after the fact.

Both are nullable: existing historical rows have neither value available
retroactively and are left as NULL, never backfilled with a guess.

Revision ID: 0044_reverif_check_detail
Revises: 0043_reverif_interval_min
Create Date: 2026-09-02 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0044_reverif_check_detail"
down_revision: str | None = "0043_reverif_interval_min"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("reverification_checks", sa.Column("raw_verdict", sa.String(length=20), nullable=True))
    op.add_column("reverification_checks", sa.Column("check_interval_minutes", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("reverification_checks", "check_interval_minutes")
    op.drop_column("reverification_checks", "raw_verdict")
