"""Stored message reads for one channel: the count, a window, and the attachments on it.

Reads only. `message_evidence` holds the message as posted; `raw_messages` holds the
Telegram payload beside it, which is where attachment descriptors come from.
"""

from psycopg2.extras import DictCursor

from crawler.adapters.persistence.postgres import schema


class MessageRepository:
    """Message reads for one run. Wraps one connection; does not own it."""

    def __init__(self, conn):
        self._conn = conn

    def count_for_channel(self, channel_id):
        """How many messages are stored — more than the crawl default after a re-fetch."""
        with self._conn.cursor() as cur:
            cur.execute("SELECT count(*) FROM message_evidence WHERE channel_id = %s",
                        (channel_id,))
            return cur.fetchone()[0]

    def recent(self, channel_id, limit):
        """The most recent `limit` stored messages, newest first."""
        with self._conn.cursor(cursor_factory=DictCursor) as cur:
            cur.execute("""
                SELECT message_id, message_date, raw_text, has_media
                FROM message_evidence WHERE channel_id = %s
                ORDER BY message_id DESC LIMIT %s""", (channel_id, limit))
            return [dict(r) for r in cur.fetchall()]

    def media(self, channel_id, message_ids):
        """Attachment descriptors for the given messages.

        Small fields only — `message_json` carries embedded thumbnails.
        """
        if not message_ids:
            return []
        with self._conn.cursor(cursor_factory=DictCursor) as cur:
            cur.execute("""
                SELECT r.msg_id,
                       me.message_date,
                       r.message_json->'media'->>'_'                     AS media_type,
                       r.message_json->'media'->'document'->>'mime_type' AS mime_type,
                       r.message_json->'media'->'document'->>'size'      AS file_size,
                       r.message_json->'media'->'document'->'attributes' AS attrs,
                       r.message_json->'media'->'webpage'->>'url'        AS webpage_url
                FROM raw_messages r
                LEFT JOIN message_evidence me
                       ON me.channel_id = r.channel_id AND me.message_id = r.msg_id
                WHERE r.channel_id = %s AND r.msg_id = ANY(%s)
                  -- A text-only message stores "media": null, and JSON null is not SQL NULL.
                  AND jsonb_typeof(r.message_json->'media') = 'object'
                ORDER BY r.msg_id DESC""", (channel_id, list(message_ids)))
            return [dict(r) for r in cur.fetchall()]

    def all_rows(self):
        """Every stored message in the run. Large: the Dashboard groups them by channel."""
        with self._conn.cursor(cursor_factory=DictCursor) as cur:
            cur.execute("SELECT * FROM message_evidence")
            return [dict(r) for r in cur.fetchall()]

    def messages_carrying(self, sha256):
        """Every (channel_id, message_id) that posted this blob.

        **UNREFERENCED: nothing calls this.** Same standing as `sightings.for_selectors` — it is
        measured, it is correct, and it is the natural basis for the per-image drill-down that
        Reverse Lookup does not have yet. Left deliberately. Verified 2026-08-10.

        The provenance side of deduplication: OCR text found once applies to all of these, and an
        analyst looking at the text needs to know which messages it came from.
        """
        schema.ensure_media_tables(self._conn)
        with self._conn.cursor() as cur:
            cur.execute(
                "SELECT channel_id, message_id FROM message_media WHERE sha256 = %s "
            "ORDER BY channel_id, message_id",
                (sha256,),
            )
            return [(r[0], r[1]) for r in cur.fetchall()]
