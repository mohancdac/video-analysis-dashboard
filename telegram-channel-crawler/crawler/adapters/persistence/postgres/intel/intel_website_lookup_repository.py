"""The website reverse lookup, answered from `intel` instead of from one run schema.

Same five methods as `postgres/websites.WebsiteLookupRepository`, so `lookup_website` does not
change at all — the use case never knew what a run was except to name one in its audit entry.
Swapping the repository is the whole migration, which is what the port was for.

**What changes for the analyst is the denominator.** The run-scoped version answers "which
channels in *this* crawl promoted the site"; this one answers "which channels we have *ever*
seen promoting it". Measured on the current data that is +13% distinct channels for domains
appearing in more than one run, and the gap is concentrated exactly where it hurts: a lookup
for `yesspin1.com` against the best single run returns 2 of the 5 channels that promoted it,
with nothing to indicate the other 3 exist.

Rows come back with the same keys the channel CSV expects, plus `campaigns` (which crawls saw
this) and `last_observed` (when we last looked). That second one is not decoration: without it
"no promotion since May" cannot be told apart from "nobody crawled it since May".
"""

from crawler.adapters.persistence.postgres.website_lookup_repository import WebsiteLookupRepository
from crawler.domain.policy import selectors

#: Matches the run-scoped repository's ceiling so the two behave alike under a redirector.
URL_CANDIDATE_LIMIT = 5000


class IntelWebsiteLookupRepository:
    """Website-to-entity reads over the whole index. Wraps a connection; does not own it."""

    def __init__(self, conn):
        self._conn = conn

    # ------------------------------------------------------------------- candidates
    def all_domains(self):
        """Every indexed host, as `[(selector_id, value_norm)]`.

        The normalized form is returned rather than a stored spelling because in `intel` it
        *is* the identity — every raw variant already folded into it on projection. The
        evidential spellings are still there, per sighting, on `observations.raw_value`, and
        `channels_promoting` returns them.
        """
        with self._conn.cursor() as cur:
            cur.execute("""SELECT selector_id, value_norm FROM intel.selectors
                            WHERE kind = 'domain' ORDER BY value_norm""")
            return [(row[0], row[1]) for row in cur.fetchall()]

    def candidate_urls(self, hosts, limit=URL_CANDIDATE_LIMIT):
        """Indexed URLs that *might* belong to one of `hosts`, as `[(selector_id, value)]`.

        Deliberately a superset, exactly as in the run-scoped version: a substring match also
        catches the host sitting in someone else's path (`redirect?to=…`), and the caller's
        pure rule is the only thing allowed to reject. The hosts have already been reduced to
        letters, digits, hyphen and dot by `normalize_host`, so no pattern metacharacter can
        reach the LIKE.
        """
        hosts = [h for h in (hosts or ()) if h]
        if not hosts:
            return []
        with self._conn.cursor() as cur:
            cur.execute("""
                SELECT selector_id, value_norm FROM intel.selectors
                 WHERE kind = 'url'
                   AND value_norm ILIKE ANY (
                       SELECT '%%' || h || '%%' FROM unnest(%(hosts)s::text[]) AS h)
                 ORDER BY value_norm
                 LIMIT %(limit)s""",
                {"hosts": list(hosts), "limit": int(limit)})
            return [(row[0], row[1]) for row in cur.fetchall()]

    # ------------------------------------------------------------------- the answer
    def channels_promoting(self, selector_ids):
        """Channels that emitted any of `selector_ids`, highest risk first.

        One row per channel however many runs saw it — the deduplication that makes this
        worth doing. `campaigns` records which crawls contributed, so a result can still be
        traced back to where it was collected.
        """
        ids = [int(i) for i in (selector_ids or ())]
        if not ids:
            return []

        with self._conn.cursor() as cur:
            cur.execute("""
                WITH hits AS (
                    SELECT o.entity_id,
                           sum(o.times)                        AS mentions,
                           array_agg(DISTINCT o.raw_value)     AS matched_domains,
                           array_agg(DISTINCT o.campaign)      AS campaigns,
                           min(o.first_at)                     AS first_promoted_at,
                           max(o.last_at)                      AS last_promoted_at,
                           max(o.last_observed)                AS last_observed
                      FROM intel.observations o
                     WHERE o.selector_id = ANY(%(ids)s)
                  GROUP BY o.entity_id
                )
                SELECT e.key, h.mentions, h.matched_domains, h.campaigns,
                       h.first_promoted_at, h.last_promoted_at, h.last_observed,
                       e.display_name, e.link, e.risk_score, e.risk_scheme,
                       e.state, e.state_at, e.last_seen, e.attrs,
                       (SELECT array_agg(DISTINCT s2.value_norm)
                          FROM intel.observations o2
                          JOIN intel.selectors s2 ON s2.selector_id = o2.selector_id
                         WHERE o2.entity_id = h.entity_id
                           AND s2.kind = 'domain')             AS linked_domains
                  FROM hits h
                  JOIN intel.entities e ON e.entity_id = h.entity_id
              ORDER BY e.risk_score DESC NULLS LAST, h.mentions DESC, e.key
            """, {"ids": ids})
            rows = cur.fetchall()

        return [_channel_row(row) for row in rows]

    def url_usage(self, selector_ids):
        """Per-URL mention and channel counts, most-mentioned first.

        The exact links are where referral codes live, and a code shared by several channels
        is the cleanest evidence in the dataset that one affiliate runs all of them — which is
        why URL case below the host is preserved on projection rather than folded.
        """
        ids = [int(i) for i in (selector_ids or ())]
        if not ids:
            return []
        with self._conn.cursor() as cur:
            cur.execute("""
                SELECT s.value_norm                        AS url,
                       sum(o.times)                        AS mentions,
                       count(DISTINCT o.entity_id)         AS channels,
                       array_agg(DISTINCT e.key)           AS channel_ids
                  FROM intel.observations o
                  JOIN intel.selectors s ON s.selector_id = o.selector_id
                  JOIN intel.entities e  ON e.entity_id = o.entity_id
                 WHERE o.selector_id = ANY(%(ids)s)
              GROUP BY s.value_norm
              ORDER BY mentions DESC, url""", {"ids": ids})
            columns = [d[0] for d in cur.description]
            rows = [dict(zip(columns, row)) for row in cur.fetchall()]
        for row in rows:
            row["channel_ids"] = tuple(int(c) for c in (row.get("channel_ids") or ()))
        return rows

    def probe_results(self, targets):
        """Stored liveness verdicts for these hosts.

        Still read from the run schemas: `url_status` holds 37 rows across every run and is
        written by the Investigation page's link checker, which has not moved. It belongs in
        `intel` eventually — a site being up is a global fact, not a per-run one — but moving
        it is a change to a writer, and this repository only reads.
        """
        return WebsiteLookupRepository(self._conn).load_url_status(list(targets or ()))


def _channel_row(row):
    """One database row as the dict the channel CSV and the page expect."""
    (key, mentions, matched_domains, campaigns, first_at, last_at, last_observed,
     display_name, link, risk_score, risk_scheme, state, state_at, last_seen,
     attrs, linked_domains) = row
    attrs = attrs or {}

    return {
        "channel_id": int(key),
        "mentions": int(mentions or 0),
        # One row per (channel, message, domain) upstream, so a mention *is* a distinct
        # promoting message. Both keys are returned because the page shows them separately.
        "promoting_messages": int(mentions or 0),
        "matched_domains": tuple(d for d in (matched_domains or ()) if d),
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


__all__ = ["URL_CANDIDATE_LIMIT", "IntelWebsiteLookupRepository"]
