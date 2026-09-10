"""Close the resolve tasks whose answer is already in the database.

    .venv/bin/python scripts/settle_known_resolves.py --dry-run    # report, write nothing
    .venv/bin/python scripts/settle_known_resolves.py --apply

A `RESOLVE_ENTITY` asks Telegram "what channel is this?". Some of the pending ones are asking
about an identifier the database can already answer for — an invite hash the worker resolved
weeks ago and recorded in `observations`, or a handle that is now a `channel_aliases` row. The
identifier is not the channel's *name*, so `find_channel` used to miss it and the task was
queued anyway.

That is expensive in the one place the system has least room. An invite resolve is
`CheckChatInvite`, the most ban-prone call the crawler makes and the trigger of every
multi-hour flood wait in the logs, capped at `INVITE_CHECKS_PER_HOUR` (5) against a 50/hour
resolve budget. Measured when this was written: 77 pending resolves were answerable from stored
data, 17 of them invite checks — 3.4 hours of that budget, spent to learn channel ids already
on file.

`find_channel` no longer misses them, so nothing new accumulates. This is the backlog.

**Nothing an analyst asked for is dropped.** A resolve queued by a launch carries the fetch
window that was meant to follow it (`worker.followup_params` copies it onto the fetch the
resolve creates). Completing such a task without queueing that fetch would silently discard
somebody's request, so this queues the fetch itself — exactly what the resolve would have done,
minus the API call.

Idempotent: a second run finds nothing, because the tasks it settled are no longer PENDING.
"""

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import db_pg as db                                                    # noqa: E402
from crawler.adapters.persistence.postgres.account_repository import (         # noqa: E402
    AccountRepository,
)
from crawler.adapters.persistence.postgres.investigation_repository import (     # noqa: E402
    InvestigationRepository,
)
from crawler.domain.policy import fetch_window, progress              # noqa: E402
from psycopg2.extras import DictCursor                                # noqa: E402


def settle(run, *, dry_run=True):
    """Returns (settled, fetches_queued, invite_checks_saved)."""
    settled = queued = invites = 0
    with db.get_db(run=run) as conn:
        repo = InvestigationRepository(conn)
        accounts = AccountRepository(conn)
        with conn.cursor(cursor_factory=DictCursor) as cur:
            cur.execute("""
                SELECT task_id, target_identifier, origin, params
                  FROM crawl_tasks
                 WHERE status = 'PENDING' AND task_type = 'RESOLVE_ENTITY'
                 ORDER BY origin DESC, task_id""")
            pending = [dict(r) for r in cur.fetchall()]

        print(f"{len(pending):,} pending resolves in run {run!r}\n")
        for task in pending:
            identifier = task["target_identifier"]
            known = repo.find_channel(handle=identifier)
            if not known:
                continue

            is_invite = repo.is_invite(identifier)
            invites += bool(is_invite)
            params = task.get("params") or {}
            channel_id = known["channel_id"]
            note = (f"already resolved: {identifier} is channel {channel_id} "
                    f"({known.get('title') or 'untitled'}). Settled from stored data by "
                    f"scripts/settle_known_resolves.py — no Telegram call was made.")

            # A launch's window has to survive, or somebody's request vanishes.
            wants_fetch = "launch" in params or "requested_by" in params
            action = "settle"
            if wants_fetch and not repo.open_fetch_task(channel_id):
                action = "settle + queue fetch"

            # **The pin does not travel.** It means different things on the two rows, and
            # copying it verbatim produced a task nothing could ever claim -- task 15149,
            # which took SQL to clear. On a RESOLVE_ENTITY `account_id` names the account that
            # makes the CheckChatInvite, a call any logged-in account can make. On a
            # FETCH_HISTORY it names the account that *reads the channel*, which
            # `claim_next_task` gates on a `channel_access` row. The worker's own path is safe
            # because resolving grants that access as a side effect; settling from stored data
            # skips the resolve, so it skips the grant, and the pinned account is left unable
            # to address a channel it never resolved.
            fetch_params = dict(params)
            pinned = fetch_params.get("account_id")
            unpinned_note = ""
            if pinned is not None:
                readers = {str(a["account_id"]) for a in accounts.for_channel(channel_id)}
                if str(pinned) not in readers:
                    fetch_params.pop("account_id", None)
                    fetch_params.pop("account_label", None)
                    fetch_params["unpinned_reason"] = (
                        f"pin on account {pinned} dropped: no read access to channel "
                        f"{channel_id}, so no worker could ever claim it")
                    unpinned_note = f"  [unpinned {pinned}: no access]"

            print(f"  #{task['task_id']:<7}{str(identifier)[:24]:<26}"
                  f"{'INVITE' if is_invite else 'handle':<8}-> {channel_id} "
                  f"{str(known.get('title'))[:28]:<30}{action}{unpinned_note}")

            if dry_run:
                settled += 1
                queued += (action != "settle")
                continue

            if action != "settle":
                window = fetch_window.from_params(fetch_params)
                repo.request_refetch(channel_id, window.limit,
                                     fetch_params.get("requested_by"), params=fetch_params)
                queued += 1
            # Through the policy, so the blob has the shape every other writer uses
            # and `progress.of` can read it back without a special case.
            db.record_task_progress(
                conn, task["task_id"], progress.report(progress.DONE, note=note))
            db.complete_task(conn, task["task_id"])
            settled += 1

    return settled, queued, invites


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", default="default")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--dry-run", action="store_true", help="report only, write nothing")
    group.add_argument("--apply", action="store_true", help="settle them")
    args = parser.parse_args()

    settled, queued, invites = settle(args.run, dry_run=args.dry_run)
    verb = "would settle" if args.dry_run else "settled"
    print(f"\n{verb} {settled} resolve task(s); {queued} fetch(es) queued in their place.")
    print(f"{invites} of them were invite checks — at INVITE_CHECKS_PER_HOUR=5 that is "
          f"{invites / 5:.1f} hours of the scarcest budget in the system.")
    if args.dry_run:
        print("\nNothing was written. Re-run with --apply.")


if __name__ == "__main__":
    main()
