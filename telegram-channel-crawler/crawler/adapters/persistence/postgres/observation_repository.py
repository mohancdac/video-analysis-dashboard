"""What the crawl has seen an identifier be, and what it turned out to be.

`observations` records every reference at discovery time; `resolved_non_channels` is the
skip-list that stops a settled target costing another API call.
"""


class ObservationRepository:
    """Wraps one run-scoped connection."""

    def __init__(self, conn):
        self._conn = conn

    def record(self, obs_type, identifier, from_channel=None, channel_id=None):
        with self._conn.cursor() as cur:
            cur.execute(
                """
            INSERT INTO observations (type, identifier, from_channel, channel_id)
            VALUES (%s, %s, %s, %s)
            ON CONFLICT (type, identifier, from_channel) DO UPDATE SET
                discovered_at = NOW(),
                channel_id = COALESCE(EXCLUDED.channel_id, observations.channel_id)
            """,
                (obs_type, identifier, from_channel, channel_id)
            )

    def resolve(self, identifier, channel_id):
        with self._conn.cursor() as cur:
            cur.execute(
                "UPDATE observations SET channel_id = %s WHERE identifier = %s",
                (channel_id, identifier)
            )

    def type_of(self, identifier):
        """'PRIVATE_INVITE', 'PUBLIC_USERNAME', or None if never observed.

        The authoritative invite/username discriminator: the type is captured at discovery,
        so the worker never guesses from the string shape — which misfired on mixed-case
        usernames and sent them to the flood-prone CheckChatInvite call. Invites win a tie, so
        an ambiguous identifier is never mistaken for a cheap username resolve.
        """
        if not identifier:
            return None
        with self._conn.cursor() as cur:
            cur.execute(
                """
            SELECT type FROM observations WHERE identifier = %s
            ORDER BY (type = 'PRIVATE_INVITE') DESC LIMIT 1
            """,
                (identifier,),
            )
            row = cur.fetchone()
            return row[0] if row else None

    def invite_hashes(self):
        """{channel_id: invite_hash} for every private channel reached through an invite.

        The only usable public link for a channel with no @username.
        """
        with self._conn.cursor() as cur:
            cur.execute("""
            SELECT DISTINCT ON (channel_id) channel_id, identifier
            FROM observations
            WHERE type = 'PRIVATE_INVITE' AND channel_id IS NOT NULL
            ORDER BY channel_id, discovered_at DESC
        """)
            return {row[0]: row[1] for row in cur.fetchall()}

    # -------------------------------------------------------------------- the skip-list
    def mark_non_channel(self, identifier, kind="user"):
        """Remember that a handle resolved to something uncrawlable, so it is never re-queued.

        A skip-list, not a user store — no profile data is kept.
        """
        with self._conn.cursor() as cur:
            cur.execute(
                "INSERT INTO resolved_non_channels (identifier, kind) VALUES (lower(%s), %s) ON CONFLICT (identifier) DO NOTHING",
                (identifier.lstrip("@"), kind),
            )

    def mark_invite_handled(self, invite_hash, kind="invite_done"):
        """Mark a private-invite hash terminal so it is never re-checked.

        A CheckChatInvite on a not-yet-joined channel returns no channel_id, so the
        observation could never be marked resolved and was re-queued every scheduler tick — an
        infinite CheckChatInvite loop behind multi-hour flood bans. `kind` distinguishes
        join-queued / skipped / expired for later inspection.
        """
        with self._conn.cursor() as cur:
            cur.execute(
                "INSERT INTO resolved_non_channels (identifier, kind) VALUES (lower(%s), %s) ON CONFLICT (identifier) DO NOTHING",
                (invite_hash, kind),
            )

    # -------------------------------------------------------------------------- bots
    def record_bot(self, username, tg_user_id=None):
        """A bot confirmed at resolve time, linked to every channel that mentioned it.

        Rare — most are caught by the 'bot' suffix at discovery.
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
            SELECT DISTINCT o.from_channel, %s, 1
            FROM observations o
            WHERE lower(o.identifier) = lower(%s) AND o.from_channel IS NOT NULL
            ON CONFLICT (channel_id, bot_id) DO UPDATE SET last_seen = NOW()
            """,
                (bot_id, username),
            )
