#!/usr/bin/env python
"""Give every stuck seed the outcome it already had.

`SeedRegistry.mark_by_identifier` was only ever called on the resolve *success* path, so a
seed whose resolve failed, or that turned out to be a bot or a person, stayed at "waiting"
indefinitely with nothing in its error column. Measured on the live data: 151 seeds showed as
waiting and **not one of them was actually waiting** — 0 PENDING and 0 CLAIMED tasks between
them.

The worker records this going forward. This settles the backlog from evidence already in the
database, in this order, most authoritative first:

1. the identifier resolves to a known channel or alias  -> RESOLVED
2. it is on the skip-list                               -> NOT_A_CHANNEL, with the recorded kind
3. its last task FAILED                                 -> FAILED
4. it ends in "bot"                                     -> NOT_A_CHANNEL (never queued at all:
   `create_resolve_task_if_new` refuses bot handles, so no task was ever created)

Nothing is invented: a seed with no evidence either way is left alone, because "waiting" is
the honest answer for one nobody has attempted yet.

    .venv/bin/python scripts/settle_seeds.py --dry-run
    .venv/bin/python scripts/settle_seeds.py
"""

import argparse
import os
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from crawler.adapters.persistence.postgres.connection import DEFAULT_RUN, run_connection
from crawler.domain.extraction import seeds as seed_kinds  # noqa: E402

#: Why the skip-list holds an identifier, in words a reader can act on.
SKIP_REASONS = {
    "bot": "resolved to a bot; bots are recorded but never crawled",
    "user": "resolved to a Telegram user, not a channel",
    "dead": "the resolve failed permanently (handle gone, invite expired, or not a channel)",
    "other": "resolved to something that is not a crawlable channel",
    "unresolved_noop": "resolved without producing a crawlable channel",
    "invite_member": "this account is already a member; nothing left to resolve",
    "invite_skipped": "invite check skipped by policy",
}


def decide(cur, identifier):
    """`(status, reason)` for one stuck seed, or `(None, None)` to leave it alone."""
    cur.execute("""SELECT channel_id FROM channels WHERE lower(username) = lower(%s)
                    UNION SELECT channel_id FROM channel_aliases WHERE lower(alias) = lower(%s)
                    LIMIT 1""", (identifier, identifier))
    channel = cur.fetchone()
    if channel:
        return seed_kinds.RESOLVED, None, channel[0]

    cur.execute("SELECT kind FROM resolved_non_channels WHERE identifier = lower(%s)",
                (identifier,))
    skipped = cur.fetchone()
    if skipped:
        kind = skipped[0] or "other"
        return seed_kinds.NOT_A_CHANNEL, SKIP_REASONS.get(kind, kind), None

    cur.execute("""SELECT status FROM crawl_tasks WHERE lower(target_identifier) = lower(%s)
                 ORDER BY task_id DESC LIMIT 1""", (identifier,))
    task = cur.fetchone()
    if task and task[0] == "FAILED":
        return seed_kinds.FAILED, "the resolve was attempted and failed", None
    if task and task[0] in ("PENDING", "CLAIMED"):
        return None, None, None          # genuinely waiting

    if identifier.lower().endswith("bot"):
        return (seed_kinds.NOT_A_CHANNEL,
                "a bot handle; the scheduler never queues these, so it was never attempted",
                None)
    return None, None, None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    with run_connection(DEFAULT_RUN) as conn:
        conn.autocommit = False
        cur = conn.cursor()
        cur.execute("SELECT seed_id, identifier FROM crawl.seeds WHERE status = %s",
                    (seed_kinds.QUEUED,))
        stuck = cur.fetchall()
        print(f"{len(stuck)} seeds showing as waiting\n")

        tally = Counter()
        for seed_id, identifier in stuck:
            status, reason, channel_id = decide(cur, identifier)
            if status is None:
                tally["left as waiting (genuinely queued)"] += 1
                continue
            tally[f"{status}: {reason or 'resolved to a channel'}"] += 1
            cur.execute("""UPDATE crawl.seeds
                              SET status = %s, status_at = NOW(), last_error = %s,
                                  resolved_channel_id = COALESCE(%s, resolved_channel_id)
                            WHERE seed_id = %s""", (status, reason, channel_id, seed_id))

        for label, count in tally.most_common():
            print(f"  {count:>4}  {label}")

        cur.execute("SELECT status, count(*) FROM crawl.seeds GROUP BY 1 ORDER BY 2 DESC")
        print("\nseed registry after:", dict(cur.fetchall()))

        if args.dry_run:
            conn.rollback()
            print("\nrolled back (--dry-run)")
        else:
            conn.commit()
            print("\ncommitted")


if __name__ == "__main__":
    main()
