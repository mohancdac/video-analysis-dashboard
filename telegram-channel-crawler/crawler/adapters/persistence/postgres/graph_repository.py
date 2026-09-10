"""Reference-graph reads: which channel points at which, and the node rows to label them.

Queries only. The traversal — depth, caps, self-branding, dedup — stays with the caller,
the same split as `domain/policy/frontier.py`: the adapter runs the query, the caller decides.
"""

from psycopg2.extras import DictCursor

#: Latest resolution per identifier. `ctid DESC` keeps the most recently written row, which
#: is what the Dashboard's Python loop did when it kept the last observation it saw.
_RESOLVED_REFS = """
    SELECT DISTINCT ON (identifier) identifier, channel_id
    FROM observations ORDER BY identifier, ctid DESC
"""


class GraphRepository:
    """Edge and node reads for one run. Wraps one connection; does not own it."""

    def __init__(self, conn):
        self._conn = conn

    def out_edges(self, channel_ids, include_bots):
        """Outbound references for a set of channels, grouped and weighted. One query."""
        if not channel_ids:
            return []
        with self._conn.cursor(cursor_factory=DictCursor) as cur:
            cur.execute(f"""
                SELECT from_channel_id, ref_key, edge_type, max(to_channel_id) AS to_channel_id,
                       count(*) AS cnt, min(message_date) AS first_seen, max(message_date) AS last_seen
                FROM edges
                WHERE from_channel_id = ANY(%s) {"" if include_bots else "AND edge_type <> 'bot'"}
                GROUP BY from_channel_id, ref_key, edge_type
                ORDER BY cnt DESC, from_channel_id, ref_key, edge_type
            """, (list(channel_ids),))
            return [dict(r) for r in cur.fetchall()]

    def resolve_refs(self, ref_keys):
        """{lowercased ref_key: channel_id} for whichever references name a known channel.

        Only forward edges store a resolved id; link, mention and invite edges keep the
        ref_key string, so an alias lookup is what walks the graph past a rename.
        """
        keys = sorted({(k or "").lower() for k in ref_keys if k})
        if not keys:
            return {}
        out = {}
        with self._conn.cursor() as cur:
            cur.execute("""
                SELECT lower(alias), channel_id FROM channel_aliases WHERE lower(alias) = ANY(%s)
                UNION
                SELECT lower(username), channel_id FROM channels WHERE lower(username) = ANY(%s)
                UNION
                SELECT lower(identifier), channel_id FROM observations
                 WHERE lower(identifier) = ANY(%s) AND channel_id IS NOT NULL
            """, (keys, keys, keys))
            for key, cid in cur.fetchall():
                out.setdefault(key, cid)
        # Forward edges name their target directly as "channel:<id>".
        for k in keys:
            if k.startswith("channel:") and k[8:].isdigit():
                out.setdefault(k, int(k[8:]))
        return out

    def inbound_edges(self, channel_id, idents=()):
        """Who points at this channel: resolved forwards, plus anyone citing one of `idents`."""
        with self._conn.cursor(cursor_factory=DictCursor) as cur:
            if idents:
                cur.execute("""
                    SELECT from_channel_id, edge_type, count(*) AS cnt,
                           min(message_date) AS first_seen, max(message_date) AS last_seen
                    FROM edges WHERE to_channel_id = %s OR lower(ref_key) = ANY(%s)
                    GROUP BY from_channel_id, edge_type
                    ORDER BY cnt DESC, from_channel_id, edge_type""",
                    (channel_id, list(idents)))
            else:
                cur.execute("""
                    SELECT from_channel_id, edge_type, count(*) AS cnt,
                           min(message_date) AS first_seen, max(message_date) AS last_seen
                    FROM edges WHERE to_channel_id = %s
                    GROUP BY from_channel_id, edge_type
                    ORDER BY cnt DESC, from_channel_id, edge_type""", (channel_id,))
            return [dict(r) for r in cur.fetchall()]

    def nodes(self, channel_ids):
        """{channel_id: row} for labelling graph nodes."""
        if not channel_ids:
            return {}
        with self._conn.cursor(cursor_factory=DictCursor) as cur:
            cur.execute("""
                SELECT channel_id, username, title,
                       effective_risk_score AS risk_score,
                       effective_classifier_result AS classifier_result,
                       member_count, status, restricted
                FROM channels WHERE channel_id = ANY(%s)""", (list(channel_ids),))
            return {r["channel_id"]: dict(r) for r in cur.fetchall()}

    def reference_count(self):
        """How many references have been observed. Counted, not fetched — the page shows a
        number, and the list is 66k rows."""
        with self._conn.cursor() as cur:
            cur.execute("SELECT count(*) FROM observations")
            return cur.fetchone()[0]

    def aggregated_edge_count(self):
        """How many aggregated edges there are, without fetching them.

        The overview shows a number. Counting it by materialising 138,964 rows and calling
        len() cost 1.1 s of a 1.6 s response, on a panel that loads every time somebody opens
        the Dashboard.
        """
        with self._conn.cursor() as cur:
            cur.execute(f"""
                WITH resolved AS ({_RESOLVED_REFS})
                SELECT count(*) FROM (
                    SELECT 1
                      FROM edges e
                      LEFT JOIN resolved r ON r.identifier = e.ref_key
                     GROUP BY e.from_channel_id, e.edge_type,
                              COALESCE(e.to_channel_id, r.channel_id),
                              COALESCE(COALESCE(e.to_channel_id, r.channel_id)::text, e.ref_key)
                ) grouped
            """)
            return cur.fetchone()[0]

    def aggregated_edges(self):
        """One row per (source, target, kind) across the whole run, grouped in SQL.

        `target` is an int when the reference resolved to a channel and the raw handle
        otherwise; the graph and the tables both branch on that type.
        """
        with self._conn.cursor(cursor_factory=DictCursor) as cur:
            cur.execute(f"""
                WITH resolved AS ({_RESOLVED_REFS})
                SELECT e.from_channel_id,
                       COALESCE(e.to_channel_id, r.channel_id)          AS resolved_to,
                       (array_agg(e.ref_key ORDER BY e.ctid))[1]        AS ref_key,
                       e.edge_type,
                       count(*)                                         AS count,
                       min(e.message_date)                              AS first_seen,
                       max(e.message_date)                              AS last_seen
                FROM edges e
                LEFT JOIN resolved r ON r.identifier = e.ref_key
                GROUP BY e.from_channel_id, e.edge_type,
                         COALESCE(e.to_channel_id, r.channel_id),
                         COALESCE(COALESCE(e.to_channel_id, r.channel_id)::text, e.ref_key)
            """)
            out = []
            for row in cur.fetchall():
                edge = dict(row)
                edge["target"] = (edge["resolved_to"] if edge["resolved_to"] is not None
                                  else edge["ref_key"])
                out.append(edge)
            return out

    def edge_evidence(self, from_channel_id, edge_type, target):
        """The raw edge rows behind one aggregated edge, fetched only when one is opened.

        `target` int means look up by resolved channel, str by raw handle — the same split
        the grouping uses.
        """
        with self._conn.cursor(cursor_factory=DictCursor) as cur:
            if isinstance(target, int):
                cur.execute(f"""
                    WITH resolved AS ({_RESOLVED_REFS})
                    SELECT e.* FROM edges e
                    LEFT JOIN resolved r ON r.identifier = e.ref_key
                    WHERE e.from_channel_id = %s AND e.edge_type = %s
                      AND COALESCE(e.to_channel_id, r.channel_id) = %s
                    ORDER BY e.ctid
                """, (from_channel_id, edge_type, target))
            else:
                cur.execute(f"""
                    WITH resolved AS ({_RESOLVED_REFS})
                    SELECT e.* FROM edges e
                    LEFT JOIN resolved r ON r.identifier = e.ref_key
                    WHERE e.from_channel_id = %s AND e.edge_type = %s
                      AND COALESCE(e.to_channel_id, r.channel_id) IS NULL
                      AND e.ref_key = %s
                    ORDER BY e.ctid
                """, (from_channel_id, edge_type, target))
            return [dict(r) for r in cur.fetchall()]
