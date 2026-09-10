"""Everything a resolve, a join or a status check reads and writes, behind one connection.

Delegates to the repositories that own each table — `ChannelRepository`,
`CrawlTaskRepository`, `ObservationRepository` — rather than holding its own copy of their
queries. The two positional-heavy upserts are given keyword signatures here so a caller
cannot transpose them silently.
"""

from crawler.adapters.persistence.postgres.channel_repository import ChannelRepository
from crawler.adapters.persistence.postgres.crawl_history_repository import CrawlHistoryRepository
from crawler.adapters.persistence.postgres.crawl_task_repository import CrawlTaskRepository
from crawler.adapters.persistence.postgres.observation_repository import ObservationRepository


class ResolutionRepository:
    """Wraps one run-scoped connection for `resolve_target`."""

    def __init__(self, conn):
        self._conn = conn

    # ------------------------------------------------------------------------- task state
    def task_params(self, task_id):
        return CrawlTaskRepository(self._conn).get_task_params(task_id)

    def record_progress(self, task_id, payload):
        CrawlTaskRepository(self._conn).record_task_progress(task_id, payload)

    def observation_type(self, identifier):
        """What kind of thing this identifier was recorded as at discovery, or None."""
        return ObservationRepository(self._conn).type_of(identifier)

    def queue_task(self, channel_id, task_type, *, target_identifier=None, origin=None,
                   params=None):
        """Queue follow-on work.

        Arguments left at None are **omitted rather than forwarded**, so the call reaching
        `create_task` is the one the inline version made. They mean the same thing to the
        function — None is its own default — but they are not the same call, and the goldens
        compare arguments. Keeping them identical is what lets the differential stay a strict
        positional diff instead of one with a list of accepted exceptions.
        """
        extra = {k: v for k, v in (("target_identifier", target_identifier),
                                   ("origin", origin), ("params", params)) if v is not None}
        CrawlTaskRepository(self._conn).create_task(channel_id, task_type, **extra)

    # --------------------------------------------------------------------------- channels
    def record_channel(self, channel_id, *, username, title, description, member_count,
                       is_broadcast, visibility):
        """Upsert the channel. Every field is "unknown when None" — None preserves.

        `niche_match=1` and `status="DISCOVERED"` are what both resolve paths have always
        passed; they are fixed here rather than exposed, so the two callers cannot drift.
        """
        ChannelRepository(self._conn).upsert(channel_id, username, title, description,
                             member_count, is_broadcast, 1, "DISCOVERED", visibility)

    def record_access(self, channel_id, account_id, access_hash=None, *, capability,
                      join_method=None):
        """`join_method` is omitted when unset — see `queue_task` on why None is not forwarded."""
        extra = {} if join_method is None else {"join_method": join_method}
        ChannelRepository(self._conn).upsert_access(channel_id, account_id, access_hash,
                                    capability=capability, **extra)

    def record_crawl_origin(self, channel_id, origin):
        CrawlHistoryRepository(self._conn).record_crawl_origin(channel_id, origin)

    def record_status_check(self, channel_id, state, detail, *, checked_by):
        ChannelRepository(self._conn).record_status_check(channel_id, state, detail, checked_by=checked_by)

    # ----------------------------------------------------------------------- observations
    def resolve_observation(self, identifier, channel_id):
        ObservationRepository(self._conn).resolve(identifier, channel_id)

    def record_observation(self, obs_type, identifier):
        ObservationRepository(self._conn).record(obs_type, identifier)

    def mark_invite_handled(self, identifier, outcome):
        ObservationRepository(self._conn).mark_invite_handled(identifier, outcome)

    def mark_non_channel(self, identifier, kind):
        """Skip-list a target that is not a crawlable channel. Terminal by design."""
        ObservationRepository(self._conn).mark_non_channel(identifier, kind)

    def record_bot(self, username, user_id):
        ObservationRepository(self._conn).record_bot(username, user_id)

    # ------------------------------------------------------------------------------- joins
    def record_membership(self, channel_id, account_id, *, capability, access_hash=None,
                          join_method=None, blocked_reason=None):
        """Record what this account can do with the channel after a join attempt.

        Separate from `record_access` rather than merged with it because the two shapes
        genuinely differ: a resolve always passes the hash it read, even when that is None,
        while a join that could not learn one omits the argument entirely. Both reach the same
        default, but they are not the same recorded call, and the goldens compare arguments.
        """
        extra = {k: v for k, v in (("access_hash", access_hash), ("join_method", join_method),
                                   ("join_blocked_reason", blocked_reason)) if v is not None}
        access = extra.pop("access_hash", None)
        args = (channel_id, account_id) if access is None else (channel_id, account_id, access)
        ChannelRepository(self._conn).upsert_access(*args, capability=capability, **extra)

    def record_joined_channel(self, channel_id, username, title, *, member_count,
                              is_broadcast, visibility):
        """What the join response carried.

        For an invite-hash join this is the first and often only sight of the channel's
        metadata — there was no row at all before now. `status=None` preserves whatever the
        row already holds rather than resetting it to DISCOVERED.
        """
        ChannelRepository(self._conn).upsert(channel_id, username, title,
                             member_count=member_count, is_broadcast=is_broadcast,
                             visibility=visibility, status=None)

    def block_task(self, task_id):
        CrawlTaskRepository(self._conn).block_task(task_id)
