"""The audit log.

Records refusals as well as successes. A denied attempt at a destructive action is the
event most worth keeping, so `outcome` is part of every entry rather than only logging
what went through.

Writing an audit row must never be the reason an operation fails. `record` swallows its
own errors and reports them on stderr: losing one log line is bad, but failing an
analyst's legitimate action because the log table was momentarily unavailable is worse.
Do not use this as the mechanism for anything that has to be transactional.
"""

import sys

from psycopg2.extras import DictCursor, Json

from crawler.adapters import request_context


class AuditLog:
    """Appends to `registry.audit_log`. Wraps one connection; does not own it."""

    def __init__(self, conn):
        self._conn = conn

    def record(self, actor, action, *, outcome="ok", run=None, target_platform=None,
               target_key=None, detail=None):
        """Append one entry.

        `actor` may be None (an unauthenticated attempt — worth logging precisely because
        it is unauthenticated). The username is stored alongside the id so the trail stays
        readable after an account is removed.
        """
        analyst_id = getattr(actor, "analyst_id", None)
        username = getattr(actor, "username", None)
        # Which HTTP call this row belongs to, when there was one. None for a worker, a script
        # or a test, and that absence is itself informative: it says nobody asked through the
        # API. Never overwritten if a caller already put one in `detail`.
        rid = request_context.request_id()
        if rid and isinstance(detail, dict) and "request_id" not in detail:
            detail = {**detail, "request_id": rid}
        try:
            with self._conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO registry.audit_log
                        (analyst_id, username, action, outcome, run,
                         target_platform, target_key, detail)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (analyst_id, username, getattr(action, "value", str(action)),
                     outcome, run, target_platform, target_key,
                     Json(detail) if detail is not None else None),
                )
        except Exception as exc:  # noqa: BLE001 - see the module docstring
            print(f"[audit] could not record {action!r} for {username!r}: {exc}",
                  file=sys.stderr)

    def recent(self, limit=100, *, analyst_id=None, action=None):
        """Most recent entries, newest first — for the admin audit view."""
        clauses, params = [], []
        if analyst_id is not None:
            clauses.append("analyst_id = %s")
            params.append(analyst_id)
        if action is not None:
            clauses.append("action = %s")
            params.append(getattr(action, "value", str(action)))
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        params.append(max(1, min(int(limit), 1000)))
        with self._conn.cursor(cursor_factory=DictCursor) as cur:
            cur.execute(
                f"""SELECT event_id, analyst_id, username, action, outcome, run,
                           target_platform, target_key, detail, at
                    FROM registry.audit_log {where}
                    ORDER BY at DESC, event_id DESC LIMIT %s""",
                tuple(params),
            )
            return [dict(r) for r in cur.fetchall()]
