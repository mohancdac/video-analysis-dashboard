"""Run-wide IOC rollups for the Dashboard: every extracted value with its counts.

Distinct from `channel_evidence`, which answers the same kinds for one channel. These are
whole-run aggregates and read the base tables outward with LEFT JOINs, so a value that was
collected but never linked still appears with zero mentions.
"""

from psycopg2.extras import DictCursor


#: (FROM clause, value expression, channel column, mentions expression) for each kind, so
#: one paginated query serves all eight. `mentions` is an expression rather than a column
#: because a bot carries its own count and an admin is counted by rows — forcing those into
#: one shape would make two different questions look like one.
_KIND_SOURCES = {
    "domains":  ("domains d LEFT JOIN message_domains md ON md.domain_id = d.id",
                 "d.domain", "md.channel_id", "count(md.*)"),
    "urls":     ("urls u LEFT JOIN message_urls mu ON mu.url_id = u.id",
                 "u.url", "mu.channel_id", "count(mu.*)"),
    "emails":   ("emails e LEFT JOIN message_emails me ON me.email_id = e.id",
                 "e.email", "me.channel_id", "count(me.*)"),
    "phones":   ("phone_numbers p LEFT JOIN message_phone_numbers mp ON mp.phone_id = p.id",
                 "p.phone", "mp.channel_id", "count(mp.*)"),
    "upis":     ("upi_ids u LEFT JOIN message_upi_ids mu ON mu.upi_id_ref = u.id",
                 "u.upi_id", "mu.channel_id", "count(mu.*)"),
    "wallets":  ("crypto_wallets c LEFT JOIN message_crypto_wallets mc ON mc.wallet_id = c.id",
                 "c.address", "mc.channel_id", "count(mc.*)"),
    # An operator or a bot appearing across several channels is the strongest link the
    # dataset offers between them, which is why `channels` matters more here than `mentions`.
    "bots":     ("bots b LEFT JOIN channel_bots cb ON cb.bot_id = b.id",
                 "b.username", "cb.channel_id", "COALESCE(sum(cb.mention_count), 0)"),
    "admins":   ("channel_admins a", "COALESCE(NULLIF(a.username, ''), a.display_name, "
                 "a.tg_user_id::text)", "a.channel_id", "count(*)"),
}

KINDS = tuple(_KIND_SOURCES)


class IocRollupRepository:
    """Whole-run IOC reads. Wraps one connection; does not own it."""

    def __init__(self, conn):
        self._conn = conn

    def all_kinds(self):
        """Every IOC kind, each row carrying mention and distinct-channel counts."""
        out = {"domains": [], "urls": [], "emails": [], "phones": [], "upis": [],
               "wallets": [], "bots": [], "admins": []}
        with self._conn.cursor(cursor_factory=DictCursor) as cur:
            cur.execute("""
                SELECT d.domain AS value, count(md.*) AS mentions,
                       count(DISTINCT md.channel_id) AS channels
                FROM domains d LEFT JOIN message_domains md ON md.domain_id = d.id
                GROUP BY d.domain ORDER BY mentions DESC, value""")
            out["domains"] = [dict(r) for r in cur.fetchall()]

            cur.execute("""
                SELECT u.url AS value, count(mu.*) AS mentions,
                       count(DISTINCT mu.channel_id) AS channels
                FROM urls u LEFT JOIN message_urls mu ON mu.url_id = u.id
                GROUP BY u.url ORDER BY mentions DESC, value""")
            out["urls"] = [dict(r) for r in cur.fetchall()]

            cur.execute("""
                SELECT e.email AS value, count(me.*) AS mentions,
                       count(DISTINCT me.channel_id) AS channels
                FROM emails e LEFT JOIN message_emails me ON me.email_id = e.id
                GROUP BY e.email ORDER BY mentions DESC, value""")
            out["emails"] = [dict(r) for r in cur.fetchall()]

            cur.execute("""
                SELECT p.phone AS value, count(mp.*) AS mentions,
                       count(DISTINCT mp.channel_id) AS channels
                FROM phone_numbers p LEFT JOIN message_phone_numbers mp ON mp.phone_id = p.id
                GROUP BY p.phone ORDER BY mentions DESC, value""")
            out["phones"] = [dict(r) for r in cur.fetchall()]

            cur.execute("""
                SELECT u.upi_id AS value, count(mu.*) AS mentions,
                       count(DISTINCT mu.channel_id) AS channels,
                       string_agg(DISTINCT mu.source, '/') AS source
                FROM upi_ids u LEFT JOIN message_upi_ids mu ON mu.upi_id_ref = u.id
                GROUP BY u.upi_id ORDER BY mentions DESC, value""")
            out["upis"] = [dict(r) for r in cur.fetchall()]

            cur.execute("""
                SELECT c.wallet_type AS type, c.address AS value, count(mc.*) AS mentions,
                       count(DISTINCT mc.channel_id) AS channels
                FROM crypto_wallets c LEFT JOIN message_crypto_wallets mc ON mc.wallet_id = c.id
                GROUP BY c.wallet_type, c.address ORDER BY mentions DESC, value""")
            out["wallets"] = [dict(r) for r in cur.fetchall()]

            cur.execute("""
                SELECT b.username AS value, count(DISTINCT cb.channel_id) AS channels,
                       COALESCE(sum(cb.mention_count), 0) AS mentions
                FROM bots b LEFT JOIN channel_bots cb ON cb.bot_id = b.id
                GROUP BY b.username ORDER BY channels DESC, mentions DESC, value""")
            out["bots"] = [dict(r) for r in cur.fetchall()]

            # Channel owners/admins — an operator running several channels links them.
            cur.execute("""
                SELECT COALESCE(NULLIF(username, ''), display_name, tg_user_id::text) AS value,
                       max(role) AS type,
                       count(DISTINCT channel_id) AS channels,
                       count(*) AS mentions
                FROM channel_admins
                GROUP BY 1 ORDER BY channels DESC, value""")
            out["admins"] = [dict(r) for r in cur.fetchall()]
        return out

    def bot_usernames(self):
        """{lowercased username: "bot"} so the graph renders a mentioned bot as its own node
        type. Plain users are out of scope and never rendered."""
        kinds = {}
        with self._conn.cursor() as cur:
            cur.execute("SELECT lower(username) FROM bots")
            for (u,) in cur.fetchall():
                kinds[u] = "bot"
        return kinds

    def by_kind(self, kind, *, limit, offset, search=None):
        """One IOC kind, paginated, with the total. `search` is a substring filter.

        `search` is escaped: `%` and `_` are LIKE wildcards, and a query holding one would
        silently widen without saying so.
        """
        source, value, channel, mentions = _KIND_SOURCES[kind]
        params = {"limit": limit, "offset": offset}
        clause = ""
        if search:
            from crawler.domain.policy import search as policy_search
            params["pattern"] = f"%{policy_search.escape_like(search)}%"
            clause = f"WHERE {value} ILIKE %(pattern)s ESCAPE '\\'"
        with self._conn.cursor(cursor_factory=DictCursor) as cur:
            cur.execute(f"SELECT count(DISTINCT {value}) FROM {source} {clause}", params)
            total = cur.fetchone()[0]
            cur.execute(f"""
                SELECT {value} AS value, {mentions} AS mentions,
                       count(DISTINCT {channel}) AS channels
                FROM {source} {clause}
                GROUP BY {value}
                ORDER BY mentions DESC, value
                LIMIT %(limit)s OFFSET %(offset)s""", params)
            return [dict(r) for r in cur.fetchall()], total
