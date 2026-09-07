"""The Telethon boundary.

Two things matter here and nothing else does:

1. **No MTProto exception escapes.** If `FloodWaitError` reaches a use case, that use case
   has Telethon in its dependency graph and so does everything downstream. Every path is
   asserted to raise a domain error instead.
2. **A Telethon Message becomes a RawMessage faithfully** — including the parts that are easy
   to lose: URLs hidden in buttons and disguised hyperlinks, the album id, and the forward
   source.

Uses hand-built stand-ins rather than real Telethon objects. Constructing genuine MTProto
types needs a session and a connection, and what is under test is this module's translation,
not Telethon's constructors.
"""

import asyncio
from datetime import datetime

import pytest
from telethon import errors
from telethon.tl.types import PeerChannel

from crawler.adapters.telegram.telethon_source import (
    TelethonMessageSource,
    collect_link_urls,
    to_raw_message,
)
from crawler.domain.errors import (
    ChannelPrivate,
    FloodWait,
    PermanentCrawlError,
    RetryableCrawlError,
)
from crawler.domain.ports.message_source import ChannelRef, MessageSource

REF = ChannelRef(channel_id=1899364938, username="agnesodds1")


# ------------------------------------------------------------------- stand-in types
class FakeButton:
    def __init__(self, url=None):
        self.url = url


class FakeEntity:
    def __init__(self, url=None):
        self.url = url


class FakeMessage:
    def __init__(self, message_id=1, text="", buttons=None, entities=None, media=None,
                 grouped_id=None, fwd_from=None, date=None):
        self.id = message_id
        self.raw_text = text
        self._buttons = buttons
        self.entities = entities or []
        self.media = media
        self.grouped_id = grouped_id
        self.fwd_from = fwd_from
        self.date = date or datetime(2026, 7, 30, 12, 0)

    @property
    def buttons(self):
        return self._buttons

    def to_dict(self):
        return {"_": "Message", "id": self.id, "message": self.raw_text}


class ExplodingButtons(FakeMessage):
    """`msg.buttons` is a Telethon property that can raise while building markup."""

    @property
    def buttons(self):
        raise RuntimeError("could not build the reply markup")


class FakeFwd:
    def __init__(self, channel_id):
        self.from_id = PeerChannel(channel_id) if channel_id else None


class FakeClient:
    """Minimal async client. `messages` may be a list or an exception to raise."""

    def __init__(self, messages=None, entity=None, entity_error=None):
        self.messages = messages if messages is not None else []
        self._entity = entity or object()
        self._entity_error = entity_error
        self.iter_calls = []

    async def get_entity(self, channel_id):
        if self._entity_error:
            raise self._entity_error
        return self._entity

    def iter_messages(self, peer, limit=None):
        self.iter_calls.append((peer, limit))
        outer = self

        class _Iter:
            def __aiter__(self):
                return self

            def __init__(self):
                self._items = list(outer.messages) if not isinstance(
                    outer.messages, Exception) else []
                self._raise = outer.messages if isinstance(
                    outer.messages, Exception) else None
                self._i = 0

            async def __anext__(self):
                if self._raise is not None:
                    raise self._raise
                if self._i >= len(self._items):
                    raise StopAsyncIteration
                item = self._items[self._i]
                self._i += 1
                return item

        return _Iter()


async def _collect(source, ref=REF, limit=10):
    return [m async for m in source.iter_messages(ref, limit)]


def _run(coro):
    return asyncio.run(coro)


# --------------------------------------------------------------- the port contract
def test_the_adapter_satisfies_the_port():
    assert isinstance(TelethonMessageSource(FakeClient()), MessageSource)


# ------------------------------------------------------------------- error mapping
def test_a_flood_wait_becomes_a_domain_flood_wait_carrying_telegrams_delay():
    """Retrying sooner than Telegram dictated is how an account goes from limited to banned."""
    client = FakeClient(messages=errors.FloodWaitError(request=None))
    client.messages.seconds = 600
    source = TelethonMessageSource(client, lambda cid: 12345)
    with pytest.raises(FloodWait) as exc:
        _run(_collect(source))
    # +1 on purpose: returning at exactly the boundary has earned a second, longer wait.
    assert exc.value.delay_seconds == 601
    assert exc.value.seconds == 601


def test_a_private_channel_becomes_channel_private_not_a_generic_failure():
    """The response is specific — queue a JOIN task — so the type has to be distinguishable."""
    client = FakeClient(messages=errors.ChannelPrivateError(request=None))
    source = TelethonMessageSource(client, lambda cid: 12345)
    with pytest.raises(ChannelPrivate):
        _run(_collect(source))


def test_a_borrowed_access_hash_is_reported_as_what_it_actually_is():
    """ChannelInvalidError reads like the channel is gone. It almost always means the hash
    came from another account — a per-account value that cannot be shared."""
    client = FakeClient(messages=errors.ChannelInvalidError(request=None))
    source = TelethonMessageSource(client, lambda cid: 999)
    with pytest.raises(PermanentCrawlError, match="issued per account"):
        _run(_collect(source))


def test_an_unknown_failure_is_retryable_rather_than_permanent():
    """Defaulting an unrecognised error to permanent would silently abandon channels."""
    client = FakeClient(messages=OSError("connection reset"))
    source = TelethonMessageSource(client, lambda cid: 12345)
    with pytest.raises(RetryableCrawlError):
        _run(_collect(source))


def test_a_failure_resolving_the_entity_is_permanent():
    client = FakeClient(entity_error=ValueError("no such channel"))
    source = TelethonMessageSource(client)          # no stored hash -> get_entity path
    with pytest.raises(PermanentCrawlError):
        _run(_collect(source))


def test_a_flood_wait_while_resolving_is_still_a_flood_wait():
    err = errors.FloodWaitError(request=None)
    err.seconds = 30
    source = TelethonMessageSource(FakeClient(entity_error=err))
    with pytest.raises(FloodWait) as exc:
        _run(_collect(source))
    assert exc.value.delay_seconds == 31


@pytest.mark.parametrize("raised", [
    errors.FloodWaitError(request=None),
    errors.ChannelPrivateError(request=None),
    errors.ChannelInvalidError(request=None),
    OSError("boom"),
    ValueError("boom"),
])
def test_no_telethon_exception_ever_escapes(raised):
    """The whole point of the boundary."""
    if isinstance(raised, errors.FloodWaitError):
        raised.seconds = 5
    client = FakeClient(messages=raised)
    source = TelethonMessageSource(client, lambda cid: 12345)
    try:
        _run(_collect(source))
    except Exception as exc:
        assert not isinstance(exc, errors.RPCError), \
            f"{type(exc).__name__} leaked out of the adapter"
        assert exc.__class__.__module__.startswith("crawler.domain"), \
            f"{type(exc).__name__} is not a domain error"
    else:
        pytest.fail("expected an error")


# ----------------------------------------------------------------- access_hash use
def test_a_stored_access_hash_avoids_a_resolve_call():
    """One fewer API call per fetch, on the most rate-limited surface there is."""
    client = FakeClient(messages=[FakeMessage(1, "hi")])
    calls = []

    def _entity(cid):
        calls.append(cid)
        raise AssertionError("get_entity should not have been called")

    client.get_entity = _entity
    source = TelethonMessageSource(client, lambda cid: 555)
    messages = _run(_collect(source))
    assert len(messages) == 1
    assert calls == []
    peer, limit = client.iter_calls[0]
    assert (peer.channel_id, peer.access_hash) == (REF.channel_id, 555)
    assert limit == 10


def test_no_stored_hash_falls_back_to_resolving():
    sentinel = object()
    client = FakeClient(messages=[FakeMessage(1, "hi")], entity=sentinel)
    source = TelethonMessageSource(client)
    _run(_collect(source))
    assert client.iter_calls[0][0] is sentinel


# ------------------------------------------------------------------- message mapping
def test_visible_text_and_hidden_urls_are_kept_apart():
    """The visible text is stored as evidence; the enriched form is only scanned. Storing the
    enriched version would show an analyst a message the channel never posted."""
    message = FakeMessage(7, "Join now", buttons=[[FakeButton("https://casino.example")]],
                          entities=[FakeEntity("https://t.me/+AbCdEf")])
    raw = to_raw_message(message)
    assert raw.text == "Join now"
    assert "casino.example" not in raw.text
    assert "casino.example" in raw.text_for_extraction
    assert "t.me/+AbCdEf" in raw.text_for_extraction


def test_button_urls_and_text_url_entities_are_both_collected():
    message = FakeMessage(buttons=[[FakeButton("https://a.example"), FakeButton(None)],
                                   [FakeButton("https://b.example")]],
                          entities=[FakeEntity("https://c.example"), FakeEntity(None)])
    assert collect_link_urls(message) == ["https://a.example", "https://b.example",
                                          "https://c.example"]


def test_a_message_whose_buttons_raise_does_not_abort_the_crawl():
    """msg.buttons is a property that builds markup and can throw on an odd message. One bad
    button must not cost the rest of the channel."""
    message = ExplodingButtons(3, "text", entities=[FakeEntity("https://kept.example")])
    assert collect_link_urls(message) == ["https://kept.example"]
    assert to_raw_message(message).text == "text"


def test_the_album_id_survives():
    """Telegram attaches an album's caption to one message only; its siblings arrive empty.
    Anything counting messages-with-text has to know, or it reports a channel as image-only."""
    assert to_raw_message(FakeMessage(1, "", grouped_id=99)).grouped_id == 99
    assert to_raw_message(FakeMessage(1, "", grouped_id=99)).in_album
    assert not to_raw_message(FakeMessage(1, "text")).in_album


def test_a_forward_source_is_read_off_the_header_without_an_api_call():
    raw = to_raw_message(FakeMessage(1, "fwd", fwd_from=FakeFwd(4242)))
    assert raw.forwarded_from_channel_id == 4242
    assert raw.is_forward


def test_a_forward_from_a_user_is_not_treated_as_a_channel():
    """fwd_from.from_id is a PeerUser for a person; only PeerChannel names a channel."""
    assert to_raw_message(FakeMessage(1, "fwd", fwd_from=FakeFwd(None))).is_forward is False


def test_media_presence_and_text_emptiness_are_independent():
    """An image-only post has media and no text — exactly the case OCR exists for."""
    raw = to_raw_message(FakeMessage(1, "", media=object()))
    assert raw.has_media and not raw.has_text


def test_the_verbatim_telethon_dict_is_preserved_for_the_archive():
    raw = to_raw_message(FakeMessage(12, "hello"))
    assert raw.raw["id"] == 12 and raw.raw["message"] == "hello"


def test_a_message_with_no_hidden_urls_extracts_its_plain_text_unchanged():
    raw = to_raw_message(FakeMessage(1, "plain text"))
    assert raw.text_for_extraction == "plain text"


def test_messages_are_yielded_in_order_and_all_of_them():
    client = FakeClient(messages=[FakeMessage(i, f"m{i}") for i in range(5)])
    source = TelethonMessageSource(client, lambda cid: 1)
    assert [m.message_id for m in _run(_collect(source))] == [0, 1, 2, 3, 4]


def test_an_empty_channel_yields_nothing_without_erroring():
    source = TelethonMessageSource(FakeClient(messages=[]), lambda cid: 1)
    assert _run(_collect(source)) == []
