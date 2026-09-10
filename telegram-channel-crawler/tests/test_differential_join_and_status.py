"""Recorded shapes of `join_channel` and `recheck_status`, the two remaining task handlers.

Both are branch tables where the paths write different sequences, and neither had a pin.
`join_channel` matters most: its failure branches are the ones that decide whether a channel
is retried, blocked or silently dropped, and three of them write nothing at all.

Recorded at the repository boundary — see `differential.recording_class`.

    UPDATE_GOLDEN=1 .venv/bin/pytest tests/test_differential_join_and_status.py
"""

import asyncio
import json
import os
from datetime import datetime, timezone

import pytest
from telethon import errors
from telethon.tl.types import Channel, ChannelForbidden

from crawler.presentation.cli import crawl_worker as worker
from crawler.adapters.persistence.postgres.resolution_repository import ResolutionRepository
from crawler.domain.policy import progress as progress_policy
from crawler.domain.errors import PermanentCrawlError, RetryableCrawlError
from tests.differential import CallLog, RecordingConn, recording_class

GOLDEN_DIR = os.path.join(os.path.dirname(__file__), "golden")
FROZEN_NOW = datetime(2026, 9, 9, 12, 0, tzinfo=timezone.utc)

#: A 16-character invite hash. Sixteen alphanumerics beginning with a letter, so the
#: structural guess reads it as an ordinary username — which is why the observation type is
#: always stated explicitly in these scenarios rather than left to be inferred.
INVITE = "IuLh62A9WFJkNzJl"


class Joined:
    """What a successful join answers with: the real chat, id and access_hash included.

    A **real** `telethon.tl.types.Channel`. It was a duck-typed stand-in, which worked only
    while `join_channel` tested `hasattr(chat, "access_hash")` — the gate is now on the type,
    because `ChannelForbidden` carries an access_hash too and the old test admitted it.
    """

    def __init__(self, *, channel_id=4242, username="mahadevbook", title="Mahadev Book",
                 access_hash=987654321, members=1200, broadcast=True):
        self.chats = [Channel(id=channel_id, title=title, photo=None, date=None,
                              username=username, access_hash=access_hash,
                              participants_count=members, broadcast=broadcast)]


class JoinedForbidden:
    """A join whose response carried a channel this account cannot read.

    `ChannelForbidden` has an `access_hash`, so the previous duck-typed gate accepted it and
    the caller wrote `capability='MEMBER'` and queued a read that could only fail.
    """

    def __init__(self, *, channel_id=4242, title="Mahadev Book"):
        self.chats = [ChannelForbidden(id=channel_id, access_hash=987654321, title=title,
                                       broadcast=True, megagroup=False)]


class NoChat:
    """A join that returned no chat at all — nothing can be recorded from it."""

    chats = []


class Client:
    """Callable for the join requests, and answers `get_entity` for the status check."""

    def __init__(self, answer):
        self._answer = answer

    async def __call__(self, request):
        if isinstance(self._answer, BaseException):
            raise self._answer
        return self._answer

    async def get_entity(self, target):
        if isinstance(self._answer, BaseException):
            raise self._answer
        return self._answer


# --------------------------------------------------------------------------- join_channel
#: (name, what Telegram answers, the task's channel_id, the recorded observation type)
JOIN_BRANCHES = [
    ("public_join", Joined(), 4242, "PUBLIC_USERNAME"),
    ("invite_join", Joined(), None, "PRIVATE_INVITE"),
    ("invite_join_private_chat", Joined(username=None), None, "PRIVATE_INVITE"),
    ("join_returned_no_chat", NoChat(), 4242, "PUBLIC_USERNAME"),
    ("join_returned_a_forbidden_channel", JoinedForbidden(), 4242, "PUBLIC_USERNAME"),
    ("already_a_participant", errors.UserAlreadyParticipantError(request=None), 4242,
     "PUBLIC_USERNAME"),
    ("already_a_participant_no_channel_id",
     errors.UserAlreadyParticipantError(request=None), None, "PRIVATE_INVITE"),
    ("blocked_with_channel_id", errors.ChannelPrivateError(request=None), 4242,
     "PUBLIC_USERNAME"),
    ("blocked_without_channel_id", errors.ChannelPrivateError(request=None), None,
     "PRIVATE_INVITE"),
]


def record_join(monkeypatch, answer, channel_id, observation_type):
    log = CallLog()
    report = progress_policy.report
    monkeypatch.setattr(progress_policy, "report",
                        lambda *a, **k: report(*a, **{**k, "now": FROZEN_NOW}))
    returns = {
        "ResolutionRepository.observation_type": lambda *a, **k: observation_type,
        "ResolutionRepository.task_params": lambda *a, **k: {"limit": 3000,
                                                             "requested_by": "asha"},
    }
    target = INVITE if observation_type == "PRIVATE_INVITE" else "mahadevbook"
    with recording_class(log, ResolutionRepository, returns=returns):
        asyncio.run(worker.join_channel(
            Client(answer), RecordingConn(log), 42, channel_id, target, 4))
    return log


@pytest.mark.parametrize("name,answer,channel_id,otype", JOIN_BRANCHES,
                         ids=[b[0] for b in JOIN_BRANCHES])
def test_each_join_branch_matches_its_golden(monkeypatch, name, answer, channel_id, otype):
    log = record_join(monkeypatch, answer, channel_id, otype)
    path = os.path.join(GOLDEN_DIR, f"join_channel.{name}.json")
    if os.environ.get("UPDATE_GOLDEN"):
        log.dump(path)
        return
    diff = log.diff(CallLog.load(path))
    assert not diff, f"join_channel/{name} changed:\n\n" + "\n".join(diff[:20])


def test_a_missing_target_is_refused_before_anything_is_written(monkeypatch):
    """The guard fires before the progress write, so a malformed task records nothing."""
    log = CallLog()
    with recording_class(log, ResolutionRepository):
        with pytest.raises(PermanentCrawlError):
            asyncio.run(worker.join_channel(Client(Joined()), RecordingConn(log), 42, 4242,
                                            None, 4))
    assert log.calls == [], f"a refused join wrote {log.names}"


def test_a_flood_wait_during_a_join_stays_retryable(monkeypatch):
    log = CallLog()
    report = progress_policy.report
    monkeypatch.setattr(progress_policy, "report",
                        lambda *a, **k: report(*a, **{**k, "now": FROZEN_NOW}))
    with recording_class(log, ResolutionRepository, returns={
            "ResolutionRepository.observation_type": lambda *a, **k: "PUBLIC_USERNAME"}):
        with pytest.raises(RetryableCrawlError) as caught:
            asyncio.run(worker.join_channel(
                Client(errors.FloodWaitError(request=None)), RecordingConn(log), 42, 4242,
                "mahadevbook", 4))
    assert caught.value.delay_seconds is not None


# ------------------------------------------------------------------------- recheck_status
def entity(*, restricted=False, text="banned in India"):
    reason = type("R", (), {"platform": "all", "reason": "law", "text": text})()
    return type("E", (), {"restricted": restricted,
                          "restriction_reason": [reason] if restricted else []})()


#: (name, what get_entity answers, the state the check should conclude)
STATUS_BRANCHES = [
    ("live", entity(), "live"),
    ("banned", entity(restricted=True), "banned"),
    ("gone_private", errors.ChannelPrivateError(request=None), "gone"),
    ("gone_username_free", errors.UsernameNotOccupiedError(request=None), "gone"),
    ("gone_username_invalid", errors.UsernameInvalidError(request=None), "gone"),
]


def record_status(answer):
    log = CallLog()
    with recording_class(log, ResolutionRepository):
        state = asyncio.run(worker.recheck_status(
            Client(answer), RecordingConn(log), 4242, "mahadevbook", 4))
    return log, state


@pytest.mark.parametrize("name,answer,expected", STATUS_BRANCHES,
                         ids=[b[0] for b in STATUS_BRANCHES])
def test_each_status_branch_matches_its_golden(name, answer, expected):
    log, state = record_status(answer)
    assert state == expected
    path = os.path.join(GOLDEN_DIR, f"recheck_status.{name}.json")
    if os.environ.get("UPDATE_GOLDEN"):
        log.dump(path)
        return
    diff = log.diff(CallLog.load(path))
    assert not diff, f"recheck_status/{name} changed:\n\n" + "\n".join(diff[:20])


def test_gone_is_never_recorded_as_banned():
    """The distinction the module exists to protect.

    Telegram saying there is nothing there is not Telegram saying anything was violated, and
    a report that called an empty username a takedown would assert something nobody
    established. Checked across all three "gone" errors, not just the obvious one.
    """
    for name, answer, expected in STATUS_BRANCHES:
        if expected != "gone":
            continue
        log, _state = record_status(answer)
        states = [c["args"][1] for c in log.calls
                  if c["call"] == "ResolutionRepository.record_status_check"]
        assert states == ["gone"], f"{name} recorded {states}"


def test_every_outcome_is_recorded_including_an_unchanged_one():
    """A check that found nothing changed is new information: it moves the clock forward."""
    for name, answer, _expected in STATUS_BRANCHES:
        log, _state = record_status(answer)
        assert "ResolutionRepository.record_status_check" in log.names, f"{name} recorded nothing"


#: Join branches that write **identical** database sequences. One pair, and it is honest:
#: a response carrying no chat and one carrying a channel this account cannot read both
#: complete the task having written nothing past the opening three calls. They differ only in
#: the line each prints. Declared rather than silently tolerated, so a future change that
#: splits or merges a group fails here.
EXPECTED_JOIN_GROUPS = [
    {"public_join"}, {"invite_join"}, {"invite_join_private_chat"},
    {"already_a_participant"}, {"already_a_participant_no_channel_id"},
    {"blocked_with_channel_id"}, {"blocked_without_channel_id"},
    {"join_returned_no_chat", "join_returned_a_forbidden_channel"},
]


def test_the_branches_partition_the_way_they_are_expected_to(monkeypatch):
    """Compared on arguments, not names. Two joins can call the same functions and differ
    only in the channel id they pass, which is exactly what must not be lost."""
    groups = {}
    for name, *args in JOIN_BRANCHES:
        recorded = json.dumps(record_join(monkeypatch, *args).calls, sort_keys=True)
        groups.setdefault(recorded, set()).add(name)
    found = sorted(groups.values(), key=lambda g: sorted(g))
    expected = sorted(EXPECTED_JOIN_GROUPS, key=lambda g: sorted(g))
    assert found == expected, (
        f"join branches no longer group as expected.\n"
        f"  expected: {expected}\n  got:      {found}")


def test_a_forbidden_channel_is_not_recorded_as_a_membership(monkeypatch):
    """The behaviour this slice deliberately changed.

    `ChannelForbidden` carries an `access_hash`, so the inline `hasattr(chat, "access_hash")`
    gate accepted it: the join wrote `capability='MEMBER'` for a channel the account is
    forbidden from and queued a FETCH_HISTORY that could only fail. The gate is now on the
    type. The tolerance the duck-typing appeared to buy was not real — the only other type it
    would have admitted, a basic `Chat`, has no `access_hash` and was rejected anyway.
    """
    log = record_join(monkeypatch, JoinedForbidden(), 4242, "PUBLIC_USERNAME")
    assert "ResolutionRepository.record_membership" not in log.names
    assert "ResolutionRepository.queue_task" not in log.names
    assert "ResolutionRepository.record_joined_channel" not in log.names


def test_a_real_join_is_still_recorded_in_full(monkeypatch):
    """The control for the test above: the gate must not have closed on the ordinary case."""
    log = record_join(monkeypatch, Joined(), 4242, "PUBLIC_USERNAME")
    for expected in ("ResolutionRepository.record_membership",
                     "ResolutionRepository.record_joined_channel",
                     "ResolutionRepository.queue_task"):
        assert expected in log.names, f"an ordinary join no longer records {expected}"
