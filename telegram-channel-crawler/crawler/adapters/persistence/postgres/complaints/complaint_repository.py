"""Reading and writing complaints, and gathering the facts their states are decided from.

Writes only to `complaints`. Everything it reads about a channel's fate -- whether the
identifier resolved, whether a task is in flight, whether the crawl settled it -- is read from
the tables that already own those facts. This adapter gathers; `domain/policy/complaints`
decides. The adapter runs the query, the policy decides.
"""

import psycopg2.extras

from crawler.adapters.persistence.postgres.complaints import schema
from crawler.domain.extraction import seeds as seed_kinds


class ComplaintRepository:
    """Complaints and the channels they name. Wraps one run connection.

    The run connection rather than the registry one, even though `complaints` is a global
    schema: every question this answers is half about a complaint and half about a channel in
    the dataset, and reading the two across separate connections would let a target's state
    disagree with the channel row it was derived from.
    """

    def __init__(self, conn):
        self._conn = conn

    def _cur(self):
        return self._conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)

    # ------------------------------------------------------------------------- writing
    def remember(self, complaint_number, *, filed_by, note=None, complaint_date=None):
        """Record the complaint, or count another submission against it. Returns the case.

        A second filing is the normal way a complaint grows -- the officer learns of more
        channels -- so it is counted rather than refused, the reading `crawl.seeds` takes of a
        re-submitted seed. `filed_by` and `note` from the first filing are kept: credit for a
        filing stays with whoever made it.

        `complaint_date` is theirs -- when the complaint reached the office that filed it --
        and is `COALESCE`d like the note: a later filing that omits it must not erase the date
        the first one carried, and the identifier printed on every report is built from it.
        """
        schema.ensure_case_columns(self._conn)
        with self._cur() as cur:
            cur.execute("""
                INSERT INTO complaints.cases (complaint_number, filed_by, note, complaint_date)
                VALUES (%s, %s, %s, %s)
                ON CONFLICT (complaint_number) DO UPDATE SET
                    submissions   = complaints.cases.submissions + 1,
                    last_added_at = NOW(),
                    note          = COALESCE(complaints.cases.note, EXCLUDED.note),
                    complaint_date = COALESCE(complaints.cases.complaint_date,
                                              EXCLUDED.complaint_date)
                RETURNING *, (xmax = 0) AS was_new
            """, (complaint_number, filed_by, note, complaint_date))
            return dict(cur.fetchone())

    def add_target(self, complaint_number, *, raw_text, kind=None, identifier=None,
                   channel_id=None, rejected_reason=None, job_id=None):
        """Record one named channel. Returns (row, was_new).

        Idempotent per (complaint, raw text): a channel named twice in one filing, or named
        again in a later one, is one row. `was_new` is what tells the caller whether to queue
        it -- see `complaint_intake.file_complaint`, which also re-queues a target whose
        earlier resolve failed.

        **Their job id is the one thing a re-filing overwrites.** It is minted by their
        dispatcher, and a second filing carrying a different one means they have re-dispatched
        this target -- a callback for the old job would address a job they have already closed.
        Only a supplied id replaces one: a filing that omits it (their poller, or the console)
        leaves what is already there.
        """
        with self._cur() as cur:
            cur.execute("""
                INSERT INTO complaints.targets
                    (complaint_number, raw_text, kind, identifier, channel_id,
                     rejected_reason, job_id)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (complaint_number, raw_text) DO UPDATE SET
                    -- Nothing the crawl learned is overwritten. Re-filing the same channel
                    -- must not undo what has been learned about it since, and the parse cannot
                    -- change: the same text yields the same identifier every time. Their own
                    -- job id is the exception, and only when this filing carried one.
                    job_id = COALESCE(EXCLUDED.job_id, complaints.targets.job_id),

                    -- The other exception: a target we once refused to parse, which parses
                    -- now. A successful parse arrives with a `kind`, and it clears the old
                    -- reason -- left behind, `state_for` would keep reading the row as
                    -- `rejected` while the crawl was already working it.
                    kind       = COALESCE(EXCLUDED.kind, complaints.targets.kind),
                    identifier = COALESCE(EXCLUDED.identifier, complaints.targets.identifier),
                    rejected_reason = CASE WHEN EXCLUDED.kind IS NOT NULL THEN NULL
                                           ELSE COALESCE(EXCLUDED.rejected_reason,
                                                         complaints.targets.rejected_reason)
                                      END
                RETURNING *, (xmax = 0) AS was_new
            """, (complaint_number, raw_text, kind, identifier, channel_id, rejected_reason,
                  job_id))
            row = dict(cur.fetchone())
            return row, row.pop("was_new")

    # ------------------------------------------------------------------------- reading
    def case(self, complaint_number):
        """The complaint, or None."""
        with self._cur() as cur:
            cur.execute("SELECT * FROM complaints.cases WHERE complaint_number = %s",
                        (complaint_number,))
            row = cur.fetchone()
            return dict(row) if row else None

    def targets(self, complaint_number=None):
        """Every channel the complaint names, with the facts each state is decided from.

        `None` reads every complaint's targets in one pass. The console's work queue needs a
        state per target across all of them, and asking per complaint would be one of these
        joins per row on the screen. One query and one code path, so a listing and a detail
        page cannot come to disagree about what state something is in.

        **`channel_id` is resolved here, not written by a worker.** Nothing in the crawl knows
        this schema exists, so a column filled at resolve time would need the worker to learn
        about complaints -- a dependency pointing the wrong way for a feature the crawl does
        not serve. Instead the identifier is followed through the tables that already record
        the link: `observations`, which `SeedRepository.queue` writes on the way in and the
        worker resolves, then the channel's own username, then its aliases, because a channel
        renames and the handle a complaint carries is often the old one.

        Returned as plain values. Nothing here decides what a state is called.
        """
        with self._cur() as cur:
            cur.execute("""
                SELECT
                    t.complaint_number,
                    t.raw_text, t.kind, t.identifier, t.rejected_reason, t.added_at,
                    t.job_id,
                    COALESCE(t.channel_id, o.channel_id, cu.channel_id, al.channel_id)
                        AS channel_id,
                    rnc.kind AS settled,
                    task.status AS task_status,
                    task.task_type AS task_type,
                    ch.title, ch.username, ch.last_crawled, ch.member_count,
                    ch.restricted, ch.restriction_reason,
                    ch.effective_risk_score AS risk_score,
                    ch.effective_classifier_result AS classifier_result,
                    ch.status_state, ch.status_checked_at,
                    (SELECT count(*) FROM message_evidence m
                      WHERE m.channel_id = COALESCE(t.channel_id, o.channel_id,
                                                    cu.channel_id, al.channel_id)) AS messages
                FROM complaints.targets t

                -- The identifier a human gave, followed to the channel it turned out to be.
                --
                -- **LATERAL with LIMIT 1, not a plain join, and that is not tidiness.**
                -- `observations` holds one row per sighting, so a channel named three times
                -- has three rows for one identifier -- and a plain join multiplied the target
                -- by three. Seen live on complaint 214: 21 filed channels came back as 27
                -- rows, three of them repeated, with every state count inflated to match.
                -- `channel_aliases` fans out the same way once a channel has been renamed.
                LEFT JOIN LATERAL (
                    SELECT o2.channel_id FROM observations o2
                    WHERE o2.type = t.kind AND o2.identifier = t.identifier
                      AND o2.channel_id IS NOT NULL
                    ORDER BY o2.channel_id LIMIT 1
                ) o ON TRUE
                LEFT JOIN LATERAL (
                    SELECT c2.channel_id FROM channels c2
                    WHERE t.kind = %(username_kind)s AND lower(c2.username) = t.identifier
                    ORDER BY c2.channel_id LIMIT 1
                ) cu ON TRUE
                LEFT JOIN LATERAL (
                    SELECT a2.channel_id FROM channel_aliases a2
                    WHERE t.kind = %(username_kind)s AND lower(a2.alias) = t.identifier
                    ORDER BY a2.channel_id LIMIT 1
                ) al ON TRUE

                -- What the crawl concluded about the identifier and will not revisit.
                --
                -- **`lower()` on both sides, as every other reader of this table does.**
                -- `mark_invite_handled` stores `lower(identifier)`, while an invite hash is
                -- case-sensitive and is kept as filed here -- so a raw join matched nothing
                -- for exactly the targets whose outcome matters most. Complaint 214 had four
                -- invites Telegram had already answered ("approves join requests by hand")
                -- reported as `queued` for ever, because a missing skip-list row and an
                -- unstarted target are indistinguishable to `state_for`. There is an index on
                -- `lower(identifier)`, so this costs nothing.
                LEFT JOIN resolved_non_channels rnc
                       ON lower(rnc.identifier) = lower(t.identifier)

                -- Whatever is in flight for it, by channel once known and by identifier
                -- before that. A resolve is keyed by the text; a fetch by the channel.
                LEFT JOIN LATERAL (
                    SELECT ct.status, ct.task_type FROM crawl_tasks ct
                    WHERE ct.status IN ('PENDING', 'CLAIMED')
                      AND (ct.target_identifier = t.identifier
                           OR (ct.channel_id IS NOT NULL
                               AND ct.channel_id = COALESCE(t.channel_id, o.channel_id,
                                                            cu.channel_id, al.channel_id)))
                    ORDER BY ct.status DESC, ct.task_id DESC
                    LIMIT 1
                ) task ON TRUE

                LEFT JOIN channels ch
                       ON ch.channel_id = COALESCE(t.channel_id, o.channel_id,
                                                   cu.channel_id, al.channel_id)
                WHERE (%(number)s::bigint IS NULL OR t.complaint_number = %(number)s)
                ORDER BY t.complaint_number, t.added_at, t.raw_text
            """, {"number": complaint_number,
                  "username_kind": seed_kinds.PUBLIC_USERNAME})
            return [dict(r) for r in cur.fetchall()]

    def register(self, *, limit=200):
        """Every complaint, newest first, with how many channels each names."""
        with self._cur() as cur:
            cur.execute("""
                SELECT c.*, count(t.raw_text) AS targets
                FROM complaints.cases c
                LEFT JOIN complaints.targets t USING (complaint_number)
                GROUP BY c.complaint_number
                ORDER BY c.last_added_at DESC
                LIMIT %s
            """, (limit,))
            return [dict(r) for r in cur.fetchall()]
