"""What we have told the complaint-tracking tool, and what is still owed to them.

**Not a state table.** A target's state stays derived -- see `complaints/schema.py`. This
records a communication: an outbound POST, its attempts and its answer. That is a fact of ours
that nothing else holds, and unlike a copy of a derived state it cannot go stale, because what
we said last Tuesday does not change when a worker finishes something today.
"""

import psycopg2.extras


class DeliveryRepository:
    """The outbox. Wraps the run connection, beside `ComplaintRepository`."""

    def __init__(self, conn):
        self._conn = conn

    def _cur(self):
        return self._conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)

    def outstanding(self, *, limit=200):
        """Targets owed a delivery: never sent, or due for another attempt.

        Three cases in one index scan. **No row** is a target nothing has been said about yet;
        it may not be finished, and whether there is anything to say is the policy's decision,
        not this query's. **A row due now** is a retry. **A dead letter** is excluded --
        `next_attempt_at` is NULL and `delivered_at` is NULL, so nothing picks it up again on
        its own, which is what a dead letter means.

        Ordered oldest first: a complaint that has been waiting since this morning goes before
        one filed a minute ago.
        """
        with self._cur() as cur:
            cur.execute("""
                SELECT t.complaint_number, t.raw_text, t.job_id,
                       COALESCE(d.attempts, 0) AS attempts, d.last_error, d.http_status
                FROM complaints.targets t
                LEFT JOIN complaints.deliveries d
                       ON d.complaint_number = t.complaint_number
                      AND d.raw_text = t.raw_text
                WHERE d.delivered_at IS NULL
                  AND (d.complaint_number IS NULL OR d.next_attempt_at <= NOW())
                ORDER BY t.added_at, t.raw_text
                LIMIT %s
            """, (limit,))
            return [dict(r) for r in cur.fetchall()]

    def for_complaint(self, complaint_number):
        """Every delivery row for one complaint, keyed by the target's raw text.

        What the console reads to say delivered / pending / failed after N attempts per target.
        """
        with self._cur() as cur:
            cur.execute("""
                SELECT * FROM complaints.deliveries WHERE complaint_number = %s
            """, (complaint_number,))
            return {r["raw_text"]: dict(r) for r in cur.fetchall()}

    def all(self, *, limit=2000):
        """Every delivery row, keyed by (complaint number, raw text).

        The console's work queue reads every complaint at once, and one query per complaint on
        a listing is the shape that turns a page into a hundred round trips.
        """
        with self._cur() as cur:
            cur.execute("SELECT * FROM complaints.deliveries LIMIT %s", (limit,))
            return {(r["complaint_number"], r["raw_text"]): dict(r) for r in cur.fetchall()}

    def resend(self, complaint_number, raw_text):
        """Make a delivery due again now. Returns the row, or None if there is nothing to send.

        **The attempt count is kept.** It is a record of what happened, not a budget: zeroing
        it would say five attempts never occurred, and the next failure would restart a backoff
        that has already been walked. So a re-send is one more attempt -- if it fails, it dead
        letters again, this time with the new reason, which is what a person pressing the
        button needs to see.
        """
        with self._cur() as cur:
            cur.execute("""
                UPDATE complaints.deliveries
                   SET next_attempt_at = NOW(), delivered_at = NULL
                 WHERE complaint_number = %s AND raw_text = %s
                RETURNING *
            """, (complaint_number, raw_text))
            row = cur.fetchone()
            return dict(row) if row else None

    def resend_all(self, complaint_number):
        """Make every settled delivery for one complaint due again. Returns the rows.

        **Settled, not every row.** A row still inside its backoff (`next_attempt_at` set,
        `delivered_at` NULL) is already on its way; pulling it forward would restart a wait
        their box asked for by failing. So this takes the two that have stopped moving on
        their own: delivered, and dead-lettered.

        The attempt count is kept for the same reason `resend` keeps it -- it records what
        happened, and a re-send is one more attempt, not a fresh start.
        """
        with self._cur() as cur:
            cur.execute("""
                UPDATE complaints.deliveries
                   SET next_attempt_at = NOW(), delivered_at = NULL
                 WHERE complaint_number = %s
                   AND (delivered_at IS NOT NULL OR next_attempt_at IS NULL)
                RETURNING *
            """, (complaint_number,))
            return [dict(r) for r in cur.fetchall()]

    def delivered(self, complaint_number, raw_text, *, outcome, state_sent, http_status):
        """Record that they took it. `next_attempt_at` NULL: there is nothing more owed."""
        self._write(complaint_number, raw_text, outcome=outcome, state_sent=state_sent,
                    http_status=http_status, last_error=None, delivered=True, delay=None)

    def failed(self, complaint_number, raw_text, *, outcome, state_sent, http_status, error,
               delay_minutes):
        """Record an attempt that did not land, and when to try again.

        `delay_minutes` None is the dead letter: the row keeps its error and its count, and
        `outstanding` will not return it again. Nothing is deleted -- a delivery that was given
        up on is exactly the row somebody needs to find.
        """
        self._write(complaint_number, raw_text, outcome=outcome, state_sent=state_sent,
                    http_status=http_status, last_error=error, delivered=False,
                    delay=delay_minutes)

    def _write(self, complaint_number, raw_text, *, outcome, state_sent, http_status,
               last_error, delivered, delay):
        """One upsert for both dispositions, so an attempt can never be counted twice.

        `attempts` is incremented by the database rather than by the caller: two dispatcher
        runs overlapping would otherwise both read 2 and both write 3, and the backoff would
        stop widening exactly when their service is having the worst of it.
        """
        with self._cur() as cur:
            cur.execute("""
                INSERT INTO complaints.deliveries
                    (complaint_number, raw_text, outcome, state_sent, attempts,
                     next_attempt_at, delivered_at, http_status, last_error)
                VALUES (%(number)s, %(raw)s, %(outcome)s, %(state)s, 1,
                        CASE WHEN %(delivered)s OR %(delay)s IS NULL THEN NULL
                             ELSE NOW() + (%(delay)s * INTERVAL '1 minute') END,
                        CASE WHEN %(delivered)s THEN NOW() END,
                        %(status)s, %(error)s)
                ON CONFLICT (complaint_number, raw_text) DO UPDATE SET
                    outcome         = EXCLUDED.outcome,
                    state_sent      = EXCLUDED.state_sent,
                    attempts        = complaints.deliveries.attempts + 1,
                    next_attempt_at = EXCLUDED.next_attempt_at,
                    delivered_at    = EXCLUDED.delivered_at,
                    http_status     = EXCLUDED.http_status,
                    last_error      = EXCLUDED.last_error
                RETURNING *
            """, {"number": complaint_number, "raw": raw_text, "outcome": outcome,
                  "state": state_sent, "status": http_status, "error": last_error,
                  "delivered": delivered, "delay": delay})
            return dict(cur.fetchone())
