"""Storage for the analyst-driven actions on the Investigation page.

Delegates to `CrawlTaskRepository` for the same reason `SeedRepository` does: `request_refetch` decides task
priority and deduplicates against an already-open fetch, and the suppression functions
carry the scoring consequences of hiding a domain. Reimplementing either to be tidy would
create a second version of a rule the crawler depends on.

What this adds is a connection the caller chose deliberately, and a home for the queries
when they are eventually lifted properly.
"""

from psycopg2.extras import DictCursor, Json

from crawler.adapters.persistence.postgres.crawl_task_repository import TASK_ERROR_MAX
from crawler.adapters.persistence.postgres import schema
from crawler.adapters.persistence.postgres.crawl_task_repository import CrawlTaskRepository
from crawler.adapters.persistence.postgres.seed_repository import SeedRepository


class InvestigationRepository:
    """Re-fetch requests and domain suppression for one run. Wraps one connection."""

    def __init__(self, conn):
        self._conn = conn

    def request_refetch(self, channel_id, limit, requested_by, params=None):
        """Queue a deeper fetch of one channel. Returns the task id, or None if one is
        already open for that channel — the caller reports the difference so a no-op does
        not look like a broken button.

        `params` carries the fetch window and, when the analyst named one, the account the
        task is pinned to. See `domain/policy/fetch_window.py`.
        """
        return CrawlTaskRepository(self._conn).request_refetch(channel_id, limit, requested_by,
                                     params=params)

    def open_fetch_task(self, channel_id):
        return CrawlTaskRepository(self._conn).open_fetch_task(channel_id)

    # ------------------------------------------------------------------ launching
    #: The columns every `find_channel` branch returns, so the three lookups cannot drift.
    _CHANNEL_COLUMNS = """
        c.channel_id, c.username, c.title, c.status, c.last_crawled,
        c.effective_risk_score AS risk_score,
        c.effective_classifier_result AS classifier_result
    """

    def find_channel(self, numeric_id=None, handle=None):
        """The channel this identifier names, or None. Aliases and past resolutions count.

        The alias half is what makes a launch against a *renamed* channel work. A handle
        copied out of a post from March may be the channel's third-most-recent name, and
        matching only `channels.username` would report it as never crawled — which would then
        spend a resolve confirming what is already on file.

        **`observations` is the same argument for an invite hash, and it costs far more.** A
        hash is neither a username nor an alias, so an invite always looked unknown and always
        queued a `RESOLVE_ENTITY` — which is `CheckChatInvite`, the most ban-prone call this
        system makes, capped at `INVITE_CHECKS_PER_HOUR` (5) against a 50/hour resolve budget.
        But the worker records what an invite opened: `observations.channel_id` is written when
        the resolve succeeds. Measured on the live queue: 633 pending resolves are invite
        hashes and 20 pending resolves target something already mapped to a known channel,
        including one an analyst was waiting on — task 14831, `VFren2eO5T41MzE1`, already on
        file as "Prime Book ( primebook.win )", already DONE. Spending the scarcest call in the
        system to learn a channel id that is already stored is the worst available use of it.

        **Only an unambiguous mapping is trusted.** An identifier can appear in `observations`
        against more than one channel — 1,073 of them do, across the corpus — and picking one
        arbitrarily would attach a fetch to the wrong channel, which is a far worse failure
        than spending a resolve. Where the history disagrees with itself, asking Telegram is
        the right answer and the resolve still happens.
        """
        with self._conn.cursor(cursor_factory=DictCursor) as cur:
            if numeric_id is not None:
                cur.execute(f"""
                    SELECT {self._CHANNEL_COLUMNS} FROM channels c
                     WHERE c.channel_id = %s""", (numeric_id,))
                row = cur.fetchone()
                return dict(row, matched_by="id") if row else None
            if not handle:
                return None

            name = handle.lstrip("@")
            cur.execute(f"""
                SELECT {self._CHANNEL_COLUMNS} FROM channels c
                 WHERE lower(c.username) = lower(%(h)s)
                    OR EXISTS (SELECT 1 FROM channel_aliases a
                                WHERE a.channel_id = c.channel_id
                                  AND lower(a.alias) = lower(%(h)s))
                 ORDER BY (lower(c.username) = lower(%(h)s)) DESC
                 LIMIT 1""", {"h": name})
            row = cur.fetchone()
            if row:
                # How it matched, so a caller can treat the paths differently. A username or
                # alias match means an account has resolved this channel at some point and the
                # usual assumptions hold; an observation match may not, and `launch` has to
                # care -- see `_has_a_reader`.
                return dict(row, matched_by="name")

            # Nothing is named this. Has it ever been *resolved* to something? One row only:
            # `HAVING count(DISTINCT channel_id) = 1` is the ambiguity guard, and it is the
            # difference between reusing a fact and guessing.
            cur.execute(f"""
                WITH resolved AS (
                    SELECT channel_id FROM observations
                     WHERE lower(identifier) = lower(%(h)s) AND channel_id IS NOT NULL
                     GROUP BY channel_id
                )
                SELECT {self._CHANNEL_COLUMNS} FROM channels c
                 JOIN resolved r ON r.channel_id = c.channel_id
                 WHERE (SELECT count(*) FROM resolved) = 1""", {"h": name})
            row = cur.fetchone()
            return dict(row, matched_by="observation") if row else None

    def is_invite(self, identifier):
        """Whether this target is a private invite, and so needs the stricter budget.

        The same test `claim_next_task` and `CrawlTaskRepository.invite_checks_in_last_hour` use — the
        recorded `PRIVATE_INVITE` observation — rather than a guess from the string, because a
        16-character invite hash is sixteen alphanumerics starting with a letter and reads as
        an ordinary username. Guessing here would mean the panel explaining a budget that is
        not the one holding the task.
        """
        if not identifier:
            return False
        with self._conn.cursor() as cur:
            cur.execute("""
                SELECT EXISTS (SELECT 1 FROM observations
                                WHERE identifier = %s AND type = 'PRIVATE_INVITE')""",
                        (identifier,))
            return bool(cur.fetchone()[0])

    def queue_resolve(self, target, origin, params=None):
        """Queue a RESOLVE_ENTITY for a target nobody has resolved yet.

        **Delegates to `SeedRepository.queue`, which is the one way a human-chosen target
        enters the queue.** A seed and an analyst's launch are the same operation at two
        different tiers: record what kind of thing this identifier is, then queue the resolve
        if it is new. They differ in `origin` and in whether a fetch window rides along, and in
        nothing else.

        This method briefly did it itself, calling `create_resolve_task_if_new` directly, and
        the copy was one line short — it omitted the `upsert_observation`. That one line is
        what tells `worker.resolve_is_invite` whether a target is an invite hash or a public
        handle; without it the worker guesses from the string shape, and a sixteen-character
        invite hash reads as a perfectly ordinary username. A real analyst request died on
        `No user has "iulh62a9wfjknzjl" as username` on 2026-08-11. Two copies of a rule, one
        line apart, and the newer one took the shortcut. Hence: no copy.

        Returns `(task_id, created)`. The id comes back either way — an analyst whose target
        was already queued still needs the row to watch, and telling them "already known" with
        nothing to follow is the same dead end the seeds registry was built to close.
        """
        created = SeedRepository(self._conn).queue(target, origin=int(origin), params=params)
        open_task = CrawlTaskRepository(self._conn).open_resolve_task(target.identifier)
        return (open_task or {}).get("task_id"), created

    def set_task_params(self, task_id, params):
        """Replace a PENDING task's params. Used to move a pin, or to clear one.

        `status = 'PENDING'` is in the WHERE clause, not just checked beforehand: a worker can
        claim the row between the use case reading it and this writing, and rewriting the
        params of a task that has already started would change the job under the process
        running it. Returns whether anything was updated, so a caller can tell "moved" from
        "somebody claimed it while you were deciding".
        """
        with self._conn.cursor() as cur:
            cur.execute("""
                UPDATE crawl_tasks SET params = %s
                 WHERE task_id = %s AND status = 'PENDING'""",
                        (Json(params), int(task_id)))
            return cur.rowcount > 0

    def cancel_task(self, task_id, note):
        """Withdraw a PENDING task, keeping the row and recording why.

        CANCELLED rather than deleted, and `last_error` carries the note: that column means
        "why this task is not done", which is exactly what a withdrawal is. A deleted row
        cannot say it was withdrawn — it reads as work nobody ever asked for, which is the
        opposite of the truth and unrecoverable.

        Same `status = 'PENDING'` race guard as `set_task_params`.
        """
        with self._conn.cursor() as cur:
            cur.execute("""
                UPDATE crawl_tasks
                   SET status = 'CANCELLED', last_error = %s, last_error_at = NOW(),
                       finished_at = NOW()
                 WHERE task_id = %s AND status = 'PENDING'""",
                        (str(note)[:TASK_ERROR_MAX], int(task_id)))
            return cur.rowcount > 0

    def request_stop(self, task_id, requested_by):
        """Ask a running FETCH_HISTORY task to finish early, on its next progress check.

        Merged into `params`, not written elsewhere: the row is CLAIMED and a worker owns it,
        so this can only add a flag beside what the worker put there, never replace it. Scoped
        to FETCH_HISTORY because it is the only task type with a read loop long enough to check
        one — a resolve or a join is one API call, over before a flag could be seen.

        Returns whether anything was updated, so the caller can tell "the worker will see this"
        from "there was nothing to stop" (already finished, or never CLAIMED to begin with).
        """
        with self._conn.cursor() as cur:
            cur.execute("""
                UPDATE crawl_tasks
                   SET params = COALESCE(params, '{}'::jsonb)
                                || jsonb_build_object('stop_requested', true,
                                                       'stop_requested_by', %s,
                                                       'stop_requested_at', NOW()::text)
                 WHERE task_id = %s AND status = 'CLAIMED' AND task_type = 'FETCH_HISTORY'""",
                        (requested_by, int(task_id)))
            return cur.rowcount > 0

    def adopt_task(self, task_id, *, launch_id, requested_by):
        """Record that a person is now waiting on a task the crawl created. Returns True if so.

        A launch that lands on an already-open fetch does not queue a duplicate — it hands the
        analyst that task's id instead. When the open task is the crawl's own, it carries no
        `requested_by` and no `launch`, so the two panels that exist to follow a job both hide
        it: the queue filters on `params ? 'requested_by'`, and progress follows the `launch`
        id. The analyst is pointed at a row and then cannot see it anywhere, which is
        indistinguishable from their request having vanished. 4,476 crawl-created fetches carry
        NULL params, so any launch reaching one lands here.

        Stamping those two keys is not a workaround — somebody *is* now waiting on it, which is
        exactly what the fields mean.

        **Merged, not replaced**, and that matters twice. The row is usually CLAIMED and a
        worker owns that blob, so a whole-object write could clobber what it is recording; and
        `params` is frequently NULL, which `||` handles via the COALESCE while a naive update
        would have to special-case. `origin` is deliberately untouched: the task is already
        claimed so re-tiering it changes no scheduling, and it would misreport how the target
        was discovered.
        """
        with self._conn.cursor() as cur:
            cur.execute("""
                UPDATE crawl_tasks
                   SET params = COALESCE(params, '{}'::jsonb)
                                || jsonb_build_object('launch', %s, 'requested_by', %s)
                 WHERE task_id = %s AND status IN ('PENDING', 'CLAIMED')""",
                        (str(launch_id), requested_by, int(task_id)))
            return cur.rowcount > 0

    def release_claim(self, task_id, note):
        """Hand a CLAIMED task back to the queue. See `CrawlTaskRepository.release_claim` for why the retry
        count is deliberately not bumped."""
        return CrawlTaskRepository(self._conn).release_claim(task_id, reason=note)

    def pending_tasks(self, limit=60, human_only=True):
        """The queue as a person needs to read it: what is waiting, for whom, on which crawler.

        **Human-requested only, by default.** The crawl's own backlog is 3,434 rows and nobody
        is waiting on any of them; mixing them in would bury the handful somebody actually
        pressed a button for, which is the only part of the queue a person can act on. The
        Control Center is where the whole queue belongs.

        `params ? 'requested_by'` and not `NOT (params ? ...)` for the inverse: those rows have
        a NULL `params`, and `NOT (NULL ? 'k')` is NULL rather than true, so the negation
        silently matches nothing. Caught while counting — the inverse read 0 against 3,434 rows
        that plainly exist.

        Ordered the way the claim query orders, so the row near the top is near the top for the
        same reason a worker would take it next.
        """
        schema.ensure_task_params(self._conn)
        where = ["status IN ('PENDING', 'CLAIMED')"]
        if human_only:
            where.append("params ? 'requested_by'")
        with self._conn.cursor(cursor_factory=DictCursor) as cur:
            cur.execute(f"""
                SELECT task_id, task_type, status, channel_id, target_identifier,
                       origin, priority, created_at, started_at, params, progress, progress_at,
                       assigned_to, last_error
                  FROM crawl_tasks
                 WHERE {' AND '.join(where)}
                 ORDER BY origin DESC,
                          (CASE task_type WHEN 'FETCH_HISTORY'  THEN 100
                                          WHEN 'RECHECK_STATUS' THEN 75
                                          WHEN 'JOIN_CHANNEL'   THEN 50 ELSE 10 END) DESC,
                          task_id
                 LIMIT %s""", (int(limit),))
            return [dict(r) for r in cur.fetchall()]

    def settled_as(self, identifier):
        """The skip-list row for this identifier, or None.

        `resolved_non_channels` is the crawl's memory of "do not spend another resolve on
        this", and it is deliberately terminal — which makes it the one place a wrong entry
        lasts forever. The launch panel reads it so it can say *which* terminal state applies
        rather than guessing between two of them.
        """
        with self._conn.cursor(cursor_factory=DictCursor) as cur:
            cur.execute("SELECT identifier, kind, first_seen FROM resolved_non_channels "
                        "WHERE lower(identifier) = lower(%s)", ((identifier or "").lstrip("@"),))
            row = cur.fetchone()
            return dict(row) if row else None

    def clear_settled(self, identifier):
        """Forget that an identifier was skip-listed. Returns how many rows went.

        The way back from a terminal decision, and there was none before. A `dead` entry
        written by one bad resolve made a live channel permanently unreachable from the
        console — no page could queue it and no page could say why.

        Deliberately not something the crawl can do. Only `launch_investigation` calls this,
        with an analyst's explicit second press behind it, and it is audited with the kind that
        was cleared. The scheduler must keep treating the skip-list as final, because the
        endless CheckChatInvite loop it was built to stop is what caused every multi-hour flood
        wait in the logs.
        """
        with self._conn.cursor() as cur:
            cur.execute("DELETE FROM resolved_non_channels WHERE lower(identifier) = lower(%s)",
                        ((identifier or "").lstrip("@"),))
            return cur.rowcount

    def message_id_range(self, channel_id):
        """`(oldest, newest)` stored message id for a channel, or `(None, None)`.

        The launch panel offers "continue past the oldest message we hold", which is how a
        channel deeper than `MAX_REFETCH_MESSAGES` gets read in deliberate passes instead of
        one unbounded pull. That control needs a real id, not an estimate.
        """
        with self._conn.cursor() as cur:
            cur.execute("SELECT MIN(message_id), MAX(message_id) FROM message_evidence "
                        "WHERE channel_id = %s", (channel_id,))
            row = cur.fetchone()
        return (row[0], row[1]) if row else (None, None)

    # ------------------------------------------------------------------ progress
    def task(self, task_id):
        """One queue row, with everything the progress panel reads. None when it is gone."""
        schema.ensure_task_params(self._conn)
        schema.ensure_task_error(self._conn)
        schema.ensure_task_progress(self._conn)
        with self._conn.cursor(cursor_factory=DictCursor) as cur:
            cur.execute("""
                SELECT task_id, channel_id, target_identifier, task_type, status, origin,
                       priority, assigned_to, params, progress, progress_at,
                       last_error, last_error_at, retry_count,
                       created_at, started_at, finished_at
                  FROM crawl_tasks WHERE task_id = %s""", (task_id,))
            row = cur.fetchone()
            return dict(row) if row else None

    def unfinished_launches(self, requested_by=None, limit=5):
        """Launches that are still going, newest first. One row per launch.

        **A browser reload starts a new client session**, so anything kept only in
        `st.session_state` is gone — and the job it was following is still running, invisibly.
        That is the worst version of this page's failure mode: the work continues, the queue
        knows all about it, and the person who started it is told nothing. The URL carries the
        launch id so a reload keeps watching, and this is the fallback for a new tab, another
        browser, or a link that was never copied.

        Scoped to one analyst by default. Their own unfinished work is the thing they came back
        for; everybody else's is the Control Center's job to show.
        """
        schema.ensure_task_params(self._conn)
        schema.ensure_task_progress(self._conn)
        clauses = ["params ? 'launch'", "status IN ('PENDING', 'CLAIMED')"]
        args = {"limit": max(1, int(limit))}
        if requested_by:
            clauses.append("params->>'requested_by' = %(who)s")
            args["who"] = requested_by
        with self._conn.cursor(cursor_factory=DictCursor) as cur:
            cur.execute(f"""
                SELECT DISTINCT ON (params->>'launch')
                       params->>'launch' AS launch_id, task_id, task_type, status,
                       channel_id, target_identifier, params, progress, progress_at,
                       created_at
                  FROM crawl_tasks
                 WHERE {' AND '.join(clauses)}
                 ORDER BY params->>'launch', task_id DESC
                 LIMIT %(limit)s""", args)
            return [dict(r) for r in cur.fetchall()]

    def chain(self, launch_id):
        """Every task belonging to one launch, oldest first.

        A launch against an unknown handle is one row that becomes two or three: resolve, then
        possibly join, then fetch. Following only the row the button returned would show the
        job as finished the moment the resolve completed — which is the moment before the
        actual work starts.

        Matched on the **launch id the tasks carry**, not on the channel. A resolve has no
        channel id at all (that is what it exists to learn), so a channel join would find
        nothing until the step it is meant to be following had already happened. The id is
        stamped by `launch_investigation` and copied hop to hop by `worker.followup_params`.
        """
        if not launch_id:
            return []
        schema.ensure_task_params(self._conn)
        schema.ensure_task_error(self._conn)
        schema.ensure_task_progress(self._conn)
        with self._conn.cursor(cursor_factory=DictCursor) as cur:
            cur.execute("""
                SELECT task_id, channel_id, target_identifier, task_type, status, origin,
                       assigned_to, params, progress, progress_at,
                       last_error, last_error_at, retry_count,
                       created_at, started_at, finished_at
                  FROM crawl_tasks
                 WHERE params->>'launch' = %s
                 ORDER BY task_id""", (str(launch_id),))
            return [dict(r) for r in cur.fetchall()]

    # ------------------------------------------------------------------ liveness
    def channel_status(self, channel_id):
        """The columns `bans.status` needs, or None when the channel is unknown."""
        schema.ensure_status_check(self._conn)
        with self._conn.cursor(cursor_factory=DictCursor) as cur:
            cur.execute("""
                SELECT channel_id, username, status, last_crawled,
                       restricted, restriction_reason,
                       status_state, status_checked_at, status_checked_by
                  FROM channels WHERE channel_id = %s""", (channel_id,))
            row = cur.fetchone()
            return dict(row) if row else None

    def request_status_recheck(self, channel_id, requested_by):
        """Queue a liveness check. Returns the task id, or None if one is already open."""
        return CrawlTaskRepository(self._conn).request_status_recheck(channel_id, requested_by)

    def open_status_task(self, channel_id):
        return CrawlTaskRepository(self._conn).open_status_task(channel_id)

    def suppress_domains(self, domains, reason=None, by=None):
        """Hides domains from the website views for everyone on this run. Returns rows added."""
        schema.ensure_domain_suppressions(self._conn)
        added = 0
        with self._conn.cursor() as cur:
            for d in {(x or "").lower().strip() for x in domains if x}:
                cur.execute(
                    """INSERT INTO domain_suppressions (domain, reason, suppressed_by)
                   VALUES (%s, %s, %s) ON CONFLICT (domain) DO NOTHING""",
                    (d, reason, by))
                added += cur.rowcount
        return added

    def unsuppress_domains(self, domains):
        """Puts domains back in the website views. Returns rows removed."""
        schema.ensure_domain_suppressions(self._conn)
        targets = [(x or "").lower().strip() for x in domains if x]
        if not targets:
            return 0
        with self._conn.cursor() as cur:
            cur.execute("DELETE FROM domain_suppressions WHERE domain = ANY(%s)", (targets,))
            return cur.rowcount

    def domain_suppressions(self):
        """`{domain: row}` for every domain an analyst has hidden.

        The reader half of the two writers above. It sat apart from them for a while,
        which is how a repository ends up able to change a thing it cannot read back.
        """
        schema.ensure_domain_suppressions(self._conn)
        with self._conn.cursor(cursor_factory=DictCursor) as cur:
            cur.execute("SELECT * FROM domain_suppressions ORDER BY domain")
            return {r["domain"]: dict(r) for r in cur.fetchall()}

    def queue_pressure(self):
        """What every account has waiting, so an analyst can pick one that is free.

        `unfinished_launches` deliberately shows an analyst only their own work — that is what
        somebody returning to the page came back for. This is the opposite scoping and exists
        for a different decision: **which crawler should I run this on.**

        A pin is exclusive. `claim_next_task` and `claim_specific_task` both gate on
        `params.account_id`, so a task pinned to a busy account waits behind everything else
        pinned to it, however idle the other crawlers are — and nothing on the page said so.
        An analyst could sit watching a queued job with no way to know that naming a different
        account would have started it immediately.

        Grouped by the pinned account with `NULL` meaning the shared pool, which is not a
        formatting detail: an unpinned task is claimable by any account holding read access,
        so pool depth and per-account depth answer different questions and must not be summed.

        `requested_by` is carried because "12 waiting, all asha's bulk run" and "12 waiting from
        six people" are different situations for someone deciding whether to queue a thirteenth.
        """
        schema.ensure_task_params(self._conn)
        with self._conn.cursor(cursor_factory=DictCursor) as cur:
            cur.execute("""
                SELECT params->>'account_id'                                   AS account_id,
                       max(params->>'account_label')                           AS label,
                       count(*) FILTER (WHERE status = 'PENDING')              AS pending,
                       count(*) FILTER (WHERE status = 'CLAIMED')              AS running,
                       -- Work a person is waiting on, as opposed to the crawl's own backlog.
                       -- The pool holds thousands of DISCOVERED tasks; those are not what
                       -- somebody deciding where to queue a request needs to weigh.
                       count(*) FILTER (WHERE status = 'PENDING'
                                          AND params ? 'requested_by')         AS pending_human,
                       min(created_at) FILTER (WHERE status = 'PENDING')       AS waiting_since,
                       array_remove(array_agg(DISTINCT params->>'requested_by'), NULL)
                                                                               AS requesters
                  FROM crawl_tasks
                 WHERE status IN ('PENDING', 'CLAIMED')
                 GROUP BY params->>'account_id'
                 ORDER BY pending DESC""")
            return [dict(r) for r in cur.fetchall()]

    # ------------------------------------------------------------------ fetch history
    def recent_fetch_tasks(self, channel_id, limit=5):
        """This channel's most recent FETCH_HISTORY tasks, newest first.

        Beside `request_refetch` and `open_fetch_task` because it answers the question those
        two raise: the button says a fetch is already queued, and this says what happened to
        the last few.
        """
        schema.ensure_task_params(self._conn)
        with self._conn.cursor(cursor_factory=DictCursor) as cur:
            cur.execute("""
                SELECT task_id, status, assigned_to, created_at, started_at, finished_at,
                       retry_count, params
                FROM crawl_tasks
                WHERE channel_id = %s AND task_type = 'FETCH_HISTORY'
                ORDER BY task_id DESC LIMIT %s""", (channel_id, limit))
            return [dict(r) for r in cur.fetchall()]

    # ------------------------------------------------------------------ backup claims
    def promotions(self, channel_id, idents=()):
        """`(outbound, inbound)` backup claims for one channel.

        outbound = channels this one advertises as its backup.
        inbound  = channels advertising THIS one as their backup, which is the half that
        matters: it is how you find out that a channel is somebody's declared successor
        before the ban that makes it live.

        `idents` carries the channel's own handles and aliases, because a claim is recorded
        against a raw `ref_key` before anything resolves it to a channel id.
        """
        schema.ensure_channel_promotions(self._conn)
        with self._conn.cursor(cursor_factory=DictCursor) as cur:
            cur.execute("""
                SELECT p.*, c.channel_id AS tgt_id, c.username AS tgt_username,
                       c.title AS tgt_title,
                       c.effective_risk_score AS tgt_risk,
                       c.effective_classifier_result AS tgt_result,
                       c.status AS tgt_status
                FROM channel_promotions p
                LEFT JOIN channels c ON c.channel_id = p.to_channel_id
                WHERE p.from_channel_id = %s
                ORDER BY p.confidence DESC, p.message_id DESC""", (channel_id,))
            outbound = [dict(r) for r in cur.fetchall()]

            cur.execute("""
                SELECT p.*, c.username AS src_username, c.title AS src_title,
                       c.effective_risk_score AS src_risk,
                       c.effective_classifier_result AS src_result
                FROM channel_promotions p
                LEFT JOIN channels c ON c.channel_id = p.from_channel_id
                WHERE p.to_channel_id = %s OR lower(p.ref_key) = ANY(%s)
                ORDER BY p.confidence DESC, p.message_id DESC""",
                (channel_id, [i.lower() for i in idents]))
            inbound = [dict(r) for r in cur.fetchall()]
        return outbound, inbound

    # ------------------------------------------------------------------ manual risk
    def channel_risk(self, channel_id):
        """The columns `risk.effective` needs, or None when the channel is unknown."""
        schema.ensure_manual_risk(self._conn)
        with self._conn.cursor(cursor_factory=DictCursor) as cur:
            cur.execute("""
                SELECT risk_score, classifier_result,
                       manual_risk_score, manual_classifier_result,
                       manual_risk_reason, manual_risk_by, manual_risk_at
                  FROM channels WHERE channel_id = %s""", (channel_id,))
            row = cur.fetchone()
            return dict(row) if row else None

    def set_manual_risk(self, channel_id, classification, score, reason, username):
        """Store an analyst's verdict. Never touches the classifier's own columns."""
        schema.ensure_manual_risk(self._conn)
        with self._conn.cursor() as cur:
            cur.execute("""
                UPDATE channels
                   SET manual_classifier_result = %s,
                       manual_risk_score = %s,
                       manual_risk_reason = %s,
                       manual_risk_by = %s,
                       manual_risk_at = NOW(),
                       updated_at = NOW()
                 WHERE channel_id = %s""",
                        (classification, score, reason, username, channel_id))

    def promote_references(self, channel_id, origin):
        """Lift this channel's references to the front of the queue. Costs no API calls."""
        return CrawlTaskRepository(self._conn).promote_channel_references(channel_id, origin)

    def clear_manual_risk(self, channel_id):
        """Drop the override so the classifier's value applies again."""
        schema.ensure_manual_risk(self._conn)
        with self._conn.cursor() as cur:
            cur.execute("""
                UPDATE channels
                   SET manual_classifier_result = NULL, manual_risk_score = NULL,
                       manual_risk_reason = NULL, manual_risk_by = NULL,
                       manual_risk_at = NULL, updated_at = NOW()
                 WHERE channel_id = %s""", (channel_id,))
