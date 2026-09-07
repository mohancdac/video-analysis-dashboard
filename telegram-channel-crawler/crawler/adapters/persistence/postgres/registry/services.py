"""Storage for sister-project credentials in `registry.service_clients`.

Only the SHA-256 of a token is ever stored, so a database leak yields nothing usable. The
plaintext exists once, in the reply to whoever issued it.
"""

from psycopg2.extras import DictCursor


class ServiceClientRepository:
    """Service credentials. Wraps one registry connection; does not own it."""

    _COLUMNS = """
        service_id, name, description, is_active, created_at, created_by,
        expires_at, revoked_at, revoked_by, revoked_why, last_seen_at
    """

    def __init__(self, conn):
        self._conn = conn

    def create(self, *, name, token_hash, created_by, description=None, expires_at=None):
        """Store a new credential. Returns the row, or None if the name is taken."""
        with self._conn.cursor(cursor_factory=DictCursor) as cur:
            cur.execute(f"""
                INSERT INTO registry.service_clients
                       (name, description, token_hash, created_by, expires_at)
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT (name) DO NOTHING
                RETURNING {self._COLUMNS}""",
                (name, description, token_hash, created_by, expires_at))
            row = cur.fetchone()
            return dict(row) if row else None

    def by_token_hash(self, token_hash):
        """The credential a presented token belongs to, or None.

        Returns revoked and expired rows too: the caller decides *why* a token is dead, and
        "revoked" is a more useful answer to the operator than "unknown".
        """
        with self._conn.cursor(cursor_factory=DictCursor) as cur:
            cur.execute(f"SELECT {self._COLUMNS} FROM registry.service_clients "
                        f"WHERE token_hash = %s", (token_hash,))
            row = cur.fetchone()
            return dict(row) if row else None

    def by_name(self, name):
        with self._conn.cursor(cursor_factory=DictCursor) as cur:
            cur.execute(f"SELECT {self._COLUMNS} FROM registry.service_clients "
                        f"WHERE name = %s", (name,))
            row = cur.fetchone()
            return dict(row) if row else None

    def listing(self):
        """Every credential ever issued, newest first. Revoked ones stay: a credential that
        vanishes when it is turned off cannot be reviewed afterwards."""
        with self._conn.cursor(cursor_factory=DictCursor) as cur:
            cur.execute(f"SELECT {self._COLUMNS} FROM registry.service_clients "
                        f"ORDER BY created_at DESC, service_id DESC")
            return [dict(r) for r in cur.fetchall()]

    def revoke(self, name, *, by, why=None):
        """Turn a credential off. Returns True if this call was the one that did it."""
        with self._conn.cursor() as cur:
            cur.execute("""
                UPDATE registry.service_clients
                   SET revoked_at = NOW(), revoked_by = %s, revoked_why = %s, is_active = FALSE
                 WHERE name = %s AND revoked_at IS NULL""", (by, why, name))
            return cur.rowcount == 1

    def touch(self, service_id, now):
        """Record that the credential was used.

        Written from the caller's clock rather than NOW() only because it is advisory; nothing
        authorises on it. Failures are swallowed: a service must not lose a request because
        the bookkeeping write did.
        """
        try:
            with self._conn.cursor() as cur:
                cur.execute("UPDATE registry.service_clients SET last_seen_at = %s "
                            "WHERE service_id = %s", (now, service_id))
        except Exception:
            self._conn.rollback()
