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
from telethon.tl.types import Channel

from crawler.presentation.cli import crawl_worker as worker
from crawler.adapters.persistence.postgres.crawl_history_repository import CrawlHistoryRepository
from crawler.domain.entities.message import RawMessage
from tests.differential import install_over


def FakeChannel(channel_id=4242, username="babaodds", title="BABA ODDS Betting",
                access_hash=987654321):
    """A **real** Telethon Channel — they construct fine from keywords, no session needed.

    Was a stand-in class, which worked only while `handle_forward_source` did the
    `isinstance` check itself and the test could substitute `worker.Channel`. The check moved
    to `classify_resolution` in the adapter, where the types are the real ones and cannot be
    swapped — so a duck-typed fake is now rejected and every scenario collapses to the same
    early return.
    """
    return Channel(id=channel_id, title=title, photo=None, date=None, broadcast=True,
                   username=username, access_hash=access_hash,
                   restricted=False, restriction_reason=[])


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

    def channel_needs_fetch(self, channel_id):
        self.calls.append(("channel_needs_fetch", channel_id))
        return self._needs_fetch

    def __getattr__(self, name):
        def record(*args, **kwargs):
            # `args[0]` is the repository instance: `__getattr__` returns a plain function,
            # which *is* a descriptor, so installing it on the class binds it. A named method
            # on this recorder is a bound method and gets no instance — hence the difference.
            self.calls.append((name, *args[1:]))
            return 1
        return record

    def names(self):
        return [c[0] for c in self.calls]


def _stub_judge(title, description=None):
    """Stands in for the LLM name gate. A unit test must not dial the model.

    **Without this the suite calls out to the network.** `ENFORCE_NICHE_FILTER` below puts
    `name_gate.matches_niche` on the path, which posts to `NAME_GATE_URL` -- a LAN host in
    `.env`. With the model box reachable the call merely made the test slow; with it off the
    network each one burns `NAME_GATE_TIMEOUT` x `NAME_GATE_ATTEMPTS`, about 140 seconds, and
    the whole suite times out. What is under test here is the forward path, not the model.
    """
    lowered = (title or "").lower()
    return any(word in lowered for word in ("bet", "odds", "casino", "satta"))


@pytest.fixture
def wired(monkeypatch):
    """Isolate handle_forward_source from Postgres, Telethon's real types and the model."""
    db = RecordingDb()
    # Installed over the repository the forward path reaches the database through.
    install_over(monkeypatch, CrawlHistoryRepository, db)
    monkeypatch.setattr(worker.config, "ENFORCE_NICHE_FILTER", True)
    monkeypatch.setattr(worker.name_gate, "matches_niche", _stub_judge)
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
    assert "record_forwarded_channel" in names, \
        "the forwarded source was not resolved — provider_handle is not being used"
    assert "record_readable_access" in names
    assert "queue_fetch" in names


def test_the_resolved_source_is_queued_for_a_history_fetch(wired):
    _run(wired, _message(FakeForward(chat=FakeChannel())))
    # `queue_fetch(channel_id)` carries the task type in its name now, so there is no third
    # argument to check — the method IS the assertion that a history fetch was queued.
    task = next(c for c in wired.calls if c[0] == "queue_fetch")
    assert task[1] == 4242


def test_the_accounts_own_access_hash_is_stored_for_the_source(wired):
    """Stored per account: another account's hash for the same channel is unusable."""
    _run(wired, _message(FakeForward(chat=FakeChannel(access_hash=555))))
    access = next(c for c in wired.calls if c[0] == "record_readable_access")
    assert access[1] == 4242 and access[2] == 7 and access[3] == 555


# ------------------------------------------------------------------- niche filtering
def test_an_off_niche_source_is_recorded_but_not_queued(wired):
    """The forward edge is still worth having; the channel is not worth crawling."""
    off_niche = FakeChannel(title="Daily Recipes and Cooking Tips", username="recipes")
    names = _run(wired, _message(FakeForward(chat=off_niche)))
    assert "record_forwarded_channel" in names
    assert "queue_fetch" not in names
    assert "record_readable_access" not in names


def test_a_source_with_no_access_hash_falls_back_to_a_resolve_task(wired):
    names = _run(wired, _message(FakeForward(chat=FakeChannel(access_hash=None))))
    assert "queue_resolve" in names
    assert "queue_fetch" not in names


# --------------------------------------------------------------------- short circuits
def test_a_channel_already_being_fetched_is_not_re_resolved(wired, monkeypatch):
    """Avoids spending a resolve on something already queued."""
    db = RecordingDb(needs_fetch=False)
    install_over(monkeypatch, CrawlHistoryRepository, db)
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
