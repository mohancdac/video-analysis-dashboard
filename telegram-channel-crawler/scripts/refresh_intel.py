#!/usr/bin/env python
"""Rebuild the `intel` index from what the crawl has collected.

The index is a projection, so anything crawled since the last run is invisible to Reverse
Lookup. Workers now refresh it themselves every `INTEL_REFRESH_SECONDS`; this exists for the
cases that does not cover: no worker running, a deliberate rebuild after changing a
normalization rule, or an operator who would rather drive it from cron.

Idempotent and additive. It reads the collection tables and writes only to `intel`, so a
projection that is wrong costs a rebuild and nothing else — which is why it is safe to run
against live data while workers are crawling.

    .venv/bin/python scripts/refresh_intel.py --dry-run
    .venv/bin/python scripts/refresh_intel.py
"""

import argparse
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from crawler.adapters.persistence.postgres.connection import run_connection
from crawler.adapters.persistence.postgres.intel.intel_projection import IntelProjection  # noqa: E402

KINDS = ("domain", "url", "wallet", "phone", "email", "upi", "tg_handle", "image_sha256")


def counts(conn):
    with conn.cursor() as cur:
        cur.execute("SELECT kind, count(*) FROM intel.selectors GROUP BY 1")
        by_kind = dict(cur.fetchall())
        cur.execute("SELECT count(*) FROM intel.entities WHERE kind = 'telegram_channel'")
        by_kind["(channels)"] = cur.fetchone()[0]
    return by_kind


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", default="default")
    parser.add_argument("--dry-run", action="store_true",
                        help="project, report the difference, then roll back")
    args = parser.parse_args()

    with run_connection(args.run) as conn:
        conn.autocommit = False
        before = counts(conn)
        started = time.time()
        result = IntelProjection(conn).project_run(args.run)
        after = counts(conn)

        print(f"projected {args.run} in {time.time() - started:.1f}s: {result}\n")
        print(f"{'kind':16}{'before':>10}{'after':>10}{'added':>10}")
        for kind in list(KINDS) + ["(channels)"]:
            a, b = before.get(kind, 0), after.get(kind, 0)
            print(f"{kind:16}{a:>10,}{b:>10,}{b - a:>+10,}")

        if args.dry_run:
            conn.rollback()
            print("\nrolled back (--dry-run)")
        else:
            conn.commit()
            print("\ncommitted")


if __name__ == "__main__":
    main()
