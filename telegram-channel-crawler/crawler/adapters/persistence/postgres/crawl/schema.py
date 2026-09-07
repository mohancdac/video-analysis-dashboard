"""DDL for the global `crawl` schema: the seed registry.

**Why this is global and the task queue is not.** A task is a unit of work for one crawl and
means nothing outside it. A *seed* is a statement about the world — somebody decided this
channel is worth looking at — and that decision does not stop being true when a different run
starts. Keeping seeds per-run is why the same channel can be seeded three times without anyone
noticing, and why "has this been a seed before" currently has no answer at all.

It also replaces `seeds.txt`. A text file cannot record who added a line or when, cannot say
whether the seed ever resolved, and is silently different per run (`seeds_<run>.txt` shadows
the shared file). Every one of those is a question an analyst asks, and the file's answer to
all of them is a shrug.

`resolved_channel_id` is the column that closes the loop the user actually asked about — given
a channel, whether it was ever nominated by a human, and by whom. That cannot be reconstructed
from live data: a seed that resolved to a channel since banned leaves no trace anywhere else,
and `channels.discovered_from` is NULL on all 2052 rows.

Additive only, same as `media/schema.py` and `intel/schema.py`.
"""

DDL = """
CREATE SCHEMA IF NOT EXISTS crawl;

CREATE TABLE IF NOT EXISTS crawl.seeds (
    seed_id       BIGSERIAL PRIMARY KEY,

    -- Identity, exactly as `domain/extraction/seeds.parse_seed` produces it: usernames
    -- lowercased because Telegram treats them case-insensitively, invite hashes left alone
    -- because folding one yields a hash that resolves to nothing.
    kind          TEXT NOT NULL,      -- PUBLIC_USERNAME | PRIVATE_INVITE
    identifier    TEXT NOT NULL,
    UNIQUE (kind, identifier),

    -- Who first thought this was worth crawling, and when.
    first_added_at TIMESTAMP NOT NULL DEFAULT NOW(),
    first_added_by TEXT,

    -- Re-submission is recorded rather than rejected. Two analysts independently nominating
    -- the same channel is a signal about the target, not a mistake to swallow -- and the
    -- count is the cheapest form of corroboration the system has.
    times_submitted INT NOT NULL DEFAULT 1,
    last_added_at  TIMESTAMP NOT NULL DEFAULT NOW(),
    last_added_by  TEXT,

    -- QUEUED | RESOLVED | NOT_A_CHANNEL | FAILED -- see domain/extraction/seeds.py
    status        TEXT NOT NULL DEFAULT 'QUEUED',
    status_at     TIMESTAMP,
    resolved_channel_id BIGINT,
    last_error    TEXT,

    -- Which crawls this seed has been fed into. An array rather than a row per run: the
    -- seed is one decision, and the runs it reached are an attribute of it.
    campaigns     TEXT[] NOT NULL DEFAULT '{}',

    note          TEXT
);

-- The two questions the page asks: what is outstanding, and has this channel ever been a
-- seed. The second is a lookup by channel, which is why it is indexed rather than scanned.
CREATE INDEX IF NOT EXISTS crawl_seeds_status_idx ON crawl.seeds (status, last_added_at DESC);
CREATE INDEX IF NOT EXISTS crawl_seeds_channel_idx ON crawl.seeds (resolved_channel_id)
    WHERE resolved_channel_id IS NOT NULL;
"""


def ensure_schema(conn):
    """Create the crawl schema and the seed registry if they are not already there."""
    with conn.cursor() as cur:
        cur.execute(DDL)
