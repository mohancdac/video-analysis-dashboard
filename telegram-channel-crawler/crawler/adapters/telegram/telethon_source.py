"""MessageSource over Telethon. The only module that knows what MTProto is.

Everything MTProto-specific is contained here and translated: exceptions become domain
errors, Telethon `Message` objects become `RawMessage` values, and the per-account
`access_hash` dance stays behind the interface.

**The access_hash rule, which has bitten twice.** A channel's `access_hash` is issued per
account. Account A's hash for a channel is meaningless to account B — passing it raises
`ChannelInvalidError`, which reads like the channel is gone rather than like a permissions
mistake. So this class is constructed for one signed-in client and looks up only that
account's hash, and `channel_access` is queried scoped by `account_id`.

**Why the hash lookup is injected.** It lives in the `channel_access` table, which is
per-run. Rather than give this adapter a database connection and a run, it takes an
`access_hash_for(channel_id)` callable. That keeps a Telegram adapter from also being a
persistence adapter, and lets tests supply a dict.
"""

import asyncio

from telethon import errors
from telethon.tl.functions.channels import GetFullChannelRequest
from telethon.tl.types import (
    ChannelParticipantsAdmins,
    InputMessagesFilterDocument,
    InputMessagesFilterGif,
    InputMessagesFilterMusic,
    InputMessagesFilterPhotos,
    InputMessagesFilterPinned,
    InputMessagesFilterUrl,
    InputMessagesFilterVideo,
    InputMessagesFilterVoice,
    InputPeerChannel,
    PeerChannel,
)

from crawler.domain.entities.message import ChannelProfile, RawMessage
from crawler.domain.errors import (
    ChannelPrivate,
    FloodWait,
    PermanentCrawlError,
    RetryableCrawlError,
)
from crawler.domain.policy import fetch_window

#: The domain's media vocabulary, in Telegram's terms. This map is the reason
#: `fetch_window.py` can name a filter without importing Telethon, and it is the only place
#: the word `InputMessagesFilterDocument` appears outside Telethon itself.
#:
#: `MEDIA_FILES` is `InputMessagesFilterDocument` and not something APK-shaped, because
#: **Telegram does not declare APKs as APKs** — every one in this corpus arrives as
#: `application/octet-stream`. Asking for documents and sniffing the bytes afterwards is the
#: only path that works; see `domain/policy/media.py`.
_MEDIA_FILTERS = {
    fetch_window.MEDIA_PHOTOS: InputMessagesFilterPhotos,
    fetch_window.MEDIA_VIDEOS: InputMessagesFilterVideo,
    fetch_window.MEDIA_FILES: InputMessagesFilterDocument,
    fetch_window.MEDIA_LINKS: InputMessagesFilterUrl,
    fetch_window.MEDIA_VOICE: InputMessagesFilterVoice,
    fetch_window.MEDIA_MUSIC: InputMessagesFilterMusic,
    fetch_window.MEDIA_GIFS: InputMessagesFilterGif,
    fetch_window.MEDIA_PINNED: InputMessagesFilterPinned,
}


def telethon_kwargs(window):
    """A `FetchWindow` as keyword arguments for `client.iter_messages`.

    Everything Telegram itself can answer, and nothing else. `stop_date` is absent on purpose:
    the API takes one date offset per call and has no lower bound, so that half of a date range
    is applied by the caller while it reads. Keeping the split visible here is what stops
    somebody adding a `min_date=` that Telethon would silently ignore.

    Empty values are omitted rather than passed as None: Telethon's defaults for `max_id` and
    `min_id` are `0`, not `None`, and passing None reaches the request builder as a null where
    an int is expected.
    """
    if window is None:
        return {}
    kwargs = {}
    if window.oldest_first:
        kwargs["reverse"] = True
    if window.before_date is not None:
        kwargs["offset_date"] = window.before_date
    if window.after_id is not None:
        kwargs["min_id"] = window.after_id
    if window.before_id is not None:
        kwargs["max_id"] = window.before_id
    if window.search:
        kwargs["search"] = window.search
    media_filter = _MEDIA_FILTERS.get(window.media)
    if media_filter is not None:
        kwargs["filter"] = media_filter
    return kwargs


def _past_stop_date(message, window):
    """Whether this message is beyond the caller-side date bound, so the read may stop.

    Direction decides which way "beyond" points: reading newest first walks backwards, so a
    message *older* than the bound is past it; reading oldest first, a *newer* one is.

    A message with no date is never past the bound. Telegram always sends one, but a message
    that somehow lacks it must not end the read early — losing the rest of a channel's history
    is a much worse outcome than reading a few messages that will be discarded.
    """
    if window is None or window.stop_date is None:
        return False
    when = getattr(message, "date", None)
    if when is None:
        return False
    if when.tzinfo is None:
        when = when.replace(tzinfo=window.stop_date.tzinfo)
    return when > window.stop_date if window.oldest_first else when < window.stop_date


def collect_link_urls(message):
    """URLs hidden outside a message's visible text: buttons and disguised hyperlinks.

    On gambling channels almost every post carries buttons ("PLAY NOW" → a casino or bot
    link) and `text_url` entities whose visible label hides the target, so scanning
    `raw_text` alone loses invite links, redirect domains and bot referrals.

    Both accesses are defensive on purpose. `msg.buttons` is a Telethon *property* that can
    raise while building the markup for an unusual message, and entity types vary — a
    malformed button must not abort a whole channel's crawl.
    """
    urls = []
    try:
        for row in (message.buttons or ()):
            for button in row:
                url = getattr(button, "url", None)
                if url:
                    urls.append(url)
    except Exception:  # noqa: BLE001 - see the docstring
        pass
    for entity in (getattr(message, "entities", None) or ()):
        url = getattr(entity, "url", None)   # MessageEntityTextUrl carries the real target
        if url:
            urls.append(url)
    return urls


def describe_media(message):
    """(kind, size, mime, file_id, file_name) for whatever is attached — as Telegram declares it.

    `message.file` is Telethon's uniform view over photos and documents, and every access is
    defensive because it is a property that builds a wrapper and can raise on an unusual
    message. A crawl must not die because one attachment had a shape Telethon disliked.

    Nothing here is trusted for naming. See `domain/policy/media` — the format that decides a
    filename comes from the downloaded bytes, not from any of this. `file_name` is carried
    because it is the only pre-download signal that an attachment is an Android package
    (Telegram declares those `application/octet-stream`), and it is used for that decision
    alone.
    """
    if getattr(message, "media", None) is None:
        return "", None, "", None, ""

    kind = "photo" if getattr(message, "photo", None) is not None else "document"
    size = mime = file_id = None
    file_name = None
    try:
        handle = message.file
        if handle is not None:
            size = getattr(handle, "size", None)
            mime = getattr(handle, "mime_type", None)
            file_id = getattr(handle, "id", None)
            file_name = getattr(handle, "name", None)
    except Exception:  # noqa: BLE001 - see the docstring
        pass
    return kind, size, mime or "", file_id, file_name or ""


def to_raw_message(message):
    """A Telethon Message as a domain `RawMessage`."""
    forward = getattr(message, "fwd_from", None)
    from_id = getattr(forward, "from_id", None) if forward is not None else None
    source_channel = from_id.channel_id if isinstance(from_id, PeerChannel) else None
    media_kind, media_size, media_mime, media_file_id, media_file_name = describe_media(message)

    return RawMessage(
        message_id=message.id,
        date=getattr(message, "date", None),
        text=message.raw_text or "",
        link_urls=tuple(collect_link_urls(message)),
        has_media=getattr(message, "media", None) is not None,
        media_kind=media_kind,
        media_size=media_size,
        media_mime=media_mime,
        media_file_id=media_file_id,
        media_file_name=media_file_name,
        grouped_id=getattr(message, "grouped_id", None),
        forwarded_from_channel_id=source_channel,
        raw=message.to_dict(),
        # The live Telethon message. Needed to resolve a forward's source from the entity
        # Telegram already attached (avoiding an extra rate-limited resolve), and shortly to
        # download media before its file reference expires.
        provider_handle=message,
    )


class TelethonMessageSource:
    """One signed-in Telethon client, presented as a MessageSource.

    `access_hash_for` is a callable taking a channel id and returning this account's stored
    hash, or None to fall back to `client.get_entity`.

    `media_timeout` bounds one attachment transfer. It is an argument rather than read from
    `config` here because an adapter that reaches for global configuration cannot be tested
    against a stalled server without editing a file; the composition root supplies it.
    """

    #: Seconds one attachment may take. Generous: the ceiling is 100MB for an APK, and a
    #: desktop on a slow link legitimately needs minutes. It exists to bound a transfer that
    #: has stopped moving entirely, not to police a slow one.
    MEDIA_TIMEOUT = 180

    def __init__(self, client, access_hash_for=None, media_timeout=None):
        self._client = client
        self._access_hash_for = access_hash_for or (lambda channel_id: None)
        self._media_timeout = media_timeout or self.MEDIA_TIMEOUT

    # ------------------------------------------------------------------ resolution
    async def _peer(self, ref):
        """An input peer for `ref`, preferring this account's stored access_hash.

        Using the stored hash avoids a resolve call per fetch. Falling back to `get_entity`
        costs one call and is what happens the first time this account touches a channel.
        """
        access_hash = self._access_hash_for(ref.channel_id)
        if access_hash:
            return InputPeerChannel(ref.channel_id, access_hash)
        try:
            return await self._client.get_entity(ref.channel_id)
        except errors.FloodWaitError as exc:
            raise FloodWait(exc.seconds + 1) from exc
        except Exception as exc:
            raise PermanentCrawlError(
                f"Could not get an entity for {ref}: {exc}") from exc

    # ------------------------------------------------------------------- messages
    async def iter_messages(self, ref, limit, *, window=None):
        """Yield RawMessage objects, translating MTProto failures.

        Newest-first unless `window` says otherwise. The try/except wraps the whole iteration
        rather than each message because Telethon raises on the *network* call that fetches
        each batch, not on individual messages.

        The `stop_date` check `break`s rather than filtering: history arrives in date order in
        both directions, so the first message past the bound means every remaining one is too,
        and continuing would read to the end of the channel to discard all of it.
        """
        peer = await self._peer(ref)
        try:
            async for message in self._client.iter_messages(
                    peer, limit=limit, **telethon_kwargs(window)):
                if _past_stop_date(message, window):
                    break
                yield to_raw_message(message)
        except errors.FloodWaitError as exc:
            # +1 second: Telegram's figure is a floor, and coming back at exactly the
            # boundary has been observed to earn a second, longer wait.
            raise FloodWait(exc.seconds + 1) from exc
        except errors.ChannelPrivateError as exc:
            raise ChannelPrivate(
                f"{ref} cannot be read without joining it") from exc
        except (errors.ChannelInvalidError, errors.ChannelIdInvalidError) as exc:
            # Almost always a borrowed access_hash rather than a missing channel. Said
            # explicitly because the raw error reads like the channel is gone.
            raise PermanentCrawlError(
                f"{ref} is not addressable by this account — an access_hash is issued per "
                f"account and cannot be shared: {exc}") from exc
        except Exception as exc:
            raise RetryableCrawlError(
                f"Temporary failure reading {ref}: {exc}") from exc

    # ---------------------------------------------------------------------- media
    async def download_media(self, message, *, max_bytes=None):
        """The bytes of a message's attachment, or None.

        **Must be called during the crawl, from the live message.** Telegram file references
        expire — typically within the hour — so the handle on `provider_handle` is the only
        thing that can fetch these bytes, and nothing stored for later will work. This is the
        second of the two reasons `provider_handle` exists.

        Best-effort by design. A single unfetchable attachment is worth losing; a channel's
        whole history is not, so everything except a flood wait returns None and lets the
        crawl continue. A flood wait is re-raised because ignoring it and carrying on is how
        an account gets limited, and the caller already knows how to back off.

        **Bounded by `timeout`, and that bound is the whole reason this wrapper exists.**
        Telethon retries a stalled transfer internally and `download_media` has no deadline of
        its own, so a file server that accepts the connection and then goes quiet blocks this
        coroutine for ever. It is not hypothetical: it wedged three workers for as long as ten
        and a half hours each, and the failure is close to invisible — the process stays alive
        and `get_worker_status` keeps reporting `running: True`, the task stays CLAIMED so its
        channel cannot be re-queued, and the only evidence anywhere is that `progress.done`
        stops advancing. 621 `GetFileRequest` timeouts across the worker logs are the same
        server behaviour caught by Telethon's own per-request deadline; this catches the case
        where its retry loop hides them.

        A timeout is deliberately **not** swallowed into `None`. It leaves as
        `asyncio.TimeoutError`, the caller prints it against the message id and carries on
        with the next attachment, so a stalled file costs one line in the log rather than the
        rest of the channel.

        **The whole file is held in memory** (`file=bytes`), and `max_bytes` is checked only
        after the transfer — it is the fallback for a size Telegram declared wrongly or not at
        all, not the primary guard. `policy.media.should_download` rejects on the *declared*
        size first, which is what keeps the common case cheap. This mattered little at the
        25MB image ceiling and matters more since APKs raised it to 100MB: a worker can now
        hold that much for one attachment.
        """
        handle = getattr(message, "provider_handle", None) or message
        try:
            data = await asyncio.wait_for(
                self._client.download_media(handle, file=bytes),
                timeout=self._media_timeout)
        except errors.FloodWaitError as exc:
            raise FloodWait(exc.seconds + 1) from exc
        except asyncio.TimeoutError:
            # Out, not None. See the docstring: this is the failure that stops a worker dead,
            # and it has to be visible in the log rather than counted as an empty attachment.
            raise
        except Exception:  # noqa: BLE001 - see the docstring
            return None

        if data is None:
            return None
        if max_bytes is not None and len(data) > max_bytes:
            # Telegram's declared size was wrong or absent. Discard rather than store: the
            # ceiling exists to bound what one message can cost, and honouring it only when
            # the declaration was honest would make it decorative.
            return None
        return bytes(data)

    # -------------------------------------------------------------------- profile
    async def get_profile(self, ref):
        """The channel's own profile, or None when this account cannot see one.

        `GetFullChannel` is the ONLY source of member count and bio — neither is on the
        Channel object a resolve returns, which is why every channel had a null count and an
        empty description until this call was added. The bio also feeds the classifier, so
        its absence was quietly degrading risk scores.
        """
        peer = await self._peer(ref)
        try:
            full = await self._client(GetFullChannelRequest(channel=peer))
        except errors.FloodWaitError as exc:
            raise FloodWait(exc.seconds + 1) from exc
        except errors.ChannelPrivateError as exc:
            raise ChannelPrivate(f"{ref} cannot be read without joining it") from exc
        except Exception:
            # Many broadcast channels simply do not expose a full profile. Ordinary, not an
            # error — the caller records the attempt so it is not retried forever.
            return None

        chat = next((c for c in (getattr(full, "chats", None) or ())
                     if getattr(c, "id", None) == ref.channel_id), None)
        chat = chat or (full.chats[0] if getattr(full, "chats", None) else None)
        full_chat = getattr(full, "full_chat", None)

        return ChannelProfile(
            channel_id=ref.channel_id,
            title=getattr(chat, "title", "") or "",
            username=getattr(chat, "username", "") or "",
            description=getattr(full_chat, "about", "") or "",
            member_count=getattr(full_chat, "participants_count", None),
            is_broadcast=getattr(chat, "broadcast", None),
            restricted=bool(getattr(chat, "restricted", False)),
            restriction_reason=_restriction_reason(chat),
        )

    # --------------------------------------------------------------------- admins
    async def get_admin_user_ids(self, ref):
        """The channel's operators, or () when the list is hidden.

        Hidden is the normal case for public broadcast channels, so a failure here is
        returned as "none found" rather than raised — it is not worth failing a crawl over.
        """
        peer = await self._peer(ref)
        try:
            participants = await self._client.get_participants(
                peer, filter=ChannelParticipantsAdmins())
        except errors.FloodWaitError as exc:
            raise FloodWait(exc.seconds + 1) from exc
        except Exception:
            return ()

        admins = []
        for user in participants or ():
            name = " ".join(p for p in (getattr(user, "first_name", None),
                                        getattr(user, "last_name", None)) if p)
            admins.append((user.id, getattr(user, "username", None) or None, name or None,
                           "admin"))
        return tuple(admins)


def _restriction_reason(chat):
    """A readable reason a channel is restricted, or None.

    Telegram returns a list of per-platform reasons; the text is the useful part, and an
    operator wants to know *which* platform because a channel restricted only on iOS is
    still readable elsewhere.
    """
    reasons = getattr(chat, "restriction_reason", None) or ()
    parts = [f"{getattr(r, 'platform', '?')}: {getattr(r, 'text', '')}".strip()
             for r in reasons]
    return "; ".join(p for p in parts if p) or None
