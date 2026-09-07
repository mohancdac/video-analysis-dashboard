"""Reading the labelling queue and writing the verdicts.

Reads `public.channels` and `public.message_evidence`; writes **only** to `research`. That
split is the safety property the whole experiment rests on, and `tests/test_labelling.py`
walks this module's source to hold it.
"""

import psycopg2.extras

from crawler.domain.policy import labelling

#: The population the sample is drawn from. Crawled, and holding enough stored messages to
#: be judged at the budgets the study tests. Channels with a handful of posts are not a
#: statement about how much evidence a classifier needs — they are a statement about the
#: crawl having been interrupted.
MIN_MESSAGES = 100

#: How the 1,000 are spread across the corpus, and the one place a reviewer will look hardest.
#:
#: **Stratified on the classifier's own bands, and that is not circular.** Sampling on an
#: auxiliary variable is standard practice; it decides who gets *looked at*, never what the
#: label is. The labeller cannot see the band (`labelling.WITHHELD`), and `weight` carries
#: what one row of each stratum is worth so results reweight back to true prevalence.
#:
#: The gambling and medium bands are deliberately oversampled. Drawn proportionally, 1,000
#: channels would yield about 105 positives, and every per-band figure in the results chapter
#: would carry an interval too wide to conclude anything from.
ALLOCATION = (
    ("gambling", "High Risk (Gambling)", 300),
    ("medium", "Medium Risk", 150),
    ("crypto", "Crypto (non-gambling)", 250),
    ("clean", "Low Risk / Clean", 280),
    ("other", None, 20),
)

_NAMED = tuple(label for _, label, _ in ALLOCATION if label)


class LabelStudyRepository:
    """The gold-set cohort and the verdicts against it. Wraps one run connection."""

    def __init__(self, conn):
        self._conn = conn

    def _cur(self):
        return self._conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)

    # ------------------------------------------------------------------ drawing the sample
    def cohort_size(self):
        """How many channels are in the cohort. 0 means it has not been drawn."""
        with self._cur() as cur:
            cur.execute("SELECT count(*) AS n FROM research.label_cohort")
            return cur.fetchone()["n"]

    def build_cohort(self, *, total=1000, seed=0.42):
        """Draw the cohort, once. Returns the per-stratum tally.

        Refuses to redraw a cohort that already exists — see `channel_labelling.build_cohort`
        for why that refusal matters more than it looks.

        `setseed` makes the draw reproducible: the paper states the seed, and anyone can
        redraw the identical sample from the same corpus. A sample nobody can reconstruct is
        a sample nobody can check.
        """
        drawn = []
        with self._cur() as cur:
            cur.execute("SELECT setseed(%s)", (seed,))
            for name, label, want in ALLOCATION:
                if label is None:
                    where = "c.effective_classifier_result IS NULL OR " \
                            "c.effective_classifier_result <> ALL(%(named)s)"
                else:
                    where = "c.effective_classifier_result = %(label)s"
                cur.execute(f"""
                    SELECT c.channel_id, m.n AS messages
                    FROM channels c
                    JOIN (SELECT channel_id, count(*) n FROM message_evidence
                          GROUP BY channel_id) m ON m.channel_id = c.channel_id
                    WHERE c.last_crawled IS NOT NULL AND m.n >= %(floor)s AND ({where})
                    ORDER BY random()
                    LIMIT %(want)s
                """, {"label": label, "named": list(_NAMED),
                      "floor": MIN_MESSAGES, "want": want})
                rows = cur.fetchall()

                # The weight is the population divided by what was actually taken, not by what
                # was asked for. A stratum thinner than its allocation is common (Medium Risk
                # has 268 eligible against an allocation of 150 today, but a future corpus
                # may not), and weighting by the request would silently overstate it.
                cur.execute(f"""
                    SELECT count(*) AS n FROM channels c
                    JOIN (SELECT channel_id, count(*) n FROM message_evidence
                          GROUP BY channel_id) m ON m.channel_id = c.channel_id
                    WHERE c.last_crawled IS NOT NULL AND m.n >= %(floor)s AND ({where})
                """, {"label": label, "named": list(_NAMED), "floor": MIN_MESSAGES})
                population = cur.fetchone()["n"]
                weight = (population / len(rows)) if rows else 1.0
                for row in rows:
                    drawn.append((name, weight, row["channel_id"], row["messages"]))

            # One deterministic shuffle across every stratum, so a labeller meets a mixture
            # rather than working through 300 gambling channels and then 280 clean ones. A
            # sorted queue would put every labeller's fatigue on the same part of the corpus,
            # and their drift would look like a property of those channels.
            cur.execute("SELECT setseed(%s)", (seed,))
            cur.execute("SELECT i FROM generate_series(0, %s) i ORDER BY random()",
                        (len(drawn) - 1,))
            order = [r["i"] for r in cur.fetchall()]

            for position, index in enumerate(order):
                stratum, weight, channel_id, messages = drawn[index]
                cur.execute("""
                    INSERT INTO research.label_cohort
                        (channel_id, position, stratum, weight, messages_at_sampling)
                    VALUES (%s, %s, %s, %s, %s)
                    ON CONFLICT (channel_id) DO NOTHING
                """, (channel_id, position, stratum, weight, messages))

        tally = {}
        for stratum, _, _, _ in drawn:
            tally[stratum] = tally.get(stratum, 0) + 1
        return tally

    # -------------------------------------------------------------------- who judges what
    def assign(self, plan):
        """Write the assignment plan: `{position: [labeller, ...]}`. Returns rows written.

        Replaces whatever was there. Re-running after somebody joins or leaves is a normal
        operation, and an assignment is not evidence -- the verdicts are, and they live in a
        different table and are never touched by this.
        """
        with self._cur() as cur:
            cur.execute("SELECT channel_id, position FROM research.label_cohort")
            by_position = {r["position"]: r["channel_id"] for r in cur.fetchall()}
            cur.execute("DELETE FROM research.label_assignments")
            written = 0
            for position, people in plan.items():
                channel_id = by_position.get(position)
                if channel_id is None:
                    continue
                core = len(people) > 1
                for who in people:
                    cur.execute("""
                        INSERT INTO research.label_assignments
                            (channel_id, labelled_by, is_core)
                        VALUES (%s, %s, %s)
                        ON CONFLICT (channel_id, labelled_by) DO UPDATE
                            SET is_core = EXCLUDED.is_core
                    """, (channel_id, who, core))
                    written += 1
        return written

    def assignment_counts(self):
        """`{labeller: {assigned, core, done}}` — the division of work, and progress in it."""
        with self._cur() as cur:
            cur.execute("""
                SELECT a.labelled_by,
                       count(*) AS assigned,
                       count(*) FILTER (WHERE a.is_core) AS core,
                       count(l.label_id) AS done
                FROM research.label_assignments a
                LEFT JOIN research.channel_labels l
                       ON l.channel_id = a.channel_id
                      AND l.labelled_by = a.labelled_by
                      AND l.protocol = %(protocol)s
                GROUP BY 1 ORDER BY 1
            """, {"protocol": labelling.PROGRESSIVE})
            return [dict(r) for r in cur.fetchall()]

    # ------------------------------------------------------------------------- the queue
    def next_channel(self, *, labeller, protocol=labelling.PROGRESSIVE):
        """The next channel `labeller` has not yet judged, or None when they have done all.

        **One shared order, walked by everybody, with no reservation.** Every analyst judges
        every channel, so there is nothing to hand out exclusively — and a reservation would
        now block the duplicate judgement the study is collecting. Two labellers pressing a
        key at the same instant get the same channel, which is correct.

        The order being shared is what makes a partial run useful: someone who stops at 400
        still agrees or disagrees with everybody else on all 400, whereas two people working
        opposite ends of the queue would share nothing at all.
        """
        with self._cur() as cur:
            cur.execute("""
                SELECT c.channel_id, c.position, c.messages_at_sampling
                FROM research.label_cohort c
                -- Only what this person was given. When nothing has been assigned at all the
                -- whole cohort is theirs, so the screen still works before anybody has
                -- divided the work -- an empty assignment table must not read as "you are
                -- finished".
                WHERE (NOT EXISTS (SELECT 1 FROM research.label_assignments)
                       OR EXISTS (SELECT 1 FROM research.label_assignments a
                                  WHERE a.channel_id = c.channel_id
                                    AND a.labelled_by = %(who)s))
                  AND NOT EXISTS (
                        SELECT 1 FROM research.channel_labels l
                        WHERE l.channel_id = c.channel_id AND l.labelled_by = %(who)s
                          AND l.protocol = %(protocol)s)
                  -- Only channels this pass can actually be run on. A progressive read walks
                  -- up to 1000 messages, and serving a channel whose fetch was withdrawn
                  -- would record a stopping point that says more about the crawl than about
                  -- the channel.
                  AND EXISTS (SELECT 1 FROM message_evidence m
                              WHERE m.channel_id = c.channel_id)
                ORDER BY c.position
                LIMIT 1
            """, {"who": labeller, "protocol": protocol})
            return cur.fetchone()

    def judged_channel(self, *, labeller, after_position=-1,
                       protocol=labelling.FULL_WINDOW):
        """The next channel `labeller` has ALREADY judged, after `after_position`.

        Revision is a first-class action, not an escape hatch. The first pass over this cohort
        was made against an unwritten criterion, and 46 channels whose titles name a casino
        outright were judged `no` — correct under "would we act on this", wrong under the rule
        now written in `labelling.CRITERION`. Without a way back, the only remedies are
        discarding a day of work or shipping labels that contradict the stated criterion.

        Carries the current verdict so the labeller can see what they said before.
        """
        with self._cur() as cur:
            cur.execute("""
                SELECT c.channel_id, c.position, l.verdict AS previous
                FROM research.label_cohort c
                JOIN research.channel_labels l
                  ON l.channel_id = c.channel_id AND l.labelled_by = %(who)s
                 AND l.protocol = %(protocol)s
                WHERE c.position > %(after)s
                ORDER BY c.position
                LIMIT 1
            """, {"who": labeller, "after": after_position, "protocol": protocol})
            return cur.fetchone()

    def card(self, channel_id, *, recent=None):
        """Everything shown for one channel: its identity, its bio and its posts.

        `recent=N` returns the N MOST RECENT posts, newest first -- what the crawler itself
        reads, and therefore what the human must read for the two curves to be comparable.
        `recent=None` keeps the first pass's behaviour: 25 posts spread across the whole
        window, which answers "what is this channel" rather than "how far in was the answer".

        Redacted here rather than in the route. A card assembled by some later caller must not
        be able to leak the classifier's answer by forgetting to filter.
        """
        with self._cur() as cur:
            cur.execute("""
                SELECT channel_id, username, title, description, member_count, language,
                       is_broadcast, first_seen, last_crawled
                FROM channels WHERE channel_id = %s
            """, (channel_id,))
            channel = cur.fetchone()
            if channel is None:
                return None

            cur.execute("""
                SELECT count(*) AS total,
                       count(*) FILTER (WHERE btrim(coalesce(raw_text,'')) <> '') AS with_text,
                       coalesce(sum(array_length(
                           regexp_split_to_array(btrim(coalesce(raw_text,'')), '\\s+'), 1)
                       ) FILTER (WHERE btrim(coalesce(raw_text,'')) <> ''), 0) AS words
                FROM message_evidence WHERE channel_id = %s
            """, (channel_id,))
            counts = cur.fetchone()

            posts = []
            if recent is not None:
                cur.execute("""
                    SELECT message_id, message_date, raw_text,
                           coalesce(has_media, FALSE) AS has_media
                    FROM message_evidence WHERE channel_id = %s
                    ORDER BY message_date DESC, message_id DESC
                    LIMIT %s
                """, (channel_id, recent))
                posts = [dict(r) for r in cur.fetchall()]
                return {"channel": labelling.redact(channel), "counts": dict(counts),
                        "posts": posts}

            positions = labelling.sample_positions(counts["total"])
            if positions:
                cur.execute("""
                    SELECT message_id, message_date, raw_text, has_media
                    FROM (
                        SELECT m.message_id, m.message_date, m.raw_text,
                               coalesce(m.has_media, FALSE) AS has_media,
                               row_number() OVER (ORDER BY m.message_date, m.message_id) - 1 AS rn
                        FROM message_evidence m WHERE m.channel_id = %s
                    ) ranked
                    WHERE rn = ANY(%s) ORDER BY rn
                """, (channel_id, positions))
                posts = [dict(r) for r in cur.fetchall()]

        return {"channel": labelling.redact(channel), "counts": dict(counts), "posts": posts}

    # ------------------------------------------------------------------------ the verdict
    def record(self, channel_id, *, labeller, verdict, seconds=None,
               protocol=labelling.FULL_WINDOW, rung=None, messages_seen=None, words_seen=None):
        """Write one person's verdict, and on the progressive pass where they stopped.

        A second press under the SAME protocol is a correction; the same channel judged under
        both protocols is two observations, which is what the widened unique index allows.
        """
        with self._cur() as cur:
            cur.execute("""
                INSERT INTO research.channel_labels
                    (channel_id, labelled_by, verdict, seconds, protocol, rung,
                     messages_seen, words_seen)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (channel_id, labelled_by, protocol) DO UPDATE
                    SET verdict = EXCLUDED.verdict,
                        seconds = EXCLUDED.seconds,
                        rung = EXCLUDED.rung,
                        messages_seen = EXCLUDED.messages_seen,
                        words_seen = EXCLUDED.words_seen,
                        decided_at = NOW()
                RETURNING label_id
            """, (channel_id, labeller, verdict, seconds, protocol, rung,
                  messages_seen, words_seen))
            written = cur.fetchone()
        return written["label_id"]

    def undo(self, *, labeller, protocol=labelling.FULL_WINDOW):
        """Delete this labeller's most recent verdict and return the channel it was on.

        A wrong key press at 900 of 1,000 is the failure this exists for. It removes only the
        caller's own row, so undo can never reach across to the other labeller's work.
        """
        with self._cur() as cur:
            cur.execute("""
                DELETE FROM research.channel_labels
                 WHERE label_id = (SELECT label_id FROM research.channel_labels
                                   WHERE labelled_by = %s AND protocol = %s
                                   ORDER BY decided_at DESC, label_id DESC LIMIT 1)
                RETURNING channel_id, verdict
            """, (labeller, protocol))
            return cur.fetchone()

    # -------------------------------------------------------------------------- progress
    def progress(self, *, labeller=None, protocol=labelling.PROGRESSIVE):
        """How far the study has got: the cohort, this labeller's own count, everybody's
        tallies, and where the labellers who judged one channel do not agree."""
        with self._cur() as cur:
            cur.execute("""
                SELECT
                  (SELECT count(*) FROM research.label_cohort) AS cohort,
                  (SELECT count(DISTINCT channel_id) FROM research.channel_labels
                    WHERE protocol = %(protocol)s) AS labelled,
                  (SELECT count(*) FROM research.channel_labels
                    WHERE labelled_by = %(who)s AND protocol = %(protocol)s) AS mine,
                  -- The cohort a progressive pass can be run on at all: it needs messages to
                  -- read upward through. A channel whose DEEP fetch was withdrawn still holds
                  -- everything collected before, so it is judgeable -- it simply cannot reach
                  -- the upper rungs, which `messages_seen` records per judgement.
                  (SELECT count(*) FROM research.label_cohort c
                    WHERE EXISTS (SELECT 1 FROM message_evidence m
                                  WHERE m.channel_id = c.channel_id)) AS reachable,
                  -- What THIS person was given, and the denominator on their progress bar.
                  -- A labeller holding 292 channels must not be measured against 1,000.
                  --
                  -- (Written without a per-cent sign on purpose. psycopg2 scans the whole
                  -- query string for placeholders, SQL comments included, so one loose in
                  -- prose here is read as a positional format and the call dies on "argument
                  -- formats can't be mixed" -- an error that points at the query and never at
                  -- the sentence in it.)
                  (SELECT count(*) FROM research.label_assignments a
                    WHERE a.labelled_by = %(who)s) AS assigned,
                  -- The shared head everybody judges. Named on the page because it explains
                  -- why a labeller meets channels a colleague has already done.
                  (SELECT count(*) FROM research.label_assignments a
                    WHERE a.labelled_by = %(who)s AND a.is_core) AS core,
                  -- Whether the work has been divided AT ALL. Without this the page cannot
                  -- tell "nobody has been assigned anything yet, so the whole cohort is
                  -- yours" from "the cohort was divided and none of it went to you" -- two
                  -- states that both empty the queue and mean opposite things.
                  EXISTS (SELECT 1 FROM research.label_assignments) AS divided
            """, {"who": labeller, "protocol": protocol})
            totals = dict(cur.fetchone())

            cur.execute("""
                SELECT labelled_by, verdict, count(*) AS n
                FROM research.channel_labels WHERE protocol = %(protocol)s
                GROUP BY 1, 2 ORDER BY 1, 2
            """, {"protocol": protocol})
            totals["by_labeller"] = [dict(r) for r in cur.fetchall()]

            # Only channels at least two people have judged can disagree, so the count is
            # reported against that denominator rather than against the cohort. "12
            # disagreements" out of 40 double-judged and out of 1,000 are different findings,
            # and the second reads as agreement when it is mostly absence of a second opinion.
            cur.execute("""
                SELECT count(*) FILTER (WHERE labellers >= %(min)s) AS comparable,
                       count(*) FILTER (WHERE labellers >= %(min)s AND verdicts > 1) AS split
                FROM (
                    SELECT channel_id, count(*) AS labellers,
                           count(DISTINCT verdict) AS verdicts
                    FROM research.channel_labels WHERE protocol = %(protocol)s
                    GROUP BY channel_id
                ) d
            """, {"min": labelling.AGREEMENT_MIN_LABELLERS, "protocol": protocol})
            row = cur.fetchone()
            totals["comparable"] = row["comparable"]
            totals["disagreements"] = row["split"]

            # Where readers actually stopped, per verdict. A `yes` stops at the first
            # conclusive post; a `no` never stops, it runs out -- so the two distributions
            # mean different things and are never pooled into one median.
            cur.execute("""
                SELECT verdict,
                       count(*) AS n,
                       percentile_cont(0.5) WITHIN GROUP (ORDER BY messages_seen) AS median,
                       percentile_cont(0.9) WITHIN GROUP (ORDER BY messages_seen) AS p90
                FROM research.channel_labels
                WHERE protocol = %(protocol)s AND messages_seen IS NOT NULL
                GROUP BY 1 ORDER BY 1
            """, {"protocol": labelling.PROGRESSIVE})
            totals["stopping"] = [dict(r) for r in cur.fetchall()]
        return totals
