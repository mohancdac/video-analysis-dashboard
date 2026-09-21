"""The database's shape: what it is, how it is created, and how an old one is patched.

`SCHEMA` is every table; `MIGRATIONS` is what an existing database is missing; `init_db`
applies both under an advisory lock; `reset_run` empties a dataset without dropping it. The
`ensure_*` guards below patch one column or table on demand: `init_db` carries the same
statements, but only a worker calls it, and a worker part-way through a large fetch may not
restart for hours — the console has to work before then. Every guard is idempotent and cheap.

Imports no repository, so any of them may depend on it without a cycle.
"""

import psycopg2

import config
from crawler.adapters.persistence.postgres.connection import (
    DEFAULT_RUN,
    schema_for_run,
)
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
    checked_at  TIMESTAMP NOT NULL DEFAULT NOW(),
    -- When it last answered, and when it last did not. `checked_at` is overwritten by every
    -- probe, so without these a site that was serving yesterday and is gone today says only
    -- "dead, checked today" -- and a report cannot tell that apart from one that never
    -- existed. Only a probe that reached a verdict writes them: `unknown` moves neither,
    -- because not knowing is not evidence either way.
    last_live_at TIMESTAMP,
    last_dead_at TIMESTAMP,
    -- What the host resolved to, and the SHA-256 of the certificate it served. Both are
    -- properties of one probe and are dated by its `checked_at`: an address changes when the
    -- operator moves hosts, and that movement is itself a finding.
    --
    -- An array, because these hosts sit behind CDNs and routinely answer on several
    -- addresses; recording one of them would make two probes of the same host look like a
    -- relocation.
    ip_addresses TEXT[],
    -- Who holds each address, index for index with `ip_addresses`: the party a takedown
    -- notice goes to, which the address alone does not name.
    ip_providers TEXT[],
    -- The reverse-DNS name of each address. Evidence in its own right: it is what separates a
    -- shared delivery edge from the operator's own host, and it names the CDN's point of
    -- presence -- `server-18-172-64-3.bom78.r.cloudfront.net` is Mumbai.
    ip_ptr       TEXT[],
    cert_sha256  TEXT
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


def ensure_url_status(conn):
    """Creates the url_status table if this run's schema predates it. Cheap and idempotent.

    The two `ALTER`s are for a database that already has the table: `CREATE TABLE IF NOT
    EXISTS` adds no column to one that exists, so without them every probe would write two
    values into columns that are not there.
    """
    with conn.cursor() as cur:
        cur.execute(URL_STATUS_DDL)
        cur.execute("ALTER TABLE url_status ADD COLUMN IF NOT EXISTS ip_addresses TEXT[]")
        cur.execute("ALTER TABLE url_status ADD COLUMN IF NOT EXISTS ip_providers TEXT[]")
        cur.execute("ALTER TABLE url_status ADD COLUMN IF NOT EXISTS ip_ptr TEXT[]")
        cur.execute("ALTER TABLE url_status ADD COLUMN IF NOT EXISTS cert_sha256 TEXT")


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


def ensure_channel_origin(conn):
    """Adds channels.crawl_origin if this run's schema predates it.

    Left NULL rather than defaulted: a channel crawled before this column existed has no
    recorded provenance, and `frontier.inherited_origin(None)` reads that as DISCOVERED —
    which is correct, since nothing then recorded human intent so nothing can claim any.
    """
    with conn.cursor() as cur:
        cur.execute("ALTER TABLE channels ADD COLUMN IF NOT EXISTS crawl_origin INT")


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

    Same reasoning as `ensure_task_error`: only a worker calls `init_db`, and the launch
    panel reads these every two seconds while a job runs.
    """
    with conn.cursor() as cur:
        cur.execute(TASK_PROGRESS_DDL)


def ensure_phone_source(conn):
    """Adds message_phone_numbers.source if this schema predates it.

    `MIGRATIONS` carries the same statement, but only a worker calls `init_db` — the backfill
    runs against schemas whose worker may not have restarted since, so it ensures the column
    itself rather than failing on a run nobody has crawled lately.
    """
    with conn.cursor() as cur:
        cur.execute("ALTER TABLE message_phone_numbers ADD COLUMN IF NOT EXISTS source TEXT")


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

    init_db applies MIGRATIONS, but only a *worker* calls init_db — the console never does, so
    the UI cannot assume the column exists on a run whose worker has not restarted since.
    """
    if (id(conn), "params") in _TASK_COLUMNS_ENSURED:
        return
    with conn.cursor() as cur:
        cur.execute("ALTER TABLE crawl_tasks ADD COLUMN IF NOT EXISTS params JSONB")
    # Marked after the statement, never before: a failure has to leave the guard armed.
    _TASK_COLUMNS_ENSURED.add((id(conn), "params"))


def ensure_domain_suppressions(conn):
    """Creates the domain_suppressions table if this run's schema predates it."""
    with conn.cursor() as cur:
        cur.execute(DOMAIN_SUPPRESSION_DDL)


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


# Column additions for schemas created before a field existed. CREATE TABLE IF NOT EXISTS
# does NOT add columns to an already-existing table, so every new column on an existing
# table must be listed here too — init_db applies these after SCHEMA for every run.
MIGRATIONS = """
-- The liveness history behind the channel report's "Last up" / "Last down" columns. Existing
-- rows keep NULL: when a site last worked cannot be reconstructed after the fact, the same
-- reason `status_checked_by` was left NULL on the 406 rows that predate it.
ALTER TABLE url_status ADD COLUMN IF NOT EXISTS last_live_at TIMESTAMP;
ALTER TABLE url_status ADD COLUMN IF NOT EXISTS last_dead_at TIMESTAMP;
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
