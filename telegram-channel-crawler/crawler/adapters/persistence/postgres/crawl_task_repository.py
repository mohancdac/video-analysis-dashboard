"""Everything that reads or writes `crawl_tasks`, behind one connection.

One owner for the queue, because three repositories touch it — the worker's task lifecycle,
the resolve path and the investigation panel — and a second copy of the claim ordering or the
dedup rules is a second definition of how the crawler spends its API budget.
"""

import datetime

from psycopg2.extras import DictCursor, Json

import config

from crawler.adapters.persistence.postgres.account_repository import AccountRepository
from crawler.adapters.persistence.postgres.schema import (
    ensure_channel_promotions,
    ensure_task_origin,
    ensure_task_params,
)
from crawler.domain.extraction import extractors
from crawler.domain.policy import claims
from crawler.domain.policy import frontier

#: Longest reason stored on a task row. Truncated centrally because a limit each caller has to
#: remember is one the caller holding an unexpected exception will forget.
TASK_ERROR_MAX = 500

#: How many references one tick may promote into resolve tasks.
PROMOTE_LIMIT = 150

GAMBLING_CLASSES = frontier.GAMBLING_CLASSES


class CrawlTaskRepository:
    """Wraps one run-scoped connection."""

    def __init__(self, conn):
        self._conn = conn

    def claim_next_task(self, account_id, allow_resolve=True, allow_invite=True):
        """Claims the next task.
        allow_resolve gates *all* new resolutions (spent when the hourly resolve budget is used).
        allow_invite gates only the ban-prone CheckChatInvite resolutions separately: an invite
        resolve requires BOTH budgets, a plain @username resolve only the overall one. Fetching
        and joining known channels is always allowed (cheap, flood-safe).
        **A task pinned to an account is invisible to every other account.** `params.account_id` is
        set when an analyst chose which crawler runs the job — accounts differ in what they can
        read, in how much resolve budget they have left, and in how exposed they already are to a
        ban, so the choice is a real one. Without this gate the pin would be advisory: the analyst
        picks account B, and account A's worker, which polls this query every few seconds, claims
        the row first. The job would still run, and nothing anywhere would record that it ran as
        somebody else."""
        # Recover work a dead worker never released, before looking for any. Doing it here rather
        # than on a schedule means the system heals whenever it is used, with nothing to remember
        # to run — and a task stuck CLAIMED otherwise blocks its channel forever, because
        # open_fetch_task will not queue a replacement while one is open.
        self.release_abandoned_claims()
        # Same self-healing idea: an account whose flood window lapsed is already working again,
        # so leave nothing behind claiming otherwise. See clear_expired_floods.
        AccountRepository(self._conn).clear_expired_floods()
        with self._conn.cursor() as cur:
            cur.execute(
                """
            WITH account_check AS (
                -- `is_active` is the operator saying "do not use this one", and until this
                -- clause existed nothing enforced it: the Control Center offered to stop an
                -- account, the picker stopped offering it, and a worker already running for
                -- it went on claiming work exactly as before. COALESCE because the column is
                -- nullable with DEFAULT TRUE -- an account whose flag was never written must
                -- keep crawling, not go silent.
                SELECT account_id FROM accounts
                WHERE account_id = %(account_id)s AND COALESCE(is_active, TRUE)
                  AND (flood_until IS NULL OR flood_until < NOW())
            ),
            next_task AS (
                SELECT t.task_id
                FROM crawl_tasks t
                JOIN account_check ac ON true
                LEFT JOIN channel_access ca ON ca.channel_id = t.channel_id AND ca.account_id = ac.account_id
                WHERE t.status = 'PENDING'
                -- An analyst's pinned account, honoured before anything else is considered.
                -- `->>` on a NULL params yields NULL, so an ordinary task is unaffected.
                AND (t.params->>'account_id' IS NULL
                     OR t.params->>'account_id' = %(account_id_str)s)
                AND (
                    (t.task_type = 'FETCH_HISTORY' AND ca.capability IN ('READABLE', 'MEMBER'))
                    OR
                    (t.task_type = 'JOIN_CHANNEL' AND ca.capability = 'JOIN_REQUIRED' AND ca.join_blocked_reason IS NULL)
                    OR
                    -- Invite-hash join: the channel id is unknown until we import the invite,
                    -- so there is no channel_access row yet. Identified by a NULL channel_id
                    -- plus a target hash to import.
                    (t.task_type = 'JOIN_CHANNEL' AND t.channel_id IS NULL AND t.target_identifier IS NOT NULL)
                    OR
                    -- Plain @username resolves flow while the overall resolve budget holds;
                    -- invite checks additionally require the stricter invite budget.
                    (t.task_type = 'RESOLVE_ENTITY' AND %(allow_resolve)s
                        AND (%(allow_invite)s OR NOT EXISTS (
                            SELECT 1 FROM observations o
                            WHERE o.identifier = t.target_identifier AND o.type = 'PRIVATE_INVITE')))
                    OR
                    -- **This clause was missing entirely.** RECHECK_STATUS has a handler in the
                    -- worker, wired at both dispatch sites, and a button on the Investigation
                    -- page -- but no branch here, so no account could ever claim one. Three
                    -- analysts pressed "check it is still up" and the tasks sat PENDING for
                    -- over a day with no assignment, no error and no reason. Queue-wide:
                    -- 3 PENDING, 0 DONE, ever.
                    --
                    -- The two ways it can run cost differently, so they gate differently.
                    -- `recheck_status` calls `get_entity(target_identifier or channel_id)`:
                    -- against a bare channel id that is an InputPeerChannel lookup needing this
                    -- account's own `access_hash` -- cheap, and no more ban-prone than a fetch.
                    -- Against a username it is a ResolveUsername, the same call the resolve
                    -- budget exists to pace, so it waits for that budget like any other.
                    (t.task_type = 'RECHECK_STATUS' AND (
                        (t.target_identifier IS NULL AND ca.capability IN ('READABLE', 'MEMBER'))
                        OR (t.target_identifier IS NOT NULL AND %(allow_resolve)s)))
                )
                -- Origin first, and it dominates everything below it: work a human asked for
                -- outranks any amount of crawl-discovered evidence. Before this column
                -- existed a seed an admin typed in entered at priority 0 and sat behind every
                -- pending fetch and every discovered resolve — the opposite of what anyone
                -- pressing "add seed" expects.
                --
                -- Within one origin the old ordering stands: fetching a known channel is the
                -- goal and is cheap/safe, so it outranks resolves; join next; then resolves by
                -- evidence (invite > link > corroborated mention), which spends the scarce
                -- resolve budget on the most channel-likely candidates first.
                ORDER BY
                    t.origin DESC,
                    (CASE t.task_type
                        WHEN 'FETCH_HISTORY' THEN 100
                        -- Above JOIN and RESOLVE: a status check is one call against a channel
                        -- already known, and it is only ever created by a person pressing a
                        -- button. Left on the ELSE it would rank with a discovered resolve and
                        -- queue behind 3,438 of them.
                        WHEN 'RECHECK_STATUS' THEN 75
                        WHEN 'JOIN_CHANNEL' THEN 50
                        ELSE 0 END) + t.priority DESC,
                    t.created_at ASC
                LIMIT 1
                FOR UPDATE OF t SKIP LOCKED
            )
            UPDATE crawl_tasks
            SET status = 'CLAIMED', assigned_to = %(account_id_str)s, started_at = NOW()
            FROM next_task
            WHERE crawl_tasks.task_id = next_task.task_id
            RETURNING crawl_tasks.task_id, crawl_tasks.channel_id, crawl_tasks.target_identifier, crawl_tasks.task_type, crawl_tasks.origin
            """,
                {
                    "account_id": account_id,
                    "account_id_str": str(account_id),
                    "allow_resolve": bool(allow_resolve),
                    "allow_invite": bool(allow_invite),
                },
            )
            return cur.fetchone()
    def create_resolve_task_if_new(self, identifier, priority=0, origin=frontier.DISCOVERED,
                                   params=None):
        """Creates a RESOLVE_ENTITY task for `identifier` only if it is not already known.
        Skips identifiers that (a) already resolve to a known channel — matched against
        channels.username and channel_aliases — or (b) already have an open (PENDING/CLAIMED)
        RESOLVE_ENTITY task. This stops the resolve→fetch loop that self-mentions and
        already-crawled channels would otherwise create. Returns True if a task was created.
        Bot usernames (which always end in "bot") are never channels, so they are never
        queued here — they are recorded via record_channel_bot at discovery time instead.
        `params` travels with the task and is passed on to the FETCH_HISTORY the resolve creates
        (see `worker.resolve_entity`). An analyst launching an investigation against a handle
        nobody has resolved yet is describing the *fetch* they want; the resolve is only the step
        that has to happen first, and dropping the description there is how a carefully specified
        request becomes a default one with nothing to show that it did.
        """
        identifier = (identifier or "").lstrip("@")  # normalize so all checks compare consistently
        if not identifier:
            return False
        ensure_task_origin(self._conn)
        ensure_task_params(self._conn)
        # One definition of the rule, in the domain. It was spelled out inline here as well,
        # which is how the two could have disagreed about what a bot is.
        if extractors.is_bot_username(identifier):
            return False
        with self._conn.cursor() as cur:
            # Already resolved to a channel (primary username or a known alias)?
            cur.execute("SELECT 1 FROM channels WHERE lower(username) = lower(%s) LIMIT 1", (identifier,))
            if cur.fetchone():
                return False
            cur.execute("SELECT 1 FROM channel_aliases WHERE lower(alias) = lower(%s) LIMIT 1", (identifier,))
            if cur.fetchone():
                return False
            # Already *resolved* to a channel, even though nothing is named this? An invite hash is
            # neither a username nor an alias, so the two checks above never match one and every
            # invite the crawl re-encountered was queued again — a `CheckChatInvite`, the most
            # ban-prone call here, capped at INVITE_CHECKS_PER_HOUR (5) against a 50/hour resolve
            # budget, spent to learn a channel id already on file. Observed directly: five hashes
            # settled from stored data were re-created by the workers within minutes, so the
            # backlog refilled as fast as it was cleared.
            #
            # `HAVING count(DISTINCT channel_id) = 1` is the same ambiguity guard
            # `InvestigationRepository.find_channel` uses, and for the same reason: an identifier
            # can appear against more than one channel, and skipping on an ambiguous mapping would
            # suppress a resolve that is genuinely the right way to settle the disagreement.
            cur.execute(
                """
            SELECT 1 FROM (
                SELECT channel_id FROM observations
                 WHERE lower(identifier) = lower(%s) AND channel_id IS NOT NULL
                 GROUP BY channel_id
            ) resolved
            JOIN channels c ON c.channel_id = resolved.channel_id
            HAVING count(*) = 1
            """,
                (identifier,),
            )
            if cur.fetchone():
                return False
            # Already confirmed NOT a channel (a plain user, etc.)? Don't re-resolve it.
            cur.execute("SELECT 1 FROM resolved_non_channels WHERE lower(identifier) = lower(%s) LIMIT 1", (identifier,))
            if cur.fetchone():
                return False
            # Already has an open resolve task for this target?
            cur.execute(
                """
            SELECT 1 FROM crawl_tasks
            WHERE task_type = 'RESOLVE_ENTITY'
              AND lower(target_identifier) = lower(%s)
              AND status IN ('PENDING', 'CLAIMED')
            LIMIT 1
            """,
                (identifier,),
            )
            if cur.fetchone():
                # Already queued — but possibly in a lower tier. An admin seeding a channel the
                # crawl had already discovered should move it to the front, not be told "already
                # known" while it stays buried behind two thousand discovered resolves. Promotion
                # only ever raises the origin, so re-running the scheduler cannot demote a seed.
                #
                # `params` rides along on the same condition. A discovered resolve that an analyst
                # has now asked for carries their fetch instructions from this point on; one that
                # is already at or above this tier is left entirely alone, so a second analyst
                # cannot quietly rewrite the window the first is waiting on.
                cur.execute(
                    """
                UPDATE crawl_tasks
                   SET origin = %s, priority = GREATEST(priority, %s),
                       params = COALESCE(%s, params)
                 WHERE task_type = 'RESOLVE_ENTITY'
                   AND lower(target_identifier) = lower(%s)
                   AND status IN ('PENDING', 'CLAIMED')
                   AND origin < %s
                """,
                    (int(origin), priority, Json(params) if params else None, identifier,
                     int(origin)),
                )
                return False
            cur.execute(
                """
            INSERT INTO crawl_tasks (channel_id, task_type, target_identifier, priority, origin,
                                     params)
            VALUES (NULL, 'RESOLVE_ENTITY', %s, %s, %s, %s)
            """,
                (identifier, priority, int(origin), Json(params) if params else None),
            )
            return True
    def promote_channel_references(self, channel_id, origin=None, limit=None):
        """Push everything a channel references to the front of the queue.
        Called when an analyst raises a channel into the gambling set. The reasoning is theirs:
        a human looked at this channel and found something the classifier missed, so its
        neighbourhood is the most promising place to spend the next resolves — more promising
        than anything the crawl found by itself.
        **Costs no API calls.** Every reference is already in `observations` from when the channel
        was crawled; this only decides what the queue does with them.
        Most of the work is *raising* rather than creating. A channel's references are usually
        already queued at `DISCOVERED` sitting behind three thousand other tasks, so
        `create_resolve_task_if_new` would dedup them away and change nothing — the promotion has
        to lift the origin on the rows that already exist. Origin is the first `ORDER BY` term in
        `claim_next_task`, so raising it is exactly "move to the front".
        Bounded by `PROMOTE_LIMIT`, most-cited first: a channel this one named forty times is a
        stronger lead than one it mentioned once, and an unbounded promotion lets a single click
        monopolise the fleet's whole hourly budget.
        Returns {"raised": n, "created": n, "fetches_raised": n, "skipped": n}.
        """
        origin = int(frontier.ANALYST_REQUEST if origin is None else origin)
        limit = PROMOTE_LIMIT if limit is None else int(limit)
        ensure_task_origin(self._conn)
        counts = {"raised": 0, "created": 0, "fetches_raised": 0, "skipped": 0}
        with self._conn.cursor() as cur:
            cur.execute(
                """SELECT lower(identifier) AS ident, count(*) AS cited
                 FROM observations
                WHERE from_channel = %s
                  AND type = ANY(%s)
                  AND identifier IS NOT NULL AND identifier <> ''
             GROUP BY lower(identifier)
             ORDER BY cited DESC, ident""",
                (channel_id, list(frontier.CRAWLABLE_OBS_TYPES)))
            ranked = [r[0] for r in cur.fetchall()]
            identifiers, overflow = ranked[:limit], ranked[limit:]
            counts["skipped"] = len(overflow)
            if identifiers:
                # Raise, never lower: a task already queued as an ANALYST_REQUEST for some other
                # reason must not be demoted by arriving here a second time.
                cur.execute(
                    """UPDATE crawl_tasks SET origin = %s
                    WHERE task_type = 'RESOLVE_ENTITY' AND status = 'PENDING'
                      AND lower(target_identifier) = ANY(%s) AND origin < %s""",
                    (origin, identifiers, origin))
                counts["raised"] = cur.rowcount
            # Channels this one references that are already resolved but never fetched. Their
            # fetch task exists; it is just sitting at the bottom.
            cur.execute(
                """UPDATE crawl_tasks t SET origin = %s
                 FROM observations o
                WHERE t.task_type = 'FETCH_HISTORY' AND t.status = 'PENDING'
                  AND o.from_channel = %s AND o.channel_id = t.channel_id
                  AND t.origin < %s""",
                (origin, channel_id, origin))
            counts["fetches_raised"] = cur.rowcount
        # Anything never queued at all. Delegated so the "already resolved / already open" rules
        # stay in one place — see the note in CLAUDE.md about adapters that deliberately delegate.
        for identifier in identifiers:
            if self.create_resolve_task_if_new(identifier, origin=origin):
                counts["created"] += 1
        return counts
    def prune_offniche_pending_resolves(self):
        """Delete PENDING resolve tasks that only exist because an off-niche channel referenced
        them — i.e. the inverse of the schedule_new_targets frontier gate (same GAMBLING_CLASSES
        label logic, so gray-band crypto sources — now labelled crypto — no longer count).
        **UNREFERENCED: nothing calls this.** Its one call site was in the monolithic `app.py`,
        and it was dropped when that file was split into views. Verified
        2026-08-10 by searching the whole tree rather than the imports.
        Kept rather than deleted, and the distinction matters: this is the *inverse* of the gate
        in `schedule_new_targets`, so anything that wires it back up must make it read the same
        column that gate reads. It reads `effective_classifier_result` today and
        `tests/test_effective_risk.py` holds both halves to that. A pruner reading a different
        column from the scheduler deletes the work the scheduler just created, every tick, with
        nothing in the logs to say so.
        Whoever re-enables it should know the scale first: it deletes PENDING rows, and 3,242
        tasks are pending.
        A task is pruned when it came through the observation pipeline (has an observation) AND
        none of its observing channels are on-niche and it is not a seed. Tasks with no observation
        (e.g. direct forward-source or invite-join queues) are left untouched. Only PENDING rows are
        affected, so in-flight CLAIMED work is never removed. Safe to re-run. Returns rows deleted.
        Reclassify the run FIRST so channel labels reflect the current classifier."""
        expandable = list(GAMBLING_CLASSES) if getattr(config, "EXPAND_MIN_RISK", 30) < 60 \
            else ["High Risk (Gambling)"]
        ensure_channel_promotions(self._conn)
        with self._conn.cursor() as cur:
            cur.execute(
                """
            DELETE FROM crawl_tasks t
            WHERE t.task_type = 'RESOLVE_ENTITY' AND t.status = 'PENDING'
              AND EXISTS (SELECT 1 FROM observations o WHERE o.identifier = t.target_identifier)
              AND NOT EXISTS (
                  SELECT 1 FROM observations o
                  LEFT JOIN channels src ON src.channel_id = o.from_channel
                  WHERE o.identifier = t.target_identifier
                    -- The effective class, exactly as schedule_new_targets uses it: this is
                    -- that gate inverted, and a pruner reading a different column from the
                    -- scheduler deletes the work the scheduler just created.
                    AND (o.from_channel IS NULL OR src.effective_classifier_result = ANY(%s))
              )
              -- Never prune a declared backup channel. The pruner asks "did an on-niche
              -- channel reference this?", and a successor named by a channel that has since
              -- been banned (so it no longer classifies as anything) would fail that test —
              -- deleting the one target the ban made urgent.
              AND NOT EXISTS (
                  SELECT 1 FROM channel_promotions p
                  WHERE lower(p.ref_key) = lower(t.target_identifier)
                    AND p.promo_kind = 'backup'
              )
            """,
                (expandable,),
            )
            return cur.rowcount
    def request_refetch(self, channel_id, limit, requested_by=None, priority=5, params=None,
                        origin=None):
        """Queues a re-fetch of this channel's recent history.
        By default this does NOT pick an account. claim_next_task already restricts FETCH_HISTORY
        to accounts holding READABLE/MEMBER access for the channel, so a private channel's task can
        only be claimed by the account that actually joined it — routing falls out of the existing
        queue rather than needing a second mechanism here.
        `params` overrides that when the analyst named a crawler. It carries the fetch window (see
        `domain/policy/fetch_window.py`) and may carry `account_id`, which pins the task: see
        `claim_next_task`. Pinning is opt-in on purpose — the pool is faster and safer than any one
        account, and an unpinned task is the right default for somebody who just wants the messages.
        `limit` is still taken separately and still wins, so every existing caller keeps its
        meaning; a window passed in `params` supplies the rest.
        `origin` defaults to ANALYST_REQUEST, which is right for the caller this was written for:
        somebody is on a page waiting. It is a parameter because a *bulk* re-fetch is a different
        claim. `crawl_origin` is inherited by everything the read discovers, minus `ORIGIN_DECAY`,
        so a thousand channels re-read at 30 would queue their discoveries at 27 -- ahead of every
        one of the 6,615 pending resolves sitting at 10. The re-fetch would finish and leave the
        frontier reordered behind it, which is not something a bulk job should decide. Queued at
        DISCOVERED the fetches still run first (FETCH_HISTORY outranks RESOLVE at equal origin)
        and their discoveries land at 7, below the existing queue rather than in front of it.
        Returns the new task_id, or None when one is already in flight.
        """
        ensure_task_params(self._conn)
        ensure_task_origin(self._conn)
        if self.open_fetch_task(channel_id):
            return None
        stored = dict(params or {})
        stored.update({
            "requested_by": requested_by,
            "requested_at": datetime.datetime.now().isoformat(timespec="seconds"),
        })
        # `None` means read the whole history, and it is carried by `params["all"]` rather than by
        # a null here. Writing `"limit": null` would be read back by
        # `params.get("limit") or default` as "no limit given" and silently become the config
        # default, so a request for a hundred thousand messages would quietly read three hundred.
        if limit is not None:
            stored["limit"] = int(limit)
        with self._conn.cursor() as cur:
            cur.execute(
                # ANALYST_REQUEST — the top tier. Someone is on the Investigation page waiting for
                # this specific channel, which is a stronger claim on the next API call than any
                # amount of queued discovery, and stronger than a seed nominated for later.
                """INSERT INTO crawl_tasks (channel_id, task_type, priority, origin, params)
               VALUES (%s, 'FETCH_HISTORY', %s, %s, %s) RETURNING task_id""",
                (channel_id, priority,
                 int(frontier.ANALYST_REQUEST if origin is None else origin), Json(stored)))
            return cur.fetchone()[0]
    def claim_specific_task(self, task_id, account_id):
        """Claims ONE named task for this account, enforcing the same access gate as
        claim_next_task.
        Used by the one-shot worker an analyst triggers from the Investigation page: that worker
        exists to run a single re-fetch, not to drain the queue. The capability check is repeated
        here rather than trusted from the UI — a private channel must still only be read by the
        account that actually joined it.
        The pinned-account gate is repeated here for the same reason. A one-shot is launched with a
        session name chosen in the browser, and the two choices are made in different places; if
        they disagree, the task must not run rather than run as the wrong account.
        """
        with self._conn.cursor() as cur:
            cur.execute(
                """
            UPDATE crawl_tasks t
            SET status = 'CLAIMED', assigned_to = %(account_id_str)s, started_at = NOW()
            FROM accounts a
            WHERE t.task_id = %(task_id)s
              AND t.status = 'PENDING'
              AND a.account_id = %(account_id)s
              AND (a.flood_until IS NULL OR a.flood_until < NOW())
              AND (t.params->>'account_id' IS NULL
                   OR t.params->>'account_id' = %(account_id_str)s)
              AND (
                  t.task_type NOT IN ('FETCH_HISTORY', 'JOIN_CHANNEL')
                  OR EXISTS (
                      SELECT 1 FROM channel_access ca
                      WHERE ca.channel_id = t.channel_id
                        AND ca.account_id = %(account_id)s
                        AND ((t.task_type = 'FETCH_HISTORY' AND ca.capability IN ('READABLE', 'MEMBER'))
                             OR (t.task_type = 'JOIN_CHANNEL' AND ca.capability = 'JOIN_REQUIRED'
                                 AND ca.join_blocked_reason IS NULL))
                  )
              )
            RETURNING t.task_id, t.channel_id, t.target_identifier, t.task_type, t.origin
            """,
                {"task_id": task_id, "account_id": account_id, "account_id_str": str(account_id)},
            )
            return cur.fetchone()
    def fail_task(self, task_id, retry=True, reason=None):
        """Record a failure. `reason` is one line saying why, for whoever reads the queue later.
        Written on both paths. A retryable failure goes back to PENDING and keeps its reason, so
        a task that has been bouncing off a flood wait for a day says so instead of sitting in the
        pending count looking like ordinary work.
        Truncated here rather than at the call sites — `str(exc)` on an unexpected error can be
        arbitrarily long, and the queue is not a log store. The journal keeps the traceback.
        """
        text = (reason or "").strip()[:TASK_ERROR_MAX] or None
        with self._conn.cursor() as cur:
            if retry:
                # Progress is dropped, the reason is kept. They answer different questions: the
                # reason is why this task is not done, which is still true and still worth reading,
                # while "1,400 of 3,000 messages" belonged to an attempt that has ended. Left in
                # place it would sit on a PENDING row looking like a job in flight, and the panel
                # would count up the age of a number nothing is going to advance.
                cur.execute(
                    """UPDATE crawl_tasks
                      SET status = 'PENDING', retry_count = retry_count + 1,
                          progress = NULL, progress_at = NULL,
                          last_error = COALESCE(%s, last_error),
                          last_error_at = CASE WHEN %s IS NULL THEN last_error_at
                                               ELSE NOW() END
                    WHERE task_id = %s""",
                    (text, text, task_id)
                )
            else:
                cur.execute(
                    """UPDATE crawl_tasks
                      SET status = 'FAILED', finished_at = NOW(),
                          last_error = COALESCE(%s, last_error), last_error_at = NOW()
                    WHERE task_id = %s""",
                    (text, task_id)
                )
    def release_claim(self, task_id, reason=""):
        """Return one CLAIMED task to PENDING immediately. Returns True if it was released.
        The deliberate counterpart to `release_abandoned_claims`, which waits out a six-hour lease
        because it cannot tell a dead worker from one sitting in a flood wait. Two callers *can*
        tell, and should not wait:
        - a worker shutting down, which knows its own claim is about to have nobody behind it;
        - the queue panel, when the account holding a claim has no worker running at all.
        `retry_count` is deliberately **not** bumped. That column answers "how many attempts did
        this take", and a clean hand-back is not a failed attempt -- counting it would make an
        operator restarting the console look like a task that keeps killing its worker, which is
        the signal `release_abandoned_claims` bumps the count to preserve.
        `last_error` carries the reason, because that column means "why this task is not done" and
        a row that went back to PENDING with no explanation is the silence this whole panel exists
        to end.
        """
        text = (reason or "").strip()[:TASK_ERROR_MAX] or None
        with self._conn.cursor() as cur:
            cur.execute(
                """UPDATE crawl_tasks
                  SET status = 'PENDING', assigned_to = NULL, started_at = NULL,
                      progress = NULL, progress_at = NULL,
                      last_error = %s, last_error_at = NOW()
                WHERE task_id = %s AND status = 'CLAIMED'""",
                (text, int(task_id)))
            return cur.rowcount > 0
    def open_resolve_task(self, identifier):
        """The in-flight RESOLVE_ENTITY task for this identifier, if any.
        `create_resolve_task_if_new` deliberately returns only whether it created work — the
        seeds page reports "queued" against exactly that, and widening it to "queued or already
        queued" would make a re-submission indistinguishable from a new one. But an analyst
        launching an investigation needs the task id either way, because that row is what the
        progress panel follows. So the id is fetched here rather than by changing what that
        function means.
        """
        identifier = (identifier or "").lstrip("@")
        if not identifier:
            return None
        ensure_task_params(self._conn)
        with self._conn.cursor(cursor_factory=DictCursor) as cur:
            cur.execute(
                """
            SELECT task_id, status, origin, priority, params, created_at
              FROM crawl_tasks
             WHERE task_type = 'RESOLVE_ENTITY'
               AND lower(target_identifier) = lower(%s)
               AND status IN ('PENDING', 'CLAIMED')
             ORDER BY task_id DESC LIMIT 1
            """,
                (identifier,),
            )
            row = cur.fetchone()
            return dict(row) if row else None
    def request_status_recheck(self, channel_id, requested_by=None):
        """Queues a liveness re-check for one channel. Returns the task id, or None if one is open.
        A separate task type rather than a re-used RESOLVE_ENTITY: `create_resolve_task_if_new`
        deliberately refuses any identifier that already resolves to a known channel, which is what
        stops the resolve→fetch loop, and a status check is precisely a re-resolve of something we
        already know. Reusing it would mean weakening that guard for every caller.
        ANALYST_REQUEST, so it goes to the front — someone is on the Investigation page waiting to
        find out whether this channel is still up, and that is a stronger claim on the next API
        call than any amount of queued discovery.
        """
        ensure_task_params(self._conn)
        ensure_task_origin(self._conn)
        with self._conn.cursor() as cur:
            cur.execute("""SELECT task_id FROM crawl_tasks
                        WHERE channel_id = %s AND task_type = 'RECHECK_STATUS'
                          AND status IN ('PENDING', 'CLAIMED') LIMIT 1""", (channel_id,))
            open_task = cur.fetchone()
            if open_task:
                return None
            cur.execute(
                """INSERT INTO crawl_tasks (channel_id, task_type, priority, origin, params)
               VALUES (%s, 'RECHECK_STATUS', 0, %s, %s) RETURNING task_id""",
                (channel_id, int(frontier.ANALYST_REQUEST),
                 Json({"requested_by": requested_by,
                       "requested_at": datetime.datetime.now().isoformat(timespec="seconds")})))
            return cur.fetchone()[0]
    def create_task(self, channel_id, task_type, target_identifier=None, priority=0,
                    origin=frontier.DISCOVERED, params=None):
        """Queues a task. `origin` says who asked and defaults to the crawl itself.
        Callers that are following up on earlier work must pass the *parent* task's origin —
        see `frontier.inherits`. A seed whose resolve is prioritised and whose fetch is not gets
        resolved quickly and then waits behind everything, which looks fixed and is not.
        `params` carries per-task options the handler needs and the scheduler does not. It is the
        other half of the same idea: a resolve queued by an analyst who asked for 3,000 messages
        from May must hand those instructions to the fetch it creates, or the request silently
        becomes an ordinary 300-message pass and nothing says it changed. Returns the new task id.
        """
        ensure_task_origin(self._conn)
        ensure_task_params(self._conn)
        with self._conn.cursor() as cur:
            cur.execute(
                """
            INSERT INTO crawl_tasks (channel_id, task_type, target_identifier, priority, origin,
                                     params)
            VALUES (%s, %s, %s, %s, %s, %s) RETURNING task_id
            """,
                (channel_id, task_type, target_identifier, priority, int(origin),
                 Json(params) if params else None)
            )
            return cur.fetchone()[0]
    def release_abandoned_claims(self, lease_seconds=None):
        """Return long-CLAIMED tasks to PENDING. Returns how many were released.
        A worker that dies never releases its claims, and a task stuck CLAIMED blocks its own
        replacement — `open_fetch_task` will not queue a channel that already has an open task, so
        the channel becomes permanently unfetchable. See `domain/policy/claims.py`.
        Called at the top of `claim_next_task`, so recovery needs no operator action and no cron:
        the next worker to ask for work performs it. `retry_count` is bumped so a task that
        repeatedly kills its worker is visible rather than cycling silently forever.
        """
        seconds = int(claims.LEASE_SECONDS if lease_seconds is None else lease_seconds)
        with self._conn.cursor() as cur:
            cur.execute(
                """UPDATE crawl_tasks
                  SET status = 'PENDING', assigned_to = NULL, started_at = NULL,
                      retry_count = COALESCE(retry_count, 0) + 1
                WHERE status = 'CLAIMED'
                  AND (started_at IS NULL OR started_at < NOW() - make_interval(secs => %s))""",
                (seconds,))
            return cur.rowcount
    def invite_checks_in_last_hour(self, account_id):
        """How many CheckChatInvite resolutions this account finished in the last 60 minutes.
        Counted separately from plain @username resolves so invite checks — the most ban-prone
        call, and the trigger of every multi-hour flood in the logs — can be paced on their own
        stricter budget (see config.INVITE_CHECKS_PER_HOUR)."""
        with self._conn.cursor() as cur:
            cur.execute(
                """
            SELECT count(*) FROM crawl_tasks t
            WHERE t.task_type = 'RESOLVE_ENTITY' AND t.assigned_to = %s
              AND t.finished_at > NOW() - INTERVAL '1 hour'
              AND EXISTS (SELECT 1 FROM observations o
                          WHERE o.identifier = t.target_identifier AND o.type = 'PRIVATE_INVITE')
            """,
                (str(account_id),),
            )
            return cur.fetchone()[0]
    def record_task_progress(self, task_id, payload):
        """Store where a task has got to. `payload` comes from `domain.policy.progress.report`.
        `progress_at` is set from the **database's** clock, not from the payload. The blob carries
        the worker's own `at` for the record, but staleness has to be measured against one clock or
        three workers on three boxes would each be judged against their own — and the whole reason
        to measure it is that the worker may be the thing that has stopped.
        Failures here are swallowed. Progress is a courtesy to somebody watching a page; a fetch
        that has read 2,000 messages must not lose them because the row saying so would not write.
        """
        try:
            with self._conn.cursor() as cur:
                cur.execute(
                    "UPDATE crawl_tasks SET progress = %s, progress_at = NOW() WHERE task_id = %s",
                    (Json(payload), task_id))
        except Exception as exc:  # noqa: BLE001 - see the docstring
            print(f"  [progress] task {task_id}: not recorded ({exc})")
    def channel_needs_fetch(self, channel_id):
        """True if the channel isn't already crawled and has no open FETCH_HISTORY task —
        used to avoid re-queueing forward sources we've already handled."""
        with self._conn.cursor() as cur:
            cur.execute("SELECT status FROM channels WHERE channel_id = %s", (channel_id,))
            row = cur.fetchone()
            if row and row[0] == "DONE":
                return False
            cur.execute(
                """
            SELECT 1 FROM crawl_tasks
            WHERE channel_id = %s AND task_type = 'FETCH_HISTORY'
              AND status IN ('PENDING', 'CLAIMED') LIMIT 1
            """,
                (channel_id,),
            )
            return cur.fetchone() is None
    def complete_task(self, task_id):
        """Mark the task done, and clear any reason left by an earlier attempt.
        Clearing matters: `last_error` means *why this task is not done*, so a DONE row carrying
        one would read as failed to anyone scanning the queue. How many attempts it took is a
        different question and `retry_count` keeps answering it.
        """
        with self._conn.cursor() as cur:
            cur.execute(
                """UPDATE crawl_tasks
                  SET status = 'DONE', finished_at = NOW(),
                      last_error = NULL, last_error_at = NULL
                WHERE task_id = %s""",
                (task_id,)
            )
    def channel_already_known(self, identifier):
        """The channel this identifier already resolves to, or None.

        The same three matches `create_resolve_task_if_new` refuses on -- primary username,
        alias, and an unambiguous observation -- so a caller can tell *why* a resolve was
        skipped. Without it "already known" and "nothing to do" are the same answer, and a
        complaint naming a channel the crawl had seen but never read queued nothing at all.

        Ambiguity is a miss, not a guess: the same `count = 1` guard, because an identifier
        mapping to two channels is a disagreement a resolve should settle.
        """
        identifier = (identifier or "").lstrip("@")
        if not identifier:
            return None
        with self._conn.cursor() as cur:
            cur.execute("SELECT channel_id FROM channels WHERE lower(username) = lower(%s) LIMIT 1",
                        (identifier,))
            row = cur.fetchone()
            if row:
                return row[0]
            cur.execute("SELECT channel_id FROM channel_aliases WHERE lower(alias) = lower(%s) LIMIT 1",
                        (identifier,))
            row = cur.fetchone()
            if row:
                return row[0]
            cur.execute("""
            SELECT resolved.channel_id FROM (
                SELECT channel_id FROM observations
                 WHERE lower(identifier) = lower(%s) AND channel_id IS NOT NULL
                 GROUP BY channel_id
            ) resolved
            JOIN channels c ON c.channel_id = resolved.channel_id
            HAVING count(*) = 1
            """, (identifier,))
            row = cur.fetchone()
            return row[0] if row else None

    def readable_by_any_account(self, channel_id):
        """Whether some account holds read access to this channel.

        The condition `claim_next_task` puts on a FETCH_HISTORY. An `access_hash` is issued
        per account, so a channel known only by id and title -- discovered from a forward
        header, never resolved by anyone -- has no row here, and a fetch queued for it can
        never be claimed by anybody. It waits PENDING with no assignment, no error and no
        reason, which is the failure worth spending a query to avoid.
        """
        with self._conn.cursor() as cur:
            cur.execute("""SELECT 1 FROM channel_access
                            WHERE channel_id = %s AND capability IN ('READABLE', 'MEMBER')
                            LIMIT 1""", (channel_id,))
            return cur.fetchone() is not None

    def never_crawled(self, channel_id):
        """Whether the channel exists and no crawl has read its messages."""
        with self._conn.cursor() as cur:
            cur.execute("SELECT last_crawled IS NULL FROM channels WHERE channel_id = %s",
                        (channel_id,))
            row = cur.fetchone()
        return bool(row and row[0])

    def open_fetch_task(self, channel_id):
        """The channel's in-flight FETCH_HISTORY task, if any. Used to stop an analyst queuing
        the same re-fetch twice while the first is still waiting for a worker."""
        ensure_task_params(self._conn)
        with self._conn.cursor(cursor_factory=DictCursor) as cur:
            cur.execute("""
            SELECT task_id, status, assigned_to, created_at, started_at, finished_at,
                   retry_count, params
            FROM crawl_tasks
            WHERE channel_id = %s AND task_type = 'FETCH_HISTORY'
              AND status IN ('PENDING', 'CLAIMED')
            ORDER BY task_id DESC LIMIT 1""", (channel_id,))
            row = cur.fetchone()
            return dict(row) if row else None
    def resolves_in_last_hour(self, account_id):
        """How many username resolutions this account has finished in the last 60 minutes
        (rolling window) — used to enforce the self-imposed resolve rate cap."""
        with self._conn.cursor() as cur:
            cur.execute(
                """
            SELECT count(*) FROM crawl_tasks
            WHERE task_type = 'RESOLVE_ENTITY' AND assigned_to = %s
              AND finished_at > NOW() - INTERVAL '1 hour'
            """,
                (str(account_id),),
            )
            return cur.fetchone()[0]
    def stop_requested(self, task_id):
        """Whether an analyst has asked this task to finish early since it was claimed.
        Checked from inside `fetch_history`'s read loop, at the same cadence as its progress
        report — a fresh read each time, because `params` was loaded once before the loop started
        and a stop request only ever arrives after that.
        """
        with self._conn.cursor() as cur:
            cur.execute("""SELECT params->>'stop_requested' FROM crawl_tasks
                        WHERE task_id = %s""", (task_id,))
            row = cur.fetchone()
        return bool(row and row[0] == "true")
    def open_status_task(self, channel_id):
        """The open RECHECK_STATUS task for this channel, or None — so a queued check reads as
        queued rather than as a button that did nothing."""
        with self._conn.cursor() as cur:
            cur.execute("""SELECT task_id, status FROM crawl_tasks
                        WHERE channel_id = %s AND task_type = 'RECHECK_STATUS'
                          AND status IN ('PENDING', 'CLAIMED')
                     ORDER BY task_id DESC LIMIT 1""", (channel_id,))
            row = cur.fetchone()
            return {"task_id": row[0], "status": row[1]} if row else None
    def block_task(self, task_id):
        with self._conn.cursor() as cur:
            cur.execute(
                "UPDATE crawl_tasks SET status = 'BLOCKED', finished_at = NOW() WHERE task_id = %s",
                (task_id,)
            )
    def get_task_params(self, task_id):
        """The params dict stored on a task ({} when absent)."""
        with self._conn.cursor() as cur:
            cur.execute("""SELECT params FROM crawl_tasks WHERE task_id = %s""", (task_id,))
            row = cur.fetchone()
        return (row[0] if row and row[0] else {}) or {}
    def has_pending_resolves(self):
        """True if resolve tasks are waiting (e.g. only held back by the hourly rate cap)."""
        with self._conn.cursor() as cur:
            cur.execute("SELECT 1 FROM crawl_tasks WHERE task_type = 'RESOLVE_ENTITY' AND status = 'PENDING' LIMIT 1")
            return cur.fetchone() is not None

    def schedule_new_targets(self):
        """Promote worthwhile unresolved references into RESOLVE_ENTITY tasks.

        Two halves, deliberately separated: this function *gathers facts and writes tasks*, and
        `crawler.domain.policy.frontier` *decides*. The decision half is unit-tested exhaustively
        with no database — see tests/test_frontier.py — because it governs how the crawl spends a
        rate-limited API budget, and it used to be unreachable except through Postgres.

        Returns the number of tasks created this tick.
        """
        expandable = frontier.expandable_classes(getattr(config, "EXPAND_MIN_RISK", 30))
        with self._conn.cursor() as cur:
            cur.execute(
                """
            WITH cand AS (
                SELECT o.identifier,
                       bool_or(o.type = 'PRIVATE_INVITE') AS is_invite,
                       count(DISTINCT o.from_channel) FILTER (WHERE o.from_channel IS NOT NULL) AS observers,
                       bool_or(o.from_channel IS NULL) AS is_seed,
                       -- `effective_classifier_result`, not `classifier_result`: an analyst
                       -- escalating a channel to High Risk is not adjusting a display value,
                       -- it is declaring that channel's references worth API budget. Reading
                       -- the classifier's column here meant the escalation changed nothing
                       -- the crawler did. See EFFECTIVE_RISK_DDL and domain/policy/risk.py.
                       bool_or(src.effective_classifier_result = ANY(%(expandable)s)) AS from_onniche,
                       -- The strongest claim any observing channel has. A reference named by
                       -- both a seed and an ordinary channel belongs to the seed's halo, so
                       -- this is a max, not a first or an average.
                       max(src.crawl_origin) AS source_origin
                FROM observations o
                LEFT JOIN channels src ON src.channel_id = o.from_channel
                WHERE o.type = ANY(%(types)s) AND o.channel_id IS NULL
                GROUP BY o.identifier
            ),
            linked AS (
                SELECT DISTINCT lower(ref_key) AS ident FROM edges WHERE edge_type = 'link'
            )
            SELECT c.identifier, c.is_invite, c.observers, (l.ident IS NOT NULL) AS has_link,
                   c.is_seed, c.from_onniche, c.source_origin
            FROM cand c
            LEFT JOIN linked l ON l.ident = lower(c.identifier)
            """,
                {"types": list(frontier.CRAWLABLE_OBS_TYPES), "expandable": expandable},
            )
            rows = cur.fetchall()

        # The niche gate used to be `WHERE c.is_seed OR c.from_onniche` above. It is now part of
        # the policy, so the query returns every candidate and `decide` drops the ones that may
        # not expand the crawl — one place where "should we crawl this" is answered instead of
        # two.
        #
        # That costs about 10ms per tick, measured on the `default` run: the query goes 51.9ms ->
        # 55.3ms returning 12201 rows instead of 2066 (the CTE does the same aggregation either
        # way; the WHERE only filtered its output), plus 6.3ms for the policy pass. Against a
        # crawl that sleeps 1.5-4.5s between API calls that is nothing, and it buys a single
        # authority for the gate. Please do not push the filter back into the SQL as an
        # "optimisation" — that is how the rule ends up in two places that drift.
        candidates = [
            frontier.Candidate(identifier=identifier, is_invite=bool(is_invite),
                               observers=observers or 0, has_link=bool(has_link),
                               is_seed=bool(is_seed), from_onniche=bool(from_onniche))
            for identifier, is_invite, observers, has_link, is_seed, from_onniche, _origin in rows
        ]
        # Provenance is a separate question from whether the reference is worth queueing, and it
        # takes a different input — the tier of the channels that named it, not the candidate's
        # own evidence. So `decide` still rules on the evidence and the origin is carried
        # alongside it; both rules live in the frontier policy.
        source_origins = {identifier: origin
                          for identifier, _i, _o, _h, _s, _f, origin in rows}

        created = 0
        for identifier, priority in frontier.decide(candidates,
                                                    self.backup_flagged_identifiers()):
            origin = frontier.inherited_origin(source_origins.get(identifier))
            if CrawlTaskRepository(self._conn).create_resolve_task_if_new(identifier, priority=priority, origin=origin):
                created += 1
        return created

    def is_identifier_settled(self, identifier):
        """True if `identifier` has reached a terminal state and must not be re-resolved.

        Settled means: it resolved to a known channel (username or alias), its observation now
        carries a channel_id, or it is on the skip-list. Anything else would be re-promoted by
        schedule_new_targets on the next tick, which is how the invite and bot resolve loops
        happened — see the loop-guard in worker.main."""
        identifier = (identifier or "").lstrip("@")
        if not identifier:
            return True
        with self._conn.cursor() as cur:
            cur.execute("SELECT 1 FROM channels WHERE lower(username) = lower(%s) LIMIT 1", (identifier,))
            if cur.fetchone():
                return True
            cur.execute("SELECT 1 FROM channel_aliases WHERE lower(alias) = lower(%s) LIMIT 1", (identifier,))
            if cur.fetchone():
                return True
            cur.execute("SELECT 1 FROM resolved_non_channels WHERE lower(identifier) = lower(%s) LIMIT 1", (identifier,))
            if cur.fetchone():
                return True
            cur.execute(
                "SELECT 1 FROM observations WHERE identifier = %s AND channel_id IS NOT NULL LIMIT 1",
                (identifier,))
            return cur.fetchone() is not None

    def backup_flagged_identifiers(self, min_confidence=0.6):
        """Lowercased identifiers claimed as a backup channel — the set schedule_new_targets
        promotes without waiting for corroboration."""
        ensure_channel_promotions(self._conn)
        with self._conn.cursor() as cur:
            cur.execute("""SELECT DISTINCT lower(ref_key) FROM channel_promotions
                       WHERE promo_kind = 'backup' AND confidence >= %s""",
                        (float(min_confidence),))
            return {r[0] for r in cur.fetchall()}
