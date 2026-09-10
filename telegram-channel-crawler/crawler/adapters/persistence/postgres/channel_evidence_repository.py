"""What one channel posted: websites, financial and contact identifiers, and images.

Each read carries `also_channels` — how many *other* channels in the run share the value,
which is the column that turns a lone identifier into evidence of a shared operator.
"""

import psycopg2
from psycopg2.extras import DictCursor

#: Keyed by the name the page uses. Each returns value / mentions / also_channels.
_IOC_QUERIES = {
    "wallets": """
        SELECT c.address AS value, c.wallet_type, count(*) AS mentions,
               (SELECT count(DISTINCT x.channel_id) FROM message_crypto_wallets x
                 WHERE x.wallet_id = mc.wallet_id) - 1 AS also_channels
          FROM message_crypto_wallets mc JOIN crypto_wallets c ON c.id = mc.wallet_id
         WHERE mc.channel_id = %(cid)s
      GROUP BY c.address, c.wallet_type, mc.wallet_id ORDER BY 3 DESC, 1""",
    "upi_ids": """
        SELECT u.upi_id AS value, count(*) AS mentions,
               (SELECT count(DISTINCT x.channel_id) FROM message_upi_ids x
                 WHERE x.upi_id_ref = mu.upi_id_ref) - 1 AS also_channels
          FROM message_upi_ids mu JOIN upi_ids u ON u.id = mu.upi_id_ref
         WHERE mu.channel_id = %(cid)s
      GROUP BY u.upi_id, mu.upi_id_ref ORDER BY 2 DESC, 1""",
    "phones": """
        SELECT p.phone AS value, min(mp.source) AS source, count(*) AS mentions,
               (SELECT count(DISTINCT x.channel_id) FROM message_phone_numbers x
                 WHERE x.phone_id = mp.phone_id) - 1 AS also_channels
          FROM message_phone_numbers mp JOIN phone_numbers p ON p.id = mp.phone_id
         WHERE mp.channel_id = %(cid)s
      GROUP BY p.phone, mp.phone_id ORDER BY 3 DESC, 1""",
    "emails": """
        SELECT e.email AS value, count(*) AS mentions,
               (SELECT count(DISTINCT x.channel_id) FROM message_emails x
                 WHERE x.email_id = me.email_id) - 1 AS also_channels
          FROM message_emails me JOIN emails e ON e.id = me.email_id
         WHERE me.channel_id = %(cid)s
      GROUP BY e.email, me.email_id ORDER BY 2 DESC, 1""",
}


#: (label, query) for what a channel shares with its peers. Each returns value / peers.
_SHARED_SPECS = [
    ("Admins / operators", """
        SELECT COALESCE(NULLIF(a.username, ''), a.display_name, a.tg_user_id::text) AS value,
               array_agg(DISTINCT a.channel_id) AS peers
        FROM channel_admins a
        WHERE a.channel_id = ANY(%(peers)s) AND a.tg_user_id IN (
            SELECT tg_user_id FROM channel_admins WHERE channel_id = %(cid)s)
        GROUP BY 1 ORDER BY 1"""),
    ("Bots", """
        SELECT b.username AS value, array_agg(DISTINCT cb.channel_id) AS peers
        FROM channel_bots cb JOIN bots b ON b.id = cb.bot_id
        WHERE cb.channel_id = ANY(%(peers)s) AND cb.bot_id IN (
            SELECT bot_id FROM channel_bots WHERE channel_id = %(cid)s)
        GROUP BY 1 ORDER BY 1"""),
    ("Domains", """
        SELECT d.domain AS value, array_agg(DISTINCT md.channel_id) AS peers
        FROM message_domains md JOIN domains d ON d.id = md.domain_id
        WHERE md.channel_id = ANY(%(peers)s) AND md.domain_id IN (
            SELECT domain_id FROM message_domains WHERE channel_id = %(cid)s)
        GROUP BY 1 ORDER BY 1"""),
    ("Crypto wallets", """
        SELECT c.wallet_type || ': ' || c.address AS value,
               array_agg(DISTINCT mc.channel_id) AS peers
        FROM message_crypto_wallets mc JOIN crypto_wallets c ON c.id = mc.wallet_id
        WHERE mc.channel_id = ANY(%(peers)s) AND mc.wallet_id IN (
            SELECT wallet_id FROM message_crypto_wallets WHERE channel_id = %(cid)s)
        GROUP BY 1 ORDER BY 1"""),
    ("UPI IDs", """
        SELECT u.upi_id AS value, array_agg(DISTINCT mu.channel_id) AS peers
        FROM message_upi_ids mu JOIN upi_ids u ON u.id = mu.upi_id_ref
        WHERE mu.channel_id = ANY(%(peers)s) AND mu.upi_id_ref IN (
            SELECT upi_id_ref FROM message_upi_ids WHERE channel_id = %(cid)s)
        GROUP BY 1 ORDER BY 1"""),
]


class ChannelEvidenceRepository:
    """Evidence reads for one run. Wraps one connection; does not own it."""

    def __init__(self, conn):
        self._conn = conn

    def websites(self, channel_id):
        """Domains and full URLs this channel posted, with reach across the rest of the run."""
        with self._conn.cursor(cursor_factory=DictCursor) as cur:
            cur.execute("""
                SELECT d.domain AS value, count(*) AS mentions,
                       min(md.message_id) AS first_msg, max(md.message_id) AS last_msg,
                    (SELECT count(DISTINCT channel_id) FROM message_domains x
                      WHERE x.domain_id = d.id) - 1 AS also_channels
                FROM message_domains md JOIN domains d ON md.domain_id = d.id
                WHERE md.channel_id = %s
                GROUP BY d.id, d.domain ORDER BY mentions DESC, d.domain""", (channel_id,))
            domains = [dict(r) for r in cur.fetchall()]

            cur.execute("""
                SELECT u.url AS value, count(*) AS mentions, max(mu.message_id) AS last_msg
                FROM message_urls mu JOIN urls u ON mu.url_id = u.id
                WHERE mu.channel_id = %s
                GROUP BY u.id, u.url ORDER BY mentions DESC, u.url""", (channel_id,))
            urls = [dict(r) for r in cur.fetchall()]
        return {"domains": domains, "urls": urls}

    def iocs(self, channel_id):
        """Financial and contact identifiers, by kind.

        A kind whose table predates this run yields [] rather than failing the whole read —
        that is "none collected", not an error worth losing a report over.
        """
        found = {key: [] for key in _IOC_QUERIES}
        for key, sql in _IOC_QUERIES.items():
            try:
                with self._conn.cursor(cursor_factory=DictCursor) as cur:
                    cur.execute(sql, {"cid": channel_id})
                    found[key] = [dict(r) for r in cur.fetchall()]
            except Exception:
                self._conn.rollback()
        return found

    def images(self, channel_id):
        """Downloaded images with whatever OCR read from them.

        DISTINCT on the hash: a creative posted five times is one image with five message
        ids, not five pieces of evidence. Returns [] for a run predating media capture.
        """
        try:
            with self._conn.cursor(cursor_factory=DictCursor) as cur:
                cur.execute("""
                    SELECT o.sha256, o.size_bytes, o.format, o.mime, o.ocr_state,
                           o.ocr_text, o.ocr_engine, o.ocr_at, o.ocr_skip_reason,
                           min(mm.message_id) AS first_msg,
                           count(DISTINCT mm.message_id) AS posted_times,
                           array_agg(DISTINCT mm.message_id ORDER BY mm.message_id) AS message_ids,
                           (SELECT count(DISTINCT x.channel_id) FROM message_media x
                             WHERE x.sha256 = o.sha256) - 1 AS also_channels
                    FROM message_media mm
                    JOIN media.objects o ON o.sha256 = mm.sha256
                    WHERE mm.channel_id = %s
                    GROUP BY o.sha256, o.size_bytes, o.format, o.mime, o.ocr_state,
                             o.ocr_text, o.ocr_engine, o.ocr_at, o.ocr_skip_reason
                    ORDER BY min(mm.message_id) DESC, o.sha256""", (channel_id,))
                return [dict(r) for r in cur.fetchall()]
        except Exception:
            self._conn.rollback()
            return []

    def shared_with(self, channel_id, peer_ids):
        """What ties this channel to its peers: same operator, bot, domain, wallet or UPI ID.

        A kind with no overlap is omitted rather than returned empty — the page renders the
        keys it gets.
        """
        peers = [p for p in peer_ids if p != channel_id]
        if not peers:
            return {}
        out = {}
        with self._conn.cursor(cursor_factory=DictCursor) as cur:
            for label, sql in _SHARED_SPECS:
                cur.execute(sql, {"peers": peers, "cid": channel_id})
                rows = [dict(r) for r in cur.fetchall()]
                if rows:
                    out[label] = rows
        return out

    def dashboard_detail(self, channel_id, username=None):
        """The Dashboard's per-channel projection: operators, bots, IOCs and connections.

        A different shape from `iocs()` and `websites()` above — different keys, and it
        carries the edge counts both ways. Kept separate rather than merged: reconciling the
        two projections would change what one of the two pages shows.
        """
        out = {"admins": [], "bots": [], "urls": [], "domains": [], "wallets": [],
               "emails": [], "phones": [], "upis": [], "conn_out": [], "conn_in": [],
               "aliases": []}
        with self._conn.cursor(cursor_factory=DictCursor) as cur:
            cur.execute("SELECT alias FROM channel_aliases WHERE channel_id = %s", (channel_id,))
            out["aliases"] = [r[0] for r in cur.fetchall()]
            idents = sorted({i.lower() for i in ([username] if username else []) + out["aliases"] if i})
            cur.execute("""
                SELECT ca.tg_user_id, ca.username, ca.display_name, ca.role,
                    (SELECT count(DISTINCT channel_id) FROM channel_admins x
                       WHERE x.tg_user_id = ca.tg_user_id) - 1 AS also_channels
                FROM channel_admins ca WHERE ca.channel_id = %s
                ORDER BY (ca.role = 'creator') DESC, ca.username NULLS LAST,
                         ca.tg_user_id""", (channel_id,))
            out["admins"] = [dict(r) for r in cur.fetchall()]

            cur.execute("""
                SELECT b.username, cb.mention_count,
                    (SELECT count(DISTINCT channel_id) FROM channel_bots x
                       WHERE x.bot_id = cb.bot_id) - 1 AS also_channels
                FROM channel_bots cb JOIN bots b ON b.id = cb.bot_id
                WHERE cb.channel_id = %s ORDER BY cb.mention_count DESC, b.username""", (channel_id,))
            out["bots"] = [dict(r) for r in cur.fetchall()]

            cur.execute("""
                SELECT u.url AS value, count(*) AS mentions
                FROM message_urls mu JOIN urls u ON mu.url_id = u.id
                WHERE mu.channel_id = %s GROUP BY u.url ORDER BY mentions DESC, u.url""", (channel_id,))
            out["urls"] = [dict(r) for r in cur.fetchall()]

            cur.execute("""
                SELECT d.domain AS value, count(*) AS mentions,
                    (SELECT count(DISTINCT channel_id) FROM message_domains x
                       WHERE x.domain_id = d.id) - 1 AS also_channels
                FROM message_domains md JOIN domains d ON md.domain_id = d.id
                WHERE md.channel_id = %s GROUP BY d.id, d.domain ORDER BY mentions DESC, d.domain""", (channel_id,))
            out["domains"] = [dict(r) for r in cur.fetchall()]

            cur.execute("""
                SELECT c.wallet_type AS wtype, c.address AS value, count(*) AS mentions,
                    (SELECT count(DISTINCT channel_id) FROM message_crypto_wallets x
                       WHERE x.wallet_id = c.id) - 1 AS also_channels
                FROM message_crypto_wallets mc JOIN crypto_wallets c ON mc.wallet_id = c.id
                WHERE mc.channel_id = %s GROUP BY c.id, c.wallet_type, c.address ORDER BY mentions DESC, c.address""", (channel_id,))
            out["wallets"] = [dict(r) for r in cur.fetchall()]

            cur.execute("""
                SELECT e.email AS value, count(*) AS mentions,
                    (SELECT count(DISTINCT channel_id) FROM message_emails x
                       WHERE x.email_id = e.id) - 1 AS also_channels
                FROM message_emails me JOIN emails e ON me.email_id = e.id
                WHERE me.channel_id = %s GROUP BY e.id, e.email ORDER BY mentions DESC, e.email""", (channel_id,))
            out["emails"] = [dict(r) for r in cur.fetchall()]

            cur.execute("""
                SELECT p.phone AS value, count(*) AS mentions,
                    (SELECT count(DISTINCT channel_id) FROM message_phone_numbers x
                       WHERE x.phone_id = p.id) - 1 AS also_channels
                FROM message_phone_numbers mp JOIN phone_numbers p ON mp.phone_id = p.id
                WHERE mp.channel_id = %s GROUP BY p.id, p.phone ORDER BY mentions DESC, p.phone""", (channel_id,))
            out["phones"] = [dict(r) for r in cur.fetchall()]

            # UPI IDs — the deposit rail for Indian gambling channels. `source` shows whether
            # the ID came from message text or (once OCR lands) an image/QR code.
            cur.execute("""
                SELECT u.upi_id AS value, count(*) AS mentions,
                    string_agg(DISTINCT mu.source, '/') AS source,
                    (SELECT count(DISTINCT channel_id) FROM message_upi_ids x
                       WHERE x.upi_id_ref = u.id) - 1 AS also_channels
                FROM message_upi_ids mu JOIN upi_ids u ON mu.upi_id_ref = u.id
                WHERE mu.channel_id = %s GROUP BY u.id, u.upi_id ORDER BY mentions DESC, u.upi_id""", (channel_id,))
            out["upis"] = [dict(r) for r in cur.fetchall()]

            cur.execute("""
                SELECT ref_key, edge_type, to_channel_id, count(*) AS cnt
                FROM edges WHERE from_channel_id = %s
                GROUP BY ref_key, edge_type, to_channel_id
                ORDER BY cnt DESC, ref_key, edge_type, to_channel_id""", (channel_id,))
            out["conn_out"] = [dict(r) for r in cur.fetchall()]

            # Inbound: resolved edges pointing here, plus edges whose ref_key is one of our handles.
            if idents:
                cur.execute("""
                    SELECT from_channel_id, edge_type, count(*) AS cnt
                    FROM edges
                    WHERE to_channel_id = %s OR lower(ref_key) = ANY(%s)
                    GROUP BY from_channel_id, edge_type
                    ORDER BY cnt DESC, from_channel_id, edge_type""",
                    (channel_id, idents))
            else:
                cur.execute("""
                    SELECT from_channel_id, edge_type, count(*) AS cnt
                    FROM edges WHERE to_channel_id = %s
                    GROUP BY from_channel_id, edge_type
                    ORDER BY cnt DESC, from_channel_id, edge_type""", (channel_id,))
            out["conn_in"] = [dict(r) for r in cur.fetchall()]
        return out

    def scoring_inputs(self, channel_id, include_ocr=True):
        """(message_texts, media_count, domains) — everything analyze_channel scores a channel on.

        One definition, used by `reclassify_run` here and `rescore_channels.rescore_channel`.
        Those two carried near-identical SQL, and adding OCR text to one and not the other is
        exactly the drift that shows up months later as two pages disagreeing about a risk score.

        **OCR text is appended to the message list, never written into `message_evidence.raw_text`.**
        Storing it there would show an analyst a message the channel never posted — the same
        separation `RawMessage.text_for_extraction` keeps between what is stored as evidence and
        what is scanned. The consequence, worth knowing: a classifier reason will say a keyword was
        found in this channel's messages without distinguishing a caption from a poster. That is a
        deliberate simplification for now; segregating it means giving analyze_channel its own
        argument for image text.
        """
        with self._conn.cursor() as cur:
            cur.execute(
                "SELECT raw_text, has_media FROM message_evidence WHERE channel_id = %s",
                (channel_id,),
            )
            rows = cur.fetchall()
            texts = [r[0] or "" for r in rows]
            media_count = sum(1 for r in rows if r[1])

            cur.execute(
                """SELECT DISTINCT d.domain
               FROM message_domains md JOIN domains d ON md.domain_id = d.id
               WHERE md.channel_id = %s""",
                (channel_id,),
            )
            domains = [r[0] for r in cur.fetchall()]

            if include_ocr:
                texts.extend(self._ocr_texts_for(cur, channel_id))
        return texts, media_count, domains

    def _ocr_texts_for(self, cur, channel_id):
        """Text read out of this channel's images, or [] when the media tables do not exist yet.

        DISTINCT on the hash rather than per message: one creative posted five times in a channel
        is one piece of text, and counting it five times would inflate every keyword that appears
        in it.
        """
        try:
            cur.execute(
                """SELECT DISTINCT o.sha256, o.ocr_text
               FROM message_media mm
               JOIN media.objects o ON o.sha256 = mm.sha256
               WHERE mm.channel_id = %s
                 AND o.ocr_state = 'DONE'
                 AND o.ocr_text IS NOT NULL AND o.ocr_text <> ''""",
                (channel_id,),
            )
            return [row[1] for row in cur.fetchall()]
        except psycopg2.errors.UndefinedTable:
            # A run crawled before media existed. Not an error — there is simply no image text.
            cur.connection.rollback()
            return []
