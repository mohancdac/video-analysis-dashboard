"""DDL for the `research` schema: the gold set for the evidence-budget study.

**Why a schema of its own, and why this is the important decision here.** The obvious place
for a human verdict is `channels.manual_classifier_result`. It must not go there. That column
is COALESCEd into the generated `effective_classifier_result`, and `schedule_new_targets`
gates crawl expansion on exactly that value — so a thousand study judgements written through
the ordinary override path would silently re-steer the live crawl, opening some channels'
references and shutting others, with nothing anywhere saying an experiment had done it.
Keeping the labels in their own schema makes that impossible rather than merely unintended.

The two tables answer two different questions and are deliberately not one:

* `label_cohort` is **the sample** — which 1,000 channels the study is about, fixed once and
  never redrawn. A sample that moves is not a sample.
* `channel_labels` is **the judgements** — one row per (channel, person), so the same channel
  judged by several people is several rows and their disagreement is visible rather than
  overwritten. Every analyst judges every channel; nobody is served a subset.

Additive only, same as `crawl/schema.py`, `media/schema.py` and `intel/schema.py`.
"""

DDL = """
CREATE SCHEMA IF NOT EXISTS research;

CREATE TABLE IF NOT EXISTS research.label_cohort (
    channel_id  BIGINT PRIMARY KEY,

    -- Deterministic shuffle order. Two labellers work this from opposite ends, so it is the
    -- queue itself and not merely a tiebreak.
    position    INT NOT NULL UNIQUE,

    -- Which slice of the corpus this channel was drawn from, and what one row of that slice
    -- is worth when the results are reweighted back to the population. Recorded rather than
    -- recomputed: the corpus keeps growing, so a weight derived later would not be the weight
    -- the sample was actually drawn under.
    stratum     TEXT NOT NULL,
    weight      DOUBLE PRECISION NOT NULL DEFAULT 1.0,

    -- Frozen at sampling time so the paper can state the corpus as it stood, not as it is
    -- when somebody runs the analysis months later.
    messages_at_sampling INT NOT NULL DEFAULT 0,

    built_at    TIMESTAMP NOT NULL DEFAULT NOW()
);

-- The queue is one shared order walked by everybody, so `position` is the whole index.
CREATE INDEX IF NOT EXISTS research_cohort_position_idx
    ON research.label_cohort (position);

-- Dropped when the study moved from "two people split the queue" to "everybody judges
-- everything". A reservation stops two people judging the same channel, which is now the
-- measurement rather than waste; `is_overlap` marked a subset that is now the whole cohort.
-- Stated as migrations because the schema already exists on the machine running the study.
ALTER TABLE research.label_cohort DROP COLUMN IF EXISTS claimed_by;
ALTER TABLE research.label_cohort DROP COLUMN IF EXISTS claimed_until;
ALTER TABLE research.label_cohort DROP COLUMN IF EXISTS is_overlap;
ALTER TABLE research.channel_labels ADD COLUMN IF NOT EXISTS source TEXT NOT NULL
    DEFAULT 'analyst';
ALTER TABLE research.channel_labels ADD COLUMN IF NOT EXISTS protocol TEXT NOT NULL
    DEFAULT 'full-window';
ALTER TABLE research.channel_labels ADD COLUMN IF NOT EXISTS rung INT;
ALTER TABLE research.channel_labels ADD COLUMN IF NOT EXISTS messages_seen INT;
ALTER TABLE research.channel_labels ADD COLUMN IF NOT EXISTS words_seen INT;
-- Widened from (channel_id, labelled_by): one analyst judging a channel under both protocols
-- is two observations, and the old constraint would have made the second overwrite the first.
ALTER TABLE research.channel_labels DROP CONSTRAINT IF EXISTS channel_labels_channel_id_labelled_by_key;
CREATE UNIQUE INDEX IF NOT EXISTS research_labels_one_per_protocol
    ON research.channel_labels (channel_id, labelled_by, protocol);
DROP INDEX IF EXISTS research.research_cohort_claim_idx;

CREATE TABLE IF NOT EXISTS research.channel_labels (
    label_id    BIGSERIAL PRIMARY KEY,
    channel_id  BIGINT NOT NULL,

    -- The person, not the role. Several independent labellers are the point, and an
    -- unattributed label cannot contribute to an agreement statistic.
    labelled_by TEXT NOT NULL,

    -- Who actually made the call. 'analyst' is a person judging in the console; anything
    -- else is a machine or an assistant acting on their behalf. A label produced by an LLM
    -- sitting undisclosed in a hand-labelled gold set would invalidate every number measured
    -- against it, so the distinction is a column rather than a memory. The analysis can
    -- exclude these, and the paper can state how many there were.
    source      TEXT NOT NULL DEFAULT 'analyst',

    -- yes | no | unsure -- see domain/policy/labelling.py. `unsure` is an answer and not a
    -- skip: how often it is needed is the ceiling on what any classifier reading the same
    -- evidence could achieve.
    verdict     TEXT NOT NULL,
    decided_at  TIMESTAMP NOT NULL DEFAULT NOW(),

    -- How long the card was open. A verdict reached in two seconds and one reached in ninety
    -- are different claims, and the paper can report the distribution rather than assert that
    -- every judgement had the same care behind it.
    seconds     NUMERIC(8,2),

    -- Which pass this verdict came from -- see domain/policy/labelling. The first pass read
    -- the whole window; the second reads upward from five messages and stops when the reader
    -- is sure. They answer different questions and must never be pooled.
    protocol    TEXT NOT NULL DEFAULT 'full-window',

    -- Only on the progressive pass: the rung the reader was standing on when they decided,
    -- and what they had actually seen there. `rung` is the requested budget and
    -- `messages_seen` is what the channel could supply -- they differ whenever a channel ran
    -- out, and a row where they differ is NOT evidence that reading further would not have
    -- helped. It is evidence there was nothing further to read.
    rung          INT,
    messages_seen INT,
    words_seen    INT,

    -- One verdict per person per channel PER PROTOCOL. The same analyst legitimately judges
    -- one channel twice -- once with the whole window, once reading upward -- and those are
    -- two data points, not a correction.
    UNIQUE (channel_id, labelled_by, protocol)
);

CREATE INDEX IF NOT EXISTS research_labels_channel_idx
    ON research.channel_labels (channel_id);

CREATE TABLE IF NOT EXISTS research.label_assignments (
    channel_id  BIGINT NOT NULL,
    labelled_by TEXT   NOT NULL,

    -- The head of the shared order, given to everybody. Agreement is measured on these, which
    -- is why they are the HEAD rather than a scattered subset: a labeller who stops half way
    -- still shares their whole run with every colleague.
    is_core     BOOLEAN NOT NULL DEFAULT FALSE,

    assigned_at TIMESTAMP NOT NULL DEFAULT NOW(),
    PRIMARY KEY (channel_id, labelled_by)
);

-- The queue asks "what is left for this person", so the index leads with the person.
CREATE INDEX IF NOT EXISTS research_assignments_who_idx
    ON research.label_assignments (labelled_by, is_core);
"""


def ensure_schema(conn):
    """Create the research schema and its two tables if they are not already there."""
    with conn.cursor() as cur:
        cur.execute(DDL)
