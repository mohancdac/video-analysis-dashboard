"""A crawled message, and a channel's own profile, as plain values.

Sits between Telethon and everything downstream. A `RawMessage` carries what the pipeline
actually uses — no Telethon object, so extraction, classification and (shortly) OCR can be
exercised on hand-built inputs instead of a mocked MTProto client.

**Why `text_for_extraction` is separate from `text`.** On gambling channels nearly every
message carries inline-keyboard buttons ("PLAY NOW" → a casino or bot link) and disguised
`text_url` hyperlinks. Those URLs are invisible in `raw_text`, so scanning it alone loses
invite links, redirect domains and bot referrals. But the *visible* text is what gets stored
and searched as evidence — an analyst looking at a message should see what the channel
posted, not a version with hidden URLs appended. So the two are kept apart deliberately:
`text` is stored, `text_for_extraction` is scanned.

**Why `grouped_id` is here.** Telegram albums attach the caption to only ONE message of the
group; its siblings arrive with empty text. Anything counting "messages with text" has to
know about that or it will report a channel as image-only when it is not.
"""

from dataclasses import dataclass, field
from datetime import datetime


@dataclass(frozen=True)
class RawMessage:
    """One message as the pipeline sees it."""

    message_id: int
    date: datetime = None
    text: str = ""
    #: URLs found in buttons and disguised hyperlinks — invisible in `text`.
    link_urls: tuple = ()
    has_media: bool = False
    #: What Telegram *says* is attached: "photo", "document", or "" for nothing.
    #:
    #: These three fields are Telegram's own metadata and are **declared, not verified**. They
    #: are good enough to decide whether a download is worth the bandwidth, and are never used
    #: to name a file or pick a path — the format is sniffed from the downloaded bytes by
    #: `domain/policy/media.sniff_format`. A channel can claim `image/png` for anything at all;
    #: it cannot make the magic bytes lie.
    media_kind: str = ""
    #: Declared size in bytes, or None when Telegram did not say.
    media_size: int = None
    #: Declared MIME type, or "". Photos carry none — Telegram sends them as a distinct type.
    media_mime: str = ""
    #: Declared filename, or "". The **only** signal that an attachment is an Android package
    #: before it is downloaded: Telegram sends APKs as `application/octet-stream`, so
    #: `media_mime` cannot identify them. Written by the channel and treated accordingly —
    #: it may decide whether to spend bandwidth, never what the stored file is called.
    media_file_name: str = ""
    #: Telegram's own id for the attached file, stable across reposts of the *same upload*.
    #: A cheap way to skip re-downloading a creative already seen; the content hash remains
    #: the truth, this only avoids paying for the bytes to discover it.
    media_file_id: int = None
    #: Album id: siblings share it, and only one of them carries the caption.
    grouped_id: int = None
    #: channel_id of the original poster when this is a forward, else None.
    forwarded_from_channel_id: int = None
    #: The Telethon dict, kept verbatim for the raw_messages archive.
    raw: dict = field(default_factory=dict, compare=False, repr=False)

    #: Opaque, adapter-owned handle to the live provider object. **Never inspected here.**
    #:
    #: A deliberate escape hatch, and worth being upfront about rather than pretending the
    #: value object is pure. Two operations genuinely need the live object and cannot work
    #: from copied data:
    #:
    #:   - resolving a forward's source channel, which reads an entity Telegram already
    #:     attached to the message. Going back through `get_entity(channel_id)` instead
    #:     would cost an extra rate-limited resolve per forwarded channel, and would fail
    #:     for sources this account cannot address directly.
    #:   - downloading media, because Telegram's file references expire. OCR has to fetch
    #:     during the crawl, from this handle, not from anything stored for later.
    #:
    #: Excluded from equality and repr so it cannot affect comparisons or leak into logs.
    #: Domain code must treat it as None; only the adapter that created it may use it.
    provider_handle: object = field(default=None, compare=False, repr=False)

    @property
    def text_for_extraction(self):
        """Visible text plus any hidden URLs, for IOC and reference extraction only.

        Never store this as evidence — see the module docstring.
        """
        if not self.link_urls:
            return self.text or ""
        return "\n".join([self.text or "", *self.link_urls])

    @property
    def is_forward(self):
        return self.forwarded_from_channel_id is not None

    @property
    def in_album(self):
        return self.grouped_id is not None

    @property
    def has_text(self):
        return bool((self.text or "").strip())


@dataclass(frozen=True)
class ChannelProfile:
    """A channel's own description of itself, from GetFullChannel.

    `participants_count` and `about` exist nowhere else — neither is on the Channel object a
    resolve returns, which is why every channel had a null member count and an empty bio
    until GetFullChannel started being called. The bio matters twice over: it also feeds the
    classifier, so its absence was silently degrading every risk score.
    """

    channel_id: int
    title: str = ""
    username: str = ""
    description: str = ""
    member_count: int = None
    is_broadcast: bool = None
    restricted: bool = False
    restriction_reason: str = None
