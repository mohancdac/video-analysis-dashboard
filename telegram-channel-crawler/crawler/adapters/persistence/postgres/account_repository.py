"""Telegram crawler accounts (the phone numbers), not the analysts who sign in.

Two different things are called "account" in this project and it is worth keeping straight:
`registry.analysts` is people, this is the pool of Telegram identities the workers crawl
with. They are per-run, because `access_hash` is per-account *and* per-dataset.

Replaces a run-less function that opened its own connection.
"""

from psycopg2.extras import DictCursor



#: Connections this process has already checked. Keyed by `id(conn)`, and marked only *after*
#: the statement runs so a failure leaves the guard armed.
_HIDDEN_AT_ENSURED = set()


def _ensure_hidden_at(conn):
    """Add `accounts.hidden_at` if this schema predates it.

    `MIGRATIONS` carries the same statement, but only a worker calls `init_db`, and a worker
    part-way through a large fetch may not restart for hours. The console has to be able to
    hide an account before then.
    """
    if (id(conn), "hidden_at") in _HIDDEN_AT_ENSURED:
        return
    with conn.cursor() as cur:
        cur.execute("ALTER TABLE accounts ADD COLUMN IF NOT EXISTS hidden_at TIMESTAMP")
    _HIDDEN_AT_ENSURED.add((id(conn), "hidden_at"))


class AccountRepository:
    """The crawler-account roster. Wraps one connection; does not own it."""

    def __init__(self, conn):
        self._conn = conn

    def hide(self, session_file):
        """Take an account off the console's list, keeping everything it owns.

        **Nothing is deleted, and that is the point.** The row owns this account's
        `channel_access` entries: of the 1,777 channels `vedant_session` can address, 1,622
        are addressable by no other account at all (measured 2026-09-02). A delete would take
        those with it and there is no way back short of re-resolving every one from a live
        session — so "remove" hides the row and stops the account taking work, and signing the
        account in again puts it back exactly as it was.

        Returns True if a row changed.
        """
        return self._flag(session_file, hidden=True, is_active=False)

    def restore(self, session_file):
        """Put a hidden account back on the list and into use.

        Called when the account signs in again. That is what makes hiding safe to do on a
        hunch: the undo is signing in, which is the same thing somebody would do anyway to
        start using the account.
        """
        return self._flag(session_file, hidden=False, is_active=True)

    def _flag(self, session_file, *, hidden, is_active):
        _ensure_hidden_at(self._conn)
        stem, suffixed = self._spellings(session_file)
        with self._conn.cursor() as cur:
            cur.execute(
                """
                UPDATE accounts
                   SET hidden_at = CASE WHEN %(hidden)s THEN NOW() ELSE NULL END,
                       is_active = %(is_active)s
                 WHERE session_file IN (%(stem)s, %(suffixed)s)
                   AND ((hidden_at IS NOT NULL) IS DISTINCT FROM %(hidden)s
                        OR is_active IS DISTINCT FROM %(is_active)s)
                """,
                {"hidden": hidden, "is_active": is_active, "stem": stem,
                 "suffixed": suffixed},
            )
            return cur.rowcount > 0

    def hidden(self):
        """Session names currently off the list. Read so the console can leave them out."""
        _ensure_hidden_at(self._conn)
        with self._conn.cursor() as cur:
            cur.execute("SELECT session_file FROM accounts WHERE hidden_at IS NOT NULL")
            return {str(r[0]).removesuffix(".session") for r in cur.fetchall()}

    @staticmethod
    def _spellings(session_file):
        """Both ways the two rosters spell a session: `accounts.json` stores the bare stem,
        the database column holds whatever was written when the account was first seen."""
        stem = str(session_file or "").removesuffix(".session")
        return stem, f"{stem}.session"

    def set_active(self, session_file, is_active):
        """Take an account out of use, or put it back. Returns True if a row changed.

        **Deliberately not a DELETE.** The row owns this account's `channel_access` entries,
        and an `access_hash` is issued per account: of the 1,777 channels `vedant_session`
        holds access to, 1,622 are addressable by no other account at all (measured
        2026-09-02). Deleting the row would take that access with it, and there is no way
        back short of re-resolving every one of them from a live session. Inactive is the
        strongest reversible answer to "do not use this one", and `waiting.blockers_for`
        already reads it as a reason a task will not be claimed.

        Matched with and without the `.session` suffix because the two rosters spell it both
        ways: `accounts.json` stores the bare stem, the database column holds whatever was
        written when the account was first seen.
        """
        stem, suffixed = self._spellings(session_file)
        with self._conn.cursor() as cur:
            cur.execute(
                """
                UPDATE accounts SET is_active = %s
                 WHERE session_file IN (%s, %s) AND is_active IS DISTINCT FROM %s
                """,
                (is_active, stem, suffixed, is_active),
            )
            return cur.rowcount > 0

    def knows(self, session_file):
        """Whether the database holds an account for this session, active or not."""
        stem, suffixed = self._spellings(session_file)
        with self._conn.cursor() as cur:
            cur.execute("SELECT 1 FROM accounts WHERE session_file IN (%s, %s) LIMIT 1",
                        (stem, suffixed))
            return cur.fetchone() is not None

    def health(self):
        """Per-account state for the Control Center: activity, join counts, flood status."""
        with self._conn.cursor(cursor_factory=DictCursor) as cur:
            cur.execute(
                """
                SELECT name, session_file, status, last_activity,
                       joins_today, joins_hour, flood_until, is_active
                FROM accounts
                ORDER BY name
                """
            )
            return [dict(r) for r in cur.fetchall()]

    def roster(self):
        """Every crawler account, with the id a task is pinned by and the budget it has left.

        `health()` answers "how are the accounts doing" and deliberately omits `account_id`,
        which is meaningless in that table. Pinning a task needs exactly that id, so this is a
        second, narrower read rather than a column bolted onto the first.

        Inactive accounts are included and flagged. An account that cannot take work is still
        the answer to "why can I not choose this one", and leaving it out of the list turns
        that into a question with no answer on the page.

        **`resolves_used` is the column that stops a silent stall.** `claim_next_task` computes
        `allow_resolve = used < cap` and drops every RESOLVE_ENTITY from the query when it is
        false, so an account at its hourly cap cannot take a resolve — and a task *pinned* to
        that account cannot be taken by anyone else either. It sits PENDING with no error, no
        assignment and no reason, which is exactly what happened to a real analyst request on
        2026-08-11: pinned to an account sitting at 20/20. The count is a rolling hour, matching
        `resolves_in_last_hour`, which is what the worker actually reads.
        """
        with self._conn.cursor(cursor_factory=DictCursor) as cur:
            cur.execute(
                """
                SELECT a.account_id, a.name, a.session_file, a.status, a.is_active,
                       a.flood_until, a.last_activity,
                       (a.flood_until IS NOT NULL AND a.flood_until > NOW()) AS in_flood,
                       -- `finished_at`, matching `CrawlTaskRepository.resolves_in_last_hour` exactly. It is
                       -- tempting to count started work instead, and it would be wrong: the
                       -- page would then show a number the worker does not enforce, and the
                       -- two would disagree precisely when an account is busy.
                       (SELECT count(*) FROM crawl_tasks t
                         WHERE t.task_type = 'RESOLVE_ENTITY'
                           AND t.assigned_to = a.account_id::text
                           AND t.finished_at > NOW() - INTERVAL '1 hour') AS resolves_used,
                       -- The *stricter* sub-budget, and the one that actually binds. An invite
                       -- resolve needs both `allow_resolve` and `allow_invite`, and
                       -- INVITE_CHECKS_PER_HOUR is 5 against a 50/hour resolve cap — so an
                       -- account can sit at 5/50 resolves, look completely free, and still be
                       -- unable to take an invite. That is task 14831: pinned to account 3 at
                       -- 5 resolves of 50, PENDING with no error, held by a limit nothing on
                       -- the page mentioned. Same `finished_at` and same PRIVATE_INVITE test
                       -- as `CrawlTaskRepository.invite_checks_in_last_hour`, which the worker reads.
                       (SELECT count(*) FROM crawl_tasks t
                         WHERE t.task_type = 'RESOLVE_ENTITY'
                           AND t.assigned_to = a.account_id::text
                           AND t.finished_at > NOW() - INTERVAL '1 hour'
                           AND EXISTS (SELECT 1 FROM observations o
                                        WHERE o.identifier = t.target_identifier
                                          AND o.type = 'PRIVATE_INVITE')) AS invites_used
                FROM accounts a
                ORDER BY a.is_active DESC, a.name
                """
            )
            return [dict(r) for r in cur.fetchall()]

    # ------------------------------------------------------------------ per channel
    # Both of these read `channel_access`, which is keyed by account: an `access_hash` belongs
    # to the account that resolved it, and account A's hash for a channel raises
    # `ChannelInvalidError` for account B. So "who can read this channel" is a question about
    # the account roster, not about the channel, and it belongs here.

    def for_channel(self, channel_id, capabilities=("MEMBER", "READABLE")):
        """Accounts able to read this channel, best first.

        A joined MEMBER sorts before a READABLE, and an account inside a flood wait is
        excluded — offering one would name a worker that cannot take the task.
        """
        with self._conn.cursor(cursor_factory=DictCursor) as cur:
            cur.execute("""
                SELECT ca.account_id, a.name, a.session_file, ca.capability
                FROM channel_access ca JOIN accounts a ON a.account_id = ca.account_id
                WHERE ca.channel_id = %s AND ca.capability = ANY(%s)
                  AND (a.flood_until IS NULL OR a.flood_until < NOW())
                ORDER BY (ca.capability = 'MEMBER') DESC, ca.account_id""",
                (channel_id, list(capabilities)))
            return [dict(r) for r in cur.fetchall()]

    def access_for_channel(self, channel_id):
        """Every access row for this channel, whether or not it is usable.

        Drives the "who will pick this up" panel. Wider than `for_channel` on purpose: it
        keeps the accounts that were blocked and the accounts inside a flood, because a queued
        fetch that no running worker may claim looks broken until you can see why.
        """
        with self._conn.cursor(cursor_factory=DictCursor) as cur:
            cur.execute("""
                SELECT ca.account_id, a.name, a.session_file, a.status AS account_status,
                       ca.capability, ca.join_method, ca.join_blocked_reason,
                       ca.joined_at, ca.last_verified
                FROM channel_access ca
                LEFT JOIN accounts a ON a.account_id = ca.account_id
                WHERE ca.channel_id = %s
                ORDER BY (ca.capability = 'MEMBER') DESC, (ca.capability = 'READABLE') DESC,
                         ca.account_id""", (channel_id,))
            return [dict(r) for r in cur.fetchall()]

    # ------------------------------------------------------- the worker's own account row
    def get_or_create(self, name, session_file):
        """The account id for this session, creating the row on first sight."""
        with self._conn.cursor() as cur:
            cur.execute("SELECT account_id FROM accounts WHERE name = %s", (name,))
            row = cur.fetchone()
            if row:
                cur.execute("UPDATE accounts SET session_file = %s, last_activity = NOW() WHERE account_id = %s", (session_file, row[0]))
                return row[0]
            else:
                cur.execute("INSERT INTO accounts (name, session_file, status, last_activity) VALUES (%s, %s, 'healthy', NOW()) RETURNING account_id", (name, session_file))
                return cur.fetchone()[0]

    def report_flood_wait(self, account_id, seconds):
        with self._conn.cursor() as cur:
            cur.execute(
                "UPDATE accounts SET flood_until = NOW() + INTERVAL '%s seconds', status = 'flood' WHERE account_id = %s",
                (seconds, account_id)
            )

    def clear_expired_floods(self):
        """Return accounts whose flood window has passed to 'healthy'. Returns how many.

        `report_flood_wait` sets both `flood_until` and `status`, but only the timestamp was
        ever consulted afterwards — every claim gate reads `flood_until < NOW()`, so an
        account resumed work the moment its window lapsed while `status` stayed 'flood'
        forever. Observed live: two of three accounts showed FLOOD in the Control Center 8 and
        11 days after their windows expired, which reads as "these accounts are throttled"
        when they are not.

        Called from the claim path beside `release_abandoned_claims`, for the same reason: the
        system heals whenever it is used, with no cron and nothing for an operator to remember.
        """
        with self._conn.cursor() as cur:
            cur.execute("""UPDATE accounts SET status = 'healthy'
                        WHERE status = 'flood'
                          AND (flood_until IS NULL OR flood_until < NOW())""")
            return cur.rowcount

    def upsert_account(self, name, session_file):
        """**UNREFERENCED in production: `get_or_create_account` superseded this.** Only
        `tests/test_db.py` names it. Verified 2026-08-10. Two ways to create an account row is
        one more than the number of ways that can stay correct; prefer the other one."""
        with self._conn.cursor() as cur:
            cur.execute(
                """
            INSERT INTO accounts (name, session_file, status, last_activity)
            VALUES (%s, %s, 'healthy', NOW())
            ON CONFLICT (account_id) DO UPDATE SET
                session_file = EXCLUDED.session_file,
                last_activity = NOW()
            RETURNING account_id
            """,
                (name, session_file)
            )
            # If we didn't conflict on account_id (since we didn't insert it), we might want to lookup by name.
            # But wait, name is not unique. Let's make it unique or look it up.
            self._conn.commit()
