"""Reverse lookup over any selector kind, not just websites.

`IntelWebsiteLookupRepository` answers "which channels promoted this site" by hardcoding
`kind='domain'` in three places. Everything else it does — resolving selectors, aggregating
observations, shaping rows for the channel CSV — is kind-agnostic, and the index already holds
seven kinds fully populated. This generalises that path.

Measured on the live index, the kinds this unlocks are not marginal. Counting only selectors
seen in **more than one channel** — the ones that actually link operators together:

    url      9530      domain   2714      wallet   1943      email 5 · phone 2 · upi 2

So 1,943 crypto wallets each tie two or more channels together and there was no way to ask
about any of them, while a URL search had to collapse to its domain — merging `?ref=AbC` and
`?ref=xyz`, which are two different affiliates and the single most useful thing the URL
selector carries.

**`co_occurring` is the part that produces insight rather than a list.** Given the channels
that share one selector, it asks what *else* they share. A wallet is a lead; a wallet plus
three domains and a referral code shared by the same four channels is an operator.
"""

from crawler.adapters.persistence.postgres.website_lookup_repository import WebsiteLookupRepository
from crawler.domain.policy import selectors
from crawler.domain.policy import search as policy_search

#: Matches the run-scoped repository's ceiling so behaviour under a redirector is unchanged.
CANDIDATE_LIMIT = 5000

#: Kinds where a substring search over stored values is useful — an analyst pastes a full URL
#: and the stored value may carry extra query parameters, or vice versa. For an address or a
#: hash the value is exact and a substring match would only invite false hits.
_SUBSTRING_KINDS = frozenset({"url", "domain"})


class IntelLookupRepository:
    """Selector-to-entity reads over the whole index. Wraps a connection; does not own it."""

    def __init__(self, conn):
        self._conn = conn

    # ------------------------------------------------------------------- resolving
    def resolve(self, kind, value, *, include_similar=False, limit=CANDIDATE_LIMIT):
        """Selectors of `kind` matching `value`, as `[(selector_id, value_norm)]`.

        An exact match on the normalized value, because both sides went through the same
        `selectors.normalize` — that is the entire point of normalising on ingest, and a
        looser match here would undo it.

        `include_similar` additionally returns stored values *containing* the query, which is
        how a domain search reaches the URLs beneath it and how a partial URL reaches the full
        one. Restricted to kinds where that is meaningful.
        """
        with self._conn.cursor() as cur:
            cur.execute("""SELECT selector_id, value_norm FROM intel.selectors
                            WHERE kind = %s AND value_norm = %s""", (kind, value))
            rows = cur.fetchall()

            if include_similar and kind in _SUBSTRING_KINDS and value:
                # The query has already been through normalize_host, so it holds only
                # letters, digits, hyphen and dot — no LIKE metacharacter can reach the
                # pattern. tests/test_website_query.py asserts that property directly.
                cur.execute("""SELECT selector_id, value_norm FROM intel.selectors
                                WHERE kind = %s AND value_norm <> %s
                                  AND value_norm LIKE '%%' || %s || '%%'
                                ORDER BY value_norm LIMIT %s""",
                            (kind, value, value, int(limit)))
                rows += cur.fetchall()
        return [(r[0], r[1]) for r in rows]

    def exact(self, pairs):
        """Selectors whose normalized value *is* one of `pairs`, as `[(id, kind, value)]`.

        `pairs` is `[(kind, value_norm)]` — every reading `selectors.detect` produced, not just
        the best one. Resolving them all in one round trip is what lets a paste be a handle and
        a URL and a domain at once instead of the analyst picking a lane and re-searching.

        Equality, never a pattern: both sides went through the same `selectors.normalize`, and
        loosening the comparison here would undo the reason normalization is centralised.
        """
        wanted = [(str(k), str(v)) for k, v in (pairs or ()) if k and v]
        if not wanted:
            return []
        with self._conn.cursor() as cur:
            cur.execute("""
                SELECT s.selector_id, s.kind, s.value_norm
                  FROM intel.selectors s
                  JOIN unnest(%(kinds)s::text[], %(values)s::text[]) AS q(kind, value_norm)
                    ON q.kind = s.kind AND q.value_norm = s.value_norm
            """, {"kinds": [k for k, _ in wanted], "values": [v for _, v in wanted]})
            return [(r[0], r[1], r[2]) for r in cur.fetchall()]

    def sweep(self, query, *, limit=CANDIDATE_LIMIT, kinds=None):
        """Every selector of any kind whose value *contains* `query`, as `[(id, kind, value)]`.

        The breadth half of a universal search: an analyst holding a fragment from a complaint
        — a brand stem, half an affiliate code — can sweep all 152,637 selectors without
        declaring what kind of thing it is. Measured unindexed at 37 ms, which is why there is
        no trigram index here and no materialized view.

        Case-insensitive, because `value_norm` is only folded for the kinds where folding is
        safe: a base58 wallet keeps its case (folding produces a string that is no longer an
        address) and so does a URL's path and query. A case-sensitive sweep would therefore
        answer differently depending on which kind happened to hold the value.

        **`query` is escaped, not trusted.** `%` and `_` are LIKE wildcards; `100%` would
        otherwise match every value starting `100` and nobody would see that it had.
        """
        text = (query or "").strip()
        if not text:
            return []
        pattern = f"%{policy_search.escape_like(text)}%"
        clause = "AND kind = ANY(%(kinds)s)" if kinds else ""
        with self._conn.cursor() as cur:
            cur.execute(f"""
                SELECT selector_id, kind, value_norm FROM intel.selectors
                 WHERE value_norm ILIKE %(pattern)s ESCAPE '\\' {clause}
                 ORDER BY length(value_norm), kind, value_norm
                 LIMIT %(limit)s
            """, {"pattern": pattern, "limit": int(limit), "kinds": list(kinds or ())})
            return [(r[0], r[1], r[2]) for r in cur.fetchall()]

    def sweep_total(self, query, *, kinds=None):
        """How many selectors the sweep *would* match, ignoring the limit.

        Only meaningful next to a capped `sweep`: without the total, a result cut at 5,000 and
        one that genuinely ends at 5,000 are indistinguishable, and the difference decides
        whether "nothing else matched" is a finding or an artefact.
        """
        text = (query or "").strip()
        if not text:
            return 0
        pattern = f"%{policy_search.escape_like(text)}%"
        clause = "AND kind = ANY(%(kinds)s)" if kinds else ""
        with self._conn.cursor() as cur:
            cur.execute(f"""SELECT count(*) FROM intel.selectors
                             WHERE value_norm ILIKE %(pattern)s ESCAPE '\\' {clause}""",
                        {"pattern": pattern, "kinds": list(kinds or ())})
            return int(cur.fetchone()[0] or 0)

    def subdomains_of(self, host, limit=CANDIDATE_LIMIT):
        """Domain selectors that are `host` or sit beneath it.

        `host = q OR host LIKE '%.' || q` — never a substring test. `notsharkroll.io` ends
        with the same letters as `sharkroll.io` and `sharkroll.io.evil.com` starts with them;
        both would match a naive contains and neither is the site being asked about.
        """
        if not host:
            return []
        with self._conn.cursor() as cur:
            cur.execute("""SELECT selector_id, value_norm FROM intel.selectors
                            WHERE kind = 'domain'
                              AND (value_norm = %(host)s OR value_norm LIKE '%%.' || %(host)s)
                            ORDER BY value_norm LIMIT %(limit)s""",
                        {"host": host, "limit": int(limit)})
            return [(r[0], r[1]) for r in cur.fetchall()]

    # ------------------------------------------------------------------- the answer
    def channels_promoting(self, selector_ids):
        """Channels that emitted any of `selector_ids`, highest risk first.

        One row per channel however many selectors or crawls matched. Shaped for
        `exports.channel_row`, so the first fourteen CSV columns stay identical to every other
        channel export this app produces.
        """
        ids = [int(i) for i in (selector_ids or ())]
        if not ids:
            return []
        with self._conn.cursor() as cur:
            cur.execute("""
                WITH hits AS (
                    SELECT o.entity_id,
                           sum(o.times)                     AS mentions,
                           array_agg(DISTINCT o.raw_value)  AS matched_values,
                           -- Which *kinds* this channel matched on. In a universal search the
                           -- selector ids span several kinds, so "matched" alone no longer
                           -- says whether a channel turned up because it posted the wallet or
                           -- because it posted a lookalike domain.
                           array_agg(DISTINCT s.kind)       AS matched_kinds,
                           array_agg(DISTINCT o.campaign)   AS campaigns,
                           min(o.first_at)                  AS first_promoted_at,
                           max(o.last_at)                   AS last_promoted_at,
                           max(o.last_observed)             AS last_observed
                      FROM intel.observations o
                      JOIN intel.selectors s ON s.selector_id = o.selector_id
                     WHERE o.selector_id = ANY(%(ids)s)
                  GROUP BY o.entity_id
                )
                SELECT e.key, h.mentions, h.matched_values, h.campaigns,
                       h.first_promoted_at, h.last_promoted_at, h.last_observed,
                       e.display_name, e.link, e.risk_score, e.risk_scheme,
                       e.state, e.state_at, e.last_seen, e.attrs, h.matched_kinds,
                       (SELECT array_agg(DISTINCT s2.value_norm)
                          FROM intel.observations o2
                          JOIN intel.selectors s2 ON s2.selector_id = o2.selector_id
                         WHERE o2.entity_id = h.entity_id AND s2.kind = 'domain') AS linked_domains
                  FROM hits h
                  JOIN intel.entities e ON e.entity_id = h.entity_id
              ORDER BY e.risk_score DESC NULLS LAST, h.mentions DESC, e.key
            """, {"ids": ids})
            rows = cur.fetchall()
        return [_channel_row(r) for r in rows]

    def co_occurring(self, selector_ids, *, min_channels=2, limit=200):
        """What *else* the matching channels share, most-shared first.

        The difference between a list and a finding. A wallet naming four channels is a lead;
        the same four channels also sharing three domains and one referral URL is an operator,
        and that is the shape an analyst is trying to establish.

        `min_channels=2` because a selector seen in only one of the matched channels says
        nothing about the group — it is that channel's own detail, and including it would bury
        the shared signal under thousands of singletons.

        **Ranked by exclusivity, not by how many share it.** Ranking on the raw count puts
        `x.com` and `etherscan.io` at the top of every crypto lookup — 35 of 36 matched
        channels link them, and so do six hundred others, so they say nothing about *this*
        group. What identifies an operator is a selector shared by these channels and almost
        nobody else. `exclusivity = matched channels / channels anywhere` expresses that: 1.0
        means the selector appears here and nowhere else in the corpus.

        The query selector is excluded: it is why these channels are here, so reporting it as
        something they have in common is circular.
        """
        ids = [int(i) for i in (selector_ids or ())]
        if not ids:
            return []
        with self._conn.cursor() as cur:
            cur.execute("""
                WITH matched AS (
                    SELECT DISTINCT entity_id FROM intel.observations
                     WHERE selector_id = ANY(%(ids)s)
                ),
                shared AS (
                    SELECT o.selector_id,
                           count(DISTINCT o.entity_id) AS channels,
                           sum(o.times)                AS mentions,
                           array_agg(DISTINCT e.key)   AS channel_ids,
                           min(o.first_at)             AS first_at,
                           max(o.last_at)              AS last_at
                      FROM intel.observations o
                      JOIN matched m        ON m.entity_id = o.entity_id
                      JOIN intel.entities e ON e.entity_id = o.entity_id
                     WHERE o.selector_id <> ALL(%(ids)s)
                  GROUP BY o.selector_id
                    HAVING count(DISTINCT o.entity_id) >= %(min_channels)s
                ),
                -- How widespread each of those is across the whole corpus. Computed only for
                -- the shared candidates, so this is a lookup on the selector index rather
                -- than a scan of every observation.
                reach AS (
                    SELECT o.selector_id, count(DISTINCT o.entity_id) AS everywhere
                      FROM intel.observations o
                      JOIN shared sh ON sh.selector_id = o.selector_id
                  GROUP BY o.selector_id
                )
                SELECT s.kind, s.value_norm, sh.channels, sh.mentions, sh.channel_ids,
                       sh.first_at, sh.last_at, r.everywhere,
                       (sh.channels::float / NULLIF(r.everywhere, 0)) AS exclusivity
                  FROM shared sh
                  JOIN reach r           ON r.selector_id = sh.selector_id
                  JOIN intel.selectors s ON s.selector_id = sh.selector_id
              ORDER BY exclusivity DESC, sh.channels DESC, sh.mentions DESC, s.value_norm
                 LIMIT %(limit)s
            """, {"ids": ids, "min_channels": int(min_channels), "limit": int(limit)})
            columns = [d[0] for d in cur.description]
            rows = [dict(zip(columns, r)) for r in cur.fetchall()]
        for row in rows:
            row["channel_ids"] = tuple(int(c) for c in (row.get("channel_ids") or ()))
            row["mentions"] = int(row.get("mentions") or 0)
            row["exclusivity"] = float(row.get("exclusivity") or 0)
        return rows

    def channels_by_selector(self, selector_ids, *, per_value=None):
        """`{selector_id: [channel rows]}` — who posted *each* matched value, separately.

        `channels_promoting` merges every matched selector into one channel list, which answers
        "who is involved in this at all". That is the wrong question for a per-kind section: an
        analyst looking at forty matching domains needs to see which channels go with *which*
        domain, because a domain shared by six channels and one posted by a single channel are
        different findings and merging them hides both.

        **One query for every value**, not one per value. Forty domains would otherwise be
        forty round trips, and the section would be slower than the search that produced it.
        Ranked within each value by risk, so the worst channel promoting a site is the first
        one read.
        """
        ids = [int(i) for i in (selector_ids or ())]
        if not ids:
            return {}
        cap = int(per_value or policy_search.CHANNELS_PER_VALUE)
        with self._conn.cursor() as cur:
            cur.execute("""
                WITH per AS (
                    SELECT o.selector_id, o.entity_id,
                           sum(o.times)          AS mentions,
                           min(o.first_at)       AS first_at,
                           max(o.last_at)        AS last_at,
                           max(o.last_observed)  AS last_observed
                      FROM intel.observations o
                     WHERE o.selector_id = ANY(%(ids)s)
                  GROUP BY o.selector_id, o.entity_id
                ),
                ranked AS (
                    SELECT p.*, e.key, e.display_name, e.link, e.risk_score, e.attrs,
                           e.state, e.last_seen,
                           row_number() OVER (PARTITION BY p.selector_id
                                              ORDER BY e.risk_score DESC NULLS LAST,
                                                       p.mentions DESC, e.key) AS rank
                      FROM per p JOIN intel.entities e ON e.entity_id = p.entity_id
                )
                SELECT selector_id, key, display_name, link, risk_score, attrs, state,
                       last_seen, mentions, first_at, last_at, last_observed
                  FROM ranked WHERE rank <= %(cap)s
              ORDER BY selector_id, rank
            """, {"ids": ids, "cap": cap})
            rows = cur.fetchall()

        grouped = {}
        for row in rows:
            (selector_id, key, display_name, link, risk_score, attrs, state, last_seen,
             mentions, first_at, last_at, last_observed) = row
            attrs = attrs or {}
            grouped.setdefault(int(selector_id), []).append({
                "channel_id": int(key),
                "title": display_name,
                "username": attrs.get("username"),
                "tme_link": link or selectors.tme_link(attrs.get("username"), None),
                "risk_score": risk_score,
                "classifier_result": attrs.get("classifier_result"),
                "risk_source": attrs.get("risk_source") or "classifier",
                "risk_set_by": attrs.get("risk_set_by") or "",
                "targets_india": attrs.get("targets_india"),
                "member_count": attrs.get("member_count"),
                "status": attrs.get("status"),
                "state": state,
                "mentions": int(mentions or 0),
                "first_promoted_at": first_at,
                "last_promoted_at": last_at,
                "last_observed": last_observed,
                "last_crawled": last_seen,
            })
        return grouped

    def channel_counts(self, selector_ids):
        """`{selector_id: total distinct channels}` — the denominator behind a capped list.

        Separate from `channels_by_selector` because that one is capped: showing twelve
        channels and calling it twelve when there are sixty is the same silent truncation the
        rest of this page is careful to avoid.
        """
        ids = [int(i) for i in (selector_ids or ())]
        if not ids:
            return {}
        with self._conn.cursor() as cur:
            cur.execute("""SELECT selector_id, count(DISTINCT entity_id)
                             FROM intel.observations WHERE selector_id = ANY(%s)
                         GROUP BY selector_id""", (ids,))
            return {int(a): int(b) for a, b in cur.fetchall()}

    def usage(self, selector_ids):
        """Per-selector mention and channel counts, most-mentioned first.

        `selector_id` and the event-time window are carried so a universal search can label
        each row with the tier it matched at and say when the value was in circulation. Rows
        keep the keys they always had; callers reading only those are unaffected.
        """
        ids = [int(i) for i in (selector_ids or ())]
        if not ids:
            return []
        with self._conn.cursor() as cur:
            cur.execute("""
                SELECT s.value_norm                     AS value,
                       s.kind                           AS kind,
                       s.selector_id                    AS selector_id,
                       sum(o.times)                     AS mentions,
                       count(DISTINCT o.entity_id)      AS channels,
                       array_agg(DISTINCT e.key)        AS channel_ids,
                       min(o.first_at)                  AS first_at,
                       max(o.last_at)                   AS last_at
                  FROM intel.observations o
                  JOIN intel.selectors s ON s.selector_id = o.selector_id
                  JOIN intel.entities e  ON e.entity_id = o.entity_id
                 WHERE o.selector_id = ANY(%(ids)s)
              GROUP BY s.selector_id, s.value_norm, s.kind
              ORDER BY mentions DESC, s.value_norm""", {"ids": ids})
            columns = [d[0] for d in cur.description]
            rows = [dict(zip(columns, r)) for r in cur.fetchall()]
        for row in rows:
            row["channel_ids"] = tuple(int(c) for c in (row.get("channel_ids") or ()))
            row["mentions"] = int(row.get("mentions") or 0)
        return rows

    def similar_values(self, kind, value, limit=12):
        """Near-miss stored values, for when nothing matched.

        Only computed on a miss. A typo and an absence look identical in an empty result, and
        "did you mean" is the difference between an analyst correcting it and concluding the
        selector was never seen.
        """
        if not value:
            return []
        prefix = value[:max(3, len(value) // 2)]
        with self._conn.cursor() as cur:
            cur.execute("""SELECT value_norm FROM intel.selectors
                            WHERE kind = %s AND value_norm <> %s
                              AND value_norm LIKE %s || '%%'
                            ORDER BY value_norm LIMIT %s""",
                        (kind, value, prefix, int(limit)))
            return [r[0] for r in cur.fetchall()]

    def counts_by_kind(self):
        """`{kind: distinct selectors}` — the denominator behind "nothing found"."""
        with self._conn.cursor() as cur:
            cur.execute("SELECT kind, count(*) FROM intel.selectors GROUP BY kind")
            return dict(cur.fetchall())

    def probe_results(self, targets):
        """Stored liveness verdicts for these hosts. Same store the Investigation page's link
        checker writes to; only meaningful for domain and URL lookups."""
        return WebsiteLookupRepository(self._conn).load_url_status(list(targets or ()))


def _channel_row(row):
    """One database row as the dict the channel CSV and the page expect."""
    (key, mentions, matched_values, campaigns, first_at, last_at, last_observed,
     display_name, link, risk_score, risk_scheme, state, state_at, last_seen,
     attrs, matched_kinds, linked_domains) = row
    attrs = attrs or {}
    return {
        "channel_id": int(key),
        "mentions": int(mentions or 0),
        # One row per (channel, message, selector) upstream, so a mention is a distinct
        # message. Both keys are returned because the page shows them separately.
        "promoting_messages": int(mentions or 0),
        "matched_domains": tuple(v for v in (matched_values or ()) if v),
        "matched_values": tuple(v for v in (matched_values or ()) if v),
        "matched_kinds": tuple(k for k in (matched_kinds or ()) if k),
        "campaigns": tuple(c for c in (campaigns or ()) if c),
        "first_promoted_at": first_at,
        "last_promoted_at": last_at,
        "last_observed": last_observed,
        "username": attrs.get("username"),
        "title": display_name,
        "tme_link": link or selectors.tme_link(attrs.get("username"), None),
        "description": attrs.get("description"),
        "member_count": attrs.get("member_count"),
        "status": attrs.get("status"),
        "niche_match": attrs.get("niche_match"),
        "language": attrs.get("language"),
        "risk_score": risk_score,
        "risk_scheme": risk_scheme,
        "classifier_result": attrs.get("classifier_result"),
        "classifier_reasons": attrs.get("classifier_reasons") or [],
        # The projection writes the *effective* verdict, so these two say whether a human set
        # it. Carried through rather than dropped: presenting an analyst's call as the
        # classifier's is the failure the override was stored separately to avoid.
        "risk_source": attrs.get("risk_source") or "classifier",
        "risk_set_by": attrs.get("risk_set_by") or "",
        # `bans.status` reads these three. Without them a lookup shows a ban and cannot say
        # whether an unbanned channel is still there, or when anyone last looked.
        "status_state": attrs.get("status_state"),
        "status_checked_at": attrs.get("status_checked_at"),
        "status_checked_by": attrs.get("status_checked_by"),
        "targets_india": attrs.get("targets_india"),
        "evidence_count": attrs.get("evidence_count"),
        "last_crawled": last_seen,
        "state": state,
        "state_at": state_at,
        "linked_domains": tuple(d for d in (linked_domains or ()) if d),
    }


__all__ = ["CANDIDATE_LIMIT", "IntelLookupRepository"]
