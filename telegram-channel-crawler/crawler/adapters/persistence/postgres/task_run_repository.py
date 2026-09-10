"""Claiming a task, and recording how it ended.

Delegates to `CrawlTaskRepository` for the claim itself: the claim query encodes the
ordering and budget rules the whole crawl depends on, and one owner of `crawl_tasks` is what
stops a second copy of them appearing.
"""

from crawler.adapters.persistence.postgres.account_repository import AccountRepository
from crawler.adapters.persistence.postgres.channel_repository import ChannelRepository
from crawler.adapters.persistence.postgres.crawl_task_repository import CrawlTaskRepository
from crawler.adapters.persistence.postgres.observation_repository import ObservationRepository
from crawler.domain.entities.task import ClaimedTask


class TaskRunRepository:
    """Wraps one run-scoped connection for `run_task`."""

    def __init__(self, conn):
        self._conn = conn

    def claim(self, task_id, account_id):
        """The task, or None when this account cannot take it.

        None is the ordinary answer, not an error: another account may hold it, it may be
        finished, or this account may have no read access to the channel.
        """
        return ClaimedTask.of(CrawlTaskRepository(self._conn).claim_specific_task(task_id, account_id))

    def record_progress(self, task_id, payload):
        CrawlTaskRepository(self._conn).record_task_progress(task_id, payload)

    def complete(self, task_id):
        CrawlTaskRepository(self._conn).complete_task(task_id)

    def fail(self, task_id, *, retry, reason):
        CrawlTaskRepository(self._conn).fail_task(task_id, retry=retry, reason=reason)

    def link_promotions(self):
        """Match recorded successor mentions to the channels they turned out to name."""
        ChannelRepository(self._conn).link_promotions()

    def report_flood_wait(self, account_id, seconds):
        AccountRepository(self._conn).report_flood_wait(account_id, seconds)

    # ------------------------------------------------------------------------- the budget
    def resolves_in_last_hour(self, account_id):
        return CrawlTaskRepository(self._conn).resolves_in_last_hour(account_id)

    def invite_checks_in_last_hour(self, account_id):
        return CrawlTaskRepository(self._conn).invite_checks_in_last_hour(account_id)

    def has_pending_resolves(self):
        """Whether waiting for the rolling hour to free a slot would find work to do."""
        return CrawlTaskRepository(self._conn).has_pending_resolves()

    def claim_next(self, account_id, *, allow_resolve, allow_invite):
        """The next claimable task, or None. The budget flags gate what may be claimed."""
        return ClaimedTask.of(CrawlTaskRepository(self._conn).claim_next_task(
            account_id, allow_resolve=allow_resolve, allow_invite=allow_invite))

    # -------------------------------------------------------------------- the loop guard
    def is_identifier_settled(self, identifier):
        """Whether this target now resolves to a channel or is on the skip-list."""
        return CrawlTaskRepository(self._conn).is_identifier_settled(identifier)

    def mark_non_channel(self, identifier, kind):
        ObservationRepository(self._conn).mark_non_channel(identifier, kind)

    def schedule_new_targets(self):
        """Promote what the last task discovered into resolve tasks. Returns how many."""
        return CrawlTaskRepository(self._conn).schedule_new_targets()
