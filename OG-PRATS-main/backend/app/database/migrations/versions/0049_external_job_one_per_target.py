"""Add uq_external_job_service_target: at most one job per (Work Item, service).

The existing (service, job_id, investigation_target_id) constraint didn't
prevent duplicates in practice, because job_id is freshly generated on
every dispatch -- two separate "Send to Processing Services" clicks (or
two concurrent requests) each get their own job_id and therefore insert
two DIFFERENT rows that satisfy the old constraint just fine. This one
closes that gap: (service, investigation_target_id) alone, so a second
dispatch for the same Work Item + service has nothing left to insert.

BEFORE adding it, any duplicate (service, investigation_target_id) groups
already sitting in the table (created by the very bug this migration
fixes) are merged down to one row each, so the constraint can actually be
added. The survivor is chosen conservatively:

  1. a row with a stored report (report_file_path IS NOT NULL) always
     wins -- never discard an already-delivered report to keep a
     duplicate row that has nothing;
  2. failing that, prefer status='completed' over anything still in
     flight or failed;
  3. failing that, the most recently dispatched row.

The losing rows in a group are deleted -- they are transient dispatch
tracking (an external_processing_jobs row is not case evidence; the
actual report file, if any, is preserved by rule 1 above), not something
this migration should try to reconcile further.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0049_external_job_one_per_target"
down_revision: str | None = "0048_job_previous_ids"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    connection = op.get_bind()

    # Rank every row within its (service, investigation_target_id) group
    # by the same three rules described above, then delete everything
    # that isn't rank 1. A group with only one row is untouched (its rank
    # is trivially 1).
    connection.execute(sa.text("""
        WITH ranked AS (
            SELECT
                id,
                ROW_NUMBER() OVER (
                    PARTITION BY service, investigation_target_id
                    ORDER BY
                        (report_file_path IS NOT NULL) DESC,
                        (status = 'completed') DESC,
                        dispatched_at DESC
                ) AS rank
            FROM external_processing_jobs
        )
        DELETE FROM external_processing_jobs
        WHERE id IN (SELECT id FROM ranked WHERE rank > 1)
    """))

    op.create_unique_constraint(
        "uq_external_job_service_target", "external_processing_jobs",
        ["service", "investigation_target_id"],
    )


def downgrade() -> None:
    op.drop_constraint("uq_external_job_service_target", "external_processing_jobs", type_="unique")
