"""Everything a history crawl reads and writes, behind one connection.

Owns the message, edge, promotion, admin, bot and media-link writes; defers to the
repository that owns each other table rather than copying its queries, because a second copy
drifts. The three raw queries `fetch_history` used to run inline are named methods here.
"""

import json

from psycopg2.extras import Json

from crawler.adapters.persistence.postgres.channel_repository import ChannelRepository
from crawler.adapters.persistence.postgres.crawl_task_repository import CrawlTaskRepository
from crawler.adapters.persistence.postgres.observation_repository import ObservationRepository
from crawler.adapters.persistence.postgres.schema import (
    ensure_channel_origin,
    ensure_media_tables,
)
from crawler.domain.policy import frontier

# A Postgres btree index entry is capped at ~2704 bytes. A URL/value longer than this
# (almost always a data: URI or a giant tracking blob) cannot go into the UNIQUE-indexed
# entity tables; attempting it aborts the whole message-read transaction and poisons the
# channel into an endless FETCH_HISTORY retry loop. We skip indexing such values — the full
# value is still preserved verbatim in message_evidence / raw_messages, so no evidence is lost.
MAX_ENTITY_BYTES = 2000
def _indexable(value):
    return value is not None and len(str(value).encode("utf-8")) <= MAX_ENTITY_BYTES


class CrawlHistoryRepository:
    """Wraps one run-scoped connection for `CrawlChannelHistory`."""

    def __init__(self, conn):
        self._conn = conn

    # ------------------------------------------------------------------ the two raw reads
    def access_hash(self, channel_id, account_id):
        """This account's hash for the channel, or None.

        Scoped by `account_id` because a hash is issued per account; another account's is not
        merely useless but raises an error that reads like the channel is gone.
        """
        with self._conn.cursor() as cur:
            cur.execute("SELECT access_hash FROM channel_access WHERE channel_id = %s AND account_id = %s",
                        (channel_id, account_id))
            row = cur.fetchone()
        return row[0] if row else None

    def metadata(self, channel_id):
        """Title, username, description, broadcast flag, restriction and full-fetch stamp."""
        with self._conn.cursor() as cur:
            cur.execute("SELECT title, username, description, is_broadcast, restricted, restriction_reason, full_fetched_at "
                        "FROM channels WHERE channel_id = %s", (channel_id,))
            return cur.fetchone()

    def username(self, channel_id):
        """The channel's public handle, or None. Used to route a private channel to a join."""
        with self._conn.cursor() as cur:
            cur.execute("SELECT username FROM channels WHERE channel_id = %s", (channel_id,))
            row = cur.fetchone()
        return row[0] if row and row[0] else None

    # ------------------------------------------------------------------------ task state
    def task_params(self, task_id):
        return CrawlTaskRepository(self._conn).get_task_params(task_id)

    def record_progress(self, task_id, payload):
        CrawlTaskRepository(self._conn).record_task_progress(task_id, payload)

    def stop_requested(self, task_id):
        return CrawlTaskRepository(self._conn).stop_requested(task_id)

    def queue_join(self, channel_id, username):
        CrawlTaskRepository(self._conn).create_task(channel_id, "JOIN_CHANNEL", target_identifier=username)

    # -------------------------------------------------------------------------- the channel
    def record_crawl_origin(self, channel_id, origin):
        """Remember the tier a channel was crawled at, keeping the strongest claim seen.

        GREATEST rather than overwrite: a channel first reached by ordinary discovery and later
        seeded by an admin should keep the seed's standing, and re-crawling it at DISCOVERED
        later must not quietly demote the halo around it.
        """
        ensure_channel_origin(self._conn)
        with self._conn.cursor() as cur:
            cur.execute(
                "UPDATE channels SET crawl_origin = GREATEST(COALESCE(crawl_origin, %s), %s) "
            "WHERE channel_id = %s",
                (int(frontier.DISCOVERED), int(origin), channel_id))

    def set_status(self, channel_id, status):
        ChannelRepository(self._conn).upsert(channel_id, status=status)

    def set_access_capability(self, channel_id, account_id, capability):
        ChannelRepository(self._conn).upsert_access(channel_id, account_id, capability=capability)

    def count_messages(self, channel_id):
        """How many messages are stored for a channel, right now.

        Read by `fetch_history` to answer the one question `fetch_window.may_rescore` cannot
        answer for itself: whether there is an existing body of evidence that an empty read would
        be overwriting. A count rather than the rows — the caller only needs to know whether the
        channel is genuinely new or merely quiet this pass.
        """
        with self._conn.cursor() as cur:
            cur.execute("SELECT count(*) FROM message_evidence WHERE channel_id = %s", (channel_id,))
            return cur.fetchone()[0]

    def record_classification(self, channel_id, language, risk, result, reasons, india):
        ChannelRepository(self._conn).set_classification(channel_id, language, risk, result,
                                            reasons, india)

    # ------------------------------------------------------------------------- one message
    def record_message(self, channel_id, message_id, message_date, raw_text, has_media):
        with self._conn.cursor() as cur:
            cur.execute(
                """
            INSERT INTO message_evidence (channel_id, message_id, message_date, raw_text, has_media)
            VALUES (%s, %s, %s, %s, %s)
            ON CONFLICT(channel_id, message_id) DO UPDATE SET
                message_date = EXCLUDED.message_date,
                raw_text = EXCLUDED.raw_text,
                has_media = EXCLUDED.has_media
            """,
                (channel_id, message_id, message_date, raw_text, has_media)
            )

    def record_raw(self, channel_id, msg_id, message_json):
        import datetime
    
        def json_serial(obj):
            if isinstance(obj, (datetime.datetime, datetime.date)):
                return obj.isoformat()
            if isinstance(obj, bytes):
                return obj.hex()
            raise TypeError(f"Type {type(obj)} not serializable")
        
        with self._conn.cursor() as cur:
            cur.execute(
                """
            INSERT INTO raw_messages (channel_id, msg_id, message_json)
            VALUES (%s, %s, %s)
            ON CONFLICT (channel_id, msg_id) DO NOTHING
            """,
                (channel_id, msg_id, Json(message_json, dumps=lambda x: json.dumps(x, default=json_serial)))
            )

    def record_entities(self, channel_id, msg_id, entities, source="text"):
        """Persist extracted IOCs for a message.

        `source` records where the IOCs were read from — 'text' (message body, the default) or,
        once image OCR lands, 'ocr' / 'qr'. Stored on message_upi_ids today; the other junctions
        get the same column when the OCR pipeline is built.
        """
        if not entities:
            return

        with self._conn.cursor() as cur:
            # URLs
            for url in entities.get("urls", []):
                if not _indexable(url):
                    continue  # too long to index; preserved in raw message evidence
                cur.execute("INSERT INTO urls (url) VALUES (%s) ON CONFLICT (url) DO NOTHING", (url,))
                cur.execute("SELECT id FROM urls WHERE url = %s", (url,))
                row = cur.fetchone()
                if row:
                    cur.execute("INSERT INTO message_urls (channel_id, message_id, url_id) VALUES (%s, %s, %s) ON CONFLICT DO NOTHING", (channel_id, msg_id, row[0]))

            # Domains
            for domain in entities.get("domains", []):
                if not _indexable(domain):
                    continue
                cur.execute("INSERT INTO domains (domain) VALUES (%s) ON CONFLICT (domain) DO NOTHING", (domain,))
                cur.execute("SELECT id FROM domains WHERE domain = %s", (domain,))
                row = cur.fetchone()
                if row:
                    cur.execute("INSERT INTO message_domains (channel_id, message_id, domain_id) VALUES (%s, %s, %s) ON CONFLICT DO NOTHING", (channel_id, msg_id, row[0]))

            # Crypto
            for w in entities.get("crypto_wallets", []):
                w_type = w["type"]
                w_addr = w["address"]
                if not _indexable(w_addr):
                    continue
                cur.execute("INSERT INTO crypto_wallets (wallet_type, address) VALUES (%s, %s) ON CONFLICT (address) DO NOTHING", (w_type, w_addr))
                cur.execute("SELECT id FROM crypto_wallets WHERE address = %s", (w_addr,))
                row = cur.fetchone()
                if row:
                    cur.execute("INSERT INTO message_crypto_wallets (channel_id, message_id, wallet_id) VALUES (%s, %s, %s) ON CONFLICT DO NOTHING", (channel_id, msg_id, row[0]))

            # Emails
            for email in entities.get("emails", []):
                if not _indexable(email):
                    continue
                cur.execute("INSERT INTO emails (email) VALUES (%s) ON CONFLICT (email) DO NOTHING", (email,))
                cur.execute("SELECT id FROM emails WHERE email = %s", (email,))
                row = cur.fetchone()
                if row:
                    cur.execute("INSERT INTO message_emails (channel_id, message_id, email_id) VALUES (%s, %s, %s) ON CONFLICT DO NOTHING", (channel_id, msg_id, row[0]))

            # Phones. `phone_hits` carries the rule that found each number; `phones` is the same
            # values without it, for callers that predate the distinction.
            hit_sources = {h.e164: h.source for h in entities.get("phone_hits", ())}
            for phone in entities.get("phones", []):
                if not _indexable(phone):
                    continue
                cur.execute("INSERT INTO phone_numbers (phone) VALUES (%s) ON CONFLICT (phone) DO NOTHING", (phone,))
                cur.execute("SELECT id FROM phone_numbers WHERE phone = %s", (phone,))
                row = cur.fetchone()
                if row:
                    cur.execute(
                        "INSERT INTO message_phone_numbers (channel_id, message_id, phone_id, source) "
                    "VALUES (%s, %s, %s, %s) ON CONFLICT (channel_id, message_id, phone_id) "
                    "DO UPDATE SET source = COALESCE(EXCLUDED.source, message_phone_numbers.source)",
                        (channel_id, msg_id, row[0], hit_sources.get(phone)))

            # UPI IDs. `source` marks where it was seen ('text' here; 'ocr'/'qr' once images land).
            for upi in entities.get("upi_ids", []):
                if not _indexable(upi):
                    continue
                cur.execute("INSERT INTO upi_ids (upi_id) VALUES (%s) ON CONFLICT (upi_id) DO NOTHING", (upi,))
                cur.execute("SELECT id FROM upi_ids WHERE upi_id = %s", (upi,))
                row = cur.fetchone()
                if row:
                    cur.execute(
                        "INSERT INTO message_upi_ids (channel_id, message_id, upi_id_ref, source) "
                    "VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING",
                        (channel_id, msg_id, row[0], source),
                    )

    def record_promotion(self, from_channel_id, message_id, hit, message_date=None,
                         to_channel_id=None):
        """Stores one backup/successor claim (a dict from extractors.detect_promotion_context)."""
        with self._conn.cursor() as cur:
            cur.execute(
                """
            INSERT INTO channel_promotions (from_channel_id, ref_key, message_id, to_channel_id,
                promo_kind, keyword, distance, before_link, confidence, snippet, message_date)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (from_channel_id, ref_key, message_id) DO UPDATE SET
                promo_kind = EXCLUDED.promo_kind, keyword = EXCLUDED.keyword,
                distance = EXCLUDED.distance, before_link = EXCLUDED.before_link,
                confidence = EXCLUDED.confidence, snippet = EXCLUDED.snippet,
                to_channel_id = COALESCE(EXCLUDED.to_channel_id, channel_promotions.to_channel_id),
                detected_at = NOW()
            """,
                (from_channel_id, hit["identifier"], message_id, to_channel_id, hit["promo_kind"],
                 hit.get("keyword"), hit.get("distance"), hit.get("before"),
                 hit.get("confidence"), hit.get("snippet"), message_date))

    # ---------------------------------------------------------------------- what it references
    def record_bot(self, channel_id, username):
        """Records a bot as a shared entity and associates it with the channel it appeared in.

        Upserts the bot into `bots` (deduped by username) and increments the channel↔bot
        link in `channel_bots`. Mirrors the domain/wallet entity pattern; the association is
        channel-level so a bot shared across many channels links their operators.
        """
        username = username.lower().lstrip("@")
        with self._conn.cursor() as cur:
            cur.execute("INSERT INTO bots (username) VALUES (%s) ON CONFLICT (username) DO NOTHING", (username,))
            cur.execute("SELECT id FROM bots WHERE username = %s", (username,))
            row = cur.fetchone()
            if not row:
                return
            bot_id = row[0]
            cur.execute(
                """
            INSERT INTO channel_bots (channel_id, bot_id, mention_count)
            VALUES (%s, %s, 1)
            ON CONFLICT (channel_id, bot_id) DO UPDATE SET
                mention_count = channel_bots.mention_count + 1,
                last_seen = NOW()
            """,
                (channel_id, bot_id),
            )

    def record_observation(self, obs_type, identifier, from_channel):
        ObservationRepository(self._conn).record(obs_type, identifier, from_channel=from_channel)

    def add_edge(self, from_channel_id, ref_key, to_channel_id, edge_type, message_id, message_date):
        with self._conn.cursor() as cur:
            cur.execute(
                """
            INSERT INTO edges (
                from_channel_id, ref_key, to_channel_id, edge_type, message_id, message_date
            ) VALUES (%s, %s, %s, %s, %s, %s)
            ON CONFLICT (from_channel_id, ref_key, edge_type, message_id) DO NOTHING
            """,
                (from_channel_id, ref_key, to_channel_id, edge_type, message_id, message_date)
            )

    # ------------------------------------------------------------------------------- media
    def sha_for_file_id(self, file_id):
        """The content hash a Telegram file id already resolved to, or None.

        Global, because a Telegram file id is global: the same upload reposted into a channel in
        another run is the same file, and skipping that download is the point.
        """
        if not file_id:
            return None
        # str(): Telegram file ids are integers for photos and base64-ish strings for documents
        # and stickers. Both are opaque identifiers and the column is TEXT, so the comparison is
        # made on one type rather than depending on what psycopg2 infers per call.
        file_id = str(file_id)
        ensure_media_tables(self._conn)
        with self._conn.cursor() as cur:
            cur.execute("SELECT sha256 FROM media.telegram_file_ids WHERE file_id = %s",
                        (file_id,))
            row = cur.fetchone()
        return row[0] if row else None

    def record_media(self, channel_id, msg_id, sha256, size, fmt, mime, grouped_id=None,
                     skip_reason=None, reuse=False, run=None):
        """Link a message to a blob, registering the blob globally if it is new.

        Returns True when the blob had never been seen in *any* run — which is what decides
        whether OCR is worth queueing, since the same creative crawled again under another run
        carries no new text.

        `reuse=True` is the download-avoidance path: a Telegram file id already resolved to this
        hash, so the blob is known to exist and only the link is missing. The global insert is
        skipped entirely rather than attempted with nulls, which would violate NOT NULL the moment
        that assumption ever failed and turn a cache optimisation into a crawl error.
        """
        ensure_media_tables(self._conn)
        with self._conn.cursor() as cur:
            first_time = False
            if not reuse:
                state = "SKIPPED" if skip_reason else "PENDING"
                cur.execute(
                    """INSERT INTO media.objects (sha256, size_bytes, format, mime, ocr_state,
                                              ocr_skip_reason)
                   VALUES (%s, %s, %s, %s, %s, %s)
                   ON CONFLICT (sha256) DO NOTHING""",
                    (sha256, size, fmt or None, mime or None, state, skip_reason or None),
                )
                first_time = cur.rowcount > 0
            if run:
                cur.execute(
                    "INSERT INTO media.blob_runs (sha256, run) VALUES (%s, %s) "
                "ON CONFLICT DO NOTHING",
                    (sha256, run),
                )
            cur.execute(
                """INSERT INTO message_media (channel_id, message_id, sha256, grouped_id)
               VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING""",
                (channel_id, msg_id, sha256, grouped_id),
            )
        return first_time

    def remember_file_id(self, file_id, sha256):
        """Record that a Telegram file id holds these bytes, so the next repost skips the
        download. Silently ignores a missing id — plenty of attachments have none."""
        if not file_id:
            return
        file_id = str(file_id)
        ensure_media_tables(self._conn)
        with self._conn.cursor() as cur:
            cur.execute(
                "INSERT INTO media.telegram_file_ids (file_id, sha256) VALUES (%s, %s) "
            "ON CONFLICT (file_id) DO NOTHING",
                (file_id, sha256),
            )

    # ---------------------------------------------------------------------------- forwards
    def channel_needs_fetch(self, channel_id):
        return CrawlTaskRepository(self._conn).channel_needs_fetch(channel_id)

    def record_forwarded_channel(self, channel_id, username, title, niche_match):
        ChannelRepository(self._conn).upsert(channel_id, username, title, niche_match=niche_match)

    def record_readable_access(self, channel_id, account_id, access_hash):
        ChannelRepository(self._conn).upsert_access(channel_id, account_id, access_hash,
                                    capability="READABLE")

    def queue_fetch(self, channel_id):
        CrawlTaskRepository(self._conn).create_task(channel_id, "FETCH_HISTORY")

    def queue_resolve(self, username):
        """Delegates to the function that owns dedup and priority — see `SeedRepository`."""
        CrawlTaskRepository(self._conn).create_resolve_task_if_new(username)

    # ------------------------------------------------------------------ channel metadata
    def record_channel_full(self, channel_id, description, member_count):
        """Stores a GetFullChannel result and stamps full_fetched_at.

        The stamp is what makes the fetch idempotent: a channel with no bio legitimately has
        description NULL, so without it every pass would keep re-requesting the same channels.
        NULL fields still fall back to the stored value, so a partial result never erases data.
        """
        with self._conn.cursor() as cur:
            cur.execute("""
            UPDATE channels
               SET description  = COALESCE(%s, description),
                   member_count = COALESCE(%s, member_count),
                   full_fetched_at = NOW(),
                   last_seen = NOW()
             WHERE channel_id = %s
        """, (description, member_count, channel_id))

    def record_channel_admin(self, channel_id, tg_user_id, username=None, display_name=None, role="admin"):
        """Records an owner/admin of a channel (the operator signal we care about)."""
        with self._conn.cursor() as cur:
            cur.execute(
                """
            INSERT INTO channel_admins (channel_id, tg_user_id, username, display_name, role)
            VALUES (%s, %s, %s, %s, %s)
            ON CONFLICT (channel_id, tg_user_id) DO UPDATE SET
                username = COALESCE(EXCLUDED.username, channel_admins.username),
                display_name = COALESCE(EXCLUDED.display_name, channel_admins.display_name),
                role = EXCLUDED.role,
                last_seen = NOW()
            """,
                (channel_id, tg_user_id, (username or None), display_name, role),
            )
