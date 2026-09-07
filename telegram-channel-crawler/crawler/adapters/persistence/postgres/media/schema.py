"""DDL for the global `media` schema: blobs, OCR state, and the desktop worker roster.

**Why this is global and not per-run.** The text in an image does not depend on which crawl
run happened to download it, so keying OCR by content hash across every run means one operator
creative is read once rather than once per run that saw it. It also means the pull API reads
one queue instead of walking every run's schema looking for work — which, with runs being
created freely from the Control Center, would be an unbounded number of queries per claim.

Run isolation is preserved where it actually matters: `message_media` stays in the run schema,
because `channel_id` and `message_id` only mean anything there. What crosses the boundary is
the blob, which is just bytes, and `blob_runs` records which runs have seen it so an analyst
can still ask where an image came from.

There is deliberately **no foreign key** from a run's `message_media` to `media.objects`.
Resetting a run should not cascade into globally shared content, and a cross-schema FK would
couple every run's lifecycle to this one. The hash is the link; integrity is maintained by the
crawler being the only writer.

Additive only, same as `registry/schema.py`: safe to run repeatedly and against live data.
"""

DDL = """
CREATE SCHEMA IF NOT EXISTS media;

-- One row per distinct blob, ever, across every run.
CREATE TABLE IF NOT EXISTS media.objects (
    sha256          TEXT PRIMARY KEY,
    size_bytes      BIGINT NOT NULL,
    format          TEXT,              -- sniffed from magic bytes, never from Telegram
    mime            TEXT,
    first_seen      TIMESTAMP NOT NULL DEFAULT NOW(),

    -- PENDING  : waiting for a desktop
    -- LEASED   : a desktop holds it; leased_until says for how long
    -- DONE     : ocr_text is authoritative
    -- SKIPPED  : never worth reading (thumbnail, video, unrecognised) — ocr_skip_reason says
    -- FAILED   : tried and gave up after too many attempts; last_error says why
    ocr_state       TEXT NOT NULL DEFAULT 'PENDING',
    ocr_skip_reason TEXT,
    ocr_text        TEXT,
    ocr_engine      TEXT,              -- which desktop/engine produced it, for reproducibility
    ocr_at          TIMESTAMP,

    attempts        INT NOT NULL DEFAULT 0,
    leased_by       TEXT,
    leased_until    TIMESTAMP,
    last_error      TEXT
);

-- Partial index on exactly the rows a claim looks at. The table is dominated by DONE and
-- SKIPPED rows within a day of switching media on, and a full index would spend most of its
-- size on rows no claim will ever read.
CREATE INDEX IF NOT EXISTS media_objects_claimable_idx
    ON media.objects (first_seen)
    WHERE ocr_state IN ('PENDING', 'LEASED');

-- Which runs have seen a blob. Answers "where did this image come from" without a foreign
-- key, and lets a run be reported on without scanning its message_media.
CREATE TABLE IF NOT EXISTS media.blob_runs (
    sha256  TEXT NOT NULL,
    run     TEXT NOT NULL,
    seen_at TIMESTAMP NOT NULL DEFAULT NOW(),
    PRIMARY KEY (sha256, run)
);

-- Telegram's own file id -> the hash we stored it under. Global because a Telegram file id
-- is global: the same upload reposted into a channel in another run is the same file, and
-- skipping that download is the point.
--
-- TEXT, not BIGINT. `message.file.id` is an integer for photos but a base64-ish string for
-- documents and stickers ("CAADAQADyQcAAgWfSEdeguN2Jw2b6wI"), and the BIGINT this started as
-- made every such attachment raise InvalidTextRepresentation. The worker classifies an
-- unrecognised error as *retryable* -- correct in general, fail-closed rather than abandoning
-- channels -- so the task retried forever and the whole queue stopped behind one sticker.
-- A file id is an opaque identifier; TEXT is what it always was.
CREATE TABLE IF NOT EXISTS media.telegram_file_ids (
    file_id TEXT PRIMARY KEY,
    sha256  TEXT NOT NULL,
    seen_at TIMESTAMP NOT NULL DEFAULT NOW()
);

-- For installations created before the type was corrected.
ALTER TABLE media.telegram_file_ids ALTER COLUMN file_id TYPE TEXT;

-- The OCR desktops. One row per machine, so a compromised or decommissioned one can be
-- switched off without disturbing the others.
CREATE TABLE IF NOT EXISTS media.workers (
    worker_id   SERIAL PRIMARY KEY,
    name        TEXT NOT NULL UNIQUE,
    token_hash  TEXT NOT NULL UNIQUE,
    is_active   BOOLEAN NOT NULL DEFAULT TRUE,
    created_at  TIMESTAMP NOT NULL DEFAULT NOW(),
    created_by  TEXT,
    last_seen_at TIMESTAMP,
    last_ip     TEXT,
    claimed_total INT NOT NULL DEFAULT 0,
    completed_total INT NOT NULL DEFAULT 0
);

-- Only the hash of a worker's token is stored, exactly as for analyst sessions: a database
-- leak must not yield credentials that let a machine pull evidence images.
"""


def ensure_schema(conn):
    """Create the media schema and its tables if they are not already there."""
    with conn.cursor() as cur:
        cur.execute(DDL)
