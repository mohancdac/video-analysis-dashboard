"""Fill `last_live_at` / `last_dead_at` on website checks that predate those columns.

**This is reading the row, not guessing.** `url_status` already records a verdict and the
moment it was taken, and those two together are exactly the claim the new columns hold: a row
saying `live` at 14:02 on 3 August *is* the record that the site was up on 3 August. So the
history is recoverable, and the 1,754 checks made before the columns existed do not have to
come back blank.

That is the difference between this and `message_phone_numbers.source` or
`channels.status_checked_by`, which stay NULL on old rows: those recorded no fact from which
the missing one follows. Here the fact is in the row.

`unknown` rows are left alone. A probe that reached no verdict is not evidence that the site
was up or that it was gone, and stamping either date from one would be the invention this
script is careful not to make.

Idempotent, like everything in `scripts/`: it only fills a NULL, never overwrites a date a
real probe wrote, so running it twice changes nothing the second time.

    .venv/bin/python scripts/backfill_link_liveness.py --dry-run
    .venv/bin/python scripts/backfill_link_liveness.py
"""

import argparse
import sys

sys.path.insert(0, ".")

from crawler.adapters.persistence.postgres import schema
from crawler.adapters.persistence.postgres.connection import run_connection
from crawler.domain.policy import link_liveness as liveness

#: Both halves in one statement, each guarded by `IS NULL` so a real probe's date always wins.
#: The verdict list comes from the policy rather than being spelled here -- `blocked` counting
#: as "the site answered" is a rule one module owns, and a second copy in a backfill is how the
#: two come to disagree about 444 rows.
BACKFILL = """
UPDATE url_status
   SET last_live_at = CASE WHEN verdict = ANY(%(responding)s) AND last_live_at IS NULL
                           THEN checked_at ELSE last_live_at END,
       last_dead_at = CASE WHEN verdict = %(dead)s AND last_dead_at IS NULL
                           THEN checked_at ELSE last_dead_at END
 WHERE checked_at IS NOT NULL
   AND ((verdict = ANY(%(responding)s) AND last_live_at IS NULL)
     OR (verdict = %(dead)s AND last_dead_at IS NULL))
"""

COUNTS = """
SELECT verdict,
       count(*)                                    AS rows,
       count(*) FILTER (WHERE last_live_at IS NULL) AS no_live,
       count(*) FILTER (WHERE last_dead_at IS NULL) AS no_dead
  FROM url_status GROUP BY verdict ORDER BY 2 DESC
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true",
                        help="do the update inside a transaction and roll it back")
    parser.add_argument("--run", default="default")
    args = parser.parse_args()

    with run_connection(args.run) as conn:
        schema.ensure_url_status(conn)
        with conn.cursor() as cur:
            cur.execute("ALTER TABLE url_status ADD COLUMN IF NOT EXISTS last_live_at TIMESTAMP")
            cur.execute("ALTER TABLE url_status ADD COLUMN IF NOT EXISTS last_dead_at TIMESTAMP")

            print("before:")
            _report(cur)

            cur.execute(BACKFILL, {"responding": list(liveness.RESPONDING),
                                   "dead": liveness.DEAD})
            filled = cur.rowcount

            print(f"\n{'would fill' if args.dry_run else 'filled'} {filled} rows\n")
            print("after:" if not args.dry_run else "after (about to be rolled back):")
            _report(cur)

        if args.dry_run:
            conn.rollback()
            print("\nrolled back — nothing written")
        else:
            conn.commit()
            print("\ncommitted")
    return 0


def _report(cur):
    cur.execute(COUNTS)
    print(f"   {'verdict':10} {'rows':>6} {'no last_live':>13} {'no last_dead':>13}")
    for verdict, rows, no_live, no_dead in cur.fetchall():
        print(f"   {verdict or '?':10} {rows:6} {no_live:13} {no_dead:13}")


if __name__ == "__main__":
    raise SystemExit(main())
