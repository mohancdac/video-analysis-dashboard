"""The global seed registry.

Reads and writes `crawl.seeds`, which is shared across every run, so a seed nominated during
one crawl is known to all of them. Fully-qualified table names throughout — the schema is
global and must not depend on whatever `search_path` the caller happens to have.

The registry deliberately does **not** queue crawl work. `SeedRepository` still does that,
delegating to `CrawlTaskRepository.create_resolve_task_if_new` where the deduplication rules live. Keeping
the two apart means a seed can be recorded as *known* even when it produces no new task —
which is the common case on re-submission and precisely the thing the old code threw away.
"""

import psycopg2.extras

from crawler.adapters.persistence.postgres.observation_repository import (
    ObservationRepository,
)
from crawler.domain.extraction import seeds as seed_kinds


class SeedRegistry:
    """The record of what has ever been nominated as a seed. Wraps one connection."""

    def __init__(self, conn):
        self._conn = conn

    # ---------------------------------------------------------------------- writing
    def remember(self, target, *, actor=None, campaign=None, note=None):
        """Record `target` as a seed and return `(record, was_new)`.

        Upserts: a second submission bumps `times_submitted` and `last_added_by` rather than
        being refused. Two analysts independently nominating the same channel is information
        about the target — the cheapest corroboration signal the system has — and discarding
        it was what made a repeat submission indistinguishable from a first one.

        `first_added_by` is never overwritten, so credit for finding a target stays with
        whoever found it.
        """
        username = getattr(actor, "username", None)
        with self._conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            # Every `campaign` placeholder is cast to ::text explicitly. Without it Postgres
            # has no type to infer from — `text[] || $1` is ambiguous between appending an
            # element and concatenating an array — and it guessed array, then failed to parse
            # "default" as an array literal. The page reported the whole registry as
            # unavailable for what was really one missing cast.
            cur.execute("""
                INSERT INTO crawl.seeds
                    (kind, identifier, first_added_by, last_added_by, campaigns, note, status)
                VALUES (%(kind)s, %(identifier)s, %(who)s, %(who)s,
                        CASE WHEN %(campaign)s::text IS NULL THEN '{}'::text[]
                             ELSE ARRAY[%(campaign)s::text] END,
                        %(note)s, %(queued)s)
                ON CONFLICT (kind, identifier) DO UPDATE SET
                    times_submitted = crawl.seeds.times_submitted + 1,
                    last_added_at   = NOW(),
                    last_added_by   = EXCLUDED.last_added_by,
                    campaigns       = CASE
                        WHEN %(campaign)s::text IS NULL
                          OR crawl.seeds.campaigns @> ARRAY[%(campaign)s::text]
                        THEN crawl.seeds.campaigns
                        ELSE crawl.seeds.campaigns || %(campaign)s::text END,
                    note            = COALESCE(EXCLUDED.note, crawl.seeds.note)
                RETURNING *, (xmax = 0) AS was_new
            """, {"kind": target.kind, "identifier": target.identifier,
                  "who": username, "campaign": campaign, "note": note,
                  "queued": seed_kinds.QUEUED})
            row = dict(cur.fetchone())
        return row, bool(row.pop("was_new", False))

    def mark(self, target, status, *, channel_id=None, error=None):
        """Record what became of a seed. Unknown statuses are refused, not stored."""
        if status not in seed_kinds.SEED_STATUSES:
            raise ValueError(f"unknown seed status: {status!r}")
        with self._conn.cursor() as cur:
            cur.execute("""
                UPDATE crawl.seeds
                   SET status = %(status)s, status_at = NOW(),
                       resolved_channel_id = COALESCE(%(channel_id)s, resolved_channel_id),
                       last_error = %(error)s
                 WHERE kind = %(kind)s AND identifier = %(identifier)s
            """, {"status": status, "channel_id": channel_id, "error": error,
                  "kind": target.kind, "identifier": target.identifier})
            return cur.rowcount > 0

    def mark_by_identifier(self, identifier, status, *, channel_id=None, error=None):
        """Record an outcome when only the identifier is in hand.

        The crawler resolves a bare username and does not know, at that point, whether it came
        from a seed or from a discovered mention — and it should not have to. Matching on the
        identifier across both kinds keeps the marking out of the crawl's decision-making:
        if it was a seed the registry learns what happened, and if it was not, nothing matches
        and nothing is written.
        """
        if status not in seed_kinds.SEED_STATUSES:
            raise ValueError(f"unknown seed status: {status!r}")
        cleaned = (identifier or "").lstrip("@")
        if not cleaned:
            return 0
        with self._conn.cursor() as cur:
            cur.execute("""
                UPDATE crawl.seeds
                   SET status = %(status)s, status_at = NOW(),
                       resolved_channel_id = COALESCE(%(channel_id)s, resolved_channel_id),
                       last_error = %(error)s
                 WHERE lower(identifier) = lower(%(identifier)s)
            """, {"status": status, "channel_id": channel_id, "error": error,
                  "identifier": cleaned})
            return cur.rowcount

    # ---------------------------------------------------------------------- reading
    def lookup(self, target):
        """The existing record for `target`, or None. Read before writing so the caller can
        tell an operator what was already known instead of silently no-opping."""
        with self._conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute("""SELECT * FROM crawl.seeds
                            WHERE kind = %s AND identifier = %s""",
                        (target.kind, target.identifier))
            row = cur.fetchone()
        return dict(row) if row else None

    def for_channel(self, channel_id):
        """Seed records that resolved to `channel_id` — was this channel ever nominated?

        The question that could not be answered before. `channels.discovered_from` is NULL on
        every row, and a seed whose channel has since been banned leaves no other trace.
        """
        with self._conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute("""SELECT * FROM crawl.seeds WHERE resolved_channel_id = %s
                           ORDER BY first_added_at""", (int(channel_id),))
            return [dict(r) for r in cur.fetchall()]

    def all_seeds(self, *, status=None, search=None, limit=1000):
        """The registry, newest submission first. `status` and `search` narrow it."""
        clauses, params = [], {"limit": int(limit)}
        if status:
            clauses.append("status = %(status)s")
            params["status"] = status
        if search:
            clauses.append("identifier ILIKE %(search)s")
            params["search"] = f"%{search}%"
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with self._conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute(f"""SELECT * FROM crawl.seeds {where}
                            ORDER BY last_added_at DESC LIMIT %(limit)s""", params)
            return [dict(r) for r in cur.fetchall()]

    def counts(self):
        """`{status: n}` for the page header, plus `total`."""
        with self._conn.cursor() as cur:
            cur.execute("SELECT status, count(*) FROM crawl.seeds GROUP BY status")
            counts = dict(cur.fetchall())
        counts["total"] = sum(counts.values())
        return counts

    def pending_targets(self, limit=None):
        """Seeds that still need feeding to a crawl, oldest first.

        Replaces reading `seeds.txt` at worker startup. Ordered by first submission so the
        list is stable and a worker restarting does not reshuffle what it loads.
        """
        with self._conn.cursor() as cur:
            cur.execute("""SELECT kind, identifier FROM crawl.seeds
                            WHERE status = %s ORDER BY first_added_at
                            LIMIT %s""",
                        (seed_kinds.QUEUED, limit))
            return [seed_kinds.SeedTarget(kind, identifier)
                    for kind, identifier in cur.fetchall()]

    def load_into_observations(self):
        """Feed the global seed registry's outstanding targets into this run's observations.

        Reads `crawl.seeds`. Seeds are recorded as observations; `schedule_new_targets` promotes
        them to resolve tasks, same as any other reference. Their priority is not left to that
        path, though — the seed's task is created at ADMIN_SEED origin when it is added, so it
        outranks discovered work regardless of what the frontier would have scored it.
        """
        targets = self.pending_targets()
        for target in targets:
            ObservationRepository(self._conn).record(target.kind, target.identifier)
        print(f"Loaded {len(targets)} seed reference(s) from the registry.")
        return len(targets)


__all__ = ["SeedRegistry"]
