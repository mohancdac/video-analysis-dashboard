"""DDL for the `complaints` schema: complaints filed from outside, and the channels they name.

**Why this is global rather than part of the dataset.** A complaint is a statement from outside
about the world -- somebody filed it, naming these channels, on this date. That does not stop
being true when `reset_run` empties `public`, and reconstructing "which channels did complaint
4417 name" from live data fails exactly when it matters most: after a named channel has been
banned and has dropped out of the corpus. Same argument as `crawl.seeds`.

**There is deliberately no `state` column.** A target's state is derived on read from the queue
and the channel row -- see `domain/policy/complaints.state_for`. Storing it would be a second
copy of a fact those tables already hold, and it would go stale the moment a worker finished
something, with nothing to say so. `rejected_reason` is the one exception, and it is not the
same kind of thing: it records a decision taken at intake that nothing downstream can
reconstruct, because a rejected target was never queued and left no trace anywhere else.

Additive only, same as `crawl/schema.py`, `media/schema.py`, `intel/schema.py` and
`research/schema.py`.
"""

DDL = """
CREATE SCHEMA IF NOT EXISTS complaints;

CREATE TABLE IF NOT EXISTS complaints.cases (
    -- THEIR number, a plain positive integer assigned by the complaint-tracking tool. We do
    -- not invent a format and do not validate one we made up; the only rule is that it is a
    -- number and it is theirs.
    complaint_number  BIGINT PRIMARY KEY CHECK (complaint_number > 0),

    -- `svc:<name>`, taken from the bearer token and never from a field in the body. A caller
    -- that names itself is a caller that can name somebody else.
    filed_by          TEXT NOT NULL,

    received_at       TIMESTAMP NOT NULL DEFAULT NOW(),

    -- **Their date, not ours.** `received_at` is when this row was written; this is when the
    -- complaint was received by the office that filed it, which is the date printed on the
    -- report and built into its identifier. Only they know it, so it arrives on the filing.
    -- NULL is ordinary: a complaint filed before this existed, or by a caller that omits it.
    complaint_date    DATE,

    -- A complaint grows: more channels arrive against the same number as the filing officer
    -- learns more. That is the normal way this is used, not an error, so the re-filing is
    -- counted rather than refused -- the same reading `crawl.seeds.times_submitted` takes.
    last_added_at     TIMESTAMP NOT NULL DEFAULT NOW(),
    submissions       INT NOT NULL DEFAULT 1,

    note              TEXT
);

CREATE TABLE IF NOT EXISTS complaints.targets (
    complaint_number  BIGINT NOT NULL
        REFERENCES complaints.cases (complaint_number) ON DELETE CASCADE,

    -- Exactly what they sent, before normalisation. An identifier we normalised wrongly is
    -- unrecoverable without it, and their tool will quote its own string back at us when it
    -- asks what became of a channel.
    raw_text          TEXT NOT NULL,

    kind              TEXT,      -- PUBLIC_USERNAME | PRIVATE_INVITE | CHANNEL_ID
    identifier        TEXT,      -- normalised; NULL when parse_target refused it
    channel_id        BIGINT,    -- written when the resolve lands

    -- Set only at intake, and only for a target we could not parse. Everything else about a
    -- target's fate is derived; this is the one outcome that leaves no trace elsewhere,
    -- because a rejected target was never queued.
    rejected_reason   TEXT,

    -- THEIRS, and never invented here. Their callback resolves a job on the job id, so
    -- without it a finished result cannot be pushed back at all -- it can only be polled for.
    -- NULL is ordinary: a target filed before this existed, or by a caller that only polls.
    job_id            TEXT,

    added_at          TIMESTAMP NOT NULL DEFAULT NOW(),

    -- One row per named target per complaint, so re-filing is idempotent and a channel named
    -- twice in one complaint is one row.
    PRIMARY KEY (complaint_number, raw_text)
);

-- "Which complaints name this channel" -- asked by the console when an analyst opens a case
-- file, and by the report route to check that a complaint may see a channel at all.
CREATE INDEX IF NOT EXISTS complaints_targets_channel_idx
    ON complaints.targets (channel_id) WHERE channel_id IS NOT NULL;

-- "What is still outstanding" -- the console's work queue reads by complaint.
CREATE INDEX IF NOT EXISTS complaints_targets_case_idx
    ON complaints.targets (complaint_number);

-- Additive, for a table that already exists in every deployment that filed anything.
ALTER TABLE complaints.targets ADD COLUMN IF NOT EXISTS job_id TEXT;

-- Additive, for a deployment whose cases table predates the date being sent.
ALTER TABLE complaints.cases ADD COLUMN IF NOT EXISTS complaint_date DATE;

-- What we have told the complaint-tracking tool, when, and whether it landed.
--
-- **This is not the state table the header refuses.** A target's state stays derived. This
-- records a COMMUNICATION -- an outbound POST, its attempts, its answer -- which is a fact of
-- ours that nothing else holds and that cannot go stale, because what we said last Tuesday
-- does not change when a worker finishes something today.
--
-- A row is written when we decide to send, never at filing: no row means nothing has become
-- deliverable yet, which keeps "is there anything to do" one indexed query.
CREATE TABLE IF NOT EXISTS complaints.deliveries (
    complaint_number  BIGINT NOT NULL,
    raw_text          TEXT   NOT NULL,

    -- What we told them. Their model is binary: completed | failed.
    outcome           TEXT   NOT NULL,
    -- Our own eight-state name for the same moment. Kept beside it because `failed` alone
    -- loses whether it was unreachable, not_a_channel or rejected -- the first question
    -- anybody asks when a result is disputed.
    state_sent        TEXT   NOT NULL,

    attempts          INT    NOT NULL DEFAULT 0,
    next_attempt_at   TIMESTAMP,     -- NULL once delivered, or once given up on
    delivered_at      TIMESTAMP,
    http_status       INT,
    last_error        TEXT,

    created_at        TIMESTAMP NOT NULL DEFAULT NOW(),

    PRIMARY KEY (complaint_number, raw_text),
    FOREIGN KEY (complaint_number, raw_text)
        REFERENCES complaints.targets (complaint_number, raw_text) ON DELETE CASCADE
);

-- "What is due to be sent" -- the dispatcher's only query.
CREATE INDEX IF NOT EXISTS complaints_deliveries_due_idx
    ON complaints.deliveries (next_attempt_at) WHERE next_attempt_at IS NOT NULL;
"""


def ensure_schema(conn):
    """Create the complaints schema and its tables if they are not already there."""
    with conn.cursor() as cur:
        cur.execute(DDL)


def ensure_case_columns(conn):
    """Add `cases` columns a live database predates. Cheap and idempotent.

    **The `ALTER` inside `DDL` is not enough.** `DDL` runs at `ensure_schema` time and nothing
    calls that in a running deployment -- so a column added to the string reaches a fresh
    install and never reaches the database that has been taking filings for months. The
    writer then names a column that is not there and every filing answers 500.

    That is the same failure `ensure_url_status` exists for, and it cost this feature a live
    outage on 2026-09-21: the other team filed a channel against an existing complaint and got
    a 500, and so would every other filing, with or without a date.
    """
    with conn.cursor() as cur:
        cur.execute("ALTER TABLE complaints.cases "
                    "ADD COLUMN IF NOT EXISTS complaint_date DATE")
