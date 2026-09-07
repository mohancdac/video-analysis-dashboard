"""PostgreSQL database layer for the Telegram channel crawler."""

import json
import datetime
from contextlib import contextmanager
import psycopg2
from psycopg2.extras import Json, DictCursor

import config
from crawler.domain.policy import claims
from crawler.domain.policy import frontier

# Liveness of every website a channel promotes: does the site still resolve and answer?
# Kept in its own constant because the Investigation page creates it lazily — the table
# arrived after most run schemas already existed, and CREATE TABLE IF NOT EXISTS inside
# SCHEMA only runs at init_db time, which nobody re-runs for a finished crawl.
URL_STATUS_DDL = """
CREATE TABLE IF NOT EXISTS url_status (
    target      TEXT PRIMARY KEY,          -- what we were asked to check (bare domain or full URL)
    probed_url  TEXT,                      -- the URL actually requested (scheme filled in)
    verdict     TEXT NOT NULL,             -- live / blocked / dead / unknown
    detail      TEXT,                      -- human-readable reason ("404 Not Found", "DNS does not resolve")
    http_status INT,
    final_url   TEXT,                      -- after redirects; a parked/seized page shows up here
    page_title  TEXT,
    elapsed_ms  INT,
    checked_at  TIMESTAMP NOT NULL DEFAULT NOW()
);
"""

# Domains an analyst has judged irrelevant to this run. Separate from the built-in noise list
# in crawler.domain.extraction.extractors because it is per-run, editable from the UI and shared across the team —
# one person cleaning up the website list cleans it up for everyone. Display-only: nothing
# here affects extraction or scoring.
DOMAIN_SUPPRESSION_DDL = """
CREATE TABLE IF NOT EXISTS domain_suppressions (
    domain       TEXT PRIMARY KEY,
    reason       TEXT,
    suppressed_by TEXT,
    created_at   TIMESTAMP NOT NULL DEFAULT NOW()
);
"""

# References a channel makes while calling the target its backup/successor ("join our backup
# @xyz", "if this channel is banned join @xyz"). Stored per message with the verbatim snippet
# so every flag is auditable back to the sentence that produced it — this drives crawl
# priority, and a scheduling decision no one can check is a scheduling decision no one trusts.
CHANNEL_PROMOTIONS_DDL = """
CREATE TABLE IF NOT EXISTS channel_promotions (
    from_channel_id BIGINT NOT NULL,
    ref_key         TEXT NOT NULL,
    message_id      BIGINT NOT NULL,
    to_channel_id   BIGINT,
    promo_kind      TEXT NOT NULL,      -- 'backup' (explicit) or 'successor_hint' (weaker)
    keyword         TEXT,               -- the phrase that fired
    distance        INT,                -- words between the phrase and the link
    before_link     BOOLEAN,            -- phrase came before the link
    confidence      REAL,
    snippet         TEXT,               -- verbatim message window, the evidence
    message_date    TIMESTAMP,
    detected_at     TIMESTAMP NOT NULL DEFAULT NOW(),
    PRIMARY KEY (from_channel_id, ref_key, message_id)
);
CREATE INDEX IF NOT EXISTS idx_channel_promotions_ref ON channel_promotions (lower(ref_key));
CREATE INDEX IF NOT EXISTS idx_channel_promotions_to ON channel_promotions (to_channel_id);
"""

# Which message carried which image. Created lazily like the two above, because every
# existing run's schema predates it.
#
# ONLY the link lives per-run. The blob registry and OCR state are global, in the `media`
# schema (crawler/adapters/persistence/postgres/media/schema.py), because the text in an image
# does not depend on which run downloaded it — keying OCR by content hash across every run
# means one operator creative is read once rather than once per run that saw it, and the pull
# API reads one queue instead of walking every run schema looking for work.
#
# `channel_id` and `message_id` only mean anything inside a run, so the association stays here.
# There is deliberately no foreign key to media.objects: resetting a run must not cascade into
# globally shared content.
MEDIA_DDL = """
CREATE TABLE IF NOT EXISTS message_media (
    channel_id BIGINT NOT NULL,
    message_id BIGINT NOT NULL,
    sha256     TEXT NOT NULL,
    -- Album siblings each carry their own image while the caption sits on only one of them;
    -- kept so a set posted together can be reassembled.
    grouped_id BIGINT,
    PRIMARY KEY (channel_id, message_id, sha256)
);

CREATE INDEX IF NOT EXISTS idx_message_media_sha ON message_media (sha256);

-- When this channel was last scored WITH the image text available at the time. A channel is
-- stale when any blob it carries was OCR'd after this. Kept as a timestamp rather than a
-- dirty flag on purpose: the OCR result arrives at the GLOBAL api, which would otherwise have
-- to walk blob_runs into every run schema, inside a request handler, to set flags. A timestamp
-- turns "which channels have unread image text" into a join and keeps the submit path fast.
ALTER TABLE channels ADD COLUMN IF NOT EXISTS ocr_scored_at TIMESTAMP;
"""

SCHEMA = """
CREATE TABLE IF NOT EXISTS channels (
    channel_id   BIGINT PRIMARY KEY,
    -- The tier this channel was crawled at, as a frontier origin. Recorded on the *channel*
    -- rather than only on the task because it is what references discovered here inherit
    -- from: a lead's priority has to reach past the seed itself, decaying with distance, or
    -- the crawler follows one channel and then abandons the trail.
    crawl_origin INT,
    first_seen   TIMESTAMP NOT NULL DEFAULT NOW(),
    last_seen    TIMESTAMP NOT NULL DEFAULT NOW(),
    username     TEXT,
    title        TEXT,
    description  TEXT,
    member_count INT,
    is_broadcast BOOLEAN,
    niche_match  INT DEFAULT 0,
    status       TEXT NOT NULL DEFAULT 'DISCOVERED',
    visibility   TEXT NOT NULL DEFAULT 'UNKNOWN',
    priority     INT DEFAULT 0,
    discovered_from BIGINT,
    claimed_by   TEXT,
    claimed_at   TIMESTAMP,
    claimed_until TIMESTAMP,
    last_crawled TIMESTAMP,
    full_fetched_at TIMESTAMP,
    language VARCHAR DEFAULT 'Unknown',
    risk_score INTEGER DEFAULT 0,
    classifier_result VARCHAR DEFAULT 'Unclassified',
    classifier_reasons JSONB DEFAULT '[]'::jsonb,
    -- Does this channel address an INDIAN audience? The niche is India-targeting gambling,
    -- and language alone can't tell us (most such channels operate in English/Hinglish).
    -- Used for labelling/filtering; crawl expansion is deliberately NOT gated on it.
    targets_india BOOLEAN DEFAULT FALSE,
    india_signals JSONB DEFAULT '[]'::jsonb,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS observations (
    obs_id    SERIAL PRIMARY KEY,
    type      TEXT NOT NULL,
    identifier TEXT NOT NULL,
    discovered_at TIMESTAMP NOT NULL DEFAULT NOW(),
    from_channel BIGINT,
    channel_id BIGINT,
    UNIQUE(type, identifier, from_channel)
);

CREATE TABLE IF NOT EXISTS channel_aliases (
    channel_id BIGINT,
    alias TEXT,
    first_seen TIMESTAMP NOT NULL DEFAULT NOW(),
    last_seen TIMESTAMP NOT NULL DEFAULT NOW(),
    PRIMARY KEY(channel_id, alias)
);

CREATE TABLE IF NOT EXISTS accounts (
    account_id   SERIAL PRIMARY KEY,
    name         TEXT,
    session_file TEXT,
    status       TEXT,
    last_activity TIMESTAMP,
    joins_today  INT DEFAULT 0,
    joins_hour   INT DEFAULT 0,
    flood_until  TIMESTAMP,
    is_active    BOOLEAN DEFAULT TRUE
);

CREATE TABLE IF NOT EXISTS channel_access (
    channel_id         BIGINT NOT NULL,
    account_id         INT NOT NULL REFERENCES accounts(account_id),
    access_hash        BIGINT,
    capability         TEXT DEFAULT 'UNKNOWN',
    join_method        TEXT,
    join_blocked_reason TEXT,
    joined_at          TIMESTAMP,
    left_at            TIMESTAMP,
    last_verified      TIMESTAMP,
    PRIMARY KEY (channel_id, account_id)
);

CREATE TABLE IF NOT EXISTS crawl_tasks (
    task_id    SERIAL PRIMARY KEY,
    channel_id BIGINT,
    target_identifier TEXT,
    task_type  TEXT NOT NULL,
    priority   INT DEFAULT 0,
    -- Who asked for this work, as a frontier.ORIGINS value. Sorts *before* priority in the
    -- claim ordering: priority ranks evidence strength, which is a different question from
    -- whether a human is waiting. Defaults to DISCOVERED so anything queued by the crawl
    -- itself lands in the bottom tier without every call site having to say so.
    origin     INT NOT NULL DEFAULT 10,
    status     TEXT NOT NULL DEFAULT 'PENDING',
    assigned_to TEXT,
    created_at TIMESTAMP NOT NULL DEFAULT NOW(),
    started_at TIMESTAMP,
    finished_at TIMESTAMP,
    retry_count INT DEFAULT 0,
    -- Per-task options the scheduler does not need but the handler does, e.g. an analyst
    -- asking for {"limit": 1000} on a re-fetch instead of the global MESSAGES_PER_CHANNEL.
    params     JSONB
);

CREATE TABLE IF NOT EXISTS raw_messages (
    channel_id    BIGINT NOT NULL,
    msg_id        BIGINT NOT NULL,
    message_json  JSONB,
    created_at    TIMESTAMP DEFAULT NOW(),
    PRIMARY KEY(channel_id, msg_id)
);

CREATE TABLE IF NOT EXISTS edges (
    id              SERIAL PRIMARY KEY,
    from_channel_id BIGINT NOT NULL,
    ref_key         TEXT NOT NULL,
    to_channel_id   BIGINT,
    edge_type       TEXT NOT NULL,
    message_id      BIGINT NOT NULL,
    message_date    TIMESTAMP,
    UNIQUE(from_channel_id, ref_key, edge_type, message_id)
);

CREATE TABLE IF NOT EXISTS message_evidence (
    channel_id   BIGINT NOT NULL,
    message_id   BIGINT NOT NULL,
    message_date TIMESTAMP,
    raw_text     TEXT NOT NULL DEFAULT '',
    has_media    BOOLEAN NOT NULL DEFAULT FALSE,
    PRIMARY KEY (channel_id, message_id)
);

CREATE TABLE IF NOT EXISTS urls (
    id SERIAL PRIMARY KEY,
    url TEXT UNIQUE NOT NULL
);
CREATE TABLE IF NOT EXISTS domains (
    id SERIAL PRIMARY KEY,
    domain TEXT UNIQUE NOT NULL
);
CREATE TABLE IF NOT EXISTS crypto_wallets (
    id SERIAL PRIMARY KEY,
    wallet_type TEXT NOT NULL,
    address TEXT UNIQUE NOT NULL
);
CREATE TABLE IF NOT EXISTS emails (
    id SERIAL PRIMARY KEY,
    email TEXT UNIQUE NOT NULL
);
CREATE TABLE IF NOT EXISTS phone_numbers (
    id SERIAL PRIMARY KEY,
    phone TEXT UNIQUE NOT NULL
);

-- UPI IDs (Indian payment VPAs, e.g. 98765@ybl) are the deposit rail for Indian gambling
-- channels and tie a channel to a traceable bank/merchant account — a first-class IOC.
CREATE TABLE IF NOT EXISTS upi_ids (
    id SERIAL PRIMARY KEY,
    upi_id TEXT UNIQUE NOT NULL
);

CREATE TABLE IF NOT EXISTS message_urls (
    channel_id BIGINT,
    message_id BIGINT,
    url_id INT REFERENCES urls(id),
    PRIMARY KEY (channel_id, message_id, url_id)
);
CREATE TABLE IF NOT EXISTS message_domains (
    channel_id BIGINT,
    message_id BIGINT,
    domain_id INT REFERENCES domains(id),
    PRIMARY KEY (channel_id, message_id, domain_id)
);
CREATE TABLE IF NOT EXISTS message_crypto_wallets (
    channel_id BIGINT,
    message_id BIGINT,
    wallet_id INT REFERENCES crypto_wallets(id),
    PRIMARY KEY (channel_id, message_id, wallet_id)
);
CREATE TABLE IF NOT EXISTS message_emails (
    channel_id BIGINT,
    message_id BIGINT,
    email_id INT REFERENCES emails(id),
    PRIMARY KEY (channel_id, message_id, email_id)
);
-- `source` records WHICH RULE found the number, because they are not equally trustworthy:
-- a number in a wa.me link IS the contact by construction, while a bare ten-digit number
-- next to the word "contact" is an inference. Both belong in the index; collapsing them
-- would leave an analyst unable to tell which is which. See domain/extraction/phones.py.
CREATE TABLE IF NOT EXISTS message_phone_numbers (
    channel_id BIGINT,
    message_id BIGINT,
    phone_id INT REFERENCES phone_numbers(id),
    source TEXT,
    PRIMARY KEY (channel_id, message_id, phone_id)
);
-- `source` records WHERE the IOC was seen: 'text' (message body) or, once OCR lands,
-- 'ocr' / 'qr' (read out of an attached image). Provenance matters for a forensic tool —
-- a reviewer must be able to tell a captioned UPI from one read off a payment screenshot.
CREATE TABLE IF NOT EXISTS message_upi_ids (
    channel_id BIGINT,
    message_id BIGINT,
    upi_id_ref INT REFERENCES upi_ids(id),
    source TEXT NOT NULL DEFAULT 'text',
    PRIMARY KEY (channel_id, message_id, upi_id_ref)
);

-- Bots are shared infrastructure, not channels: the same bot often appears across
-- many channels run by one operator. Modeled like domains/wallets (a shared entity),
-- with a channel-level junction so "which channels share bot X" is a direct query.
CREATE TABLE IF NOT EXISTS bots (
    id SERIAL PRIMARY KEY,
    username TEXT UNIQUE NOT NULL,
    first_seen TIMESTAMP NOT NULL DEFAULT NOW()
);
CREATE TABLE IF NOT EXISTS channel_bots (
    channel_id    BIGINT NOT NULL,
    bot_id        INT NOT NULL REFERENCES bots(id),
    mention_count INT NOT NULL DEFAULT 1,
    first_seen    TIMESTAMP NOT NULL DEFAULT NOW(),
    last_seen     TIMESTAMP NOT NULL DEFAULT NOW(),
    PRIMARY KEY (channel_id, bot_id)
);

-- Channel admins/owners are the operators we care about (a person running several
-- channels is a strong operator link). Fetched per crawled channel via get_participants.
CREATE TABLE IF NOT EXISTS channel_admins (
    channel_id   BIGINT NOT NULL,
    tg_user_id   BIGINT NOT NULL,
    username     TEXT,
    display_name TEXT,
    role         TEXT NOT NULL DEFAULT 'admin',   -- 'creator' (owner) or 'admin'
    first_seen   TIMESTAMP NOT NULL DEFAULT NOW(),
    last_seen    TIMESTAMP NOT NULL DEFAULT NOW(),
    PRIMARY KEY (channel_id, tg_user_id)
);

-- Lightweight skip-list of @handles confirmed NOT to be channels (plain users, etc.).
-- Not a user store — just enough to avoid re-resolving the same non-channel repeatedly.
CREATE TABLE IF NOT EXISTS resolved_non_channels (
    identifier TEXT PRIMARY KEY,
    kind       TEXT,
    first_seen TIMESTAMP NOT NULL DEFAULT NOW()
);
""" + URL_STATUS_DDL + DOMAIN_SUPPRESSION_DDL + CHANNEL_PROMOTIONS_DDL

# The effective verdict, computed by Postgres so no query can compute it differently.
#
# An analyst's override lives in `manual_*` and must not be written into the classifier's
# own columns (see the note beside them below). That left every reader responsible for
# remembering to resolve the two, and almost none of them did: an escalation reached the
# Investigation page and nothing else -- not the Dashboard, not the CSV, not the reports,
# and not the crawl frontier, which gates expansion on `classifier_result` and so kept a
# channel's references shut after an analyst had declared it High Risk. A COALESCE spelled
# out at each call site would have the same failure mode as the two copies it replaces.
#
# The CHECK is what lets the score be a plain COALESCE. `domain/policy/risk.effective`
# falls back to `DEFAULT_SCORES[class]` when a manual class carries no score; copying that
# table into SQL would be a second definition of the rule, so instead the state it exists
# to handle is made unrepresentable. `risk.validate` already never produces it.
EFFECTIVE_RISK_DDL = """
DO $$ BEGIN
    ALTER TABLE channels ADD CONSTRAINT manual_risk_is_complete
        CHECK (manual_classifier_result IS NULL OR manual_risk_score IS NOT NULL);
EXCEPTION WHEN duplicate_object THEN NULL; END $$;
ALTER TABLE channels ADD COLUMN IF NOT EXISTS effective_risk_score INT
    GENERATED ALWAYS AS (COALESCE(manual_risk_score, risk_score)) STORED;
ALTER TABLE channels ADD COLUMN IF NOT EXISTS effective_classifier_result TEXT
    GENERATED ALWAYS AS (COALESCE(manual_classifier_result, classifier_result)) STORED;
"""

# Why a task is not done.
#
# `fail_task` recorded the status and nothing else, so all 338 FAILED rows in the live queue
# said only that they failed and the reason lived in the worker's stdout, which rolls. Both
# sibling queues already carry one — `crawl.seeds.last_error` and `media.objects.last_error` —
# and this is the same question the Seeds page answers under "Why": most of these are ordinary
# outcomes (a dead handle, an expired invite, an identifier that was never a channel) rather
# than incidents, and a failed list is unreadable without being able to tell those apart from
# a flood wait or a bug.
#
# `last_error_at` is separate from `finished_at` because a *retryable* failure puts the task
# back to PENDING and leaves `finished_at` NULL. Without its own timestamp there would be no
# way to tell a task that failed an hour ago from one that failed in July.
TASK_ERROR_DDL = """
ALTER TABLE crawl_tasks ADD COLUMN IF NOT EXISTS last_error TEXT;
ALTER TABLE crawl_tasks ADD COLUMN IF NOT EXISTS last_error_at TIMESTAMP;
"""

#: A reason is a sentence, not a log. Truncated centrally in `fail_task` rather than at each
#: call site, because a limit every caller has to remember is a limit that eventually lets a
#: 40KB traceback into a queue row.
TASK_ERROR_MAX = 500

# How far a task has got. The same question as `last_error` asks -- why is this row not done
# yet -- and the same answer: it belongs on the queue row, because the queue row is the thing
# a person is looking at while they wait.
#
# It is scheduling state, not the target's metadata, so it does not breach the rule that a
# crawl_tasks row holds an identifier and nothing describing the channel. `progress` says how
# much of *this task* is left; nothing in it survives the task.
#
# A separate `progress_at` column rather than trusting the `at` inside the blob: the blob is
# written by a worker whose clock is its own, and staleness is measured against the database's
# NOW(). Two workers, two clocks, one queue -- and "no update for four minutes" is exactly the
# reading that must not come from the machine that has gone quiet.
TASK_PROGRESS_DDL = """
ALTER TABLE crawl_tasks ADD COLUMN IF NOT EXISTS progress JSONB;
ALTER TABLE crawl_tasks ADD COLUMN IF NOT EXISTS progress_at TIMESTAMP;
"""

# Column additions for schemas created before a field existed. CREATE TABLE IF NOT EXISTS
# does NOT add columns to an already-existing table, so every new column on an existing
# table must be listed here too — init_db applies these after SCHEMA for every run.
MIGRATIONS = """
-- The dedup checks in `create_resolve_task_if_new` filter on lower(...), and a plain index on
-- the column cannot serve that -- Postgres needs the expression indexed. Without these, every
-- check was a sequential scan, and `schedule_new_targets` calls it once per candidate.
--
-- Measured on the live dataset (112,094 observations, 11,749 channels): one scheduler tick
-- took **139 seconds and created 0 tasks**, and it runs after EVERY completed task. About 90%
-- of each worker's cycle was this. It also caused the "Server closed the connection" warnings
-- in the worker logs -- Telegram drops an idle connection, and the worker was idle on Telegram
-- for over two minutes at a time while Postgres scanned.
--
-- With the three indexes: 11.15ms per check -> 0.41ms, a 27x speedup, 91s -> 3.3s per tick.
CREATE INDEX IF NOT EXISTS idx_channels_lower_username ON channels (lower(username));
CREATE INDEX IF NOT EXISTS idx_channel_aliases_lower_alias ON channel_aliases (lower(alias));
CREATE INDEX IF NOT EXISTS idx_observations_lower_identifier ON observations (lower(identifier));
-- The "is there already an open resolve for this?" check. Almost every candidate hits it --
-- that is why a tick creates 0 tasks -- so it was the single most expensive statement in the
-- loop at 2.46ms x 8,167 = 20s per tick, all of it sequentially scanning 17,157 rows.
CREATE INDEX IF NOT EXISTS idx_crawl_tasks_lower_target
    ON crawl_tasks (lower(target_identifier));
CREATE INDEX IF NOT EXISTS idx_resolved_non_channels_lower
    ON resolved_non_channels (lower(identifier));
-- An account taken off the console's list. Hidden, never deleted: the row owns this
-- account's `channel_access`, and for most accounts here the majority of those channels are
-- addressable by no other account at all -- 1,622 of `vedant_session`'s 1,777, measured
-- 2026-09-02. Signing the account in again clears this and everything is exactly as it was.
ALTER TABLE accounts ADD COLUMN IF NOT EXISTS hidden_at TIMESTAMP;
ALTER TABLE channels ADD COLUMN IF NOT EXISTS targets_india BOOLEAN DEFAULT FALSE;
ALTER TABLE channels ADD COLUMN IF NOT EXISTS india_signals JSONB DEFAULT '[]'::jsonb;
-- Telegram geo-blocks channels that "violated local laws"; the block is applied per ACCOUNT
-- region, so an Indian (+91) account reading an India-restricted gambling channel gets an
-- empty history with no error. Recording the restriction keeps that from looking like an
-- ordinary empty channel (it previously completed as DONE with 0 messages).
ALTER TABLE channels ADD COLUMN IF NOT EXISTS restricted BOOLEAN DEFAULT FALSE;
ALTER TABLE channels ADD COLUMN IF NOT EXISTS restriction_reason TEXT;
-- When GetFullChannel last succeeded for this channel. member_count/description alone can't
-- say whether we ever asked: plenty of channels have no bio, so "description IS NULL" would
-- mark them pending forever and re-spend an API call on every pass. This records the attempt.
ALTER TABLE channels ADD COLUMN IF NOT EXISTS full_fetched_at TIMESTAMP;
-- Per-task options (see the crawl_tasks definition). Added for analyst-requested re-fetches
-- that ask for a different message count than the global config default.
ALTER TABLE crawl_tasks ADD COLUMN IF NOT EXISTS params JSONB;
-- Which rule found a phone number (see message_phone_numbers). Rows written before this
-- column keep NULL, which reads correctly: the old rule recorded no provenance, and one
-- cannot be attributed to them after the fact.
ALTER TABLE message_phone_numbers ADD COLUMN IF NOT EXISTS source TEXT;
-- An analyst's judgement, kept separate from the classifier's. These are NOT written to
-- risk_score/classifier_result: reclassify_run and rescore_channel overwrite those wholesale,
-- so an override stored there would be silently undone the next time either ran. The
-- effective values are COALESCE(manual, computed) -- see domain/policy/risk.py.
ALTER TABLE channels ADD COLUMN IF NOT EXISTS manual_risk_score INT;
ALTER TABLE channels ADD COLUMN IF NOT EXISTS manual_classifier_result TEXT;
ALTER TABLE channels ADD COLUMN IF NOT EXISTS manual_risk_reason TEXT;
ALTER TABLE channels ADD COLUMN IF NOT EXISTS manual_risk_by TEXT;
ALTER TABLE channels ADD COLUMN IF NOT EXISTS manual_risk_at TIMESTAMP;
""" + EFFECTIVE_RISK_DDL + """
-- When a liveness check last ran, and what it found. Separate from `last_crawled`, which says
-- when messages were read: a restricted channel serves an EMPTY history with no error, so a
-- successful-looking crawl is not evidence the channel is up. Without a check time, "live"
-- cannot be told apart from "nobody has looked", and those are opposite conclusions --
-- the same argument docs/unified-index.md makes for observation time beside event time.
ALTER TABLE channels ADD COLUMN IF NOT EXISTS status_state TEXT;
ALTER TABLE channels ADD COLUMN IF NOT EXISTS status_checked_at TIMESTAMP;
ALTER TABLE channels ADD COLUMN IF NOT EXISTS status_checked_by TEXT;
""" + TASK_ERROR_DDL + TASK_PROGRESS_DDL

# --------------------------------------------------------------------------- Runs
# One dataset. `run` is still threaded through every signature and pinned to `default`,
# which lives in the pre-existing `public` schema; `schema_for_run` is where that mapping
# is decided, once.
#
# There is no longer an *active* run. `_ACTIVE_RUN` was a process global that `get_db()`
# fell back to, set from `CRAWLER_RUN`, from `active_run.txt`, or by whoever called
# `set_active_run` last — so in a Streamlit process serving several analysts, one analyst's
# selection silently redirected another's queries. `connection.run_connection` was written
# to refuse exactly that guess, and this block is the last of it: removed 2026-08-25 with
# `active_run.txt`, `runstate.py` and the create/clone/delete lifecycle.

DEFAULT_RUN = "default"

# One definition, in the layered home. These were byte-identical copies and
# `tests/test_connection.py` existed to assert they had not drifted — a test that only ever
# needed to exist because there were two. `connection.py` imports nothing from here, so the
# dependency runs one way.
from crawler.adapters.persistence.postgres import connection as _connection  # noqa: E402

#: Re-bound, not reimplemented. Callers still say `db_pg.sanitize_run_name`, and
#: `tests/test_connection.py` asserts these are the *same objects* — comparing outputs
#: cannot tell a shared function from two that happen to agree today.
sanitize_run_name = _connection.sanitize_run_name
schema_for_run = _connection.schema_for_run


@contextmanager
def get_db(run=None):
    """Opens a connection with search_path bound to the run's schema.

    search_path is set as a libpq connection *option* (not a cursor `SET`), so no implicit
    transaction is opened — callers can still flip conn.autocommit before their first query.
    """
    schema = schema_for_run(run)
    search_path = "public" if schema == "public" else f"{schema},public"  # schema is sanitized
    conn = psycopg2.connect(config.DB_DSN, options=f"-c search_path={search_path}")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


#: A fixed key for the advisory lock that serialises schema DDL across workers. Any constant
#: works as long as nothing else in this database uses it; written in hex so it is
#: recognisable in `pg_locks`. `worker._INTEL_LOCK_KEY` is the other one.
_MIGRATION_LOCK_KEY = 0x0DD10


def init_db(drop_first=False, run=None):
    """Creates the schema and tables for a run.

    No longer registers it. `public.crawler_runs` was a registry of run name to schema, and
    it went on 2026-08-25: nothing read it after `list_runs` was removed, and six of its
    seven rows named schemas the merge had already dropped. That is the same shape of stale
    pointer as `active_run.txt` — and `SET search_path TO gone, public` does not error, it
    silently resolves to `public`.
    """
    run = run or DEFAULT_RUN
    schema = schema_for_run(run)
    conn = psycopg2.connect(config.DB_DSN)
    conn.autocommit = True
    try:
        with conn.cursor() as cur:
            if schema == "public":
                if drop_first:
                    cur.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public;")
                cur.execute("SET search_path TO public")
            else:
                if drop_first:
                    cur.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
                cur.execute(f'CREATE SCHEMA IF NOT EXISTS "{schema}"')
                cur.execute(f'SET search_path TO "{schema}", public')
            # **One process applies the DDL at a time.** SCHEMA and MIGRATIONS are long runs
            # of CREATE/ALTER, each taking an ACCESS EXCLUSIVE lock, and every worker runs
            # them at startup. Four starting together deadlocked on 2026-09-02 and three of
            # the four died before reaching the queue -- "deadlock detected ... Process A
            # waits for AccessExclusiveLock on relation X; blocked by process B", with B
            # waiting on A. Pressing "Start all" is enough to reach it, and the same shape
            # took out three workers a day earlier when an index build ran against them.
            #
            # `pg_advisory_lock` waits rather than failing: the loser is a few seconds late
            # to a startup that already takes longer than that, and the alternative is a
            # worker that exits with a stack trace. Session-level, so it is released when the
            # connection closes in the `finally` below even if the DDL raises.
            cur.execute("SELECT pg_advisory_lock(%s)", (_MIGRATION_LOCK_KEY,))
            cur.execute(SCHEMA)
            cur.execute(MIGRATIONS)  # add columns missing from pre-existing tables
    finally:
        conn.close()


# `get_run_stats` moved to `RunLifecycle.stats` on 2026-08-10.


def reset_run(name):
    """Empties a run's data (TRUNCATE all its tables), keeping the run itself. Returns table count."""
    schema = schema_for_run(name)
    conn = psycopg2.connect(config.DB_DSN)
    conn.autocommit = True
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT tablename FROM pg_tables WHERE schemaname=%s", (schema,))
            tables = [r[0] for r in cur.fetchall()]
            if tables:
                joined = ", ".join(f'"{schema}"."{t}"' for t in tables)
                cur.execute(f"TRUNCATE TABLE {joined} RESTART IDENTITY CASCADE")
    finally:
        conn.close()
    return len(tables)


def _reset_sequences(cur, schema):
    """Sets every serial sequence in a schema to max(owning column)+1 (post-clone fixup)."""
    cur.execute(
        """
        SELECT s.relname AS seq, t.relname AS tbl, a.attname AS col
        FROM pg_class s
        JOIN pg_depend d ON d.objid = s.oid AND s.relkind = 'S'
        JOIN pg_class t ON t.oid = d.refobjid
        JOIN pg_attribute a ON a.attrelid = t.oid AND a.attnum = d.refobjsubid
        JOIN pg_namespace n ON n.oid = s.relnamespace
        WHERE n.nspname = %s
        """,
        (schema,),
    )
    for seq, tbl, col in cur.fetchall():
        cur.execute(
            f'SELECT setval(%s, COALESCE((SELECT MAX("{col}") FROM "{schema}"."{tbl}"), 0) + 1, false)',
            (f'{schema}.{seq}',),
        )


def upsert_channel(conn, channel_id, username=None, title=None, description=None, member_count=None, is_broadcast=None, niche_match=None, status="DISCOVERED", visibility=None, priority=0, discovered_from=None):
    """Upserts a channel. Every field except status is 'unknown when None' — passing None
    keeps whatever is already stored.

    niche_match and visibility used to default to 0/'UNKNOWN' and were assigned unconditionally,
    so the status-only calls at the end of fetch_history (upsert_channel(conn, id, status="DONE"))
    silently reset them on every crawl. That wiped PUBLIC/PRIVATE and the niche flag for every
    channel we ever finished. They now COALESCE like the rest, and default to None so a partial
    update means "leave it alone" rather than "reset it". status=None does the same, which lets
    callers write pure metadata (see worker.fetch_channel_full) without touching crawl state.

    Named parameters, not positional: several values are referenced twice in the statement and
    keeping those in sync by position is how a wrong-column bug gets in.
    """
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO channels (
                channel_id, username, title, description, member_count, is_broadcast, niche_match, status, visibility, priority, discovered_from, last_crawled
            ) VALUES (
                %(channel_id)s, %(username)s, %(title)s, %(description)s, %(member_count)s, %(is_broadcast)s,
                COALESCE(%(niche_match)s, 0), COALESCE(%(status)s, 'DISCOVERED'), COALESCE(%(visibility)s, 'UNKNOWN'),
                %(priority)s, %(discovered_from)s,
                CASE WHEN %(status)s = 'DONE' THEN NOW() ELSE NULL END)
            ON CONFLICT (channel_id) DO UPDATE SET
                username = COALESCE(EXCLUDED.username, channels.username),
                title = COALESCE(EXCLUDED.title, channels.title),
                description = COALESCE(EXCLUDED.description, channels.description),
                member_count = COALESCE(EXCLUDED.member_count, channels.member_count),
                is_broadcast = COALESCE(EXCLUDED.is_broadcast, channels.is_broadcast),
                niche_match = COALESCE(%(niche_match)s, channels.niche_match),
                -- status=None means "metadata-only update, leave status alone". Never
                -- downgrade a fully-crawled channel back to DISCOVERED either; a later
                -- re-resolve (e.g. from a self-mention) must not undo completion.
                status = CASE
                    WHEN %(status)s IS NULL THEN channels.status
                    WHEN channels.status = 'DONE' AND EXCLUDED.status = 'DISCOVERED'
                    THEN channels.status ELSE EXCLUDED.status END,
                -- A known PUBLIC/PRIVATE must never be downgraded back to UNKNOWN.
                visibility = COALESCE(%(visibility)s, channels.visibility),
                last_seen = NOW(),
                last_crawled = CASE WHEN %(status)s = 'DONE' THEN NOW() ELSE channels.last_crawled END
            """,
            {
                "channel_id": channel_id, "username": username, "title": title,
                "description": description, "member_count": member_count,
                "is_broadcast": is_broadcast, "niche_match": niche_match, "status": status,
                "visibility": visibility, "priority": priority, "discovered_from": discovered_from,
            },
        )
        if username:
            upsert_channel_alias(conn, channel_id, username)

def upsert_channel_alias(conn, channel_id, alias):
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO channel_aliases (channel_id, alias)
            VALUES (%s, %s)
            ON CONFLICT (channel_id, alias) DO UPDATE SET last_seen = NOW()
            """,
            (channel_id, alias)
        )

def record_channel_full(conn, channel_id, description, member_count):
    """Stores a GetFullChannel result and stamps full_fetched_at.

    The stamp is what makes the fetch idempotent: a channel with no bio legitimately has
    description NULL, so without it every pass would keep re-requesting the same channels.
    NULL fields still fall back to the stored value, so a partial result never erases data.
    """
    with conn.cursor() as cur:
        cur.execute("""
            UPDATE channels
               SET description  = COALESCE(%s, description),
                   member_count = COALESCE(%s, member_count),
                   full_fetched_at = NOW(),
                   last_seen = NOW()
             WHERE channel_id = %s
        """, (description, member_count, channel_id))


def channel_invite_hashes(conn):
    """{channel_id: invite_hash} for every private channel we reached through an invite.

    This is the only usable public link for a channel with no @username — see tme_link().
    """
    with conn.cursor() as cur:
        cur.execute("""
            SELECT DISTINCT ON (channel_id) channel_id, identifier
            FROM observations
            WHERE type = 'PRIVATE_INVITE' AND channel_id IS NOT NULL
            ORDER BY channel_id, discovered_at DESC
        """)
        return {row[0]: row[1] for row in cur.fetchall()}


def tme_link(username=None, invite_hash=None):
    """Best working t.me link for a channel, or "" when we have none.

    Deliberately never emits https://t.me/c/<id>. That form is an in-app deep link for
    private channels: it needs a message id (t.me/c/<id>/<msg>), only opens in the Telegram
    client, and only works for existing members — in a browser it is always a dead page.
    A private channel's one shareable link is the invite we discovered it through.
    """
    if username:
        return f"https://t.me/{str(username).lstrip('@')}"
    if invite_hash:
        return f"https://t.me/+{invite_hash}"
    return ""


def upsert_observation(conn, obs_type, identifier, from_channel=None, channel_id=None):
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO observations (type, identifier, from_channel, channel_id)
            VALUES (%s, %s, %s, %s)
            ON CONFLICT (type, identifier, from_channel) DO UPDATE SET
                discovered_at = NOW(),
                channel_id = COALESCE(EXCLUDED.channel_id, observations.channel_id)
            """,
            (obs_type, identifier, from_channel, channel_id)
        )

def update_observation_resolution(conn, identifier, channel_id):
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE observations SET channel_id = %s WHERE identifier = %s",
            (channel_id, identifier)
        )

def upsert_account(conn, name, session_file):
    """**UNREFERENCED in production: `get_or_create_account` superseded this.** Only
    `tests/test_db.py` names it. Verified 2026-08-10. Two ways to create an account row is
    one more than the number of ways that can stay correct; prefer the other one."""
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO accounts (name, session_file, status, last_activity)
            VALUES (%s, %s, 'healthy', NOW())
            ON CONFLICT (account_id) DO UPDATE SET
                session_file = EXCLUDED.session_file,
                last_activity = NOW()
            RETURNING account_id
            """,
            (name, session_file)
        )
        # If we didn't conflict on account_id (since we didn't insert it), we might want to lookup by name.
        # But wait, name is not unique. Let's make it unique or look it up.
        conn.commit()

def get_or_create_account(conn, name, session_file):
    with conn.cursor() as cur:
        cur.execute("SELECT account_id FROM accounts WHERE name = %s", (name,))
        row = cur.fetchone()
        if row:
            cur.execute("UPDATE accounts SET session_file = %s, last_activity = NOW() WHERE account_id = %s", (session_file, row[0]))
            return row[0]
        else:
            cur.execute("INSERT INTO accounts (name, session_file, status, last_activity) VALUES (%s, %s, 'healthy', NOW()) RETURNING account_id", (name, session_file))
            return cur.fetchone()[0]

def upsert_channel_access(conn, channel_id, account_id, access_hash=None, capability='UNKNOWN', join_method=None, join_blocked_reason=None):
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO channel_access (
                channel_id, account_id, access_hash, capability, join_method, join_blocked_reason, last_verified, joined_at
            ) VALUES (%s, %s, %s, %s, %s, %s, NOW(), CASE WHEN %s = 'MEMBER' THEN NOW() ELSE NULL END)
            ON CONFLICT (channel_id, account_id) DO UPDATE SET
                access_hash = COALESCE(EXCLUDED.access_hash, channel_access.access_hash),
                capability = EXCLUDED.capability,
                join_method = COALESCE(EXCLUDED.join_method, channel_access.join_method),
                join_blocked_reason = EXCLUDED.join_blocked_reason,
                last_verified = NOW(),
                joined_at = CASE WHEN EXCLUDED.capability = 'MEMBER' AND channel_access.joined_at IS NULL THEN NOW() ELSE channel_access.joined_at END
            """,
            (channel_id, account_id, access_hash, capability, join_method, join_blocked_reason, capability)
        )

def create_task(conn, channel_id, task_type, target_identifier=None, priority=0,
                origin=frontier.DISCOVERED, params=None):
    """Queues a task. `origin` says who asked and defaults to the crawl itself.

    Callers that are following up on earlier work must pass the *parent* task's origin —
    see `frontier.inherits`. A seed whose resolve is prioritised and whose fetch is not gets
    resolved quickly and then waits behind everything, which looks fixed and is not.

    `params` carries per-task options the handler needs and the scheduler does not. It is the
    other half of the same idea: a resolve queued by an analyst who asked for 3,000 messages
    from May must hand those instructions to the fetch it creates, or the request silently
    becomes an ordinary 300-message pass and nothing says it changed. Returns the new task id.
    """
    ensure_task_origin(conn)
    ensure_task_params(conn)
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO crawl_tasks (channel_id, task_type, target_identifier, priority, origin,
                                     params)
            VALUES (%s, %s, %s, %s, %s, %s) RETURNING task_id
            """,
            (channel_id, task_type, target_identifier, priority, int(origin),
             Json(params) if params else None)
        )
        return cur.fetchone()[0]

def create_resolve_task_if_new(conn, identifier, priority=0, origin=frontier.DISCOVERED,
                               params=None):
    """Creates a RESOLVE_ENTITY task for `identifier` only if it is not already known.

    Skips identifiers that (a) already resolve to a known channel — matched against
    channels.username and channel_aliases — or (b) already have an open (PENDING/CLAIMED)
    RESOLVE_ENTITY task. This stops the resolve→fetch loop that self-mentions and
    already-crawled channels would otherwise create. Returns True if a task was created.

    Bot usernames (which always end in "bot") are never channels, so they are never
    queued here — they are recorded via record_channel_bot at discovery time instead.

    `params` travels with the task and is passed on to the FETCH_HISTORY the resolve creates
    (see `worker.resolve_entity`). An analyst launching an investigation against a handle
    nobody has resolved yet is describing the *fetch* they want; the resolve is only the step
    that has to happen first, and dropping the description there is how a carefully specified
    request becomes a default one with nothing to show that it did.
    """
    identifier = (identifier or "").lstrip("@")  # normalize so all checks compare consistently
    if not identifier:
        return False
    ensure_task_origin(conn)
    ensure_task_params(conn)
    if identifier.lower().endswith("bot"):
        return False
    with conn.cursor() as cur:
        # Already resolved to a channel (primary username or a known alias)?
        cur.execute("SELECT 1 FROM channels WHERE lower(username) = lower(%s) LIMIT 1", (identifier,))
        if cur.fetchone():
            return False
        cur.execute("SELECT 1 FROM channel_aliases WHERE lower(alias) = lower(%s) LIMIT 1", (identifier,))
        if cur.fetchone():
            return False
        # Already *resolved* to a channel, even though nothing is named this? An invite hash is
        # neither a username nor an alias, so the two checks above never match one and every
        # invite the crawl re-encountered was queued again — a `CheckChatInvite`, the most
        # ban-prone call here, capped at INVITE_CHECKS_PER_HOUR (5) against a 50/hour resolve
        # budget, spent to learn a channel id already on file. Observed directly: five hashes
        # settled from stored data were re-created by the workers within minutes, so the
        # backlog refilled as fast as it was cleared.
        #
        # `HAVING count(DISTINCT channel_id) = 1` is the same ambiguity guard
        # `InvestigationRepository.find_channel` uses, and for the same reason: an identifier
        # can appear against more than one channel, and skipping on an ambiguous mapping would
        # suppress a resolve that is genuinely the right way to settle the disagreement.
        cur.execute(
            """
            SELECT 1 FROM (
                SELECT channel_id FROM observations
                 WHERE lower(identifier) = lower(%s) AND channel_id IS NOT NULL
                 GROUP BY channel_id
            ) resolved
            JOIN channels c ON c.channel_id = resolved.channel_id
            HAVING count(*) = 1
            """,
            (identifier,),
        )
        if cur.fetchone():
            return False
        # Already confirmed NOT a channel (a plain user, etc.)? Don't re-resolve it.
        cur.execute("SELECT 1 FROM resolved_non_channels WHERE lower(identifier) = lower(%s) LIMIT 1", (identifier,))
        if cur.fetchone():
            return False
        # Already has an open resolve task for this target?
        cur.execute(
            """
            SELECT 1 FROM crawl_tasks
            WHERE task_type = 'RESOLVE_ENTITY'
              AND lower(target_identifier) = lower(%s)
              AND status IN ('PENDING', 'CLAIMED')
            LIMIT 1
            """,
            (identifier,),
        )
        if cur.fetchone():
            # Already queued — but possibly in a lower tier. An admin seeding a channel the
            # crawl had already discovered should move it to the front, not be told "already
            # known" while it stays buried behind two thousand discovered resolves. Promotion
            # only ever raises the origin, so re-running the scheduler cannot demote a seed.
            #
            # `params` rides along on the same condition. A discovered resolve that an analyst
            # has now asked for carries their fetch instructions from this point on; one that
            # is already at or above this tier is left entirely alone, so a second analyst
            # cannot quietly rewrite the window the first is waiting on.
            cur.execute(
                """
                UPDATE crawl_tasks
                   SET origin = %s, priority = GREATEST(priority, %s),
                       params = COALESCE(%s, params)
                 WHERE task_type = 'RESOLVE_ENTITY'
                   AND lower(target_identifier) = lower(%s)
                   AND status IN ('PENDING', 'CLAIMED')
                   AND origin < %s
                """,
                (int(origin), priority, Json(params) if params else None, identifier,
                 int(origin)),
            )
            return False
        cur.execute(
            """
            INSERT INTO crawl_tasks (channel_id, task_type, target_identifier, priority, origin,
                                     params)
            VALUES (NULL, 'RESOLVE_ENTITY', %s, %s, %s, %s)
            """,
            (identifier, priority, int(origin), Json(params) if params else None),
        )
        return True


def open_resolve_task(conn, identifier):
    """The in-flight RESOLVE_ENTITY task for this identifier, if any.

    `create_resolve_task_if_new` deliberately returns only whether it created work — the
    seeds page reports "queued" against exactly that, and widening it to "queued or already
    queued" would make a re-submission indistinguishable from a new one. But an analyst
    launching an investigation needs the task id either way, because that row is what the
    progress panel follows. So the id is fetched here rather than by changing what that
    function means.
    """
    identifier = (identifier or "").lstrip("@")
    if not identifier:
        return None
    ensure_task_params(conn)
    with conn.cursor(cursor_factory=DictCursor) as cur:
        cur.execute(
            """
            SELECT task_id, status, origin, priority, params, created_at
              FROM crawl_tasks
             WHERE task_type = 'RESOLVE_ENTITY'
               AND lower(target_identifier) = lower(%s)
               AND status IN ('PENDING', 'CLAIMED')
             ORDER BY task_id DESC LIMIT 1
            """,
            (identifier,),
        )
        row = cur.fetchone()
        return dict(row) if row else None

# Reference types that denote a Telegram channel and are therefore crawlable.
# Leaf references (e.g. WHATSAPP_LINK) are recorded as observations/edges but never
# promoted to crawl tasks — they are endpoints, not channels to walk into.
# The frontier rules — which references are worth API budget, and in what order — now live
# in crawler.domain.policy.frontier. They were always pure Python; only their location was
# wrong. Re-exported here so existing importers of db_pg.CRAWLABLE_OBS_TYPES and
# db_pg.GAMBLING_CLASSES keep working during the migration.
CRAWLABLE_OBS_TYPES = frontier.CRAWLABLE_OBS_TYPES
GAMBLING_CLASSES = frontier.GAMBLING_CLASSES


def schedule_new_targets(conn):
    """Promote worthwhile unresolved references into RESOLVE_ENTITY tasks.

    Two halves, deliberately separated: this function *gathers facts and writes tasks*, and
    `crawler.domain.policy.frontier` *decides*. The decision half is unit-tested exhaustively
    with no database — see tests/test_frontier.py — because it governs how the crawl spends a
    rate-limited API budget, and it used to be unreachable except through Postgres.

    Returns the number of tasks created this tick.
    """
    expandable = frontier.expandable_classes(getattr(config, "EXPAND_MIN_RISK", 30))
    with conn.cursor() as cur:
        cur.execute(
            """
            WITH cand AS (
                SELECT o.identifier,
                       bool_or(o.type = 'PRIVATE_INVITE') AS is_invite,
                       count(DISTINCT o.from_channel) FILTER (WHERE o.from_channel IS NOT NULL) AS observers,
                       bool_or(o.from_channel IS NULL) AS is_seed,
                       -- `effective_classifier_result`, not `classifier_result`: an analyst
                       -- escalating a channel to High Risk is not adjusting a display value,
                       -- it is declaring that channel's references worth API budget. Reading
                       -- the classifier's column here meant the escalation changed nothing
                       -- the crawler did. See EFFECTIVE_RISK_DDL and domain/policy/risk.py.
                       bool_or(src.effective_classifier_result = ANY(%(expandable)s)) AS from_onniche,
                       -- The strongest claim any observing channel has. A reference named by
                       -- both a seed and an ordinary channel belongs to the seed's halo, so
                       -- this is a max, not a first or an average.
                       max(src.crawl_origin) AS source_origin
                FROM observations o
                LEFT JOIN channels src ON src.channel_id = o.from_channel
                WHERE o.type = ANY(%(types)s) AND o.channel_id IS NULL
                GROUP BY o.identifier
            ),
            linked AS (
                SELECT DISTINCT lower(ref_key) AS ident FROM edges WHERE edge_type = 'link'
            )
            SELECT c.identifier, c.is_invite, c.observers, (l.ident IS NOT NULL) AS has_link,
                   c.is_seed, c.from_onniche, c.source_origin
            FROM cand c
            LEFT JOIN linked l ON l.ident = lower(c.identifier)
            """,
            {"types": list(frontier.CRAWLABLE_OBS_TYPES), "expandable": expandable},
        )
        rows = cur.fetchall()

    # The niche gate used to be `WHERE c.is_seed OR c.from_onniche` above. It is now part of
    # the policy, so the query returns every candidate and `decide` drops the ones that may
    # not expand the crawl — one place where "should we crawl this" is answered instead of
    # two.
    #
    # That costs about 10ms per tick, measured on the `default` run: the query goes 51.9ms ->
    # 55.3ms returning 12201 rows instead of 2066 (the CTE does the same aggregation either
    # way; the WHERE only filtered its output), plus 6.3ms for the policy pass. Against a
    # crawl that sleeps 1.5-4.5s between API calls that is nothing, and it buys a single
    # authority for the gate. Please do not push the filter back into the SQL as an
    # "optimisation" — that is how the rule ends up in two places that drift.
    candidates = [
        frontier.Candidate(identifier=identifier, is_invite=bool(is_invite),
                           observers=observers or 0, has_link=bool(has_link),
                           is_seed=bool(is_seed), from_onniche=bool(from_onniche))
        for identifier, is_invite, observers, has_link, is_seed, from_onniche, _origin in rows
    ]
    # Provenance is a separate question from whether the reference is worth queueing, and it
    # takes a different input — the tier of the channels that named it, not the candidate's
    # own evidence. So `decide` still rules on the evidence and the origin is carried
    # alongside it; both rules live in the frontier policy.
    source_origins = {identifier: origin
                      for identifier, _i, _o, _h, _s, _f, origin in rows}

    created = 0
    for identifier, priority in frontier.decide(candidates,
                                                backup_flagged_identifiers(conn)):
        origin = frontier.inherited_origin(source_origins.get(identifier))
        if create_resolve_task_if_new(conn, identifier, priority=priority, origin=origin):
            created += 1
    return created

def prune_offniche_pending_resolves(conn):
    """Delete PENDING resolve tasks that only exist because an off-niche channel referenced
    them — i.e. the inverse of the schedule_new_targets frontier gate (same GAMBLING_CLASSES
    label logic, so gray-band crypto sources — now labelled crypto — no longer count).

    **UNREFERENCED: nothing calls this.** Its one call site was in the monolithic `app.py`,
    and it was dropped when that file became `presentation/streamlit/views/`. Verified
    2026-08-10 by searching the whole tree rather than the imports.

    Kept rather than deleted, and the distinction matters: this is the *inverse* of the gate
    in `schedule_new_targets`, so anything that wires it back up must make it read the same
    column that gate reads. It reads `effective_classifier_result` today and
    `tests/test_effective_risk.py` holds both halves to that. A pruner reading a different
    column from the scheduler deletes the work the scheduler just created, every tick, with
    nothing in the logs to say so.

    Whoever re-enables it should know the scale first: it deletes PENDING rows, and 3,242
    tasks are pending.

    A task is pruned when it came through the observation pipeline (has an observation) AND
    none of its observing channels are on-niche and it is not a seed. Tasks with no observation
    (e.g. direct forward-source or invite-join queues) are left untouched. Only PENDING rows are
    affected, so in-flight CLAIMED work is never removed. Safe to re-run. Returns rows deleted.
    Reclassify the run FIRST so channel labels reflect the current classifier."""
    expandable = list(GAMBLING_CLASSES) if getattr(config, "EXPAND_MIN_RISK", 30) < 60 \
        else ["High Risk (Gambling)"]
    ensure_channel_promotions(conn)
    with conn.cursor() as cur:
        cur.execute(
            """
            DELETE FROM crawl_tasks t
            WHERE t.task_type = 'RESOLVE_ENTITY' AND t.status = 'PENDING'
              AND EXISTS (SELECT 1 FROM observations o WHERE o.identifier = t.target_identifier)
              AND NOT EXISTS (
                  SELECT 1 FROM observations o
                  LEFT JOIN channels src ON src.channel_id = o.from_channel
                  WHERE o.identifier = t.target_identifier
                    -- The effective class, exactly as schedule_new_targets uses it: this is
                    -- that gate inverted, and a pruner reading a different column from the
                    -- scheduler deletes the work the scheduler just created.
                    AND (o.from_channel IS NULL OR src.effective_classifier_result = ANY(%s))
              )
              -- Never prune a declared backup channel. The pruner asks "did an on-niche
              -- channel reference this?", and a successor named by a channel that has since
              -- been banned (so it no longer classifies as anything) would fail that test —
              -- deleting the one target the ban made urgent.
              AND NOT EXISTS (
                  SELECT 1 FROM channel_promotions p
                  WHERE lower(p.ref_key) = lower(t.target_identifier)
                    AND p.promo_kind = 'backup'
              )
            """,
            (expandable,),
        )
        return cur.rowcount

def resolves_in_last_hour(conn, account_id):
    """How many username resolutions this account has finished in the last 60 minutes
    (rolling window) — used to enforce the self-imposed resolve rate cap."""
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT count(*) FROM crawl_tasks
            WHERE task_type = 'RESOLVE_ENTITY' AND assigned_to = %s
              AND finished_at > NOW() - INTERVAL '1 hour'
            """,
            (str(account_id),),
        )
        return cur.fetchone()[0]

def invite_checks_in_last_hour(conn, account_id):
    """How many CheckChatInvite resolutions this account finished in the last 60 minutes.

    Counted separately from plain @username resolves so invite checks — the most ban-prone
    call, and the trigger of every multi-hour flood in the logs — can be paced on their own
    stricter budget (see config.INVITE_CHECKS_PER_HOUR)."""
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT count(*) FROM crawl_tasks t
            WHERE t.task_type = 'RESOLVE_ENTITY' AND t.assigned_to = %s
              AND t.finished_at > NOW() - INTERVAL '1 hour'
              AND EXISTS (SELECT 1 FROM observations o
                          WHERE o.identifier = t.target_identifier AND o.type = 'PRIVATE_INVITE')
            """,
            (str(account_id),),
        )
        return cur.fetchone()[0]

def has_pending_resolves(conn):
    """True if resolve tasks are waiting (e.g. only held back by the hourly rate cap)."""
    with conn.cursor() as cur:
        cur.execute("SELECT 1 FROM crawl_tasks WHERE task_type = 'RESOLVE_ENTITY' AND status = 'PENDING' LIMIT 1")
        return cur.fetchone() is not None

def get_observation_type(conn, identifier):
    """Return the recorded discovery type for `identifier` — 'PRIVATE_INVITE',
    'PUBLIC_USERNAME', or None if never observed.

    This is the authoritative invite/username discriminator: the type is captured at
    discovery time, so the worker never has to guess from the string shape (which misfired
    on mixed-case usernames and sent them to the flood-prone CheckChatInvite call). Invites
    win a tie so an ambiguous identifier is never mistaken for a cheap username resolve."""
    if not identifier:
        return None
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT type FROM observations WHERE identifier = %s
            ORDER BY (type = 'PRIVATE_INVITE') DESC LIMIT 1
            """,
            (identifier,),
        )
        row = cur.fetchone()
        return row[0] if row else None

def claim_next_task(conn, account_id, allow_resolve=True, allow_invite=True):
    """Claims the next task.

    allow_resolve gates *all* new resolutions (spent when the hourly resolve budget is used).
    allow_invite gates only the ban-prone CheckChatInvite resolutions separately: an invite
    resolve requires BOTH budgets, a plain @username resolve only the overall one. Fetching
    and joining known channels is always allowed (cheap, flood-safe).

    **A task pinned to an account is invisible to every other account.** `params.account_id` is
    set when an analyst chose which crawler runs the job — accounts differ in what they can
    read, in how much resolve budget they have left, and in how exposed they already are to a
    ban, so the choice is a real one. Without this gate the pin would be advisory: the analyst
    picks account B, and account A's worker, which polls this query every few seconds, claims
    the row first. The job would still run, and nothing anywhere would record that it ran as
    somebody else."""
    # Recover work a dead worker never released, before looking for any. Doing it here rather
    # than on a schedule means the system heals whenever it is used, with nothing to remember
    # to run — and a task stuck CLAIMED otherwise blocks its channel forever, because
    # open_fetch_task will not queue a replacement while one is open.
    release_abandoned_claims(conn)
    # Same self-healing idea: an account whose flood window lapsed is already working again,
    # so leave nothing behind claiming otherwise. See clear_expired_floods.
    clear_expired_floods(conn)
    with conn.cursor() as cur:
        cur.execute(
            """
            WITH account_check AS (
                -- `is_active` is the operator saying "do not use this one", and until this
                -- clause existed nothing enforced it: the Control Center offered to stop an
                -- account, the picker stopped offering it, and a worker already running for
                -- it went on claiming work exactly as before. COALESCE because the column is
                -- nullable with DEFAULT TRUE -- an account whose flag was never written must
                -- keep crawling, not go silent.
                SELECT account_id FROM accounts
                WHERE account_id = %(account_id)s AND COALESCE(is_active, TRUE)
                  AND (flood_until IS NULL OR flood_until < NOW())
            ),
            next_task AS (
                SELECT t.task_id
                FROM crawl_tasks t
                JOIN account_check ac ON true
                LEFT JOIN channel_access ca ON ca.channel_id = t.channel_id AND ca.account_id = ac.account_id
                WHERE t.status = 'PENDING'
                -- An analyst's pinned account, honoured before anything else is considered.
                -- `->>` on a NULL params yields NULL, so an ordinary task is unaffected.
                AND (t.params->>'account_id' IS NULL
                     OR t.params->>'account_id' = %(account_id_str)s)
                AND (
                    (t.task_type = 'FETCH_HISTORY' AND ca.capability IN ('READABLE', 'MEMBER'))
                    OR
                    (t.task_type = 'JOIN_CHANNEL' AND ca.capability = 'JOIN_REQUIRED' AND ca.join_blocked_reason IS NULL)
                    OR
                    -- Invite-hash join: the channel id is unknown until we import the invite,
                    -- so there is no channel_access row yet. Identified by a NULL channel_id
                    -- plus a target hash to import.
                    (t.task_type = 'JOIN_CHANNEL' AND t.channel_id IS NULL AND t.target_identifier IS NOT NULL)
                    OR
                    -- Plain @username resolves flow while the overall resolve budget holds;
                    -- invite checks additionally require the stricter invite budget.
                    (t.task_type = 'RESOLVE_ENTITY' AND %(allow_resolve)s
                        AND (%(allow_invite)s OR NOT EXISTS (
                            SELECT 1 FROM observations o
                            WHERE o.identifier = t.target_identifier AND o.type = 'PRIVATE_INVITE')))
                    OR
                    -- **This clause was missing entirely.** RECHECK_STATUS has a handler in the
                    -- worker, wired at both dispatch sites, and a button on the Investigation
                    -- page -- but no branch here, so no account could ever claim one. Three
                    -- analysts pressed "check it is still up" and the tasks sat PENDING for
                    -- over a day with no assignment, no error and no reason. Queue-wide:
                    -- 3 PENDING, 0 DONE, ever.
                    --
                    -- The two ways it can run cost differently, so they gate differently.
                    -- `recheck_status` calls `get_entity(target_identifier or channel_id)`:
                    -- against a bare channel id that is an InputPeerChannel lookup needing this
                    -- account's own `access_hash` -- cheap, and no more ban-prone than a fetch.
                    -- Against a username it is a ResolveUsername, the same call the resolve
                    -- budget exists to pace, so it waits for that budget like any other.
                    (t.task_type = 'RECHECK_STATUS' AND (
                        (t.target_identifier IS NULL AND ca.capability IN ('READABLE', 'MEMBER'))
                        OR (t.target_identifier IS NOT NULL AND %(allow_resolve)s)))
                )
                -- Origin first, and it dominates everything below it: work a human asked for
                -- outranks any amount of crawl-discovered evidence. Before this column
                -- existed a seed an admin typed in entered at priority 0 and sat behind every
                -- pending fetch and every discovered resolve — the opposite of what anyone
                -- pressing "add seed" expects.
                --
                -- Within one origin the old ordering stands: fetching a known channel is the
                -- goal and is cheap/safe, so it outranks resolves; join next; then resolves by
                -- evidence (invite > link > corroborated mention), which spends the scarce
                -- resolve budget on the most channel-likely candidates first.
                ORDER BY
                    t.origin DESC,
                    (CASE t.task_type
                        WHEN 'FETCH_HISTORY' THEN 100
                        -- Above JOIN and RESOLVE: a status check is one call against a channel
                        -- already known, and it is only ever created by a person pressing a
                        -- button. Left on the ELSE it would rank with a discovered resolve and
                        -- queue behind 3,438 of them.
                        WHEN 'RECHECK_STATUS' THEN 75
                        WHEN 'JOIN_CHANNEL' THEN 50
                        ELSE 0 END) + t.priority DESC,
                    t.created_at ASC
                LIMIT 1
                FOR UPDATE OF t SKIP LOCKED
            )
            UPDATE crawl_tasks
            SET status = 'CLAIMED', assigned_to = %(account_id_str)s, started_at = NOW()
            FROM next_task
            WHERE crawl_tasks.task_id = next_task.task_id
            RETURNING crawl_tasks.task_id, crawl_tasks.channel_id, crawl_tasks.target_identifier, crawl_tasks.task_type, crawl_tasks.origin
            """,
            {
                "account_id": account_id,
                "account_id_str": str(account_id),
                "allow_resolve": bool(allow_resolve),
                "allow_invite": bool(allow_invite),
            },
        )
        return cur.fetchone()

def claim_specific_task(conn, task_id, account_id):
    """Claims ONE named task for this account, enforcing the same access gate as
    claim_next_task.

    Used by the one-shot worker an analyst triggers from the Investigation page: that worker
    exists to run a single re-fetch, not to drain the queue. The capability check is repeated
    here rather than trusted from the UI — a private channel must still only be read by the
    account that actually joined it.

    The pinned-account gate is repeated here for the same reason. A one-shot is launched with a
    session name chosen in the browser, and the two choices are made in different places; if
    they disagree, the task must not run rather than run as the wrong account.
    """
    with conn.cursor() as cur:
        cur.execute(
            """
            UPDATE crawl_tasks t
            SET status = 'CLAIMED', assigned_to = %(account_id_str)s, started_at = NOW()
            FROM accounts a
            WHERE t.task_id = %(task_id)s
              AND t.status = 'PENDING'
              AND a.account_id = %(account_id)s
              AND (a.flood_until IS NULL OR a.flood_until < NOW())
              AND (t.params->>'account_id' IS NULL
                   OR t.params->>'account_id' = %(account_id_str)s)
              AND (
                  t.task_type NOT IN ('FETCH_HISTORY', 'JOIN_CHANNEL')
                  OR EXISTS (
                      SELECT 1 FROM channel_access ca
                      WHERE ca.channel_id = t.channel_id
                        AND ca.account_id = %(account_id)s
                        AND ((t.task_type = 'FETCH_HISTORY' AND ca.capability IN ('READABLE', 'MEMBER'))
                             OR (t.task_type = 'JOIN_CHANNEL' AND ca.capability = 'JOIN_REQUIRED'
                                 AND ca.join_blocked_reason IS NULL))
                  )
              )
            RETURNING t.task_id, t.channel_id, t.target_identifier, t.task_type, t.origin
            """,
            {"task_id": task_id, "account_id": account_id, "account_id_str": str(account_id)},
        )
        return cur.fetchone()


# `accounts_for_channel` moved to `AccountRepository.for_channel` on 2026-08-10.


def report_flood_wait(conn, account_id, seconds):
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE accounts SET flood_until = NOW() + INTERVAL '%s seconds', status = 'flood' WHERE account_id = %s",
            (seconds, account_id)
        )


def clear_expired_floods(conn):
    """Return accounts whose flood window has passed to 'healthy'. Returns how many.

    `report_flood_wait` sets both `flood_until` and `status`, but only the timestamp was ever
    consulted afterwards — every claim gate reads `flood_until < NOW()`, so an account resumed
    work the moment its window lapsed while `status` stayed 'flood' forever. Observed live:
    two of three accounts showed FLOOD in the Control Center 8 and 11 days after their windows
    expired, which reads as "these accounts are throttled" when they are not, and invites an
    admin to go looking for a throughput problem that does not exist.

    Called from `claim_next_task` beside `release_abandoned_claims`, for the same reason: the
    system heals whenever it is used, with no cron and nothing for an operator to remember.
    """
    with conn.cursor() as cur:
        cur.execute("""UPDATE accounts SET status = 'healthy'
                        WHERE status = 'flood'
                          AND (flood_until IS NULL OR flood_until < NOW())""")
        return cur.rowcount

def complete_task(conn, task_id):
    """Mark the task done, and clear any reason left by an earlier attempt.

    Clearing matters: `last_error` means *why this task is not done*, so a DONE row carrying
    one would read as failed to anyone scanning the queue. How many attempts it took is a
    different question and `retry_count` keeps answering it.
    """
    with conn.cursor() as cur:
        cur.execute(
            """UPDATE crawl_tasks
                  SET status = 'DONE', finished_at = NOW(),
                      last_error = NULL, last_error_at = NULL
                WHERE task_id = %s""",
            (task_id,)
        )

def fail_task(conn, task_id, retry=True, reason=None):
    """Record a failure. `reason` is one line saying why, for whoever reads the queue later.

    Written on both paths. A retryable failure goes back to PENDING and keeps its reason, so
    a task that has been bouncing off a flood wait for a day says so instead of sitting in the
    pending count looking like ordinary work.

    Truncated here rather than at the call sites — `str(exc)` on an unexpected error can be
    arbitrarily long, and the queue is not a log store. The journal keeps the traceback.
    """
    text = (reason or "").strip()[:TASK_ERROR_MAX] or None
    with conn.cursor() as cur:
        if retry:
            # Progress is dropped, the reason is kept. They answer different questions: the
            # reason is why this task is not done, which is still true and still worth reading,
            # while "1,400 of 3,000 messages" belonged to an attempt that has ended. Left in
            # place it would sit on a PENDING row looking like a job in flight, and the panel
            # would count up the age of a number nothing is going to advance.
            cur.execute(
                """UPDATE crawl_tasks
                      SET status = 'PENDING', retry_count = retry_count + 1,
                          progress = NULL, progress_at = NULL,
                          last_error = COALESCE(%s, last_error),
                          last_error_at = CASE WHEN %s IS NULL THEN last_error_at
                                               ELSE NOW() END
                    WHERE task_id = %s""",
                (text, text, task_id)
            )
        else:
            cur.execute(
                """UPDATE crawl_tasks
                      SET status = 'FAILED', finished_at = NOW(),
                          last_error = COALESCE(%s, last_error), last_error_at = NOW()
                    WHERE task_id = %s""",
                (text, task_id)
            )

def block_task(conn, task_id):
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE crawl_tasks SET status = 'BLOCKED', finished_at = NOW() WHERE task_id = %s",
            (task_id,)
        )

def upsert_message_evidence(conn, channel_id, message_id, message_date, raw_text, has_media):
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO message_evidence (channel_id, message_id, message_date, raw_text, has_media)
            VALUES (%s, %s, %s, %s, %s)
            ON CONFLICT(channel_id, message_id) DO UPDATE SET
                message_date = EXCLUDED.message_date,
                raw_text = EXCLUDED.raw_text,
                has_media = EXCLUDED.has_media
            """,
            (channel_id, message_id, message_date, raw_text, has_media)
        )

def add_edge(conn, from_channel_id, ref_key, to_channel_id, edge_type, message_id, message_date):
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO edges (
                from_channel_id, ref_key, to_channel_id, edge_type, message_id, message_date
            ) VALUES (%s, %s, %s, %s, %s, %s)
            ON CONFLICT (from_channel_id, ref_key, edge_type, message_id) DO NOTHING
            """,
            (from_channel_id, ref_key, to_channel_id, edge_type, message_id, message_date)
        )

def record_raw_message(conn, channel_id, msg_id, message_json):
    import datetime
    
    def json_serial(obj):
        if isinstance(obj, (datetime.datetime, datetime.date)):
            return obj.isoformat()
        if isinstance(obj, bytes):
            return obj.hex()
        raise TypeError(f"Type {type(obj)} not serializable")
        
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO raw_messages (channel_id, msg_id, message_json)
            VALUES (%s, %s, %s)
            ON CONFLICT (channel_id, msg_id) DO NOTHING
            """,
            (channel_id, msg_id, Json(message_json, dumps=lambda x: json.dumps(x, default=json_serial)))
        )

# A Postgres btree index entry is capped at ~2704 bytes. A URL/value longer than this
# (almost always a data: URI or a giant tracking blob) cannot go into the UNIQUE-indexed
# entity tables; attempting it aborts the whole message-read transaction and poisons the
# channel into an endless FETCH_HISTORY retry loop. We skip indexing such values — the full
# value is still preserved verbatim in message_evidence / raw_messages, so no evidence is lost.
MAX_ENTITY_BYTES = 2000

def _indexable(value):
    return value is not None and len(str(value).encode("utf-8")) <= MAX_ENTITY_BYTES

def record_entities(conn, channel_id, msg_id, entities, source="text"):
    """Persist extracted IOCs for a message.

    `source` records where the IOCs were read from — 'text' (message body, the default) or,
    once image OCR lands, 'ocr' / 'qr'. Stored on message_upi_ids today; the other junctions
    get the same column when the OCR pipeline is built.
    """
    if not entities:
        return

    with conn.cursor() as cur:
        # URLs
        for url in entities.get("urls", []):
            if not _indexable(url):
                continue  # too long to index; preserved in raw message evidence
            cur.execute("INSERT INTO urls (url) VALUES (%s) ON CONFLICT (url) DO NOTHING", (url,))
            cur.execute("SELECT id FROM urls WHERE url = %s", (url,))
            row = cur.fetchone()
            if row:
                cur.execute("INSERT INTO message_urls (channel_id, message_id, url_id) VALUES (%s, %s, %s) ON CONFLICT DO NOTHING", (channel_id, msg_id, row[0]))

        # Domains
        for domain in entities.get("domains", []):
            if not _indexable(domain):
                continue
            cur.execute("INSERT INTO domains (domain) VALUES (%s) ON CONFLICT (domain) DO NOTHING", (domain,))
            cur.execute("SELECT id FROM domains WHERE domain = %s", (domain,))
            row = cur.fetchone()
            if row:
                cur.execute("INSERT INTO message_domains (channel_id, message_id, domain_id) VALUES (%s, %s, %s) ON CONFLICT DO NOTHING", (channel_id, msg_id, row[0]))

        # Crypto
        for w in entities.get("crypto_wallets", []):
            w_type = w["type"]
            w_addr = w["address"]
            if not _indexable(w_addr):
                continue
            cur.execute("INSERT INTO crypto_wallets (wallet_type, address) VALUES (%s, %s) ON CONFLICT (address) DO NOTHING", (w_type, w_addr))
            cur.execute("SELECT id FROM crypto_wallets WHERE address = %s", (w_addr,))
            row = cur.fetchone()
            if row:
                cur.execute("INSERT INTO message_crypto_wallets (channel_id, message_id, wallet_id) VALUES (%s, %s, %s) ON CONFLICT DO NOTHING", (channel_id, msg_id, row[0]))

        # Emails
        for email in entities.get("emails", []):
            if not _indexable(email):
                continue
            cur.execute("INSERT INTO emails (email) VALUES (%s) ON CONFLICT (email) DO NOTHING", (email,))
            cur.execute("SELECT id FROM emails WHERE email = %s", (email,))
            row = cur.fetchone()
            if row:
                cur.execute("INSERT INTO message_emails (channel_id, message_id, email_id) VALUES (%s, %s, %s) ON CONFLICT DO NOTHING", (channel_id, msg_id, row[0]))

        # Phones. `phone_hits` carries the rule that found each number; `phones` is the same
        # values without it, for callers that predate the distinction.
        hit_sources = {h.e164: h.source for h in entities.get("phone_hits", ())}
        for phone in entities.get("phones", []):
            if not _indexable(phone):
                continue
            cur.execute("INSERT INTO phone_numbers (phone) VALUES (%s) ON CONFLICT (phone) DO NOTHING", (phone,))
            cur.execute("SELECT id FROM phone_numbers WHERE phone = %s", (phone,))
            row = cur.fetchone()
            if row:
                cur.execute(
                    "INSERT INTO message_phone_numbers (channel_id, message_id, phone_id, source) "
                    "VALUES (%s, %s, %s, %s) ON CONFLICT (channel_id, message_id, phone_id) "
                    "DO UPDATE SET source = COALESCE(EXCLUDED.source, message_phone_numbers.source)",
                    (channel_id, msg_id, row[0], hit_sources.get(phone)))

        # UPI IDs. `source` marks where it was seen ('text' here; 'ocr'/'qr' once images land).
        for upi in entities.get("upi_ids", []):
            if not _indexable(upi):
                continue
            cur.execute("INSERT INTO upi_ids (upi_id) VALUES (%s) ON CONFLICT (upi_id) DO NOTHING", (upi,))
            cur.execute("SELECT id FROM upi_ids WHERE upi_id = %s", (upi,))
            row = cur.fetchone()
            if row:
                cur.execute(
                    "INSERT INTO message_upi_ids (channel_id, message_id, upi_id_ref, source) "
                    "VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING",
                    (channel_id, msg_id, row[0], source),
                )

def record_channel_bot(conn, channel_id, username):
    """Records a bot as a shared entity and associates it with the channel it appeared in.

    Upserts the bot into `bots` (deduped by username) and increments the channel↔bot
    link in `channel_bots`. Mirrors the domain/wallet entity pattern; the association is
    channel-level so a bot shared across many channels links their operators.
    """
    username = username.lower().lstrip("@")
    with conn.cursor() as cur:
        cur.execute("INSERT INTO bots (username) VALUES (%s) ON CONFLICT (username) DO NOTHING", (username,))
        cur.execute("SELECT id FROM bots WHERE username = %s", (username,))
        row = cur.fetchone()
        if not row:
            return
        bot_id = row[0]
        cur.execute(
            """
            INSERT INTO channel_bots (channel_id, bot_id, mention_count)
            VALUES (%s, %s, 1)
            ON CONFLICT (channel_id, bot_id) DO UPDATE SET
                mention_count = channel_bots.mention_count + 1,
                last_seen = NOW()
            """,
            (channel_id, bot_id),
        )

def record_bot_resolution(conn, username, tg_user_id=None):
    """Records a bot confirmed at resolve time (rare — most are caught by the 'bot' suffix
    at discovery) and links it to every channel that mentioned it."""
    username = username.lower().lstrip("@")
    with conn.cursor() as cur:
        cur.execute("INSERT INTO bots (username) VALUES (%s) ON CONFLICT (username) DO NOTHING", (username,))
        cur.execute("SELECT id FROM bots WHERE username = %s", (username,))
        row = cur.fetchone()
        if not row:
            return
        bot_id = row[0]
        cur.execute(
            """
            INSERT INTO channel_bots (channel_id, bot_id, mention_count)
            SELECT DISTINCT o.from_channel, %s, 1
            FROM observations o
            WHERE lower(o.identifier) = lower(%s) AND o.from_channel IS NOT NULL
            ON CONFLICT (channel_id, bot_id) DO UPDATE SET last_seen = NOW()
            """,
            (bot_id, username),
        )

def record_channel_restriction(conn, channel_id, restricted, reason=None):
    """Records Telegram's geo/legal restriction on a channel.

    **UNREFERENCED: nothing calls this.** `worker.py` writes the restriction inline, on both
    the resolve and the recheck paths, so this is a second way to do the same write. Verified
    2026-08-10. Left in place rather than deleted because a `RECHECK_STATUS` handler moved
    behind a repository is the obvious owner for it; delete it then, not before, and do not
    add a third way in the meantime.

    A restricted channel returns an EMPTY history to a blocked account with no error, so
    without this the crawl silently stores 0 messages and marks the channel DONE. Callers
    should set status='RESTRICTED' so it is not mistaken for a genuinely empty channel."""
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE channels SET restricted = %s, restriction_reason = %s WHERE channel_id = %s",
            (bool(restricted), reason, channel_id),
        )

def ensure_status_check(conn):
    """Adds the liveness-check columns if this schema predates them.

    Same reasoning as `ensure_manual_risk`: only a worker calls `init_db`, so the console
    cannot assume the columns exist on a database whose worker has not restarted.
    """
    with conn.cursor() as cur:
        cur.execute("""
            ALTER TABLE channels ADD COLUMN IF NOT EXISTS status_state TEXT;
            ALTER TABLE channels ADD COLUMN IF NOT EXISTS status_checked_at TIMESTAMP;
            ALTER TABLE channels ADD COLUMN IF NOT EXISTS status_checked_by TEXT;
        """)


def record_status_check(conn, channel_id, state, reason=None, checked_by=None):
    """Records what a deliberate liveness check found, and when.

    **The timestamp is the point.** "Live" with no date is not a finding — it cannot be told
    apart from "nobody has looked", which is the opposite conclusion. Every caller stamps
    `status_checked_at`, including one that changes nothing, because a re-check that confirms
    the previous answer is itself new information.

    Writes `restricted` / `restriction_reason` in step so the banned list and the status panel
    can never disagree — including **clearing** them when a channel comes back. `all/porn` is
    explicitly temporary and a restriction can be lifted; a flag that only ever goes one way
    would keep a recovered channel on the banned list forever.
    """
    ensure_status_check(conn)
    banned = state == "banned"
    with conn.cursor() as cur:
        cur.execute(
            """UPDATE channels
                  SET status_state = %s,
                      status_checked_at = NOW(),
                      status_checked_by = %s,
                      restricted = %s,
                      restriction_reason = CASE WHEN %s THEN %s ELSE NULL END
                WHERE channel_id = %s""",
            (state, checked_by, banned, banned, reason, channel_id))


def request_status_recheck(conn, channel_id, requested_by=None):
    """Queues a liveness re-check for one channel. Returns the task id, or None if one is open.

    A separate task type rather than a re-used RESOLVE_ENTITY: `create_resolve_task_if_new`
    deliberately refuses any identifier that already resolves to a known channel, which is what
    stops the resolve→fetch loop, and a status check is precisely a re-resolve of something we
    already know. Reusing it would mean weakening that guard for every caller.

    ANALYST_REQUEST, so it goes to the front — someone is on the Investigation page waiting to
    find out whether this channel is still up, and that is a stronger claim on the next API
    call than any amount of queued discovery.
    """
    ensure_task_params(conn)
    ensure_task_origin(conn)
    with conn.cursor() as cur:
        cur.execute("""SELECT task_id FROM crawl_tasks
                        WHERE channel_id = %s AND task_type = 'RECHECK_STATUS'
                          AND status IN ('PENDING', 'CLAIMED') LIMIT 1""", (channel_id,))
        open_task = cur.fetchone()
        if open_task:
            return None
        cur.execute(
            """INSERT INTO crawl_tasks (channel_id, task_type, priority, origin, params)
               VALUES (%s, 'RECHECK_STATUS', 0, %s, %s) RETURNING task_id""",
            (channel_id, int(frontier.ANALYST_REQUEST),
             Json({"requested_by": requested_by,
                   "requested_at": datetime.datetime.now().isoformat(timespec="seconds")})))
        return cur.fetchone()[0]


def open_status_task(conn, channel_id):
    """The open RECHECK_STATUS task for this channel, or None — so a queued check reads as
    queued rather than as a button that did nothing."""
    with conn.cursor() as cur:
        cur.execute("""SELECT task_id, status FROM crawl_tasks
                        WHERE channel_id = %s AND task_type = 'RECHECK_STATUS'
                          AND status IN ('PENDING', 'CLAIMED')
                     ORDER BY task_id DESC LIMIT 1""", (channel_id,))
        row = cur.fetchone()
        return {"task_id": row[0], "status": row[1]} if row else None


def ensure_url_status(conn):
    """Creates the url_status table if this run's schema predates it. Cheap and idempotent."""
    with conn.cursor() as cur:
        cur.execute(URL_STATUS_DDL)


def load_url_status(conn, targets=None):
    """{target: row-dict} of previously recorded website checks (all of them if targets is None)."""
    ensure_url_status(conn)
    with conn.cursor(cursor_factory=DictCursor) as cur:
        if targets is None:
            cur.execute("SELECT * FROM url_status")
        else:
            targets = list(targets)
            if not targets:
                return {}
            cur.execute("SELECT * FROM url_status WHERE target = ANY(%s)", (targets,))
        return {r["target"]: dict(r) for r in cur.fetchall()}


# `save_url_status` moved to `WebsiteLookupRepository.save_probe_results` on 2026-08-10.


def ensure_channel_promotions(conn):
    """Creates the channel_promotions table if this run's schema predates it."""
    with conn.cursor() as cur:
        cur.execute(CHANNEL_PROMOTIONS_DDL)


def ensure_media_tables(conn):
    """Create the per-run link table and the global media schema if either is missing."""
    from crawler.adapters.persistence.postgres.media.schema import DDL as MEDIA_SCHEMA_DDL
    with conn.cursor() as cur:
        cur.execute(MEDIA_SCHEMA_DDL)
        cur.execute(MEDIA_DDL)


def record_media(conn, channel_id, msg_id, sha256, size, fmt, mime, grouped_id=None,
                 skip_reason=None, reuse=False, run=None):
    """Link a message to a blob, registering the blob globally if it is new.

    Returns True when the blob had never been seen in *any* run — which is what decides
    whether OCR is worth queueing, since the same creative crawled again under another run
    carries no new text.

    `reuse=True` is the download-avoidance path: a Telegram file id already resolved to this
    hash, so the blob is known to exist and only the link is missing. The global insert is
    skipped entirely rather than attempted with nulls, which would violate NOT NULL the moment
    that assumption ever failed and turn a cache optimisation into a crawl error.
    """
    ensure_media_tables(conn)
    with conn.cursor() as cur:
        first_time = False
        if not reuse:
            state = "SKIPPED" if skip_reason else "PENDING"
            cur.execute(
                """INSERT INTO media.objects (sha256, size_bytes, format, mime, ocr_state,
                                              ocr_skip_reason)
                   VALUES (%s, %s, %s, %s, %s, %s)
                   ON CONFLICT (sha256) DO NOTHING""",
                (sha256, size, fmt or None, mime or None, state, skip_reason or None),
            )
            first_time = cur.rowcount > 0
        if run:
            cur.execute(
                "INSERT INTO media.blob_runs (sha256, run) VALUES (%s, %s) "
                "ON CONFLICT DO NOTHING",
                (sha256, run),
            )
        cur.execute(
            """INSERT INTO message_media (channel_id, message_id, sha256, grouped_id)
               VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING""",
            (channel_id, msg_id, sha256, grouped_id),
        )
    return first_time


def sha_for_file_id(conn, file_id):
    """The content hash a Telegram file id already resolved to, or None.

    Global, because a Telegram file id is global: the same upload reposted into a channel in
    another run is the same file, and skipping that download is the point.
    """
    if not file_id:
        return None
    # str(): Telegram file ids are integers for photos and base64-ish strings for documents
    # and stickers. Both are opaque identifiers and the column is TEXT, so the comparison is
    # made on one type rather than depending on what psycopg2 infers per call.
    file_id = str(file_id)
    ensure_media_tables(conn)
    with conn.cursor() as cur:
        cur.execute("SELECT sha256 FROM media.telegram_file_ids WHERE file_id = %s",
                    (file_id,))
        row = cur.fetchone()
    return row[0] if row else None


def remember_file_id(conn, file_id, sha256):
    """Record that a Telegram file id holds these bytes, so the next repost skips the
    download. Silently ignores a missing id — plenty of attachments have none."""
    if not file_id:
        return
    file_id = str(file_id)
    ensure_media_tables(conn)
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO media.telegram_file_ids (file_id, sha256) VALUES (%s, %s) "
            "ON CONFLICT (file_id) DO NOTHING",
            (file_id, sha256),
        )


def messages_carrying(conn, sha256):
    """Every (channel_id, message_id) that posted this blob.

    **UNREFERENCED: nothing calls this.** Same standing as `sightings.for_selectors` — it is
    measured, it is correct, and it is the natural basis for the per-image drill-down that
    Reverse Lookup does not have yet. Left deliberately. Verified 2026-08-10.

    The provenance side of deduplication: OCR text found once applies to all of these, and an
    analyst looking at the text needs to know which messages it came from.
    """
    ensure_media_tables(conn)
    with conn.cursor() as cur:
        cur.execute(
            "SELECT channel_id, message_id FROM message_media WHERE sha256 = %s "
            "ORDER BY channel_id, message_id",
            (sha256,),
        )
        return [(r[0], r[1]) for r in cur.fetchall()]


def record_promotion(conn, from_channel_id, message_id, hit, message_date=None,
                     to_channel_id=None):
    """Stores one backup/successor claim (a dict from extractors.detect_promotion_context)."""
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO channel_promotions (from_channel_id, ref_key, message_id, to_channel_id,
                promo_kind, keyword, distance, before_link, confidence, snippet, message_date)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (from_channel_id, ref_key, message_id) DO UPDATE SET
                promo_kind = EXCLUDED.promo_kind, keyword = EXCLUDED.keyword,
                distance = EXCLUDED.distance, before_link = EXCLUDED.before_link,
                confidence = EXCLUDED.confidence, snippet = EXCLUDED.snippet,
                to_channel_id = COALESCE(EXCLUDED.to_channel_id, channel_promotions.to_channel_id),
                detected_at = NOW()
            """,
            (from_channel_id, hit["identifier"], message_id, to_channel_id, hit["promo_kind"],
             hit.get("keyword"), hit.get("distance"), hit.get("before"),
             hit.get("confidence"), hit.get("snippet"), message_date))


# `promotions_by_channel` moved to `InvestigationRepository.promotions` on 2026-08-10.


def backup_watchlist(conn, min_confidence=0.6, kinds=("backup",)):
    """Every channel advertised as somebody's backup, ranked by how dangerous its promoters are.

    The point of the list: these are the channels traffic moves to when a ban lands. Most are
    empty right now — that is expected, and exactly why they never surface in the risk views.
    """
    ensure_channel_promotions(conn)
    with conn.cursor(cursor_factory=DictCursor) as cur:
        cur.execute("""
            SELECT p.ref_key,
                   max(p.to_channel_id)                       AS to_channel_id,
                   max(p.confidence)                          AS confidence,
                   count(DISTINCT p.from_channel_id)          AS promoters,
                   max(src.effective_risk_score)              AS top_promoter_risk,
                   string_agg(DISTINCT COALESCE(src.username, src.title, src.channel_id::text),
                              ', ')                           AS promoted_by,
                   max(p.message_date)                        AS last_seen,
                   (array_agg(p.snippet ORDER BY p.confidence DESC))[1] AS snippet,
                   (array_agg(p.keyword ORDER BY p.confidence DESC))[1] AS keyword,
                   max(tgt.effective_risk_score)              AS target_risk,
                   max(tgt.effective_classifier_result)       AS target_result,
                   max(tgt.status)                            AS target_status,
                   max(tgt.title)                             AS target_title,
                   count(DISTINCT me.message_id)              AS target_messages
            FROM channel_promotions p
            LEFT JOIN channels src ON src.channel_id = p.from_channel_id
            LEFT JOIN channels tgt ON tgt.channel_id = p.to_channel_id
            LEFT JOIN message_evidence me ON me.channel_id = p.to_channel_id
            WHERE p.promo_kind = ANY(%s) AND p.confidence >= %s
            GROUP BY p.ref_key
            ORDER BY max(src.effective_risk_score) DESC NULLS LAST, count(DISTINCT p.from_channel_id) DESC,
                     max(p.confidence) DESC""",
            (list(kinds), float(min_confidence)))
        return [dict(r) for r in cur.fetchall()]


def link_promotions_to_channels(conn):
    """Fills in to_channel_id for promotions whose ref_key has since resolved to a channel.

    Runs after a crawl pass: the whole point of the watchlist is that the target was unknown
    when the claim was made, so the join has to be redone as channels get resolved.
    """
    ensure_channel_promotions(conn)
    with conn.cursor() as cur:
        cur.execute("""
            UPDATE channel_promotions p SET to_channel_id = c.channel_id
            FROM channels c
            WHERE p.to_channel_id IS NULL AND lower(c.username) = lower(p.ref_key)""")
        n = cur.rowcount
        cur.execute("""
            UPDATE channel_promotions p SET to_channel_id = a.channel_id
            FROM channel_aliases a
            WHERE p.to_channel_id IS NULL AND lower(a.alias) = lower(p.ref_key)""")
        n += cur.rowcount
        cur.execute("""
            UPDATE channel_promotions p SET to_channel_id = o.channel_id
            FROM observations o
            WHERE p.to_channel_id IS NULL AND o.channel_id IS NOT NULL
              AND lower(o.identifier) = lower(p.ref_key)""")
        return n + cur.rowcount


def backup_flagged_identifiers(conn, min_confidence=0.6):
    """Lowercased identifiers claimed as a backup channel — the set schedule_new_targets
    promotes without waiting for corroboration."""
    ensure_channel_promotions(conn)
    with conn.cursor() as cur:
        cur.execute("""SELECT DISTINCT lower(ref_key) FROM channel_promotions
                       WHERE promo_kind = 'backup' AND confidence >= %s""",
                    (float(min_confidence),))
        return {r[0] for r in cur.fetchall()}


def release_claim(conn, task_id, reason=""):
    """Return one CLAIMED task to PENDING immediately. Returns True if it was released.

    The deliberate counterpart to `release_abandoned_claims`, which waits out a six-hour lease
    because it cannot tell a dead worker from one sitting in a flood wait. Two callers *can*
    tell, and should not wait:

    - a worker shutting down, which knows its own claim is about to have nobody behind it;
    - the queue panel, when the account holding a claim has no worker running at all.

    `retry_count` is deliberately **not** bumped. That column answers "how many attempts did
    this take", and a clean hand-back is not a failed attempt -- counting it would make an
    operator restarting the console look like a task that keeps killing its worker, which is
    the signal `release_abandoned_claims` bumps the count to preserve.

    `last_error` carries the reason, because that column means "why this task is not done" and
    a row that went back to PENDING with no explanation is the silence this whole panel exists
    to end.
    """
    text = (reason or "").strip()[:TASK_ERROR_MAX] or None
    with conn.cursor() as cur:
        cur.execute(
            """UPDATE crawl_tasks
                  SET status = 'PENDING', assigned_to = NULL, started_at = NULL,
                      progress = NULL, progress_at = NULL,
                      last_error = %s, last_error_at = NOW()
                WHERE task_id = %s AND status = 'CLAIMED'""",
            (text, int(task_id)))
        return cur.rowcount > 0


def release_abandoned_claims(conn, lease_seconds=None):
    """Return long-CLAIMED tasks to PENDING. Returns how many were released.

    A worker that dies never releases its claims, and a task stuck CLAIMED blocks its own
    replacement — `open_fetch_task` will not queue a channel that already has an open task, so
    the channel becomes permanently unfetchable. See `domain/policy/claims.py`.

    Called at the top of `claim_next_task`, so recovery needs no operator action and no cron:
    the next worker to ask for work performs it. `retry_count` is bumped so a task that
    repeatedly kills its worker is visible rather than cycling silently forever.
    """
    seconds = int(claims.LEASE_SECONDS if lease_seconds is None else lease_seconds)
    with conn.cursor() as cur:
        cur.execute(
            """UPDATE crawl_tasks
                  SET status = 'PENDING', assigned_to = NULL, started_at = NULL,
                      retry_count = COALESCE(retry_count, 0) + 1
                WHERE status = 'CLAIMED'
                  AND (started_at IS NULL OR started_at < NOW() - make_interval(secs => %s))""",
            (seconds,))
        return cur.rowcount


def ensure_channel_origin(conn):
    """Adds channels.crawl_origin if this run's schema predates it.

    Left NULL rather than defaulted: a channel crawled before this column existed has no
    recorded provenance, and `frontier.inherited_origin(None)` reads that as DISCOVERED —
    which is correct, since nothing then recorded human intent so nothing can claim any.
    """
    with conn.cursor() as cur:
        cur.execute("ALTER TABLE channels ADD COLUMN IF NOT EXISTS crawl_origin INT")


def record_crawl_origin(conn, channel_id, origin):
    """Remember the tier a channel was crawled at, keeping the strongest claim seen.

    GREATEST rather than overwrite: a channel first reached by ordinary discovery and later
    seeded by an admin should keep the seed's standing, and re-crawling it at DISCOVERED
    later must not quietly demote the halo around it.
    """
    ensure_channel_origin(conn)
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE channels SET crawl_origin = GREATEST(COALESCE(crawl_origin, %s), %s) "
            "WHERE channel_id = %s",
            (int(frontier.DISCOVERED), int(origin), channel_id))


def ensure_manual_risk(conn):
    """Adds the manual-risk columns, and the effective columns derived from them.

    Same reasoning as `ensure_phone_source`: only a worker calls `init_db`, so the console
    cannot assume the columns exist on a database whose worker has not restarted. The
    effective pair is included here rather than left to `init_db` because the console reads
    it on every page — a Dashboard that raised `UndefinedColumn` until somebody restarted a
    worker would be a worse bug than the one this fixes.
    """
    with conn.cursor() as cur:
        cur.execute("""
            ALTER TABLE channels ADD COLUMN IF NOT EXISTS manual_risk_score INT;
            ALTER TABLE channels ADD COLUMN IF NOT EXISTS manual_classifier_result TEXT;
            ALTER TABLE channels ADD COLUMN IF NOT EXISTS manual_risk_reason TEXT;
            ALTER TABLE channels ADD COLUMN IF NOT EXISTS manual_risk_by TEXT;
            ALTER TABLE channels ADD COLUMN IF NOT EXISTS manual_risk_at TIMESTAMP;
        """ + EFFECTIVE_RISK_DDL)


def ensure_task_error(conn):
    """Adds the queue's failure-reason columns if this schema predates them.

    Same reasoning as `ensure_manual_risk`: only a worker calls `init_db`, and the Control
    Center reads these on every rerun. A console that raised `UndefinedColumn` until somebody
    restarted a worker would be a worse outcome than the blank column it replaces.
    """
    with conn.cursor() as cur:
        cur.execute(TASK_ERROR_DDL)


def ensure_task_progress(conn):
    """Adds the queue's progress columns if this schema predates them.

    Same reasoning as `ensure_task_error`: Streamlit never calls `init_db`, and the launch
    panel reads these every two seconds while a job runs.
    """
    with conn.cursor() as cur:
        cur.execute(TASK_PROGRESS_DDL)


def record_task_progress(conn, task_id, payload):
    """Store where a task has got to. `payload` comes from `domain.policy.progress.report`.

    `progress_at` is set from the **database's** clock, not from the payload. The blob carries
    the worker's own `at` for the record, but staleness has to be measured against one clock or
    three workers on three boxes would each be judged against their own — and the whole reason
    to measure it is that the worker may be the thing that has stopped.

    Failures here are swallowed. Progress is a courtesy to somebody watching a page; a fetch
    that has read 2,000 messages must not lose them because the row saying so would not write.
    """
    try:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE crawl_tasks SET progress = %s, progress_at = NOW() WHERE task_id = %s",
                (Json(payload), task_id))
    except Exception as exc:  # noqa: BLE001 - see the docstring
        print(f"  [progress] task {task_id}: not recorded ({exc})")


#: (id(connection), column) pairs on `accounts` whose guard has already run. Same reasoning
#: as `_TASK_COLUMNS_ENSURED`: `ADD COLUMN IF NOT EXISTS` takes an ACCESS EXCLUSIVE lock even
#: when it does nothing, and the console reads this table on every Control Center load.
_ACCOUNT_COLUMNS_ENSURED = set()


def ensure_account_hidden_at(conn):
    """Adds accounts.hidden_at if this run's schema predates it.

    `MIGRATIONS` carries the same statement, but only a worker calls `init_db`, and a worker
    part-way through a large fetch may not restart for hours. The console has to be able to
    hide an account before then.
    """
    if (id(conn), "hidden_at") in _ACCOUNT_COLUMNS_ENSURED:
        return
    with conn.cursor() as cur:
        cur.execute("ALTER TABLE accounts ADD COLUMN IF NOT EXISTS hidden_at TIMESTAMP")
    # Marked after the statement, never before: a failure has to leave the guard armed.
    _ACCOUNT_COLUMNS_ENSURED.add((id(conn), "hidden_at"))


def ensure_phone_source(conn):
    """Adds message_phone_numbers.source if this schema predates it.

    `MIGRATIONS` carries the same statement, but only a worker calls `init_db` — the backfill
    runs against schemas whose worker may not have restarted since, so it ensures the column
    itself rather than failing on a run nobody has crawled lately.
    """
    with conn.cursor() as cur:
        cur.execute("ALTER TABLE message_phone_numbers ADD COLUMN IF NOT EXISTS source TEXT")


#: (id(connection), column) pairs whose guard has already run.
#:
#: These guards are two `ALTER TABLE ... ADD COLUMN IF NOT EXISTS` statements, and
#: `create_resolve_task_if_new` ran both on every call -- 16,334 of them per scheduler tick,
#: measured at 17.7s. A no-op ADD COLUMN still takes an ACCESS EXCLUSIVE lock on `crawl_tasks`,
#: which is the table all four workers claim from.
#:
#: **Keyed per column, not per connection.** One shared flag looks equivalent and is not:
#: `request_refetch` calls `ensure_task_params` before `ensure_task_origin`, so a single flag
#: set by the first would make the second skip a guard that had never run.
_TASK_COLUMNS_ENSURED = set()


def ensure_task_origin(conn):
    """Adds crawl_tasks.origin if this run's schema predates it.

    Same reasoning as `ensure_task_params`: only a worker calls `init_db`, so the UI cannot
    assume the column exists on a run whose worker has not restarted. Existing rows take the
    DISCOVERED default, which is the correct reading of history — nothing before this column
    recorded human intent, so nothing before it can claim any.
    """
    if (id(conn), "origin") in _TASK_COLUMNS_ENSURED:
        return
    with conn.cursor() as cur:
        cur.execute("ALTER TABLE crawl_tasks ADD COLUMN IF NOT EXISTS origin INT NOT NULL "
                    "DEFAULT %s", (int(frontier.DISCOVERED),))
    _TASK_COLUMNS_ENSURED.add((id(conn), "origin"))


def ensure_task_params(conn):
    """Adds crawl_tasks.params if this run's schema predates it.

    init_db applies MIGRATIONS, but only a *worker* calls init_db — Streamlit never does, so
    the UI cannot assume the column exists on a run whose worker has not restarted since.
    """
    if (id(conn), "params") in _TASK_COLUMNS_ENSURED:
        return
    with conn.cursor() as cur:
        cur.execute("ALTER TABLE crawl_tasks ADD COLUMN IF NOT EXISTS params JSONB")
    # Marked after the statement, never before: a failure has to leave the guard armed.
    _TASK_COLUMNS_ENSURED.add((id(conn), "params"))


def get_task_params(conn, task_id):
    """The params dict stored on a task ({} when absent)."""
    with conn.cursor() as cur:
        cur.execute("""SELECT params FROM crawl_tasks WHERE task_id = %s""", (task_id,))
        row = cur.fetchone()
    return (row[0] if row and row[0] else {}) or {}


def stop_requested(conn, task_id):
    """Whether an analyst has asked this task to finish early since it was claimed.

    Checked from inside `fetch_history`'s read loop, at the same cadence as its progress
    report — a fresh read each time, because `params` was loaded once before the loop started
    and a stop request only ever arrives after that.
    """
    with conn.cursor() as cur:
        cur.execute("""SELECT params->>'stop_requested' FROM crawl_tasks
                        WHERE task_id = %s""", (task_id,))
        row = cur.fetchone()
    return bool(row and row[0] == "true")


def open_fetch_task(conn, channel_id):
    """The channel's in-flight FETCH_HISTORY task, if any. Used to stop an analyst queuing
    the same re-fetch twice while the first is still waiting for a worker."""
    ensure_task_params(conn)
    with conn.cursor(cursor_factory=DictCursor) as cur:
        cur.execute("""
            SELECT task_id, status, assigned_to, created_at, started_at, finished_at,
                   retry_count, params
            FROM crawl_tasks
            WHERE channel_id = %s AND task_type = 'FETCH_HISTORY'
              AND status IN ('PENDING', 'CLAIMED')
            ORDER BY task_id DESC LIMIT 1""", (channel_id,))
        row = cur.fetchone()
        return dict(row) if row else None


# `recent_fetch_tasks` moved to `InvestigationRepository.recent_fetch_tasks` on 2026-08-10.


def request_refetch(conn, channel_id, limit, requested_by=None, priority=5, params=None,
                    origin=None):
    """Queues a re-fetch of this channel's recent history.

    By default this does NOT pick an account. claim_next_task already restricts FETCH_HISTORY
    to accounts holding READABLE/MEMBER access for the channel, so a private channel's task can
    only be claimed by the account that actually joined it — routing falls out of the existing
    queue rather than needing a second mechanism here.

    `params` overrides that when the analyst named a crawler. It carries the fetch window (see
    `domain/policy/fetch_window.py`) and may carry `account_id`, which pins the task: see
    `claim_next_task`. Pinning is opt-in on purpose — the pool is faster and safer than any one
    account, and an unpinned task is the right default for somebody who just wants the messages.

    `limit` is still taken separately and still wins, so every existing caller keeps its
    meaning; a window passed in `params` supplies the rest.

    `origin` defaults to ANALYST_REQUEST, which is right for the caller this was written for:
    somebody is on a page waiting. It is a parameter because a *bulk* re-fetch is a different
    claim. `crawl_origin` is inherited by everything the read discovers, minus `ORIGIN_DECAY`,
    so a thousand channels re-read at 30 would queue their discoveries at 27 -- ahead of every
    one of the 6,615 pending resolves sitting at 10. The re-fetch would finish and leave the
    frontier reordered behind it, which is not something a bulk job should decide. Queued at
    DISCOVERED the fetches still run first (FETCH_HISTORY outranks RESOLVE at equal origin)
    and their discoveries land at 7, below the existing queue rather than in front of it.

    Returns the new task_id, or None when one is already in flight.
    """
    ensure_task_params(conn)
    ensure_task_origin(conn)
    if open_fetch_task(conn, channel_id):
        return None
    stored = dict(params or {})
    stored.update({
        "requested_by": requested_by,
        "requested_at": datetime.datetime.now().isoformat(timespec="seconds"),
    })
    # `None` means read the whole history, and it is carried by `params["all"]` rather than by
    # a null here. Writing `"limit": null` would be read back by
    # `params.get("limit") or default` as "no limit given" and silently become the config
    # default, so a request for a hundred thousand messages would quietly read three hundred.
    if limit is not None:
        stored["limit"] = int(limit)
    with conn.cursor() as cur:
        cur.execute(
            # ANALYST_REQUEST — the top tier. Someone is on the Investigation page waiting for
            # this specific channel, which is a stronger claim on the next API call than any
            # amount of queued discovery, and stronger than a seed nominated for later.
            """INSERT INTO crawl_tasks (channel_id, task_type, priority, origin, params)
               VALUES (%s, 'FETCH_HISTORY', %s, %s, %s) RETURNING task_id""",
            (channel_id, priority,
             int(frontier.ANALYST_REQUEST if origin is None else origin), Json(stored)))
        return cur.fetchone()[0]


# `channel_access_rows` moved to `AccountRepository.access_for_channel` on 2026-08-10.


def ensure_domain_suppressions(conn):
    """Creates the domain_suppressions table if this run's schema predates it."""
    with conn.cursor() as cur:
        cur.execute(DOMAIN_SUPPRESSION_DDL)


# `load_domain_suppressions` moved to `InvestigationRepository.domain_suppressions` on 2026-08-10.


def suppress_domains(conn, domains, reason=None, by=None):
    """Hides domains from the website views for everyone on this run. Returns rows added."""
    ensure_domain_suppressions(conn)
    added = 0
    with conn.cursor() as cur:
        for d in {(x or "").lower().strip() for x in domains if x}:
            cur.execute(
                """INSERT INTO domain_suppressions (domain, reason, suppressed_by)
                   VALUES (%s, %s, %s) ON CONFLICT (domain) DO NOTHING""",
                (d, reason, by))
            added += cur.rowcount
    return added


def unsuppress_domains(conn, domains):
    """Puts domains back in the website views. Returns rows removed."""
    ensure_domain_suppressions(conn)
    targets = [(x or "").lower().strip() for x in domains if x]
    if not targets:
        return 0
    with conn.cursor() as cur:
        cur.execute("DELETE FROM domain_suppressions WHERE domain = ANY(%s)", (targets,))
        return cur.rowcount


def mark_non_channel(conn, identifier, kind="user"):
    """Remembers that an @handle resolved to a non-channel (a person, etc.) so the scheduler
    never re-queues it. This is a skip-list, not a user store — no profile data is kept."""
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO resolved_non_channels (identifier, kind) VALUES (lower(%s), %s) ON CONFLICT (identifier) DO NOTHING",
            (identifier.lstrip("@"), kind),
        )

def is_identifier_settled(conn, identifier):
    """True if `identifier` has reached a terminal state and must not be re-resolved.

    Settled means: it resolved to a known channel (username or alias), its observation now
    carries a channel_id, or it is on the skip-list. Anything else would be re-promoted by
    schedule_new_targets on the next tick, which is how the invite and bot resolve loops
    happened — see the loop-guard in worker.main."""
    identifier = (identifier or "").lstrip("@")
    if not identifier:
        return True
    with conn.cursor() as cur:
        cur.execute("SELECT 1 FROM channels WHERE lower(username) = lower(%s) LIMIT 1", (identifier,))
        if cur.fetchone():
            return True
        cur.execute("SELECT 1 FROM channel_aliases WHERE lower(alias) = lower(%s) LIMIT 1", (identifier,))
        if cur.fetchone():
            return True
        cur.execute("SELECT 1 FROM resolved_non_channels WHERE lower(identifier) = lower(%s) LIMIT 1", (identifier,))
        if cur.fetchone():
            return True
        cur.execute(
            "SELECT 1 FROM observations WHERE identifier = %s AND channel_id IS NOT NULL LIMIT 1",
            (identifier,))
        return cur.fetchone() is not None

def mark_invite_handled(conn, invite_hash, kind="invite_done"):
    """Marks a private-invite hash as resolved-terminal so it is never re-checked.

    A CheckChatInvite on a not-yet-joined channel returns a ChatInvite with no channel_id,
    so the observation could never be marked resolved and was re-queued every scheduler tick
    — an infinite CheckChatInvite loop that caused multi-hour flood bans. Recording the hash
    here (same skip-list create_resolve_task_if_new consults) makes the decision terminal:
    kind distinguishes join-queued / skipped / expired for later inspection."""
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO resolved_non_channels (identifier, kind) VALUES (lower(%s), %s) ON CONFLICT (identifier) DO NOTHING",
            (invite_hash, kind),
        )

def channel_needs_fetch(conn, channel_id):
    """True if the channel isn't already crawled and has no open FETCH_HISTORY task —
    used to avoid re-queueing forward sources we've already handled."""
    with conn.cursor() as cur:
        cur.execute("SELECT status FROM channels WHERE channel_id = %s", (channel_id,))
        row = cur.fetchone()
        if row and row[0] == "DONE":
            return False
        cur.execute(
            """
            SELECT 1 FROM crawl_tasks
            WHERE channel_id = %s AND task_type = 'FETCH_HISTORY'
              AND status IN ('PENDING', 'CLAIMED') LIMIT 1
            """,
            (channel_id,),
        )
        return cur.fetchone() is None

def record_channel_admin(conn, channel_id, tg_user_id, username=None, display_name=None, role="admin"):
    """Records an owner/admin of a channel (the operator signal we care about)."""
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO channel_admins (channel_id, tg_user_id, username, display_name, role)
            VALUES (%s, %s, %s, %s, %s)
            ON CONFLICT (channel_id, tg_user_id) DO UPDATE SET
                username = COALESCE(EXCLUDED.username, channel_admins.username),
                display_name = COALESCE(EXCLUDED.display_name, channel_admins.display_name),
                role = EXCLUDED.role,
                last_seen = NOW()
            """,
            (channel_id, tg_user_id, (username or None), display_name, role),
        )

def channel_evidence(conn, channel_id, include_ocr=True):
    """(message_texts, media_count, domains) — everything analyze_channel scores a channel on.

    One definition, used by `reclassify_run` here and `rescore_channels.rescore_channel`.
    Those two carried near-identical SQL, and adding OCR text to one and not the other is
    exactly the drift that shows up months later as two pages disagreeing about a risk score.

    **OCR text is appended to the message list, never written into `message_evidence.raw_text`.**
    Storing it there would show an analyst a message the channel never posted — the same
    separation `RawMessage.text_for_extraction` keeps between what is stored as evidence and
    what is scanned. The consequence, worth knowing: a classifier reason will say a keyword was
    found in this channel's messages without distinguishing a caption from a poster. That is a
    deliberate simplification for now; segregating it means giving analyze_channel its own
    argument for image text.
    """
    with conn.cursor() as cur:
        cur.execute(
            "SELECT raw_text, has_media FROM message_evidence WHERE channel_id = %s",
            (channel_id,),
        )
        rows = cur.fetchall()
        texts = [r[0] or "" for r in rows]
        media_count = sum(1 for r in rows if r[1])

        cur.execute(
            """SELECT DISTINCT d.domain
               FROM message_domains md JOIN domains d ON md.domain_id = d.id
               WHERE md.channel_id = %s""",
            (channel_id,),
        )
        domains = [r[0] for r in cur.fetchall()]

        if include_ocr:
            texts.extend(_ocr_texts_for(cur, channel_id))
    return texts, media_count, domains


def _ocr_texts_for(cur, channel_id):
    """Text read out of this channel's images, or [] when the media tables do not exist yet.

    DISTINCT on the hash rather than per message: one creative posted five times in a channel
    is one piece of text, and counting it five times would inflate every keyword that appears
    in it.
    """
    try:
        cur.execute(
            """SELECT DISTINCT o.sha256, o.ocr_text
               FROM message_media mm
               JOIN media.objects o ON o.sha256 = mm.sha256
               WHERE mm.channel_id = %s
                 AND o.ocr_state = 'DONE'
                 AND o.ocr_text IS NOT NULL AND o.ocr_text <> ''""",
            (channel_id,),
        )
        return [row[1] for row in cur.fetchall()]
    except psycopg2.errors.UndefinedTable:
        # A run crawled before media existed. Not an error — there is simply no image text.
        cur.connection.rollback()
        return []


def channels_needing_ocr_rescore(conn, limit=None):
    """Channels carrying image text read since they were last scored.

    The staleness join described on `ocr_scored_at`. Returns channel ids, newest OCR first, so
    a partial pass does the most recently enriched channels rather than an arbitrary slice.
    """
    try:
        with conn.cursor() as cur:
            cur.execute(
                """SELECT mm.channel_id, max(o.ocr_at) AS latest
                   FROM message_media mm
                   JOIN media.objects o ON o.sha256 = mm.sha256
                   JOIN channels c ON c.channel_id = mm.channel_id
                   WHERE o.ocr_state = 'DONE' AND o.ocr_at IS NOT NULL
                     AND (c.ocr_scored_at IS NULL OR o.ocr_at > c.ocr_scored_at)
                   GROUP BY mm.channel_id
                   ORDER BY latest DESC
                   LIMIT %s""",
                (limit if limit is not None else 100000,),
            )
            return [r[0] for r in cur.fetchall()]
    except psycopg2.errors.UndefinedTable:
        conn.rollback()
        return []


def mark_ocr_scored(conn, channel_id, when=None):
    """Record that this channel was scored with the image text available now."""
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE channels SET ocr_scored_at = COALESCE(%s, NOW()) WHERE channel_id = %s",
            (when, channel_id),
        )


def count_channel_messages(conn, channel_id):
    """How many messages are stored for a channel, right now.

    Read by `fetch_history` to answer the one question `fetch_window.may_rescore` cannot
    answer for itself: whether there is an existing body of evidence that an empty read would
    be overwriting. A count rather than the rows — the caller only needs to know whether the
    channel is genuinely new or merely quiet this pass.
    """
    with conn.cursor() as cur:
        cur.execute("SELECT count(*) FROM message_evidence WHERE channel_id = %s", (channel_id,))
        return cur.fetchone()[0]


def update_channel_classification(conn, channel_id, language, risk_score, classifier_result,
                                  classifier_reasons, india=None):
    """Persist a channel's classification. `india` is the dict returned by
    extractors.analyze_channel ({'targets_india': bool, 'signals': [...]}); when omitted the
    existing India-targeting flags are left untouched.

    Writes only the *classifier's* columns. An analyst's override lives in `manual_*` and is
    deliberately not touched here: this runs from `reclassify_run` and from the Investigation
    page's re-scan button, both pressed routinely, and either would otherwise erase a human
    judgement without saying so. Readers resolve the two with `domain/policy/risk.effective`.
    """
    india = india or {}
    with conn.cursor() as cur:
        cur.execute(
            """
            UPDATE channels
            SET language = %s,
                risk_score = %s,
                classifier_result = %s,
                classifier_reasons = %s,
                targets_india = COALESCE(%s, targets_india),
                india_signals = COALESCE(%s, india_signals),
                updated_at = NOW()
            WHERE channel_id = %s
            """,
            (language, risk_score, classifier_result, Json(classifier_reasons),
             india.get("targets_india"), Json(india["signals"]) if "signals" in india else None,
             channel_id)
        )

def reclassify_run(run=None):
    """Re-scores every channel in a run from already-stored data (messages, domains, media).

    This is a purely LOCAL analysis pass — no Telegram API calls — so it's safe to run any
    time to refresh classifications after the classifier logic changes (e.g. the structured
    tiered-evidence upgrade). Returns (channels_updated, tier_counts)."""
    # Was a function-local `import extractors` to dodge an import cycle. extractors
    # now lives in the domain layer, which imports nothing from here, so the cycle it
    # was avoiding cannot exist. Kept local only because reclassify_run is the sole
    # user in this module and is itself a use case that belongs in application/.
    from crawler.domain.extraction import extractors
    updated = 0
    tiers = {"High Risk (Gambling)": 0, "Medium Risk": 0, "Low Risk / Clean": 0,
             "Unclassified (0 Messages)": 0}
    with get_db(run=run) as conn:
        conn.autocommit = True
        with conn.cursor() as cur:
            cur.execute("SELECT channel_id, title, username, description FROM channels")
            channels = cur.fetchall()

        for channel_id, title, username, desc in channels:
            message_texts, media_count, domains = channel_evidence(conn, channel_id)

            language, risk, result, reasons, india = extractors.analyze_channel(
                title or "", username or "", desc or "", message_texts, media_count, domains)
            update_channel_classification(conn, channel_id, language, risk, result, reasons, india)
            mark_ocr_scored(conn, channel_id)
            updated += 1
            tiers[result] = tiers.get(result, 0) + 1
    return updated, tiers


# `retry_failed_tasks` and `clear_pending_queue` were here. Deleted 2026-08-10, last of the
# six run-less survivors: `TaskQueueRepository.retry_failed()` and `.clear_pending()` own
# these, and `application/queue_admin.py` guards them with QUEUE_RETRY_FAILED and
# QUEUE_CLEAR_PENDING. The copies here had neither the guard nor a run, so they deleted
# PENDING rows from whatever schema `_ACTIVE_RUN` happened to name -- an unguarded
# destructive operation sitting one import away from a view.

# `get_detailed_queue_summary` and `get_recent_crawl_tasks` were here. Deleted 2026-08-10:
# `TaskQueueRepository.summary()` and `.recent()` replaced them, nothing had called either
# since, and both opened a run-less `get_db()` -- the exact defect the repository split
# exists to fix. On a shared Streamlit process that connection targets whatever run the
# process-global `_ACTIVE_RUN` happens to hold, not the run the analyst is looking at.
# Left as dead code they were a working example of the wrong pattern, one import away from
# being copied. See crawler/adapters/persistence/postgres/tasks.py.

_TG_HOST_RE = r"(?:t\.me|telegram\.me|telegram\.dog)"

# `add_seed_channel` and `get_accounts_health` were here. Deleted 2026-08-10 for the same
# reason as the two above: both were superseded, neither had a caller left, and both opened
# a run-less `get_db()`.
#
#   add_seed_channel   -> domain/extraction/seeds.parse_seed for the parsing, and
#                         application/add_seed.py for the guarded operation. The parsing half
#                         was moved with a differential over 29 inputs; tests/test_seed_parsing
#                         .py still carries the original transcribed verbatim as `_legacy_parse`
#                         so that comparison keeps running. Deleting this copy does not touch it.
#   get_accounts_health -> AccountsRepository.health()



#: How many of a channel's references one override may push to the front.
#:
#: Measured: the median channel references 8 others and the 90th percentile 55, so this is
#: the whole neighbourhood for almost every channel. The tail is what it exists for — one
#: channel in `default` references 480, and promoting all of them put 467 tasks ahead of
#: everything else in the queue. At ~110 resolves/hour that is four hours of the entire
#: fleet's budget spent on one analyst's click, ahead of admin seeds and other analysts'
#: requests. Beyond the cap the references stay queued at their existing origin — nothing is
#: lost, it simply is not jumped to the front.
PROMOTE_LIMIT = 150


def promote_channel_references(conn, channel_id, origin=None, limit=None):
    """Push everything a channel references to the front of the queue.

    Called when an analyst raises a channel into the gambling set. The reasoning is theirs:
    a human looked at this channel and found something the classifier missed, so its
    neighbourhood is the most promising place to spend the next resolves — more promising
    than anything the crawl found by itself.

    **Costs no API calls.** Every reference is already in `observations` from when the channel
    was crawled; this only decides what the queue does with them.

    Most of the work is *raising* rather than creating. A channel's references are usually
    already queued at `DISCOVERED` sitting behind three thousand other tasks, so
    `create_resolve_task_if_new` would dedup them away and change nothing — the promotion has
    to lift the origin on the rows that already exist. Origin is the first `ORDER BY` term in
    `claim_next_task`, so raising it is exactly "move to the front".

    Bounded by `PROMOTE_LIMIT`, most-cited first: a channel this one named forty times is a
    stronger lead than one it mentioned once, and an unbounded promotion lets a single click
    monopolise the fleet's whole hourly budget.

    Returns {"raised": n, "created": n, "fetches_raised": n, "skipped": n}.
    """
    origin = int(frontier.ANALYST_REQUEST if origin is None else origin)
    limit = PROMOTE_LIMIT if limit is None else int(limit)
    ensure_task_origin(conn)
    counts = {"raised": 0, "created": 0, "fetches_raised": 0, "skipped": 0}

    with conn.cursor() as cur:
        cur.execute(
            """SELECT lower(identifier) AS ident, count(*) AS cited
                 FROM observations
                WHERE from_channel = %s
                  AND type = ANY(%s)
                  AND identifier IS NOT NULL AND identifier <> ''
             GROUP BY lower(identifier)
             ORDER BY cited DESC, ident""",
            (channel_id, list(frontier.CRAWLABLE_OBS_TYPES)))
        ranked = [r[0] for r in cur.fetchall()]
        identifiers, overflow = ranked[:limit], ranked[limit:]
        counts["skipped"] = len(overflow)

        if identifiers:
            # Raise, never lower: a task already queued as an ANALYST_REQUEST for some other
            # reason must not be demoted by arriving here a second time.
            cur.execute(
                """UPDATE crawl_tasks SET origin = %s
                    WHERE task_type = 'RESOLVE_ENTITY' AND status = 'PENDING'
                      AND lower(target_identifier) = ANY(%s) AND origin < %s""",
                (origin, identifiers, origin))
            counts["raised"] = cur.rowcount

        # Channels this one references that are already resolved but never fetched. Their
        # fetch task exists; it is just sitting at the bottom.
        cur.execute(
            """UPDATE crawl_tasks t SET origin = %s
                 FROM observations o
                WHERE t.task_type = 'FETCH_HISTORY' AND t.status = 'PENDING'
                  AND o.from_channel = %s AND o.channel_id = t.channel_id
                  AND t.origin < %s""",
            (origin, channel_id, origin))
        counts["fetches_raised"] = cur.rowcount

    # Anything never queued at all. Delegated so the "already resolved / already open" rules
    # stay in one place — see the note in CLAUDE.md about adapters that deliberately delegate.
    for identifier in identifiers:
        if create_resolve_task_if_new(conn, identifier, origin=origin):
            counts["created"] += 1

    return counts
