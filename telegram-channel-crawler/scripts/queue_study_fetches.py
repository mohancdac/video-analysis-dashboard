"""Queue the deep re-fetches the evidence-budget study needs.

`MESSAGES_PER_CHANNEL = 300` was chosen without evidence, and the corpus it built cannot be
used to check it: 3,457 channels hold 300 messages and only 27 hold 1,000, because the cap
censored exactly the range the question is about. This queues one FETCH_HISTORY per cohort
channel at `limit=1000` so the ladder can be evaluated above 300.

Three deliberate choices, each with a cost if reversed:

* **`download_media=False`.** 150 messages measured 132 s with transfers and 2.3 s without --
  58x. It changes which BYTES are stored, never which messages are read, and this study reads
  only text. It costs no OCR and no image hashes for these channels.
* **`origin=DISCOVERED`.** A read inherits its origin to everything it discovers, minus
  ORIGIN_DECAY. At ANALYST_REQUEST these thousand reads would queue their discoveries at 27,
  in front of all 6,615 pending resolves; at DISCOVERED they land at 7, behind them. The
  fetches themselves still run first, because FETCH_HISTORY outranks RESOLVE_ENTITY at equal
  origin.
* **Whatever is there.** A channel with 180 posts returns 180. How many channels can even
  supply 1,000 messages is part of the answer, not a failure of the run.

Idempotent: `request_refetch` returns None when a fetch for that channel is already in flight.
"""

import argparse
import sys

sys.path.insert(0, ".")

from crawler.adapters.persistence.postgres.crawl_task_repository import CrawlTaskRepository
from crawler.adapters.persistence.postgres.connection import DEFAULT_RUN, run_connection
from crawler.domain.policy import frontier

LIMIT = 1000


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=LIMIT)
    ap.add_argument("--commit", action="store_true")
    args = ap.parse_args()

    with run_connection(DEFAULT_RUN) as conn:
        conn.autocommit = False
        cur = conn.cursor()
        cur.execute("""
            SELECT c.channel_id, ch.title, coalesce(m.n, 0) AS stored
            FROM research.label_cohort c
            JOIN channels ch ON ch.channel_id = c.channel_id
            LEFT JOIN (SELECT channel_id, count(*) n FROM message_evidence
                       GROUP BY channel_id) m ON m.channel_id = c.channel_id
            WHERE coalesce(ch.restricted, false) = false
            ORDER BY c.position
        """)
        rows = cur.fetchall()

        queued, skipped = 0, 0
        for channel_id, _title, _stored in rows:
            task = CrawlTaskRepository(conn).request_refetch(
                channel_id, args.limit,
                requested_by="evidence-budget-study",
                params={"download_media": False},
                origin=frontier.DISCOVERED)
            if task is None:
                skipped += 1
            else:
                queued += 1

        print(f"  cohort channels eligible : {len(rows)}")
        print(f"  fetches queued           : {queued}")
        print(f"  already in flight        : {skipped}")
        cur.execute("""SELECT origin, task_type, count(*) FROM crawl_tasks
                       WHERE status='PENDING' GROUP BY 1,2 ORDER BY 1 DESC, 2""")
        print("  pending queue would be   :", [tuple(r) for r in cur.fetchall()])

        if args.commit:
            conn.commit()
            print("  COMMITTED")
        else:
            conn.rollback()
            print("  ROLLED BACK (dry run) -- pass --commit to queue for real")


if __name__ == "__main__":
    main()
