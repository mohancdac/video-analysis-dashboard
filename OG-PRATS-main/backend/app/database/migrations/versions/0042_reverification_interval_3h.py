"""Change the re-verification interval from 24 hours to 3 hours.

A website marked Not Available should become eligible for re-checking
again after 3 hours, not 24 -- this updates the column's default for
newly-enrolled targets AND brings existing monitored targets still on the
old 24h+ default forward onto the new cadence, rather than leaving them
on their original interval until their current cycle happens to complete
naturally.

For existing rows, `next_check_at` is only ever pulled EARLIER (clamped
to at most now + 3h), never pushed later -- a target already due sooner
than that keeps its existing, sooner schedule.

Revision ID: 0042_reverification_interval_3h
Revises: 0041_reverification_job_progress
Create Date: 2026-08-31 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0042_reverification_interval_3h"
down_revision: str | None = "0041_reverification_job_progress"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_OLD_DEFAULT_HOURS = 24
_NEW_DEFAULT_HOURS = 3


def upgrade() -> None:
    op.alter_column(
        "indicator_reverification", "check_interval_hours",
        server_default=str(_NEW_DEFAULT_HOURS),
    )

    connection = op.get_bind()
    connection.execute(
        sa.text(
            """
            UPDATE indicator_reverification
            SET
                check_interval_hours = :new_hours,
                next_check_at = LEAST(next_check_at, now() + (:new_hours || ' hours')::interval)
            WHERE check_interval_hours >= :old_hours
            """
        ),
        {"new_hours": _NEW_DEFAULT_HOURS, "old_hours": _OLD_DEFAULT_HOURS},
    )


def downgrade() -> None:
    op.alter_column(
        "indicator_reverification", "check_interval_hours",
        server_default=str(_OLD_DEFAULT_HOURS),
    )
    # Deliberately no data rollback: which rows were at exactly the old
    # default vs. deliberately set to 3h by an admin after this migration
    # ran is no longer distinguishable, so reversing the data change here
    # would risk overwriting a genuine admin choice made after the upgrade.
