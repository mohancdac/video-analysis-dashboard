"""Channel roster reads for one run.

Reads only; the writes to `channels` belong to the crawler and stay in `db_pg`.
Always selects the generated `effective_*` columns, so an analyst override wins.
"""

from psycopg2.extras import DictCursor

import db_pg
from crawler.domain.policy import search as policy_search


class ChannelRepository:
    """Channel reads for one run. Wraps one connection; does not own it."""

    def __init__(self, conn):
        self._conn = conn

    def index(self):
        """Every channel, highest risk first — the picker's option list.

        NULLS LAST on both keys: an unscored channel is not a channel scoring zero.
        """
        with self._conn.cursor(cursor_factory=DictCursor) as cur:
            cur.execute("""
                SELECT channel_id, username, title,
                       effective_risk_score AS risk_score,
                       effective_classifier_result AS classifier_result, member_count
                FROM channels
                ORDER BY effective_risk_score DESC NULLS LAST,
                         member_count DESC NULLS LAST, channel_id""")
            return [dict(r) for r in cur.fetchall()]

    def by_id(self, channel_id):
        """Rows for one channel id — the picker's exact-id branch."""
        with self._conn.cursor(cursor_factory=DictCursor) as cur:
            cur.execute("""
                SELECT channel_id, username, title,
                       effective_risk_score AS risk_score,
                       effective_classifier_result AS classifier_result, member_count
                FROM channels WHERE channel_id = %s""", (channel_id,))
            return [dict(r) for r in cur.fetchall()]

    def search(self, handle):
        """Channels matching a handle, with an `exact` flag; title substring also matches.

        Aliases count: channels rename, and the handle in an old post is often the only one
        an analyst has. The title pattern is escaped — `%` and `_` are LIKE wildcards.
        """
        with self._conn.cursor(cursor_factory=DictCursor) as cur:
            cur.execute("""
                SELECT c.channel_id, c.username, c.title,
                       c.effective_risk_score AS risk_score,
                       c.effective_classifier_result AS classifier_result,
                       c.member_count,
                       (lower(c.username) = lower(%(h)s)
                        OR EXISTS (SELECT 1 FROM channel_aliases a
                                    WHERE a.channel_id = c.channel_id
                                      AND lower(a.alias) = lower(%(h)s))) AS exact
                FROM channels c
                WHERE lower(c.username) = lower(%(h)s)
                   OR c.title ILIKE %(like)s ESCAPE '\\'
                   OR EXISTS (SELECT 1 FROM channel_aliases a
                               WHERE a.channel_id = c.channel_id AND lower(a.alias) = lower(%(h)s))
                ORDER BY exact DESC, c.effective_risk_score DESC NULLS LAST, c.channel_id
                LIMIT 50""",
                {"h": handle, "like": f"%{policy_search.escape_like(handle)}%"})
            return [dict(r) for r in cur.fetchall()]

    def detail(self, channel_id):
        """The full channel row plus its aliases, admins, bots and t.me link. None if absent."""
        with self._conn.cursor(cursor_factory=DictCursor) as cur:
            cur.execute("SELECT * FROM channels WHERE channel_id = %s", (channel_id,))
            row = cur.fetchone()
            if not row:
                return None
            ch = dict(row)
            cur.execute("SELECT alias FROM channel_aliases WHERE channel_id = %s", (channel_id,))
            ch["aliases"] = [r[0] for r in cur.fetchall()]
            cur.execute("""
                SELECT ca.tg_user_id, ca.username, ca.display_name, ca.role,
                    (SELECT count(DISTINCT channel_id) FROM channel_admins x
                      WHERE x.tg_user_id = ca.tg_user_id) - 1 AS also_channels
                FROM channel_admins ca WHERE ca.channel_id = %s
                ORDER BY (ca.role = 'creator') DESC, ca.username NULLS LAST,
                         ca.tg_user_id""", (channel_id,))
            ch["admins"] = [dict(r) for r in cur.fetchall()]
            cur.execute("""
                SELECT b.username, cb.mention_count,
                    (SELECT count(DISTINCT channel_id) FROM channel_bots x
                      WHERE x.bot_id = cb.bot_id) - 1 AS also_channels
                FROM channel_bots cb JOIN bots b ON b.id = cb.bot_id
                WHERE cb.channel_id = %s
                ORDER BY cb.mention_count DESC, b.username""", (channel_id,))
            ch["bots"] = [dict(r) for r in cur.fetchall()]
        ch["tme_link"] = db_pg.tme_link(ch.get("username"),
                                        db_pg.channel_invite_hashes(self._conn).get(channel_id))
        return ch

    def all_rows(self):
        """Every column of every channel — the Dashboard reads the whole roster once."""
        with self._conn.cursor(cursor_factory=DictCursor) as cur:
            cur.execute("SELECT * FROM channels")
            return [dict(r) for r in cur.fetchall()]

    def invite_hashes(self):
        """{channel_id: invite hash} for the channels reached through a private invite."""
        return db_pg.channel_invite_hashes(self._conn)

    def roster_with_links(self):
        """Every channel row with `invite_hash` and `tme_link` attached.

        Same two keys `detail()` adds, so a channel is linked identically wherever it is
        read. A private channel gets its invite; one with no public handle gets "" rather
        than a t.me/c/<id> URL, which is an in-app deep link and dead in a browser.
        """
        hashes = self.invite_hashes()
        rows = self.all_rows()
        for row in rows:
            row["invite_hash"] = hashes.get(row["channel_id"])
            row["tme_link"] = db_pg.tme_link(row.get("username"), row["invite_hash"])
        return rows

    def backup_watchlist(self):
        """Channels advertised as somebody's successor — where traffic moves after a ban."""
        return db_pg.backup_watchlist(self._conn)

    def needing_ocr_rescore(self):
        """Channels whose image text has been read since they were last scored."""
        return db_pg.channels_needing_ocr_rescore(self._conn)

    def page(self, *, limit, offset, min_risk=None, classifier=None,
             restricted_only=False, targets_india=False, status=None):
        """A filtered slice of the roster, plus the total the filter matches.

        The total is returned beside the rows because a caller shown twenty of six hundred
        has to be told it is twenty of six hundred — the same rule the reverse lookup's
        per-value channel caps follow.

        **`tme_link` is attached here, exactly as `detail()` and `roster_with_links()` do it.**
        It is not a stored column — it is derived from the username, or from the invite hash
        for a private channel with no public handle — so a query that selects columns and
        stops leaves it absent, and every consumer downstream renders an empty link without
        anything failing. That is what happened: this is the method behind both the roster
        JSON and the channel CSV, and the CSV shipped with `tme_link` blank on all 5,000 rows
        while 4,864 of them had a perfectly good username to build one from. An export handed
        to a recipient with an empty link column is worse than one without the column, because
        it reads as "this channel has no link".
        """
        where, params = ["TRUE"], {"limit": limit, "offset": offset}
        if min_risk is not None:
            where.append("effective_risk_score >= %(min_risk)s"); params["min_risk"] = min_risk
        if classifier:
            where.append("effective_classifier_result = %(classifier)s")
            params["classifier"] = classifier
        if restricted_only:
            where.append("restricted")
        if targets_india:
            where.append("targets_india")
        if status:
            where.append("status = %(status)s"); params["status"] = status
        clause = " AND ".join(where)
        with self._conn.cursor(cursor_factory=DictCursor) as cur:
            cur.execute(f"SELECT count(*) FROM channels WHERE {clause}", params)
            total = cur.fetchone()[0]
            cur.execute(f"""
                SELECT channel_id, username, title, member_count, status, last_crawled,
                       restricted, restriction_reason, targets_india,
                       status_state, status_checked_at, status_checked_by,
                       risk_score, classifier_result,
                       manual_risk_score, manual_classifier_result, manual_risk_by,
                       effective_risk_score, effective_classifier_result
                FROM channels WHERE {clause}
                ORDER BY effective_risk_score DESC NULLS LAST,
                         member_count DESC NULLS LAST, channel_id
                LIMIT %(limit)s OFFSET %(offset)s""", params)
            rows = [dict(r) for r in cur.fetchall()]

        # One lookup for the page rather than one per row. Only consulted for the rows that
        # need it: a channel with a username has its link already, and the invite map is only
        # worth reading when something on this page has no public handle.
        hashes = self.invite_hashes() if any(not r.get("username") for r in rows) else {}
        for row in rows:
            row["invite_hash"] = hashes.get(row["channel_id"])
            row["tme_link"] = db_pg.tme_link(row.get("username"), row["invite_hash"])
        return rows, total
