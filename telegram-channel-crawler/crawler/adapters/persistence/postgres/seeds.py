"""Queueing a seed target.

**Deliberately delegates to `db_pg` rather than reimplementing.**
`db_pg.create_resolve_task_if_new` is ~60 lines of deduplication and priority logic that
decides whether an identifier becomes crawl work — the same logic the scheduler depends on.
Copying it here to be tidy would create two versions of the rule that decides how the
crawler spends its scarce API budget, and they would drift.

So this wraps it: the connection is ours (run-scoped, explicitly chosen), the logic is still
the one place it has always been. When `observations.py` and the frontier policy are properly
extracted, this file changes and nothing above it does — which is the point of it being an
adapter.
"""

import db_pg
from crawler.domain.policy import frontier


class SeedRepository:
    """Records a seed observation and queues its resolve. Wraps one connection."""

    def __init__(self, conn):
        self._conn = conn

    def queue(self, target, origin=frontier.ADMIN_SEED, params=None):
        """Record `target` (a domain SeedTarget) and queue a resolve if it is new.

        **The one way a human-chosen target enters the queue.** The Seeds page and the
        Investigation page's launch panel both come through here, differing only in `origin`
        and in whether they carry `params`. That is deliberate, and it was learned: the launch
        panel briefly called `create_resolve_task_if_new` directly and skipped the
        `upsert_observation` on this line, which is the whole difference between the two — and
        it was enough. `worker.resolve_is_invite` reads the recorded type and only guesses from
        the string shape when nothing recorded one, and the guess reads a 16-character invite
        hash as an ordinary username. A real analyst request died on
        `No user has "iulh62a9wfjknzjl" as username` on 2026-08-11. Two callers, one line
        apart, and the one that took the shortcut sent an invite down the username path.

        Queued at `ADMIN_SEED` — a human chose this target. Previously this call took the
        default priority of 0, which put a hand-typed seed *below* every crawl-discovered
        reference in the queue: below a corroborated mention, below a t.me link, and behind
        every pending fetch. Nothing about the old behaviour was intended; the parameter was
        simply never passed.

        `params` rides on the task for the handler that eventually runs it — the fetch window
        an analyst described, which `worker.followup_params` copies onto the FETCH_HISTORY the
        resolve creates. A seed carries none, which is the same as it always did.

        Returns True if a resolve task was created, False if the identifier was already
        known — the caller reports the difference so an analyst can tell "queued" from
        "we already have this", which is otherwise indistinguishable and looks like a bug.
        A False here still promotes an existing lower-tier task; see
        `db_pg.create_resolve_task_if_new`.
        """
        db_pg.upsert_observation(self._conn, target.kind, target.identifier)
        return bool(db_pg.create_resolve_task_if_new(
            self._conn, target.identifier, priority=frontier.SEED, origin=origin,
            params=params))
