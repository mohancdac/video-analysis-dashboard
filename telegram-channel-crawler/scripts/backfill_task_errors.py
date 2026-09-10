#!/usr/bin/env python
"""Give the already-failed tasks a reason, where the database still knows one.

`fail_task` now records why a task did not finish, but the tasks that failed before it did
carry nothing. Some of that is recoverable and some genuinely is not, and the difference
matters more than the backfill: a reconstructed reason presented as a recorded one is a
worse artefact than a blank.

What is recoverable, and why it is sound:

    A FAILED RESOLVE_ENTITY whose target is skip-listed as `dead`.
        `ObservationRepository.mark_non_channel(identifier, "dead")` is called from exactly one place --
        the PermanentCrawlError handler in the worker's main loop. So the skip-list entry is
        proof the task ended there. The *specific* exception is gone, and the text written
        here says so rather than guessing between a dead handle, an expired invite and a
        target that was never a channel.

What is not:

    FAILED FETCH_HISTORY. Nothing else in the schema records why a fetch failed -- it could
    have been a flood wait, a private channel, or a bug. These are left blank, because blank
    is the true answer and "unknown error" dressed up as a reason would stop anyone looking.

Only ever fills a NULL. A row that already has a reason -- because a worker recorded one --
is never rewritten by a guess. Idempotent, and it deletes nothing.

    .venv/bin/python scripts/backfill_task_errors.py --dry-run
    .venv/bin/python scripts/backfill_task_errors.py
"""

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from crawler.adapters.persistence.postgres import schema
from crawler.adapters.persistence.postgres.connection import run_connection

#: Marked as reconstructed, in the text itself. Someone reading the queue in six months has
#: no other way to tell this apart from something a worker actually caught.
DEAD_RESOLVE = ("resolve failed permanently and the target was skip-listed "
                "(reconstructed: the original error predates this column)")


def survey(conn):
    """What the queue looks like before anything is written."""
    with conn.cursor() as cur:
        cur.execute("""
            SELECT t.task_type,
                   count(*)                                             AS failed,
                   count(*) FILTER (WHERE t.last_error IS NOT NULL)     AS with_reason,
                   count(*) FILTER (WHERE n.identifier IS NOT NULL)     AS skip_listed
              FROM crawl_tasks t
              LEFT JOIN resolved_non_channels n
                     ON lower(n.identifier) = lower(t.target_identifier)
                    AND n.kind = 'dead'
             WHERE t.status = 'FAILED'
             GROUP BY t.task_type
             ORDER BY 2 DESC
        """)
        return cur.fetchall()


def backfill(conn):
    """Fill what is recoverable. Returns how many rows were given a reason."""
    with conn.cursor() as cur:
        cur.execute("""
            UPDATE crawl_tasks t
               SET last_error = %s,
                   -- The time the task finished, not now: the failure happened then, and
                   -- stamping it with the backfill's clock would make every old failure look
                   -- like it happened this afternoon.
                   last_error_at = t.finished_at
              FROM resolved_non_channels n
             WHERE t.status = 'FAILED'
               AND t.task_type = 'RESOLVE_ENTITY'
               AND t.last_error IS NULL
               AND lower(n.identifier) = lower(t.target_identifier)
               AND n.kind = 'dead'
        """, (DEAD_RESOLVE,))
        return cur.rowcount


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", default="default")
    parser.add_argument("--dry-run", action="store_true",
                        help="write, report, then roll back")
    args = parser.parse_args()

    with run_connection(args.run) as conn:
        conn.autocommit = False
        schema.ensure_task_error(conn)

        print(f"{'task type':<18}{'failed':>8}{'has a reason':>14}{'recoverable':>13}")
        for task_type, failed, with_reason, skip_listed in survey(conn):
            print(f"{task_type:<18}{failed:>8}{with_reason:>14}{skip_listed:>13}")

        filled = backfill(conn)
        print(f"\nreasons written: {filled}")

        with conn.cursor() as cur:
            cur.execute("""SELECT count(*) FROM crawl_tasks
                            WHERE status = 'FAILED' AND last_error IS NULL""")
            print(f"still blank (no evidence exists): {cur.fetchone()[0]}")

        if args.dry_run:
            conn.rollback()
            print("\nrolled back")
        else:
            conn.commit()
            print("\ncommitted")


if __name__ == "__main__":
    main()
