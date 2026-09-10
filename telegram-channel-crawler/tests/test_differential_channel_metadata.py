"""Recorded shapes of `fetch_channel_full` and `fetch_channel_admins`.

The last two Telegram calls left in `worker.py`. Both are best-effort enrichment — a bio and
an admin list are bonus signals, never a reason to fail a crawl — which is exactly why their
failure handling is worth pinning: everything here is designed to be swallowed, so a mistake
is silent by construction.

    UPDATE_GOLDEN=1 .venv/bin/pytest tests/test_differential_channel_metadata.py
"""

import asyncio
import os

import pytest
from telethon import errors
from telethon.tl.types import ChannelParticipantCreator

from crawler.presentation.cli import crawl_worker as worker
from crawler.adapters.persistence.postgres.crawl_history_repository import CrawlHistoryRepository
from tests.differential import CallLog, RecordingConn, recording_class

GOLDEN_DIR = os.path.join(os.path.dirname(__file__), "golden")


class Full:
    def __init__(self, about="India's #1 book", members=1200):
        self.full_chat = type("FC", (), {"about": about, "participants_count": members})()


class Client:
    """Answers both calls. `answer` may be an exception to raise."""

    def __init__(self, answer):
        self._answer = answer

    async def __call__(self, request):
        if isinstance(self._answer, BaseException):
            raise self._answer
        return self._answer

    async def get_participants(self, entity, filter=None):
        if isinstance(self._answer, BaseException):
            raise self._answer
        return self._answer


def admin(user_id, *, username="boss", first="Ravi", last="K", creator=False):
    user = type("U", (), {})()
    user.id, user.username, user.first_name, user.last_name = user_id, username, first, last
    user.participant = (ChannelParticipantCreator(user_id=user_id, admin_rights=None)
                        if creator else object())
    return user


# ------------------------------------------------------------------------ fetch_channel_full
FULL_BRANCHES = [
    ("learned_a_bio", Full(), False),
    ("no_bio_but_a_member_count", Full(about="  "), False),
    ("already_fetched_costs_nothing", Full(), True),
    ("not_available", errors.ChannelPrivateError(request=None), False),
]


def record_full(answer, already):
    log = CallLog()
    with recording_class(log, CrawlHistoryRepository):
        about = asyncio.run(worker.fetch_channel_full(
            Client(answer), RecordingConn(log), object(), 555, already))
    return log, about


@pytest.mark.parametrize("name,answer,already", FULL_BRANCHES,
                         ids=[b[0] for b in FULL_BRANCHES])
def test_each_full_branch_matches_its_golden(name, answer, already):
    log, _about = record_full(answer, already)
    path = os.path.join(GOLDEN_DIR, f"channel_full.{name}.json")
    if os.environ.get("UPDATE_GOLDEN"):
        log.dump(path)
        return
    diff = log.diff(CallLog.load(path))
    assert not diff, f"fetch_channel_full/{name} changed:\n\n" + "\n".join(diff[:20])


def test_an_already_fetched_channel_makes_no_call_at_all():
    """Keyed on `full_fetched_at`, not on the values: a channel legitimately having no bio
    must not look pending forever and be re-requested on every crawl."""
    log, about = record_full(Full(), True)
    assert about is None
    assert log.calls == [], log.names


def test_a_flood_wait_leaves_as_a_retryable_crawl_error():
    """The behaviour this slice fixed.

    The docstring said "let fetch_history's handler turn this into a retryable backoff", and
    there was no such handler: it re-raised Telethon's own `FloodWaitError`, which is not a
    `RetryableCrawlError`, so it fell through `run_crawl_pass`'s catch-all. The task was
    retried, but the account's budget was never told and the pass never backed off — the two
    things a flood wait exists to trigger.
    """
    from crawler.domain.errors import RetryableCrawlError

    log = CallLog()
    with recording_class(log, CrawlHistoryRepository):
        with pytest.raises(RetryableCrawlError) as caught:
            asyncio.run(worker.fetch_channel_full(
                Client(errors.FloodWaitError(request=None)), RecordingConn(log),
                object(), 555, False))
    assert caught.value.delay_seconds is not None
    assert log.calls == [], "a flood wait must not write anything"


# ---------------------------------------------------------------------- fetch_channel_admins
ADMIN_BRANCHES = [
    ("creator_and_admins", [admin(1, creator=True), admin(2, username=None, last=None)]),
    ("empty_list", []),
    ("list_is_hidden", errors.ChatAdminRequiredError(request=None)),
]


def record_admins(answer):
    log = CallLog()
    with recording_class(log, CrawlHistoryRepository):
        asyncio.run(worker.fetch_channel_admins(
            Client(answer), RecordingConn(log), object(), 555))
    return log


@pytest.mark.parametrize("name,answer", ADMIN_BRANCHES, ids=[b[0] for b in ADMIN_BRANCHES])
def test_each_admin_branch_matches_its_golden(name, answer):
    log = record_admins(answer)
    path = os.path.join(GOLDEN_DIR, f"channel_admins.{name}.json")
    if os.environ.get("UPDATE_GOLDEN"):
        log.dump(path)
        return
    diff = log.diff(CallLog.load(path))
    assert not diff, f"fetch_channel_admins/{name} changed:\n\n" + "\n".join(diff[:20])


def test_the_creator_is_recorded_as_a_creator():
    """Owner and admin are different claims, and the role column is the only place it shows."""
    log = record_admins([admin(1, creator=True), admin(2)])
    roles = [c["args"][-1] for c in log.calls
             if c["call"] == "CrawlHistoryRepository.record_channel_admin"]
    assert roles == ["creator", "admin"], roles


def test_a_hidden_admin_list_writes_nothing_and_does_not_raise():
    """The normal case for a public broadcast channel, not an error worth failing a crawl."""
    assert record_admins(errors.ChatAdminRequiredError(request=None)).calls == []
