"""Queueing a seed target.

**Deliberately delegates rather than reimplementing.**
`CrawlTaskRepository.create_resolve_task_if_new` is ~60 lines of deduplication and priority logic that
decides whether an identifier becomes crawl work — the same logic the scheduler depends on.
Copying it here to be tidy would create two versions of the rule that decides how the
crawler spends its scarce API budget, and they would drift.

So this wraps it: the connection is ours (run-scoped, explicitly chosen), the logic stays in
the one place that owns `crawl_tasks`. If that rule ever moves again this file changes and
nothing above it does — which is the point of it being an adapter.
"""

from crawler.adapters.persistence.postgres.crawl_task_repository import CrawlTaskRepository
from crawler.adapters.persistence.postgres.observation_repository import ObservationRepository
from crawler.domain.extraction import extractors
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

        **A refused resolve does not mean there is nothing to do.**
        `create_resolve_task_if_new` skips an identifier that already resolves to a known
        channel, which is right -- re-resolving it spends the budget that caps the whole crawl
        to learn a channel id already on file. But only a resolve creates the FETCH_HISTORY
        that follows it, so a human naming a channel the crawl had *seen and never read*
        queued nothing whatsoever: no resolve, no fetch, and a target that sat in `crawling`
        for ever with nothing working on it. Seen live on complaint 94, against a channel
        discovered weeks earlier and never crawled -- 8,453 channels are in that state.

        So work is queued directly in that case. **Which work depends on whether anybody can
        read it.** A channel discovered from a forward header is known by id and title and has
        no `channel_access` row, because an `access_hash` is issued per account and nobody has
        resolved it -- 8,330 channels are in exactly that state. `claim_next_task` requires
        `READABLE` or `MEMBER` for a FETCH_HISTORY, so a fetch queued for one of those waits
        PENDING for ever with no assignment, no error and no reason. It gets a resolve instead,
        which is claimable on the budget alone and creates the fetch itself once it has a hash.

        Queueing that resolve means overruling the skip-list `create_resolve_task_if_new`
        applies -- deliberately, and on the same grounds the launch panel does it: a person
        typed this target, which is the strongest signal the system gets, and one resolve is
        well inside the hourly budget.

        Guarded twice either way: `never_crawled` so a channel already read is not re-read, and
        `open_fetch_task` so pressing the button twice does not queue two.

        **A bot is refused, and the refusal is written down.** A username ending in `bot` is a
        bot -- Telegram enforces the suffix -- so `create_resolve_task_if_new` never queues one,
        and until now it said so by returning False and recording nothing. Nothing then held
        the conclusion: no channel, no task, no skip-list row, and `complaints.state_for` reads
        that combination as `queued`. Complaints 182, 195 and 209 each named one bot and sat in
        `waiting` for ever, with the crawl having decided at the first instruction that there
        was nothing to do. The skip-list is where that conclusion belongs -- `_SETTLED` already
        maps `bot` to `not_a_channel` -- so every reader gets the same answer and their tool
        gets a terminal outcome instead of an open job.

        Returns True when work was queued -- a resolve or the fetch behind one -- and False
        when the target is genuinely already in hand, or is not a channel at all. The caller
        reports the difference so an analyst can tell "queued" from "we already have this",
        which is otherwise indistinguishable and looks like a bug.
        """
        observations = ObservationRepository(self._conn)
        observations.record(target.kind, target.identifier)
        if extractors.is_bot_username(target.identifier):
            observations.mark_non_channel(target.identifier, "bot")
            return False
        tasks = CrawlTaskRepository(self._conn)
        if tasks.create_resolve_task_if_new(target.identifier, priority=frontier.SEED,
                                            origin=origin, params=params):
            return True

        channel_id = tasks.channel_already_known(target.identifier)
        if channel_id is None or not tasks.never_crawled(channel_id):
            return False
        if tasks.open_fetch_task(channel_id):
            return False
        if tasks.readable_by_any_account(channel_id):
            tasks.create_task(channel_id, "FETCH_HISTORY", origin=origin, params=params)
        else:
            tasks.create_task(None, "RESOLVE_ENTITY", target_identifier=target.identifier,
                              origin=origin, params=params)
        return True
