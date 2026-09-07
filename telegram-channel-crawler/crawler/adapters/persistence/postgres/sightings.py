"""Where a selector was actually posted — the message, not the count.

Reverse Lookup could say *which* channel promoted a domain and *how many times*, and stopped
there. The thing an analyst puts in a report is the message itself, and reaching it meant
leaving the page, opening Investigation, and reading until they found it again.

**This reads the run tables, not `intel`.** `intel.observations.evidence` exists for exactly
this pointer and is `{}` on all 189,323 rows, and filling it was considered and rejected:
`docs/unified-index.md` states the index is not a second copy of the evidence, the ids would
need re-projecting after every crawl, and the join measured here costs 0.13 s. A pointer that
has to be maintained is worse than a join that does not.

Every message-bearing selector kind has the same `(channel_id, message_id, value_id)` link
table, so this is one query shape parameterised by `_MESSAGE_SOURCES` — the reverse of
`intel/projection.py`'s `_SELECTOR_SOURCES`, and it must stay in step with it. Media is the
one exception: `message_media` stores the content hash directly, so there is no value table.

**Two kinds cannot be traced to a message and the caller is told which.**
`tg_handle` is projected from `channel_aliases`, which has no `message_id` at all — an alias
is a property of the channel over a period, not something said in a post. Reporting that as an
empty result would read as "never posted", which is a different and wrong claim.

## Finding the value ids

The link tables are keyed by the value table's serial id, and the index matched on the
*normalized* value, so the two have to be reconciled. Normalizing every stored value costs
0.52 s on `urls` (132,763 rows) — too much for a per-search step. Instead the raw column is
prefiltered with `ILIKE`, and only what survives is normalized in Python for exactness.

That prefilter is sound because normalization folds and strips but never inserts, so a
normalized value that contains the query almost always came from a raw value that contains it
too, case aside. "Almost" is doing work in that sentence — NFKC folding of a fullwidth or
mathematical-bold spelling could in principle break it — so it was **measured rather than
argued**: across nine (query, kind) pairs covering 31,000 matched value ids, the prefilter
found every id the full normalize-scan found. Zero misses, and 7x faster on `urls`.
"""

import db_pg
from crawler.domain.policy import risk as risk_policy
from crawler.domain.policy import search as policy_search
from crawler.domain.policy import selectors as S

#: kind -> (link table, fk column, value table, value column). The reverse of
#: `intel/projection._SELECTOR_SOURCES`; a kind added there needs a row here or its sightings
#: silently disappear from the page.
_MESSAGE_SOURCES = {
    S.DOMAIN: ("message_domains", "domain_id", "domains", "domain"),
    S.URL: ("message_urls", "url_id", "urls", "url"),
    S.WALLET: ("message_crypto_wallets", "wallet_id", "crypto_wallets", "address"),
    S.PHONE: ("message_phone_numbers", "phone_id", "phone_numbers", "phone"),
    S.EMAIL: ("message_emails", "email_id", "emails", "email"),
    S.UPI: ("message_upi_ids", "upi_id_ref", "upi_ids", "upi_id"),
}

#: Kinds whose value is a blob hash stored directly on the junction, with no value table.
_MEDIA_KINDS = {S.IMAGE_SHA256, S.APK_SHA256}

#: Kinds the index holds but no message can be attributed to. The rule and its reasons live in
#: `domain/policy/search`, because "this evidence cannot support that claim" is a statement
#: about the evidence rather than about these tables.
UNTRACEABLE = policy_search.UNTRACEABLE_KINDS

#: How many candidate value ids are carried into the message join. Well above any realistic
#: match; it exists so a pathological query cannot build a multi-megabyte parameter array.
VALUE_ID_LIMIT = 20000


class SightingsRepository:
    """Message-level evidence for selectors and for free text. Wraps a connection."""

    def __init__(self, conn):
        self._conn = conn

    # ------------------------------------------------------------------ selectors
    def for_selectors(self, wanted, *, patterns, channel_ids=(), limit=None):
        """Messages in which any of `wanted` was posted, most recent first.

        `wanted` is `{kind: {value_norm, ...}}` — what the index matched. `patterns` are the
        raw-column `ILIKE` prefilters that narrow the value tables before normalization; the
        caller builds them from the query and from the exact values, because only it knows
        which tier each came from.

        Returns `(rows, untraceable_kinds)`. The second element is why a kind that plainly
        matched contributes no messages, so the page can say so rather than show a gap.
        """
        limit = policy_search.SIGHTING_LIMIT if limit is None else limit
        rows, untraceable = [], []
        for kind, values in (wanted or {}).items():
            if not values:
                continue
            if kind in UNTRACEABLE:
                untraceable.append(kind)
                continue
            if kind in _MEDIA_KINDS:
                rows += self._media_sightings(kind, values, channel_ids, limit)
            elif kind in _MESSAGE_SOURCES:
                rows += self._linked_sightings(kind, values, patterns, channel_ids, limit)
        return policy_search.rank_sightings(rows)[:limit], untraceable

    def _linked_sightings(self, kind, values, patterns, channel_ids, limit):
        """One kind's messages, via its link table."""
        ids = self._value_ids(kind, values, patterns)
        if not ids:
            return []
        link, fk, table, column = _MESSAGE_SOURCES[kind]
        scope, params = "", {"ids": ids, "limit": int(limit)}
        if channel_ids:
            scope = "AND m.channel_id = ANY(%(channels)s)"
            params["channels"] = [int(c) for c in channel_ids]
        with self._conn.cursor() as cur:
            cur.execute(f"""
                SELECT m.channel_id, m.message_id, s.{column},
                       me.message_date, me.raw_text, me.has_media, c.username, c.title
                  FROM {link} m
                  JOIN {table} s ON s.id = m.{fk}
             LEFT JOIN message_evidence me
                    ON me.channel_id = m.channel_id AND me.message_id = m.message_id
             LEFT JOIN channels c ON c.channel_id = m.channel_id
                 WHERE m.{fk} = ANY(%(ids)s) {scope}
              ORDER BY me.message_date DESC NULLS LAST, m.channel_id, m.message_id
                 LIMIT %(limit)s""", params)
            return [_row(kind, r) for r in cur.fetchall()]

    def _media_sightings(self, kind, values, channel_ids, limit):
        """Images and APKs: the hash is the value, so there is no table to reconcile."""
        scope, params = "", {"hashes": sorted(values), "limit": int(limit)}
        if channel_ids:
            scope = "AND mm.channel_id = ANY(%(channels)s)"
            params["channels"] = [int(c) for c in channel_ids]
        with self._conn.cursor() as cur:
            cur.execute(f"""
                SELECT mm.channel_id, mm.message_id, mm.sha256,
                       me.message_date, me.raw_text, me.has_media, c.username, c.title
                  FROM message_media mm
             LEFT JOIN message_evidence me
                    ON me.channel_id = mm.channel_id AND me.message_id = mm.message_id
             LEFT JOIN channels c ON c.channel_id = mm.channel_id
                 WHERE mm.sha256 = ANY(%(hashes)s) {scope}
              ORDER BY me.message_date DESC NULLS LAST, mm.channel_id, mm.message_id
                 LIMIT %(limit)s""", params)
            return [_row(kind, r) for r in cur.fetchall()]

    def _value_ids(self, kind, values, patterns):
        """Value-table ids whose stored spelling normalizes to one of `values`.

        The prefilter narrows; the normalize decides. Doing only the prefilter would return
        near-misses (`notsharkroll.io` for `sharkroll.io`) as if they were the thing searched
        for, which is the substring-versus-suffix mistake `website_query` exists to prevent.
        """
        wanted = {v for v in values if v}
        likes = [p for p in (patterns or ()) if p]
        if not wanted or not likes:
            return []
        _link, _fk, table, column = _MESSAGE_SOURCES[kind]
        with self._conn.cursor() as cur:
            cur.execute(f"""SELECT id, {column} FROM {table}
                             WHERE {column} ILIKE ANY(%(likes)s)
                             LIMIT %(cap)s""",
                        {"likes": likes, "cap": VALUE_ID_LIMIT})
            return [i for i, raw in cur.fetchall() if raw and S.normalize(kind, raw) in wanted]

    # ------------------------------------------------------------------ free text
    def for_text(self, query, *, limit=None):
        """Messages whose body contains `query`, most recent first.

        A different question from the selector sweep, which is why it is a separate opt-in
        control rather than always-on: that one asks who posted an identifier, this asks who
        said a word. Measured, `satta` matches no selector at all and nine messages in two
        channels — so it reaches things the index cannot, at the cost of a ~0.5 s sequential
        scan of 129 MB that six or seven analysts would otherwise pay on every search.

        **Does not cover text inside images.** OCR output is appended to message lists and
        never written into `message_evidence.raw_text` (see `CLAUDE.md`), so a phrase that only
        exists in a creative is not findable here.
        """
        text = (query or "").strip()
        if not text:
            return []
        limit = policy_search.SIGHTING_LIMIT if limit is None else limit
        pattern = f"%{policy_search.escape_like(text)}%"
        with self._conn.cursor() as cur:
            # `count(*) OVER ()` rather than a second query. Both are sequential scans of the
            # same 129 MB, so asking twice doubled the cost of the one section that was already
            # the most expensive on the page — measured at 0.82s each.
            cur.execute("""
                SELECT me.channel_id, me.message_id, NULL,
                       me.message_date, me.raw_text, me.has_media, c.username, c.title,
                       count(*) OVER () AS total
                  FROM message_evidence me
             LEFT JOIN channels c ON c.channel_id = me.channel_id
                 WHERE me.raw_text ILIKE %(pattern)s ESCAPE '\\'
              ORDER BY me.message_date DESC NULLS LAST, me.channel_id, me.message_id
                 LIMIT %(limit)s""", {"pattern": pattern, "limit": int(limit)})
            rows = cur.fetchall()
        total = int(rows[0][-1]) if rows else 0
        return [_row(None, r[:-1], source=policy_search.MESSAGE_TEXT) for r in rows], total

    # ------------------------------------------------------------------ channels by name
    def channels_named(self, query, *, limit=None):
        """Channels whose own title, handle or a past handle contains `query`.

        **Not a selector lookup, and it cannot be one.** `intel` holds `tg_handle` but has no
        notion of a channel's *title*, so the index physically cannot answer this. Measured on
        the live data: `bet` matches 45 titles/usernames against 34 aliases, so searching the
        index alone silently misses a quarter of them — and a channel calling itself
        "𝗕𝗘𝗧 𝗪𝗜𝗡𝗡𝗘𝗥" with a neutral handle is exactly the one worth finding.

        Aliases are included because a handle survives a rename: an analyst handed an old
        handle from a six-month-old complaint needs it to still resolve.
        """
        text = (query or "").strip()
        if not text:
            return []
        pattern = f"%{policy_search.escape_like(text)}%"
        limit = int(limit or policy_search.SECTION_LIMIT)
        with self._conn.cursor() as cur:
            cur.execute("""
                SELECT c.channel_id, c.username, c.title, c.risk_score, c.classifier_result,
                       c.member_count, c.status, c.targets_india, c.last_crawled,
                       c.restricted, c.restriction_reason,
                       c.status_state, c.status_checked_at, c.status_checked_by,
                       (SELECT array_agg(DISTINCT a.alias) FROM channel_aliases a
                         WHERE a.channel_id = c.channel_id
                           AND a.alias ILIKE %(pattern)s ESCAPE '\\')      AS matched_aliases,
                       (SELECT count(*) FROM message_evidence me
                         WHERE me.channel_id = c.channel_id)              AS evidence_count,
                       c.manual_risk_score, c.manual_classifier_result, c.manual_risk_by
                  FROM channels c
                 WHERE c.title ILIKE %(pattern)s ESCAPE '\\'
                    OR c.username ILIKE %(pattern)s ESCAPE '\\'
                    OR EXISTS (SELECT 1 FROM channel_aliases a
                                WHERE a.channel_id = c.channel_id
                                  AND a.alias ILIKE %(pattern)s ESCAPE '\\')
              ORDER BY c.effective_risk_score DESC NULLS LAST, c.member_count DESC NULLS LAST
                 LIMIT %(limit)s""", {"pattern": pattern, "limit": limit})
            rows = []
            for r in cur.fetchall():
                (cid, username, title, risk, verdict, members, status, india, crawled,
                 restricted, reason, state, checked_at, checked_by, aliases, evidence,
                 manual_score, manual_class, manual_by) = r
                rows.append(risk_policy.applied({
                    "channel_id": int(cid), "username": username, "title": title,
                    "tme_link": db_pg.tme_link(username, None),
                    "risk_score": risk, "classifier_result": verdict,
                    "member_count": members, "status": status, "targets_india": india,
                    "last_crawled": crawled, "restricted": restricted,
                    "restriction_reason": reason,
                    "status_state": state, "status_checked_at": checked_at,
                    "status_checked_by": checked_by,
                    "matched_aliases": tuple(a for a in (aliases or ()) if a),
                    "evidence_count": int(evidence or 0),
                    # Which field actually matched, so a hit on a renamed handle does not look
                    # like a hit on the current one.
                    "matched_on": _matched_on(text, title, username, aliases),
                    "manual_risk_score": manual_score,
                    "manual_classifier_result": manual_class,
                    "manual_risk_by": manual_by,
                }))
            return rows

    def channels_named_total(self, query):
        text = (query or "").strip()
        if not text:
            return 0
        pattern = f"%{policy_search.escape_like(text)}%"
        with self._conn.cursor() as cur:
            cur.execute("""SELECT count(*) FROM channels c
                            WHERE c.title ILIKE %(p)s ESCAPE '\\'
                               OR c.username ILIKE %(p)s ESCAPE '\\'
                               OR EXISTS (SELECT 1 FROM channel_aliases a
                                           WHERE a.channel_id = c.channel_id
                                             AND a.alias ILIKE %(p)s ESCAPE '\\')""",
                        {"p": pattern})
            return int(cur.fetchone()[0] or 0)

    # ------------------------------------------------------------------ text inside images
    def images_with_text(self, query, *, limit=None):
        """Stored images whose OCR text contains `query`, with the channels that posted them.

        **The reach nothing else has.** These operators post payment details, promo codes and
        whole price lists as pictures; 49,504 stored blobs carry readable text and none of it is
        reachable from the selector index, which only ever sees the image's hash. Measured at
        0.08-0.10 s, so the cost is not why it is opt-in — the concurrency is.

        OCR text is *derived*, not evidence: it is what a reader made of the picture, and it
        gets things wrong. The row carries the hash so an analyst can open the original, and
        the page says the text is machine-read.
        """
        text = (query or "").strip()
        if not text:
            return []
        pattern = f"%{policy_search.escape_like(text)}%"
        limit = int(limit or policy_search.SECTION_LIMIT)
        with self._conn.cursor() as cur:
            cur.execute("""
                SELECT o.sha256, o.ocr_text, o.format, o.size_bytes,
                       count(DISTINCT mm.channel_id) AS channels,
                       count(*)                      AS postings,
                       min(me.message_date)          AS first_at,
                       max(me.message_date)          AS last_at,
                       (array_agg(DISTINCT mm.channel_id))[1:%(cap)s] AS channel_ids,
                       count(*) OVER () AS total
                  FROM media.objects o
                  JOIN message_media mm ON mm.sha256 = o.sha256
             LEFT JOIN message_evidence me
                    ON me.channel_id = mm.channel_id AND me.message_id = mm.message_id
                 WHERE o.ocr_text ILIKE %(pattern)s ESCAPE '\\'
              GROUP BY o.sha256, o.ocr_text, o.format, o.size_bytes
              ORDER BY count(DISTINCT mm.channel_id) DESC, count(*) DESC, o.sha256
                 LIMIT %(limit)s""",
                        {"pattern": pattern, "limit": limit,
                         "cap": int(policy_search.CHANNELS_PER_VALUE)})
            raw_rows = cur.fetchall()
            rows = [{"sha256": r[0], "ocr_text": r[1] or "", "format": r[2],
                     "size_bytes": r[3], "channels": int(r[4] or 0),
                     "postings": int(r[5] or 0), "first_at": r[6], "last_at": r[7],
                     "channel_ids": tuple(int(c) for c in (r[8] or ()))}
                    for r in raw_rows]
            total = int(raw_rows[0][-1]) if raw_rows else 0

        # One follow-up for every channel named across every image, rather than per image.
        wanted = sorted({c for row in rows for c in row["channel_ids"]})
        by_id = self._channel_cards(wanted)
        for row in rows:
            row["promoting"] = [by_id[c] for c in row["channel_ids"] if c in by_id]
        return rows, total

    def images_with_text_total(self, query):
        text = (query or "").strip()
        if not text:
            return 0
        pattern = f"%{policy_search.escape_like(text)}%"
        with self._conn.cursor() as cur:
            cur.execute("""SELECT count(*) FROM media.objects
                            WHERE ocr_text ILIKE %s ESCAPE '\\'""", (pattern,))
            return int(cur.fetchone()[0] or 0)

    def ocr_coverage(self):
        """`(blobs carrying text, blobs stored)` — the denominator behind an empty result.

        Without it an image search that finds nothing is indistinguishable from OCR never
        having run, and those call for opposite next steps.
        """
        with self._conn.cursor() as cur:
            cur.execute("""SELECT count(*) FILTER (WHERE ocr_text IS NOT NULL AND ocr_text <> ''),
                                  count(*) FROM media.objects""")
            row = cur.fetchone()
            return int(row[0] or 0), int(row[1] or 0)

    def _channel_cards(self, channel_ids):
        """Minimal channel rows for the ids given, keyed by id."""
        ids = [int(c) for c in (channel_ids or ())]
        if not ids:
            return {}
        with self._conn.cursor() as cur:
            cur.execute("""SELECT channel_id, username, title, risk_score, classifier_result,
                                  member_count, status, targets_india,
                                  manual_risk_score, manual_classifier_result, manual_risk_by,
                                  restricted, restriction_reason,
                                  status_state, status_checked_at, status_checked_by
                             FROM channels WHERE channel_id = ANY(%s)""", (ids,))
            return {int(r[0]): risk_policy.applied(
                        {"channel_id": int(r[0]), "username": r[1], "title": r[2],
                         "tme_link": db_pg.tme_link(r[1], None),
                         "risk_score": r[3], "classifier_result": r[4],
                         "member_count": r[5], "status": r[6], "targets_india": r[7],
                         "manual_risk_score": r[8], "manual_classifier_result": r[9],
                         "manual_risk_by": r[10],
                         "restricted": r[11], "restriction_reason": r[12],
                         "status_state": r[13], "status_checked_at": r[14],
                         "status_checked_by": r[15]})
                    for r in cur.fetchall()}

    def text_total(self, query):
        """How many messages contain `query`, ignoring the limit — the capped-result denominator."""
        text = (query or "").strip()
        if not text:
            return 0
        pattern = f"%{policy_search.escape_like(text)}%"
        with self._conn.cursor() as cur:
            cur.execute("""SELECT count(*) FROM message_evidence
                            WHERE raw_text ILIKE %s ESCAPE '\\'""", (pattern,))
            return int(cur.fetchone()[0] or 0)


# ---------------------------------------------------------------------------- helpers
def _matched_on(query, title, username, aliases):
    """Which field a channel-name hit came from, most identifying first.

    Reported rather than left implicit: a hit on a *former* handle and a hit on the current one
    look identical in a results table, and only one of them tells an analyst the channel has
    been renamed since somebody wrote the complaint they are working from.
    """
    needle = (query or "").casefold()
    hits = []
    if username and needle in username.casefold():
        hits.append("handle")
    if title and needle in title.casefold():
        hits.append("title")
    if any(a and needle in a.casefold() for a in (aliases or ())):
        hits.append("former handle")
    return ", ".join(hits)


def message_link(username, message_id):
    """A permalink to one message, or None.

    `t.me/<username>/<id>` only resolves for a channel with a public username — 2,871 of the
    3,249 known. The rest return None so the page shows the channel and message id plainly
    rather than a link that 404s, which would read as the message having been deleted.
    """
    if not username or not message_id:
        return None
    return f"https://t.me/{username}/{int(message_id)}"


def _row(kind, record, *, source="selector"):
    """One database row as the dict the page and the sightings CSV expect."""
    (channel_id, message_id, value, message_date, raw_text, has_media, username, title) = record
    return {
        "channel_id": int(channel_id),
        "message_id": int(message_id) if message_id is not None else None,
        "kind": kind,
        "value": value,
        "message_date": message_date,
        "text": raw_text or "",
        "has_media": bool(has_media),
        "username": username,
        "title": title,
        "channel_link": db_pg.tme_link(username, None),
        "message_link": message_link(username, message_id),
        "source": source,
    }


__all__ = ["SightingsRepository", "UNTRACEABLE", "VALUE_ID_LIMIT", "message_link"]
