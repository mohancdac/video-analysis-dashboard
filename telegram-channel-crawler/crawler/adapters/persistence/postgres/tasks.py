"""The crawl queue.

First slice of the `db_pg` split. These four operations previously opened their *own*
connection with no run parameter (`db_pg.retry_failed_tasks`, `clear_pending_queue`,
`get_detailed_queue_summary`, `get_recent_crawl_tasks`), so they silently acted on whatever
run the process-wide `_ACTIVE_RUN` global happened to hold. On a shared Streamlit process
that meant an analyst viewing `r_29th_jul` could clear `default`'s queue.

Here the connection is passed in, and `run_connection` requires its run — so the schema is
always something the caller chose deliberately.

SQL is unchanged from the originals.
"""

from psycopg2.extras import DictCursor

import db_pg

# Worker statuses. Listed so the summary always returns every key, even at zero — a missing
# key reads as "no data" in the UI when it actually means "none in that state".
STATUSES = ("PENDING", "CLAIMED", "DONE", "FAILED", "BLOCKED")


class TaskQueueRepository:
    """Queue-wide reads and administrative writes. Wraps one connection; does not own it."""

    def __init__(self, conn):
        self._conn = conn

    # ------------------------------------------------------------------ reads
    def ensure_error_columns(self):
        """Make sure `last_error` / `last_error_at` exist before they are read.

        The view called `db_pg.ensure_task_error` itself; a repository has to be able to read
        what it reads from.
        """
        db_pg.ensure_task_error(self._conn)

    def summary(self):
        """Task counts by status, with every known status present even at zero.

        A status we do not know about is still reported rather than dropped — silently
        hiding rows would make the totals not add up, which is worse than an unfamiliar
        label appearing in the UI.
        """
        with self._conn.cursor() as cur:
            cur.execute("SELECT status, COUNT(*) FROM crawl_tasks GROUP BY status")
            counts = dict(cur.fetchall())
        result = {status: counts.pop(status, 0) for status in STATUSES}
        result.update(counts)  # anything unexpected, preserved
        return result

    def recent(self, limit=50):
        """Most recently created tasks, newest first."""
        limit = max(1, min(int(limit), 1000))
        with self._conn.cursor(cursor_factory=DictCursor) as cur:
            cur.execute(
                """
                SELECT task_id, channel_id, target_identifier, task_type, priority,
                       status, created_at, started_at, finished_at, retry_count,
                       last_error, last_error_at
                FROM crawl_tasks
                ORDER BY task_id DESC
                LIMIT %s
                """,
                (limit,),
            )
            return [dict(r) for r in cur.fetchall()]

    def failures(self, limit=200):
        """Failed and retrying tasks, worst first, with the reason each one carries.

        Separate from `recent` because the two answer different questions. `recent` is "what
        has the crawl been doing"; this is "what is stuck and why", and sorting it by task id
        would bury a task that has been bouncing off the same error since July under whatever
        was queued this morning.

        Retrying tasks are included deliberately. A task that keeps failing and going back to
        PENDING never reaches the FAILED count at all, so a page listing only FAILED reports
        the queue as healthy while the same work fails on a loop.
        """
        limit = max(1, min(int(limit), 1000))
        with self._conn.cursor(cursor_factory=DictCursor) as cur:
            cur.execute(
                """
                SELECT t.task_id, t.channel_id, t.target_identifier, t.task_type, t.status,
                       t.retry_count, t.last_error, t.last_error_at, t.created_at,
                       c.title, c.username
                  FROM crawl_tasks t
                  LEFT JOIN channels c ON c.channel_id = t.channel_id
                 WHERE t.status = 'FAILED' OR (t.retry_count > 0 AND t.status <> 'DONE')
                 ORDER BY t.last_error_at DESC NULLS LAST, t.task_id DESC
                 LIMIT %s
                """,
                (limit,),
            )
            return [dict(r) for r in cur.fetchall()]

    # ------------------------------------------------------------------ writes
    def retry_failed(self):
        """Reset every FAILED task to PENDING. Returns how many were reset.

        The reason is cleared with the attempt count. Keeping it would leave a PENDING task
        asserting both that it failed and that it has never been tried. Progress goes with it,
        for the same reason: a re-queued task has read nothing yet.
        """
        with self._conn.cursor() as cur:
            cur.execute(
                """UPDATE crawl_tasks
                   SET status = 'PENDING', retry_count = 0, assigned_to = NULL,
                       last_error = NULL, last_error_at = NULL,
                       progress = NULL, progress_at = NULL
                   WHERE status = 'FAILED'"""
            )
            return cur.rowcount

    def clear_pending(self):
        """Delete every PENDING task. Returns how many were removed.

        Destructive and not undoable — the discovery that produced those targets is not
        replayed. Guarded by Action.QUEUE_CLEAR_PENDING in the use case.
        """
        with self._conn.cursor() as cur:
            cur.execute("DELETE FROM crawl_tasks WHERE status = 'PENDING'")
            return cur.rowcount
