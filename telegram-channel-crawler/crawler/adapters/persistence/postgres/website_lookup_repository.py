"""Reads behind the website reverse lookup: which channels promoted a given site.

A read model rather than a repository — it answers one question and returns rows shaped for
the answer, instead of reconstructing entities. The reverse of what the rest of the app does
with `message_domains`, which is always "what did this channel link to".

**The matching is not here.** `crawler.domain.extraction.website_query` decides what counts
as the same website; this module supplies the candidates and then the facts. The division
matters because the deciding is the part that is subtle (ports, invisible characters, IDN,
subdomains — see that module) and the part worth testing without a database.

`all_domains` reads the whole `domains` table, which is a few thousand rows at most and
costs less than the round trips a cleverer scheme would need. `candidate_urls` cannot do the
same — `default` holds ~100k URLs — so it narrows in SQL with a substring match and lets the
domain rule confirm. The SQL is deliberately a *superset*: it may over-select, never
under-select, so the pure rule stays the only thing that decides.
"""

from psycopg2.extras import DictCursor

from crawler.adapters.persistence.postgres import schema
from crawler.adapters.persistence.postgres.observation_repository import ObservationRepository
from crawler.domain.policy import link_liveness as liveness
from crawler.domain.policy import selectors
from crawler.domain.policy import risk as risk_policy


class WebsiteLookupRepository:
    """Website-to-channel reads for one run. Wraps one connection; does not own it."""

    def __init__(self, conn):
        self._conn = conn

    # ------------------------------------------------------------------- candidates
    def all_domains(self):
        """Every stored host in this run, as `[(domain_id, domain)]`.

        Returned raw, exactly as stored — normalising here would hide the malformed values
        that the domain rule exists to cope with, and the UI needs the stored spelling to
        show which rows matched.
        """
        with self._conn.cursor() as cur:
            cur.execute("SELECT id, domain FROM domains ORDER BY domain")
            return [(row[0], row[1]) for row in cur.fetchall()]

    def candidate_urls(self, hosts, limit=5000):
        """Full URLs that *might* belong to one of `hosts`, as `[(url_id, url)]`.

        A substring match, so it also returns URLs where the host appears in a path or a
        query string (`redirect?to=fair247play.fun`). Those are for the caller's pure rule to
        reject — and a channel routing traffic through a redirector is itself worth seeing,
        which is why the narrowing is not tightened here.

        The patterns are built by concatenation in SQL rather than in Python, and the hosts
        they come from have already been stripped to letters, digits, hyphen and dot by
        `normalize_host`, so neither `%` nor `_` can reach the pattern. `tests/
        test_website_query.py` asserts that property directly, because it is the reason this
        is safe.
        """
        hosts = [h for h in (hosts or ()) if h]
        if not hosts:
            return []
        with self._conn.cursor() as cur:
            cur.execute(
                """SELECT u.id, u.url
                   FROM urls u
                   WHERE u.url ILIKE ANY (
                       SELECT '%%' || h || '%%' FROM unnest(%(hosts)s::text[]) AS h)
                   ORDER BY u.url
                   LIMIT %(limit)s""",
                {"hosts": list(hosts), "limit": int(limit)},
            )
            return [(row[0], row[1]) for row in cur.fetchall()]

    # ------------------------------------------------------------------- the answer
    def channels_promoting(self, domain_ids):
        """Channels that posted any of `domain_ids`, highest risk first.

        Shaped to carry everything the dashboard's channel export needs plus the evidence
        for *this* query — which stored hosts matched, how often, and over what period —
        so an export can stand on its own as a record of what was asked and what came back.

        `LEFT JOIN channels` on purpose: a row in `message_domains` for a channel with no
        metadata row is a channel that promoted the site, and dropping it because its title
        is unknown would understate the answer. `selectors.tme_link` then fills in the link from
        the username, or from a discovered invite when the channel is private.
        """
        ids = [int(i) for i in (domain_ids or ())]
        if not ids:
            return []

        with self._conn.cursor() as cur:
            cur.execute(
                """
                WITH hits AS (
                    SELECT md.channel_id, md.message_id, d.domain
                    FROM message_domains md
                    JOIN domains d ON d.id = md.domain_id
                    WHERE md.domain_id = ANY(%(ids)s)
                ),
                promo AS (
                    SELECT h.channel_id,
                           count(*)                        AS mentions,
                           count(DISTINCT h.message_id)    AS promoting_messages,
                           array_agg(DISTINCT h.domain)    AS matched_domains,
                           min(me.message_date)            AS first_promoted_at,
                           max(me.message_date)            AS last_promoted_at,
                           min(h.message_id)               AS first_message_id,
                           max(h.message_id)               AS last_message_id
                    FROM hits h
                    LEFT JOIN message_evidence me
                           ON me.channel_id = h.channel_id
                          AND me.message_id = h.message_id
                    GROUP BY h.channel_id
                )
                SELECT p.channel_id, p.mentions, p.promoting_messages, p.matched_domains,
                       p.first_promoted_at, p.last_promoted_at,
                       p.first_message_id, p.last_message_id,
                       c.username, c.title, c.description, c.member_count, c.status,
                       c.niche_match, c.language, c.risk_score, c.classifier_result,
                       c.classifier_reasons, c.targets_india, c.last_crawled,
                       c.manual_risk_score, c.manual_classifier_result, c.manual_risk_by,
                       (SELECT count(*) FROM message_evidence me2
                         WHERE me2.channel_id = p.channel_id)      AS evidence_count,
                       (SELECT array_agg(DISTINCT d2.domain)
                          FROM message_domains md2
                          JOIN domains d2 ON d2.id = md2.domain_id
                         WHERE md2.channel_id = p.channel_id)      AS linked_domains
                FROM promo p
                LEFT JOIN channels c ON c.channel_id = p.channel_id
                ORDER BY c.effective_risk_score DESC NULLS LAST, p.mentions DESC, p.channel_id
                """,
                {"ids": ids},
            )
            columns = [d[0] for d in cur.description]
            # `applied` resolves an analyst's override into risk_score/classifier_result and
            # carries the provenance with it, so a page listing these never presents a human
            # verdict as a computed one. See domain/policy/risk.py.
            rows = [risk_policy.applied(dict(zip(columns, row))) for row in cur.fetchall()]

        invites = ObservationRepository(self._conn).invite_hashes()
        for row in rows:
            row["tme_link"] = selectors.tme_link(row.get("username"),
                                            invites.get(row["channel_id"]))
            row["matched_domains"] = tuple(row.get("matched_domains") or ())
            row["linked_domains"] = tuple(row.get("linked_domains") or ())
        return rows

    def url_usage(self, url_ids):
        """Per-URL mention and channel counts for `url_ids`, most-mentioned first.

        The exact links are where referral codes live (`/register?ref=…`), and a code shared
        by several channels is the cleanest evidence that one affiliate runs all of them.
        """
        ids = [int(i) for i in (url_ids or ())]
        if not ids:
            return []
        with self._conn.cursor() as cur:
            cur.execute(
                """SELECT u.url,
                          count(*)                            AS mentions,
                          count(DISTINCT mu.channel_id)       AS channels,
                          array_agg(DISTINCT mu.channel_id)   AS channel_ids
                   FROM message_urls mu
                   JOIN urls u ON u.id = mu.url_id
                   WHERE mu.url_id = ANY(%(ids)s)
                   GROUP BY u.url
                   ORDER BY mentions DESC, u.url""",
                {"ids": ids},
            )
            columns = [d[0] for d in cur.description]
            return [dict(zip(columns, row)) for row in cur.fetchall()]

    def probe_results(self, targets):
        """Stored liveness verdicts for these hosts, so the lookup can say whether the site
        is still up. Same store the Investigation page's link checker writes to."""
        return self.load_url_status(list(targets or ()))

    def save_probe_results(self, results):
        """Store liveness verdicts, keyed by target. `results` is what `link_check.check`
        returns.

        The writer for `probe_results` above, which was reading a table this repository had no
        way to write. **These rows are shared**: one analyst pressing "check" changes what
        every other analyst sees on both pages, which is the point — a probe costs a network
        round trip per host and nobody should pay it twice.

        Not guarded. There is no `Action` for probing a website, so any analyst may start one.
        That predates this move and is deliberately unchanged by it; adding a gate decides who
        may work, which is not a thing a relocation should do quietly.
        """
        schema.ensure_url_status(self._conn)
        with self._conn.cursor() as cur:
            for r in results:
                cur.execute(
                    """
                    INSERT INTO url_status (target, probed_url, verdict, detail, http_status,
                                            final_url, page_title, elapsed_ms, checked_at,
                                            last_live_at, last_dead_at, ip_addresses,
                                            ip_providers, ip_ptr, cert_sha256)
                    VALUES (%(target)s, %(probed)s, %(verdict)s, %(detail)s, %(status)s,
                            %(final)s, %(title)s, %(elapsed)s, NOW(),
                            CASE WHEN %(responding)s THEN NOW() END,
                            CASE WHEN %(verdict)s = 'dead' THEN NOW() END,
                            %(addresses)s, %(providers)s, %(ptr)s, %(cert)s)
                    ON CONFLICT (target) DO UPDATE SET
                        probed_url = EXCLUDED.probed_url, verdict = EXCLUDED.verdict,
                        detail = EXCLUDED.detail, http_status = EXCLUDED.http_status,
                        final_url = EXCLUDED.final_url, page_title = EXCLUDED.page_title,
                        elapsed_ms = EXCLUDED.elapsed_ms, checked_at = NOW(),
                        -- COALESCE and never an overwrite: these are the last time each
                        -- answer was TRUE, so a live probe must not clear the date the site
                        -- was last down. `unknown` writes neither -- a probe that reached no
                        -- verdict is not evidence that the site was up or that it was gone.
                        last_live_at = COALESCE(EXCLUDED.last_live_at,
                                                url_status.last_live_at),
                        last_dead_at = COALESCE(EXCLUDED.last_dead_at,
                                                url_status.last_dead_at),
                        -- COALESCE, like the dates above: a probe that could not complete a
                        -- handshake has learned nothing about the certificate, and clearing
                        -- the fingerprint would read as the host having stopped serving one.
                        ip_addresses = COALESCE(EXCLUDED.ip_addresses,
                                                url_status.ip_addresses),
                        ip_providers = COALESCE(EXCLUDED.ip_providers,
                                                url_status.ip_providers),
                        ip_ptr = COALESCE(EXCLUDED.ip_ptr, url_status.ip_ptr),
                        cert_sha256 = COALESCE(EXCLUDED.cert_sha256, url_status.cert_sha256)
                    """,
                    {"target": r["target"], "probed": r.get("probed_url"),
                     "verdict": r["verdict"], "detail": r.get("detail"),
                     "status": r.get("http_status"), "final": r.get("final_url"),
                     "title": r.get("page_title"), "elapsed": r.get("elapsed_ms"),
                     "responding": r["verdict"] in liveness.RESPONDING,
                     "addresses": r.get("ip_addresses") or None,
                     "providers": r.get("ip_providers") or None,
                     "ptr": r.get("ip_ptr") or None,
                     "cert": r.get("cert_sha256")},
                )

    def load_url_status(self, targets=None):
        """{target: row-dict} of previously recorded website checks (all of them if targets is None)."""
        schema.ensure_url_status(self._conn)
        with self._conn.cursor(cursor_factory=DictCursor) as cur:
            if targets is None:
                cur.execute("SELECT * FROM url_status")
            else:
                targets = list(targets)
                if not targets:
                    return {}
                cur.execute("SELECT * FROM url_status WHERE target = ANY(%s)", (targets,))
            return {r["target"]: dict(r) for r in cur.fetchall()}
