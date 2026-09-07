"""What the crawl needs from Telegram, stated without mentioning Telegram.

A real seam, by the test in `ports/__init__.py`: there are two implementations that matter —
Telethon, and the fake a test uses — and the live one is slow, rate-limited, and will ban an
account if exercised carelessly. That is exactly the dependency worth putting behind a
Protocol.

The contract is that **implementations raise domain errors**, never MTProto ones. Translating
`FloodWaitError` into `FloodWait` at the boundary is the whole point: a use case that has to
know what `telethon.errors.FloodWaitError` is has Telethon in its dependency graph, and
everything downstream inherits it.

Three MTProto facts the interface deliberately hides:

- **`access_hash` is per-account.** A channel id plus one account's hash is meaningless to
  another account — borrowing one raises ChannelInvalidError. So callers pass a
  `ChannelRef` naming the channel, and the implementation supplies the hash for whichever
  account it is signed in as.
- **`GetFullChannel` is a separate call** from resolving, and is the only source of member
  count and bio.
- **Message references expire.** Media has to be downloaded during the crawl, not from a
  reference stored for later — which is why the OCR pipeline downloads at crawl time.
"""

from dataclasses import dataclass
from typing import Protocol, runtime_checkable


@dataclass(frozen=True)
class ChannelRef:
    """How to name a channel to a MessageSource.

    A channel id is enough: the implementation knows its own account's access_hash, or can
    resolve one. A username is carried alongside when known, because some operations (a join,
    or an error message worth reading) need it.
    """

    channel_id: int
    username: str = None

    def __str__(self):
        return f"@{self.username}" if self.username else str(self.channel_id)


@runtime_checkable
class MessageSource(Protocol):
    """Read-only access to one Telegram account's view of a channel."""

    async def iter_messages(self, ref, limit, *, window=None):
        """Yield `RawMessage` objects, newest first, at most `limit` of them.

        `window` is a `domain.policy.fetch_window.FetchWindow` naming which messages: a
        direction, a date or message-id boundary, a search term, a media type. It is optional
        and `None` means the ordinary pass — newest first, no filter — so every existing caller
        keeps its behaviour. When both are given, the window's own `limit` is what applies.

        Stated in terms of the window rather than of Telegram's parameters because the mapping
        is not one to one: `stop_date` has no Telegram equivalent at all and is applied by the
        implementation while it reads. See the module docstring on hiding MTProto facts.

        Raises `FloodWait` when rate-limited, `ChannelPrivate` when the channel cannot be
        read without joining, `RetryableCrawlError` for transient failures and
        `PermanentCrawlError` when the channel will never be readable by this account.
        """
        ...

    async def get_profile(self, ref):
        """The channel's `ChannelProfile`, or None if the account cannot see it.

        Returns None rather than raising for an unavailable profile: many broadcast channels
        simply do not expose one, and that is ordinary rather than an error.
        """
        ...

    async def download_media(self, message, *, max_bytes=None):
        """The bytes of a message's attachment, or None if they cannot be fetched.

        Takes the message rather than an identifier because Telegram file references expire —
        typically within the hour. The bytes can only be pulled through the live object this
        source produced, during the crawl that produced it, so an implementation that accepted
        a stored id could not honour the contract.
        """

    async def get_admin_user_ids(self, ref):
        """(user_id, username, display_name, role) tuples for the channel's operators.

        Returns an empty sequence when the list is hidden, which is the common case for
        broadcast channels — they almost always restrict it.
        """
        ...
