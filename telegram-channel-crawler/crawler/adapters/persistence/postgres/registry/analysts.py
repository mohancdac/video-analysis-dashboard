"""Analyst storage.

A class wrapping a connection rather than the module-level `db_pg` style, so a use case
can be handed a fake in a test without monkeypatching a module. That is the target shape
for repositories from here on.

The repository returns **two different things** on purpose:

- `credentials_for(username)` returns the raw authentication record, including the password
  hash, the failed-attempt counter and the lockout time. Only the sign-in use case sees it.
- `to_analyst(record)` returns the domain `Analyst` — no password material at all. That is
  what everything downstream carries as the actor.

Keeping them apart means a password hash cannot end up in a Streamlit session or an audit
row by accident.
"""

from psycopg2.extras import DictCursor

from crawler.domain.entities.analyst import Analyst, Role


def to_analyst(record):
    """Domain Analyst from a stored row, or None.

    An unrecognised role becomes `Role.ANALYST`, the least-privileged option — combined
    with the CHECK constraint on the column this should be unreachable, but defaulting a
    corrupted role *upward* is the kind of mistake worth making structurally impossible.
    """
    if record is None:
        return None
    return Analyst(
        analyst_id=record["analyst_id"],
        username=record["username"],
        role=Role.parse(record["role"]) or Role.ANALYST,
        display_name=record["display_name"] or "",
        is_active=bool(record["is_active"]),
    )


class AnalystRepository:
    """Reads and writes `registry.analysts`. Wraps one connection; does not own it."""

    def __init__(self, conn):
        self._conn = conn

    def _cursor(self):
        return self._conn.cursor(cursor_factory=DictCursor)

    # ------------------------------------------------------------------ reads
    def credentials_for(self, username):
        """The full authentication record for a username, or None if there is no such user.

        Case-insensitive on username: analysts type their own name inconsistently, and a
        failed login because of a capital letter is a support call for no security gain.
        """
        if not username or not str(username).strip():
            return None
        with self._cursor() as cur:
            cur.execute(
                """
                SELECT analyst_id, username, display_name, email, role, password_hash,
                       must_change_password, is_active, failed_attempts, locked_until,
                       created_at, created_by, last_login_at
                FROM registry.analysts
                WHERE lower(username) = lower(%s)
                """,
                (str(username).strip(),),
            )
            row = cur.fetchone()
        return dict(row) if row else None

    def get(self, analyst_id):
        """Domain Analyst by id, or None. Used to refresh an actor held in a session."""
        with self._cursor() as cur:
            cur.execute(
                """SELECT analyst_id, username, display_name, role, is_active
                   FROM registry.analysts WHERE analyst_id = %s""",
                (analyst_id,),
            )
            row = cur.fetchone()
        return to_analyst(row) if row else None

    def list_all(self):
        """Every analyst, for the admin screen. Never includes password hashes."""
        with self._cursor() as cur:
            cur.execute(
                """
                SELECT analyst_id, username, display_name, email, role, is_active,
                       must_change_password, failed_attempts, locked_until,
                       created_at, created_by, last_login_at
                FROM registry.analysts
                ORDER BY lower(username)
                """
            )
            return [dict(r) for r in cur.fetchall()]

    def count(self):
        """How many analysts exist — the bootstrap CLI's empty-database guard."""
        with self._conn.cursor() as cur:
            cur.execute("SELECT count(*) FROM registry.analysts")
            return cur.fetchone()[0]

    def count_active_admins(self):
        """Active admins. Used to refuse the change that would leave the tool with none.

        With no active admin nobody can create logins, operate the crawler, or restore an
        admin — recovery means going back to SQL or the bootstrap CLI, and the CLI refuses to
        run on a non-empty registry. So this is worth a query.
        """
        with self._conn.cursor() as cur:
            cur.execute("""SELECT count(*) FROM registry.analysts
                           WHERE role = 'admin' AND is_active""")
            return cur.fetchone()[0]

    def exists(self, username):
        """Whether a username is taken (case-insensitively, as sign-in compares)."""
        if not username or not str(username).strip():
            return False
        with self._conn.cursor() as cur:
            cur.execute("SELECT 1 FROM registry.analysts WHERE lower(username) = lower(%s)",
                        (str(username).strip(),))
            return cur.fetchone() is not None

    # ------------------------------------------------------------------ writes
    def create(self, username, password_hash, role, *, display_name=None, email=None,
               created_by=None, must_change_password=True):
        """Insert an analyst and return their id. Raises on a duplicate username."""
        username = str(username).strip()
        if not username:
            raise ValueError("Username is required.")
        with self._conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO registry.analysts
                    (username, display_name, email, role, password_hash,
                     must_change_password, created_by)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                RETURNING analyst_id
                """,
                (username, display_name, email, getattr(role, "value", role),
                 password_hash, must_change_password, created_by),
            )
            return cur.fetchone()[0]

    def record_login_success(self, analyst_id, *, new_password_hash=None):
        """Clear the failure counter and stamp the login.

        `new_password_hash` upgrades a password stored with weaker scrypt parameters. A
        successful sign-in is the only moment the plaintext exists to re-derive from, so
        it is the only place the upgrade can happen.
        """
        with self._conn.cursor() as cur:
            if new_password_hash:
                cur.execute(
                    """UPDATE registry.analysts
                       SET failed_attempts = 0, locked_until = NULL,
                           last_login_at = NOW(), password_hash = %s
                       WHERE analyst_id = %s""",
                    (new_password_hash, analyst_id),
                )
            else:
                cur.execute(
                    """UPDATE registry.analysts
                       SET failed_attempts = 0, locked_until = NULL, last_login_at = NOW()
                       WHERE analyst_id = %s""",
                    (analyst_id,),
                )

    def record_login_failure(self, analyst_id, failed_attempts, locked_until):
        """Persist the counter and lockout the credentials policy computed."""
        with self._conn.cursor() as cur:
            cur.execute(
                """UPDATE registry.analysts
                   SET failed_attempts = %s, locked_until = %s
                   WHERE analyst_id = %s""",
                (failed_attempts, locked_until, analyst_id),
            )

    def set_password(self, analyst_id, password_hash, *, must_change_password=False):
        """Replace a password. Also clears any lockout — a deliberate reset should let
        the owner straight back in rather than making them wait out a timer."""
        with self._conn.cursor() as cur:
            cur.execute(
                """UPDATE registry.analysts
                   SET password_hash = %s, must_change_password = %s,
                       failed_attempts = 0, locked_until = NULL
                   WHERE analyst_id = %s""",
                (password_hash, must_change_password, analyst_id),
            )

    def set_active(self, analyst_id, is_active):
        with self._conn.cursor() as cur:
            cur.execute(
                "UPDATE registry.analysts SET is_active = %s WHERE analyst_id = %s",
                (bool(is_active), analyst_id),
            )

    def set_role(self, analyst_id, role):
        with self._conn.cursor() as cur:
            cur.execute(
                "UPDATE registry.analysts SET role = %s WHERE analyst_id = %s",
                (getattr(role, "value", role), analyst_id),
            )

    def unlock(self, analyst_id):
        """Clear a lockout without changing the password (admin helping someone out)."""
        with self._conn.cursor() as cur:
            cur.execute(
                """UPDATE registry.analysts
                   SET failed_attempts = 0, locked_until = NULL WHERE analyst_id = %s""",
                (analyst_id,),
            )
