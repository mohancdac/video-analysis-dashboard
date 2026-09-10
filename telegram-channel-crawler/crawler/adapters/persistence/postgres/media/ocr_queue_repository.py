"""The OCR queue, and the desktop workers that drain it.

`claim` is the only interesting query. It uses `FOR UPDATE SKIP LOCKED`, the same mechanism
`CrawlTaskRepository.claim_next_task` uses for crawl tasks, because the alternative — read a batch, then
update it — hands the same images to two desktops that asked at the same moment. SKIP LOCKED
means a second claimer steps over rows the first is taking rather than blocking behind them,
which is what makes adding desktops actually add throughput.

The claim and the lease are one statement. Splitting them leaves a window where a row is
selected but not yet leased, and a crash in that window strands it until an operator notices —
the point of leasing being that nobody has to notice.

Expiry is not swept by a background job. A lapsed lease simply makes the row claimable again,
so `claim` reclaims stranded work as a side effect of asking for more. One less moving part,
and no window during which a sweeper being down means the queue silently stops recycling.
"""

from psycopg2.extras import DictCursor

from crawler.domain.policy import ocr_queue as policy


class OcrQueueRepository:
    """Blob OCR state in the global `media` schema. Wraps one connection; does not own it."""

    def __init__(self, conn):
        self._conn = conn

    # ------------------------------------------------------------------------ claiming
    def claim(self, worker, batch, now, lease_until):
        """Lease up to `batch` blobs to `worker`. Returns the rows handed out.

        Oldest first, so a backlog drains in the order it arrived rather than starving the
        blobs that have been waiting longest — with several desktops and a steady crawl,
        newest-first would leave the oldest images permanently at the back.
        """
        with self._conn.cursor(cursor_factory=DictCursor) as cur:
            cur.execute(
                """
                WITH claimable AS (
                    SELECT sha256
                    FROM media.objects
                    WHERE ocr_state = 'PENDING'
                       OR (ocr_state = 'LEASED' AND leased_until < %(now)s)
                    ORDER BY first_seen
                    LIMIT %(batch)s
                    FOR UPDATE SKIP LOCKED
                )
                UPDATE media.objects o
                SET ocr_state    = 'LEASED',
                    leased_by    = %(worker)s,
                    leased_until = %(lease_until)s,
                    attempts     = o.attempts + 1
                FROM claimable c
                WHERE o.sha256 = c.sha256
                  AND o.attempts < %(max_attempts)s
                RETURNING o.sha256, o.size_bytes, o.format, o.mime, o.attempts
                """,
                {"now": now, "batch": int(batch), "worker": worker,
                 "lease_until": lease_until, "max_attempts": policy.MAX_ATTEMPTS},
            )
            return [dict(r) for r in cur.fetchall()]

    # ------------------------------------------------------------------------ reporting
    def complete(self, sha256, worker, text, engine, now):
        """Record a successful read. Returns True if this claim was still the holder.

        Scoped to `leased_by` on purpose: a desktop whose lease lapsed while it was working
        may still submit, by which time another machine may hold the row. Letting a stale
        result overwrite a fresh one would make the answer depend on network timing.
        """
        with self._conn.cursor() as cur:
            cur.execute(
                """UPDATE media.objects
                   SET ocr_state = 'DONE', ocr_text = %s, ocr_engine = %s, ocr_at = %s,
                       leased_by = NULL, leased_until = NULL, last_error = NULL
                   WHERE sha256 = %s AND leased_by = %s AND ocr_state = 'LEASED'""",
                (text, engine, now, sha256, worker),
            )
            return cur.rowcount > 0

    def fail(self, sha256, worker, error, next_state, now):
        """Record a failed read, returning it to the queue or giving up on it."""
        with self._conn.cursor() as cur:
            cur.execute(
                """UPDATE media.objects
                   SET ocr_state = %s, last_error = %s, leased_by = NULL, leased_until = NULL,
                       ocr_at = CASE WHEN %s = 'FAILED' THEN %s ELSE ocr_at END
                   WHERE sha256 = %s AND leased_by = %s AND ocr_state = 'LEASED'""",
                (next_state, (error or "")[:500], next_state, now, sha256, worker),
            )
            return cur.rowcount > 0

    def get(self, sha256):
        with self._conn.cursor(cursor_factory=DictCursor) as cur:
            cur.execute(
                """SELECT sha256, size_bytes, format, mime, ocr_state, ocr_text, ocr_engine,
                          ocr_at, ocr_skip_reason, attempts, leased_by, leased_until, last_error
                   FROM media.objects WHERE sha256 = %s""",
                (sha256,),
            )
            row = cur.fetchone()
            return dict(row) if row else None

    def counts(self):
        """State -> count, for the Control Center and the API's status endpoint."""
        with self._conn.cursor() as cur:
            cur.execute("SELECT ocr_state, count(*) FROM media.objects GROUP BY ocr_state")
            return {state: n for state, n in cur.fetchall()}

    def requeue_failed(self, limit=None):
        """Put FAILED blobs back to PENDING with a fresh attempt budget.

        Deliberately manual. A blob reaches FAILED after defeating three desktops, so the
        useful thing to do is usually fix the engine and then ask for a retry — not have the
        queue keep trying on its own.
        """
        with self._conn.cursor() as cur:
            cur.execute(
                """UPDATE media.objects
                   SET ocr_state = 'PENDING', attempts = 0, last_error = NULL
                   WHERE sha256 IN (
                       SELECT sha256 FROM media.objects WHERE ocr_state = 'FAILED'
                       ORDER BY first_seen LIMIT %s)""",
                (limit if limit is not None else policy.MAX_BATCH * 100,),
            )
            return cur.rowcount


class OcrWorkerRepository:
    """The desktop roster in `media.workers`."""

    def __init__(self, conn):
        self._conn = conn

    def create(self, name, token_hash, created_by=None):
        with self._conn.cursor() as cur:
            cur.execute(
                """INSERT INTO media.workers (name, token_hash, created_by)
                   VALUES (%s, %s, %s) RETURNING worker_id""",
                (name, token_hash, created_by),
            )
            return cur.fetchone()[0]

    def by_token_hash(self, token_hash):
        """The worker presenting this token, or None. Only ever called with a hash."""
        with self._conn.cursor(cursor_factory=DictCursor) as cur:
            cur.execute(
                """SELECT worker_id, name, is_active FROM media.workers
                   WHERE token_hash = %s""",
                (token_hash,),
            )
            row = cur.fetchone()
            return dict(row) if row else None

    def touch(self, worker_id, now, ip_address=None, claimed=0, completed=0):
        """Record that a worker was heard from, and what it did.

        Counters accumulate rather than being set, so an operator can see which desktop is
        actually carrying the pool — the answer is rarely the one people expect.
        """
        with self._conn.cursor() as cur:
            cur.execute(
                """UPDATE media.workers
                   SET last_seen_at = %s, last_ip = COALESCE(%s, last_ip),
                       claimed_total = claimed_total + %s,
                       completed_total = completed_total + %s
                   WHERE worker_id = %s""",
                (now, ip_address, int(claimed), int(completed), worker_id),
            )

    def list_all(self):
        with self._conn.cursor(cursor_factory=DictCursor) as cur:
            cur.execute(
                """SELECT worker_id, name, is_active, created_at, created_by, last_seen_at,
                          last_ip, claimed_total, completed_total
                   FROM media.workers ORDER BY name"""
            )
            return [dict(r) for r in cur.fetchall()]

    def set_active(self, worker_id, is_active):
        with self._conn.cursor() as cur:
            cur.execute("UPDATE media.workers SET is_active = %s WHERE worker_id = %s",
                        (is_active, worker_id))
            return cur.rowcount > 0

    def exists(self, name):
        with self._conn.cursor() as cur:
            cur.execute("SELECT 1 FROM media.workers WHERE name = %s", (name,))
            return cur.fetchone() is not None

    def replace_token(self, name, token_hash, created_by=None):
        """Give `name` a new token, creating the row if it is not there. Returns worker_id.

        For the readers this console starts on its own machine. Their token is never shown to
        anybody -- it is generated, passed to the child processes in their environment, and
        forgotten -- so rotating it on every start costs nothing and means the credential does
        not outlive the processes holding it.

        Re-activates deliberately: a local reader stopped via the roster switch and then
        started again from the button should run, and leaving it inactive would look like the
        button did nothing.
        """
        with self._conn.cursor() as cur:
            cur.execute(
                """INSERT INTO media.workers (name, token_hash, created_by)
                        VALUES (%s, %s, %s)
                   ON CONFLICT (name) DO UPDATE
                        SET token_hash = EXCLUDED.token_hash, is_active = TRUE
                   RETURNING worker_id""",
                (name, token_hash, created_by),
            )
            return cur.fetchone()[0]
