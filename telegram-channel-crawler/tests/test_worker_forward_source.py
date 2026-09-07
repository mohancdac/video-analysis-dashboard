"""Resolving the channel a message was forwarded from.

Exists because of a bug that was nearly shipped. When `fetch_history` moved to yielding
domain `RawMessage` values, `handle_forward_source` was still doing
`await msg.forward.get_chat()` — a Telethon API. A RawMessage has no `.forward`, so every
forward would have hit the bare `except`, printed "get_chat failed (AttributeError)", and
returned. The graph edge would still have been drawn, so the crawl would have looked healthy
while silently never resolving or queueing a single forwarded source channel again.

Forwards are the strongest relationship signal in the dataset, so that is a expensive thing
to lose quietly. These tests pin the path.
"""

import asyncio

import pytest

import worker
from crawler.domain.entities.message import RawMessage


class FakeChannel:
    """Stands in for a Telethon Channel. Real ones need a session to construct."""

    def __init__(self, channel_id=4242, username="babaodds", title="BABA ODDS Betting",
                 access_hash=987654321):
        self.id = channel_id
        self.username = username
        self.title = title
        self.access_hash = access_hash


class FakeForward:
    def __init__(self, chat=None, error=None):
        self._chat = chat
        self._error = error

    async def get_chat(self):
        if self._error:
            raise self._error
        return self._chat


class FakeTelethonMessage:
    """The live provider object a RawMessage carries on `provider_handle`."""

    def __init__(self, forward):
        self.forward = forward


class RecordingDb:
    def __init__(self, needs_fetch=True):
        self.calls = []
        self._needs_fetch = needs_fetch

    def channel_needs_fetch(self, conn, channel_id):
        self.calls.append(("channel_needs_fetch", channel_id))
        return self._needs_fetch

    def __getattr__(self, name):
        def record(*args, **kwargs):
            self.calls.append((name, *args[1:]))
            return 1
        return record

    def names(self):
        return [c[0] for c in self.calls]


@pytest.fixture
def wired(monkeypatch):
    """Isolate handle_forward_source from Postgres and Telethon's real types."""
    db = RecordingDb()
    monkeypatch.setattr(worker, "db", db)
    monkeypatch.setattr(worker, "Channel", FakeChannel)
    monkeypatch.setattr(worker, "Chat", FakeChannel)
    monkeypatch.setattr(worker.config, "ENFORCE_NICHE_FILTER", True)
    return db


def _message(forward):
    """A RawMessage as the rewired fetch_history loop produces it."""
    return RawMessage(message_id=1, text="fwd", forwarded_from_channel_id=4242,
                      provider_handle=FakeTelethonMessage(forward))


def _run(db, message, src_id=4242):
    asyncio.run(worker.handle_forward_source(object(), object(), message, src_id, 7))
    return db.names()


# ------------------------------------------------------------------ the actual bug
def test_the_source_is_resolved_through_provider_handle(wired):
    """The regression: a RawMessage has no `.forward`, so this must go via provider_handle."""
    names = _run(wired, _message(FakeForward(chat=FakeChannel())))
    assert "upsert_channel" in names, \
        "the forwarded source was not resolved — provider_handle is not being used"
    assert "upsert_channel_access" in names
    assert "create_task" in names


def test_the_resolved_source_is_queued_for_a_history_fetch(wired):
    _run(wired, _message(FakeForward(chat=FakeChannel())))
    task = next(c for c in wired.calls if c[0] == "create_task")
    assert task[1] == 4242
    assert task[2] == "FETCH_HISTORY"


def test_the_accounts_own_access_hash_is_stored_for_the_source(wired):
    """Stored per account: another account's hash for the same channel is unusable."""
    _run(wired, _message(FakeForward(chat=FakeChannel(access_hash=555))))
    access = next(c for c in wired.calls if c[0] == "upsert_channel_access")
    assert access[1] == 4242 and access[2] == 7 and access[3] == 555


# ------------------------------------------------------------------- niche filtering
def test_an_off_niche_source_is_recorded_but_not_queued(wired):
    """The forward edge is still worth having; the channel is not worth crawling."""
    off_niche = FakeChannel(title="Daily Recipes and Cooking Tips", username="recipes")
    names = _run(wired, _message(FakeForward(chat=off_niche)))
    assert "upsert_channel" in names
    assert "create_task" not in names
    assert "upsert_channel_access" not in names


def test_a_source_with_no_access_hash_falls_back_to_a_resolve_task(wired):
    names = _run(wired, _message(FakeForward(chat=FakeChannel(access_hash=None))))
    assert "create_resolve_task_if_new" in names
    assert "create_task" not in names


# --------------------------------------------------------------------- short circuits
def test_a_channel_already_being_fetched_is_not_re_resolved(wired, monkeypatch):
    """Avoids spending a resolve on something already queued."""
    db = RecordingDb(needs_fetch=False)
    monkeypatch.setattr(worker, "db", db)
    assert _run(db, _message(FakeForward(chat=FakeChannel()))) == ["channel_needs_fetch"]


def test_a_get_chat_failure_keeps_the_edge_and_moves_on(wired):
    """Best-effort by design: get_chat can flood or fail, and losing one source must not
    fail the whole channel's crawl."""
    names = _run(wired, _message(FakeForward(error=RuntimeError("flood"))))
    assert names == ["channel_needs_fetch"]


def test_a_non_channel_source_is_ignored(wired):
    """A forward can come from a user; only channels are crawlable."""
    class NotAChannel:
        id = 1

    names = _run(wired, _message(FakeForward(chat=NotAChannel())))
    assert names == ["channel_needs_fetch"]


def test_a_message_with_no_provider_handle_degrades_without_crashing(wired):
    """A RawMessage built by a test or a future non-Telethon source has no handle. That must
    lose the source resolution, not raise inside the crawl loop."""
    bare = RawMessage(message_id=1, text="fwd", forwarded_from_channel_id=4242)
    names = _run(wired, bare)
    assert names == ["channel_needs_fetch"]
