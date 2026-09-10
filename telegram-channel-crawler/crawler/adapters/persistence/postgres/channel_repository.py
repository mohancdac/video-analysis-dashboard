"""Channel roster reads for one run.

Reads and writes for the `channels` table. Always selects the generated `effective_*`
columns, so an analyst override wins.
"""

from psycopg2.extras import DictCursor

import psycopg2
from psycopg2.extras import Json

from crawler.adapters.persistence.postgres.observation_repository import ObservationRepository
from crawler.domain.policy import selectors
from crawler.adapters.persistence.postgres.schema import (
    ensure_channel_promotions,
    ensure_status_check,
)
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
        ch["tme_link"] = selectors.tme_link(ch.get("username"),
                                        ObservationRepository(self._conn).invite_hashes().get(channel_id))
        return ch

    def all_rows(self):
        """Every column of every channel — the Dashboard reads the whole roster once."""
        with self._conn.cursor(cursor_factory=DictCursor) as cur:
            cur.execute("SELECT * FROM channels")
            return [dict(r) for r in cur.fetchall()]

    def invite_hashes(self):
        """{channel_id: invite hash} for the channels reached through a private invite."""
        return ObservationRepository(self._conn).invite_hashes()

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
            row["tme_link"] = selectors.tme_link(row.get("username"), row["invite_hash"])
        return rows

    def backup_watchlist(self, min_confidence=0.6, kinds=("backup",)):
        """Every channel advertised as somebody's backup, ranked by how dangerous its promoters are.

        The point of the list: these are the channels traffic moves to when a ban lands. Most are
        empty right now — that is expected, and exactly why they never surface in the risk views.
        """
        ensure_channel_promotions(self._conn)
        with self._conn.cursor(cursor_factory=DictCursor) as cur:
            cur.execute("""
            SELECT p.ref_key,
                   max(p.to_channel_id)                       AS to_channel_id,
                   max(p.confidence)                          AS confidence,
                   count(DISTINCT p.from_channel_id)          AS promoters,
                   max(src.effective_risk_score)              AS top_promoter_risk,
                   string_agg(DISTINCT COALESCE(src.username, src.title, src.channel_id::text),
                              ', ')                           AS promoted_by,
                   max(p.message_date)                        AS last_seen,
                   (array_agg(p.snippet ORDER BY p.confidence DESC))[1] AS snippet,
                   (array_agg(p.keyword ORDER BY p.confidence DESC))[1] AS keyword,
                   max(tgt.effective_risk_score)              AS target_risk,
                   max(tgt.effective_classifier_result)       AS target_result,
                   max(tgt.status)                            AS target_status,
                   max(tgt.title)                             AS target_title,
                   count(DISTINCT me.message_id)              AS target_messages
            FROM channel_promotions p
            LEFT JOIN channels src ON src.channel_id = p.from_channel_id
            LEFT JOIN channels tgt ON tgt.channel_id = p.to_channel_id
            LEFT JOIN message_evidence me ON me.channel_id = p.to_channel_id
            WHERE p.promo_kind = ANY(%s) AND p.confidence >= %s
            GROUP BY p.ref_key
            ORDER BY max(src.effective_risk_score) DESC NULLS LAST, count(DISTINCT p.from_channel_id) DESC,
                     max(p.confidence) DESC""",
                (list(kinds), float(min_confidence)))
            return [dict(r) for r in cur.fetchall()]

    def needing_ocr_rescore(self, limit=None):
        """Channels carrying image text read since they were last scored.

        The staleness join described on `ocr_scored_at`. Returns channel ids, newest OCR first, so
        a partial pass does the most recently enriched channels rather than an arbitrary slice.
        """
        try:
            with self._conn.cursor() as cur:
                cur.execute(
                    """SELECT mm.channel_id, max(o.ocr_at) AS latest
                   FROM message_media mm
                   JOIN media.objects o ON o.sha256 = mm.sha256
                   JOIN channels c ON c.channel_id = mm.channel_id
                   WHERE o.ocr_state = 'DONE' AND o.ocr_at IS NOT NULL
                     AND (c.ocr_scored_at IS NULL OR o.ocr_at > c.ocr_scored_at)
                   GROUP BY mm.channel_id
                   ORDER BY latest DESC
                   LIMIT %s""",
                    (limit if limit is not None else 100000,),
                )
                return [r[0] for r in cur.fetchall()]
        except psycopg2.errors.UndefinedTable:
            self._conn.rollback()
            return []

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
            row["tme_link"] = selectors.tme_link(row.get("username"), row["invite_hash"])
        return rows, total

    def upsert(self, channel_id, username=None, title=None, description=None, member_count=None, is_broadcast=None, niche_match=None, status="DISCOVERED", visibility=None, priority=0, discovered_from=None):
        """Upserts a channel. Every field except status is 'unknown when None' — passing None
        keeps whatever is already stored.

        niche_match and visibility used to default to 0/'UNKNOWN' and were assigned unconditionally,
        so the status-only calls at the end of fetch_history (self.upsert(id, status="DONE"))
        silently reset them on every crawl. That wiped PUBLIC/PRIVATE and the niche flag for every
        channel we ever finished. They now COALESCE like the rest, and default to None so a partial
        update means "leave it alone" rather than "reset it". status=None does the same, which lets
        callers write pure metadata (see worker.fetch_channel_full) without touching crawl state.

        Named parameters, not positional: several values are referenced twice in the statement and
        keeping those in sync by position is how a wrong-column bug gets in.
        """
        with self._conn.cursor() as cur:
            cur.execute(
                """
            INSERT INTO channels (
                channel_id, username, title, description, member_count, is_broadcast, niche_match, status, visibility, priority, discovered_from, last_crawled
            ) VALUES (
                %(channel_id)s, %(username)s, %(title)s, %(description)s, %(member_count)s, %(is_broadcast)s,
                COALESCE(%(niche_match)s, 0), COALESCE(%(status)s, 'DISCOVERED'), COALESCE(%(visibility)s, 'UNKNOWN'),
                %(priority)s, %(discovered_from)s,
                CASE WHEN %(status)s = 'DONE' THEN NOW() ELSE NULL END)
            ON CONFLICT (channel_id) DO UPDATE SET
                username = COALESCE(EXCLUDED.username, channels.username),
                title = COALESCE(EXCLUDED.title, channels.title),
                description = COALESCE(EXCLUDED.description, channels.description),
                member_count = COALESCE(EXCLUDED.member_count, channels.member_count),
                is_broadcast = COALESCE(EXCLUDED.is_broadcast, channels.is_broadcast),
                niche_match = COALESCE(%(niche_match)s, channels.niche_match),
                -- status=None means "metadata-only update, leave status alone". Never
                -- downgrade a fully-crawled channel back to DISCOVERED either; a later
                -- re-resolve (e.g. from a self-mention) must not undo completion.
                status = CASE
                    WHEN %(status)s IS NULL THEN channels.status
                    WHEN channels.status = 'DONE' AND EXCLUDED.status = 'DISCOVERED'
                    THEN channels.status ELSE EXCLUDED.status END,
                -- A known PUBLIC/PRIVATE must never be downgraded back to UNKNOWN.
                visibility = COALESCE(%(visibility)s, channels.visibility),
                last_seen = NOW(),
                last_crawled = CASE WHEN %(status)s = 'DONE' THEN NOW() ELSE channels.last_crawled END
            """,
                {
                    "channel_id": channel_id, "username": username, "title": title,
                    "description": description, "member_count": member_count,
                    "is_broadcast": is_broadcast, "niche_match": niche_match, "status": status,
                    "visibility": visibility, "priority": priority, "discovered_from": discovered_from,
                },
            )
            if username:
                self.upsert_alias(channel_id, username)

    def upsert_access(self, channel_id, account_id, access_hash=None, capability='UNKNOWN', join_method=None, join_blocked_reason=None):
        with self._conn.cursor() as cur:
            cur.execute(
                """
            INSERT INTO channel_access (
                channel_id, account_id, access_hash, capability, join_method, join_blocked_reason, last_verified, joined_at
            ) VALUES (%s, %s, %s, %s, %s, %s, NOW(), CASE WHEN %s = 'MEMBER' THEN NOW() ELSE NULL END)
            ON CONFLICT (channel_id, account_id) DO UPDATE SET
                access_hash = COALESCE(EXCLUDED.access_hash, channel_access.access_hash),
                capability = EXCLUDED.capability,
                join_method = COALESCE(EXCLUDED.join_method, channel_access.join_method),
                join_blocked_reason = EXCLUDED.join_blocked_reason,
                last_verified = NOW(),
                joined_at = CASE WHEN EXCLUDED.capability = 'MEMBER' AND channel_access.joined_at IS NULL THEN NOW() ELSE channel_access.joined_at END
            """,
                (channel_id, account_id, access_hash, capability, join_method, join_blocked_reason, capability)
            )

    def upsert_alias(self, channel_id, alias):
        with self._conn.cursor() as cur:
            cur.execute(
                """
            INSERT INTO channel_aliases (channel_id, alias)
            VALUES (%s, %s)
            ON CONFLICT (channel_id, alias) DO UPDATE SET last_seen = NOW()
            """,
                (channel_id, alias)
            )

    def set_classification(self, channel_id, language, risk_score, classifier_result,
                                      classifier_reasons, india=None):
        """Persist a channel's classification. `india` is the dict returned by
        extractors.analyze_channel ({'targets_india': bool, 'signals': [...]}); when omitted the
        existing India-targeting flags are left untouched.

        Writes only the *classifier's* columns. An analyst's override lives in `manual_*` and is
        deliberately not touched here: this runs from `reclassify_run` and from the Investigation
        page's re-scan button, both pressed routinely, and either would otherwise erase a human
        judgement without saying so. Readers resolve the two with `domain/policy/risk.effective`.
        """
        india = india or {}
        with self._conn.cursor() as cur:
            cur.execute(
                """
            UPDATE channels
            SET language = %s,
                risk_score = %s,
                classifier_result = %s,
                classifier_reasons = %s,
                targets_india = COALESCE(%s, targets_india),
                india_signals = COALESCE(%s, india_signals),
                updated_at = NOW()
            WHERE channel_id = %s
            """,
                (language, risk_score, classifier_result, Json(classifier_reasons),
                 india.get("targets_india"), Json(india["signals"]) if "signals" in india else None,
                 channel_id)
            )

    def record_status_check(self, channel_id, state, reason=None, checked_by=None):
        """Records what a deliberate liveness check found, and when.

        **The timestamp is the point.** "Live" with no date is not a finding — it cannot be told
        apart from "nobody has looked", which is the opposite conclusion. Every caller stamps
        `status_checked_at`, including one that changes nothing, because a re-check that confirms
        the previous answer is itself new information.

        Writes `restricted` / `restriction_reason` in step so the banned list and the status panel
        can never disagree — including **clearing** them when a channel comes back. `all/porn` is
        explicitly temporary and a restriction can be lifted; a flag that only ever goes one way
        would keep a recovered channel on the banned list forever.
        """
        ensure_status_check(self._conn)
        banned = state == "banned"
        with self._conn.cursor() as cur:
            cur.execute(
                """UPDATE channels
                  SET status_state = %s,
                      status_checked_at = NOW(),
                      status_checked_by = %s,
                      restricted = %s,
                      restriction_reason = CASE WHEN %s THEN %s ELSE NULL END
                WHERE channel_id = %s""",
                (state, checked_by, banned, banned, reason, channel_id))

    def record_restriction(self, channel_id, restricted, reason=None):
        """Records Telegram's geo/legal restriction on a channel.

        **UNREFERENCED: nothing calls this.** `worker.py` writes the restriction inline, on both
        the resolve and the recheck paths, so this is a second way to do the same write. Verified
        2026-08-10. Left in place rather than deleted because a `RECHECK_STATUS` handler moved
        behind a repository is the obvious owner for it; delete it then, not before, and do not
        add a third way in the meantime.

        A restricted channel returns an EMPTY history to a blocked account with no error, so
        without this the crawl silently stores 0 messages and marks the channel DONE. Callers
        should set status='RESTRICTED' so it is not mistaken for a genuinely empty channel."""
        with self._conn.cursor() as cur:
            cur.execute(
                "UPDATE channels SET restricted = %s, restriction_reason = %s WHERE channel_id = %s",
                (bool(restricted), reason, channel_id),
            )

    def link_promotions(self):
        """Fills in to_channel_id for promotions whose ref_key has since resolved to a channel.

        Runs after a crawl pass: the whole point of the watchlist is that the target was unknown
        when the claim was made, so the join has to be redone as channels get resolved.
        """
        ensure_channel_promotions(self._conn)
        with self._conn.cursor() as cur:
            cur.execute("""
            UPDATE channel_promotions p SET to_channel_id = c.channel_id
            FROM channels c
            WHERE p.to_channel_id IS NULL AND lower(c.username) = lower(p.ref_key)""")
            n = cur.rowcount
            cur.execute("""
            UPDATE channel_promotions p SET to_channel_id = a.channel_id
            FROM channel_aliases a
            WHERE p.to_channel_id IS NULL AND lower(a.alias) = lower(p.ref_key)""")
            n += cur.rowcount
            cur.execute("""
            UPDATE channel_promotions p SET to_channel_id = o.channel_id
            FROM observations o
            WHERE p.to_channel_id IS NULL AND o.channel_id IS NOT NULL
              AND lower(o.identifier) = lower(p.ref_key)""")
            return n + cur.rowcount

    def mark_ocr_scored(self, channel_id, when=None):
        """Record that this channel was scored with the image text available now."""
        with self._conn.cursor() as cur:
            cur.execute(
                "UPDATE channels SET ocr_scored_at = COALESCE(%s, NOW()) WHERE channel_id = %s",
                (when, channel_id),
            )
