"""DDL for the global `intel` schema: the searchable index across every source.

**An index, not a second copy of the evidence.** These tables record that an entity emitted a
selector, how often, over what window, and where to go and look. They never hold messages, page
bodies or APK contents — those stay with whoever collected them, and `evidence` points back.

That division is what keeps the index honest. Two copies of the same evidence disagree
eventually, and the copy an analyst exports is not necessarily the one anybody maintains. It is
also what keeps it fast: measured across the seven existing run schemas, the whole index is
155,333 (entity, selector) pairs standing in for 224,315 messages and 814 MB — roughly 0.2% of
what it indexes.

Because it is a projection, it can be dropped and rebuilt from the run schemas without risking
a byte of collected evidence. Every irreversible decision stays on the collection side.

Additive only, same as `media/schema.py` and `registry/schema.py`: safe to run repeatedly and
against live data.
"""

DDL = """
CREATE SCHEMA IF NOT EXISTS intel;

-- An identifier, reduced to its join key exactly once. `value_norm` is produced by
-- domain/policy/selectors.normalize and by nothing else: if two producers reduce the same
-- value differently the edge silently does not exist, and a missing edge in a reverse lookup
-- is indistinguishable from an honest "nothing found".
CREATE TABLE IF NOT EXISTS intel.selectors (
    selector_id   BIGSERIAL PRIMARY KEY,
    kind          TEXT NOT NULL,
    value_norm    TEXT NOT NULL,
    -- A readable spelling for the UI. The *evidential* spelling — the one carrying the word
    -- joiner or the emoji — lives per sighting on observations.raw_value, because the same
    -- selector is written differently by different operators and each variant is a fact.
    value_display TEXT NOT NULL,
    first_seen    TIMESTAMP NOT NULL DEFAULT NOW(),
    UNIQUE (kind, value_norm)
);

-- Search across kinds: an analyst pasting a string rarely knows whether it is a UPI handle or
-- an email, and should not have to say.
CREATE INDEX IF NOT EXISTS intel_selectors_value_idx ON intel.selectors (value_norm);

-- A thing that emits selectors. `key` is the producer's stable natural key within `kind` --
-- a Telegram channel_id, a registrable domain, an APK hash. Stability is the producer's
-- contract: the key is the identity of the thing across every submission it ever makes.
CREATE TABLE IF NOT EXISTS intel.entities (
    entity_id    BIGSERIAL PRIMARY KEY,
    kind         TEXT NOT NULL,          -- telegram_channel | website | apk
    key          TEXT NOT NULL,
    display_name TEXT,
    link         TEXT,                   -- where an analyst goes to look at it
    source       TEXT NOT NULL,          -- the producer that supplied it

    -- alive | banned | dead | unknown. A banned channel is kept and labelled, never removed:
    -- ten dead channels and three live ones promoting one site is the strongest artifact this
    -- system produces, and it is the argument for pursuing the site rather than the channels.
    state        TEXT NOT NULL DEFAULT 'unknown',
    state_at     TIMESTAMP,

    -- 0-100, and NEVER comparable across schemes. A Telegram score and a website score answer
    -- different questions on different scales; a mixed result set sorted by the bare number
    -- silently claims otherwise. Sorting across schemes requires a mapping somebody owns.
    risk_score   INT,
    risk_scheme  TEXT,

    first_seen   TIMESTAMP,
    last_seen    TIMESTAMP,
    attrs        JSONB NOT NULL DEFAULT '{}',
    UNIQUE (kind, key)
);

CREATE INDEX IF NOT EXISTS intel_entities_kind_idx ON intel.entities (kind);

-- entity --emitted--> selector. Aggregated per (entity, selector, source) rather than one row
-- per sighting: the per-message detail already exists in the collection tables and `evidence`
-- points at it, so a second copy would only be somewhere for the two to drift apart.
CREATE TABLE IF NOT EXISTS intel.observations (
    entity_id      BIGINT NOT NULL REFERENCES intel.entities(entity_id) ON DELETE CASCADE,
    selector_id    BIGINT NOT NULL REFERENCES intel.selectors(selector_id) ON DELETE CASCADE,
    source         TEXT NOT NULL,
    times          INT NOT NULL DEFAULT 1,

    -- EVENT time: when the channel posted, when the page published. What "promoted in March"
    -- means.
    first_at       TIMESTAMP,
    last_at        TIMESTAMP,

    -- OBSERVATION time: when we looked. Without it, "nothing since May" cannot be told apart
    -- from "we stopped looking in May" -- opposite conclusions from the same empty result.
    -- It is also what makes a claim defensible: "checked on 14 August, still promoting" is
    -- reviewable, "the database says live" is not.
    first_observed TIMESTAMP NOT NULL DEFAULT NOW(),
    last_observed  TIMESTAMP NOT NULL DEFAULT NOW(),

    raw_value      TEXT,                 -- the spelling actually seen, as evidence
    evidence       JSONB NOT NULL DEFAULT '{}',   -- how to find the original
    campaign       TEXT,                 -- provenance: which crawl/run/feed supplied it
    PRIMARY KEY (entity_id, selector_id, source)
);

-- THE reverse lookup: selector -> everything that emitted it. Every other access pattern is
-- secondary to this one.
CREATE INDEX IF NOT EXISTS intel_observations_selector_idx
    ON intel.observations (selector_id);

-- The forward direction, for an entity's profile page.
CREATE INDEX IF NOT EXISTS intel_observations_entity_idx
    ON intel.observations (entity_id);
"""


def ensure_schema(conn):
    """Create the intel schema and its tables if they are not already there."""
    with conn.cursor() as cur:
        cur.execute(DDL)
