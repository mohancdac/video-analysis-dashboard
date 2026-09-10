"""The evidence-budget experiment: how many messages does the classifier actually need?

`MESSAGES_PER_CHANNEL` was set to 300 without evidence and has since been raised to 1000.
This measures what either number buys. For every channel in the study cohort, it re-runs the
heuristic classifier over only the most recent N messages, at each rung of the ladder, and
compares the verdict against the hand-made label in `research.channel_labels`.

**The most recent N, not the oldest N.** That is what the crawler actually reads. Scoring the
oldest N would measure a policy nobody runs.

**Every input is cut to the budget, not just the text.** `analyze_channel` also scores the
media count and the domains it saw, so a run that fed it all the domains while limiting the
texts would report a classifier doing better on 5 messages than it can. The title, username
and bio are free at every rung — the crawler holds them from the resolve, before it reads a
single message — which is why the ladder starts above zero rather than at chance.

OCR text is excluded, deliberately and by default: it is not a message, it has no position in
the history, and it cannot be cut to a message budget honestly. Production scoring includes
it, so absolute numbers here run slightly below production. `--with-ocr` is offered for a
sensitivity check.

Writes `research.ladder_results`. Reads nothing but `public` and `research`; makes no
Telegram calls and touches no crawl state.
"""

import argparse
import sys

sys.path.insert(0, ".")

from crawler.adapters.persistence.postgres.connection import DEFAULT_RUN, run_connection
from crawler.domain.extraction import extractors
from crawler.domain.policy import frontier, labelling

#: The rungs, taken from the labelling policy rather than restated here. The human pass steps
#: through the same numbers, and two nearly-matching ladders is how the two curves end up
#: impossible to plot together -- a mismatch nothing catches until somebody tries.
LADDER = labelling.REVEAL_RUNGS

DDL = """
CREATE TABLE IF NOT EXISTS research.ladder_results (
    channel_id  BIGINT  NOT NULL,
    budget      INT     NOT NULL,          -- the N most recent messages fed in
    -- What was actually available. A channel with 180 posts contributes 180 at every rung
    -- above it, and those rows are NOT evidence that more messages did not help -- they are
    -- evidence that more messages did not EXIST. The analysis needs to tell those apart.
    messages_used INT   NOT NULL,
    words_used    INT   NOT NULL,
    saturated   BOOLEAN NOT NULL,           -- messages_used < budget: the channel ran out
    risk_score  INT     NOT NULL,
    classifier_result TEXT NOT NULL,
    gambling    BOOLEAN NOT NULL,           -- the classifier's binary, by the crawl's own rule
    PRIMARY KEY (channel_id, budget)
);
CREATE INDEX IF NOT EXISTS research_ladder_budget_idx
    ON research.ladder_results (budget);
"""


def evidence_at(cur, channel_id, budget, with_ocr):
    """(texts, media_count, domains, words) from this channel's most recent `budget` messages."""
    cur.execute("""
        SELECT message_id, coalesce(raw_text, '') AS raw_text, coalesce(has_media, false) AS has_media
        FROM message_evidence
        WHERE channel_id = %s
        ORDER BY message_date DESC, message_id DESC
        LIMIT %s
    """, (channel_id, budget))
    rows = cur.fetchall()
    ids = [r[0] for r in rows]
    texts = [r[1] for r in rows]
    media_count = sum(1 for r in rows if r[2])
    words = sum(len(t.split()) for t in texts)

    domains = []
    if ids:
        # Cut to the same messages. Feeding every domain the channel ever showed while
        # limiting the texts would credit the classifier with evidence the budget never bought.
        cur.execute("""
            SELECT DISTINCT d.domain FROM message_domains md
            JOIN domains d ON d.id = md.domain_id
            WHERE md.channel_id = %s AND md.message_id = ANY(%s)
        """, (channel_id, ids))
        domains = [r[0] for r in cur.fetchall()]

    if with_ocr and ids:
        cur.execute("""
            SELECT DISTINCT o.text FROM message_media mm
            JOIN media.objects o ON o.sha256 = mm.sha256
            WHERE mm.channel_id = %s AND mm.message_id = ANY(%s)
              AND coalesce(o.text, '') <> ''
        """, (channel_id, ids))
        texts.extend(r[0] for r in cur.fetchall())

    return texts, media_count, sorted(domains), words, len(rows)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--with-ocr", action="store_true")
    ap.add_argument("--budgets", default=",".join(str(n) for n in LADDER))
    ap.add_argument("--limit", type=int, default=None, help="first N cohort channels, for a pilot")
    args = ap.parse_args()
    budgets = [int(b) for b in args.budgets.split(",")]

    with run_connection(DEFAULT_RUN) as conn:
        conn.autocommit = True
        cur = conn.cursor()
        cur.execute(DDL)

        cur.execute(f"""
            SELECT c.channel_id, ch.title, ch.username, ch.description
            FROM research.label_cohort c JOIN channels ch USING (channel_id)
            ORDER BY c.position {'LIMIT %s' if args.limit else ''}
        """, (args.limit,) if args.limit else ())
        channels = cur.fetchall()
        print(f"  {len(channels)} channels x {len(budgets)} budgets")

        done = 0
        for channel_id, title, username, description in channels:
            for budget in budgets:
                texts, media_count, domains, words, used = evidence_at(
                    cur, channel_id, budget, args.with_ocr)
                _lang, risk, result, _reasons, _india = extractors.analyze_channel(
                    title or "", username or "", description or "",
                    texts, media_count, domains)
                cur.execute("""
                    INSERT INTO research.ladder_results
                        (channel_id, budget, messages_used, words_used, saturated,
                         risk_score, classifier_result, gambling)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
                    ON CONFLICT (channel_id, budget) DO UPDATE SET
                        messages_used=EXCLUDED.messages_used, words_used=EXCLUDED.words_used,
                        saturated=EXCLUDED.saturated, risk_score=EXCLUDED.risk_score,
                        classifier_result=EXCLUDED.classifier_result,
                        gambling=EXCLUDED.gambling
                """, (channel_id, budget, used, words, used < budget, risk, result,
                      result in frontier.GAMBLING_CLASSES))
            done += 1
            if done % 100 == 0:
                print(f"    {done}/{len(channels)}")
        print(f"  wrote {done * len(budgets)} rows")


if __name__ == "__main__":
    main()
