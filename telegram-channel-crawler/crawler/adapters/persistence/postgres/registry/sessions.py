"""Storage for sign-in sessions.

Deliberately dumb. Every rule about what makes a session valid — the two clocks, the
constant-time token comparison, the ordering that refuses to leak whether a session exists —
lives in `crawler.domain.policy.sessions`. This class stores rows and reads them back.

The split matters here more than usual: the temptation is to write
`WHERE token_hash = %s AND revoked_at IS NULL AND expires_at > NOW()` and have the database
decide. That would move the expiry rules into SQL where they cannot be unit-tested, use the
database's clock instead of the one the caller passes, and — because a row that fails the
WHERE is indistinguishable from a row that does not exist — throw away the reason an analyst
was signed out. So the query fetches the row and the policy judges it.
"""

from psycopg2.extras import DictCursor


class SessionRepository:
    """Sign-in sessions in `registry.analyst_sessions`. Wraps one connection; does not own it."""

    def __init__(self, conn):
        self._conn = conn

    def create(self, analyst_id, token_hash, expires_at, *, now=None,
               ip_address=None, user_agent=None):
        """Store a new session and return its id.

        `ip_address` and `user_agent` are recorded for the audit trail — "which machine was
        this session opened from" is a question worth being able to answer — and are
        deliberately *not* used to validate it. See the policy module on why binding to
        either would sign honest analysts out without stopping anyone.
        """
        with self._conn.cursor() as cur:
            cur.execute(
                """INSERT INTO registry.analyst_sessions
                       (analyst_id, token_hash, expires_at, created_at, last_seen_at,
                        created_ip, user_agent)
                   VALUES (%s, %s, %s, COALESCE(%s, NOW()), COALESCE(%s, NOW()), %s, %s)
                   RETURNING session_id""",
                (analyst_id, token_hash, expires_at, now, now,
                 _trim(ip_address, 64), _trim(user_agent, 400)),
            )
            return cur.fetchone()[0]

    def find(self, token_hash):
        """The stored session for this token hash, or None.

        Returns revoked and expired rows too — the caller's policy decides, and needs the row
        to say *why* it is refusing.
        """
        with self._conn.cursor(cursor_factory=DictCursor) as cur:
            cur.execute(
                """SELECT session_id, analyst_id, token_hash, created_at, last_seen_at,
                          expires_at, revoked_at, revoked_why
                   FROM registry.analyst_sessions
                   WHERE token_hash = %s""",
                (token_hash,),
            )
            row = cur.fetchone()
            return dict(row) if row else None

    def touch(self, session_id, now=None):
        """Push the idle deadline out. Called on a successful restore, once per page load."""
        with self._conn.cursor() as cur:
            cur.execute(
                """UPDATE registry.analyst_sessions
                   SET last_seen_at = COALESCE(%s, NOW())
                   WHERE session_id = %s AND revoked_at IS NULL""",
                (now, session_id),
            )
            return cur.rowcount

    def revoke(self, token_hash, why=None, now=None):
        """End one session. Idempotent, and never un-revokes an already-revoked row."""
        with self._conn.cursor() as cur:
            cur.execute(
                """UPDATE registry.analyst_sessions
                   SET revoked_at = COALESCE(%s, NOW()), revoked_why = %s
                   WHERE token_hash = %s AND revoked_at IS NULL""",
                (now, why, token_hash),
            )
            return cur.rowcount

    def revoke_all_for(self, analyst_id, why=None, now=None):
        """End every live session for an analyst. Returns how many were ended.

        The mechanism behind deactivation actually taking effect: without it, revoking access
        would leave whoever holds a valid cookie signed in until it expired on its own.
        """
        with self._conn.cursor() as cur:
            cur.execute(
                """UPDATE registry.analyst_sessions
                   SET revoked_at = COALESCE(%s, NOW()), revoked_why = %s
                   WHERE analyst_id = %s AND revoked_at IS NULL""",
                (now, why, analyst_id),
            )
            return cur.rowcount

    def live_for(self, analyst_id, now=None):
        """Sessions currently usable by this analyst, newest first.

        For showing someone where they are signed in. The expiry test is inlined here rather
        than taken from the policy because this is a *listing* — an approximation good enough
        to display. Anything that grants access goes through `policy.validate`.
        """
        with self._conn.cursor(cursor_factory=DictCursor) as cur:
            cur.execute(
                """SELECT session_id, created_at, last_seen_at, expires_at,
                          created_ip, user_agent
                   FROM registry.analyst_sessions
                   WHERE analyst_id = %s AND revoked_at IS NULL
                     AND expires_at > COALESCE(%s, NOW())
                   ORDER BY last_seen_at DESC""",
                (analyst_id, now),
            )
            return [dict(r) for r in cur.fetchall()]

    def purge(self, older_than):
        """Delete revoked and long-expired rows. Returns how many went.

        Housekeeping, not security — the policy already refuses them. Left un-run, the table
        grows by one row per sign-in forever.
        """
        with self._conn.cursor() as cur:
            cur.execute(
                """DELETE FROM registry.analyst_sessions
                   WHERE expires_at < %s OR (revoked_at IS NOT NULL AND revoked_at < %s)""",
                (older_than, older_than),
            )
            return cur.rowcount


def _trim(value, limit):
    """Bound a header-derived string before it reaches the database.

    `user_agent` is attacker-controllable in principle and there is no reason to store four
    kilobytes of it.
    """
    if value is None:
        return None
    text = str(value)
    return text[:limit] if len(text) > limit else text
