"""The recorded shape of every `resolve_entity` branch, pinned to a golden file.

The companion to `test_differential_fetch_history.py`, and the second half of the instrument
Stage 2 needs: `resolve_entity` is 156 lines and 22 database calls, the largest thing moving
into `crawler.application` after the fetch loop, and it had no pin at all.

**Six goldens, not one.** The function is a branch table, and the branches write completely
different sequences — an already-joined invite records five calls, a skipped one records
three, a public channel records eight. A single scenario would pin one column of that table
and leave the extraction free to break the other five silently. Each branch is recorded
separately and named for the outcome it represents.

Recorded at the repository boundary — see `differential.recording_class`.

Regenerate deliberately:

    UPDATE_GOLDEN=1 .venv/bin/pytest tests/test_differential_resolve_entity.py
"""

import asyncio
import json
import os
from datetime import datetime, timezone

import pytest
from telethon.tl.types import Channel, User

from crawler.adapters.llm import name_gate
from crawler.presentation.cli import crawl_worker as worker
from crawler.adapters.persistence.postgres.resolution_repository import ResolutionRepository
from crawler.domain.policy import progress as progress_policy
from tests.differential import CallLog, RecordingConn, recording_class

GOLDEN_DIR = os.path.join(os.path.dirname(__file__), "golden")
FROZEN_NOW = datetime(2026, 9, 9, 12, 0, tzinfo=timezone.utc)


# ------------------------------------------------------------------ what Telegram answers
def channel(channel_id=555, *, title="Mahadev Book", broadcast=True, restriction=None):
    return Channel(id=channel_id, title=title, photo=None, date=None, broadcast=broadcast,
                   access_hash=987654321, username="mahadevbook",
                   restricted=bool(restriction), restriction_reason=restriction or [])


def user(user_id=42, *, bot=False):
    return User(id=user_id, bot=bot, username="somebot" if bot else "someperson")


class Invite:
    """`ChatInvite` — not a member yet. Telegram sends no channel id on this path."""

    def __init__(self, *, title="VIP Betting Tips", about="daily odds", request_needed=False):
        self.title, self.about, self.request_needed = title, about, request_needed


class InviteAlready:
    """`ChatInviteAlready` — already a member. Carries ONLY `.chat`."""

    def __init__(self, chat):
        self.chat = chat


class AlreadyChat:
    def __init__(self):
        self.id, self.title, self.about = 777, "Private Book", "members only"
        self.participants_count, self.broadcast, self.access_hash = 1200, True, 555444333


class FakeClient:
    """Callable for `CheckChatInviteRequest`, and answers `get_entity`.

    `answer` is either a value or an exception instance to raise, so a branch that depends on
    Telegram refusing can be stated the same way as one that depends on it agreeing.
    """

    def __init__(self, answer):
        self._answer = answer

    async def __call__(self, request):
        if isinstance(self._answer, BaseException):
            raise self._answer
        return self._answer

    async def get_entity(self, identifier):
        if isinstance(self._answer, BaseException):
            raise self._answer
        return self._answer


# --------------------------------------------------------------------------- the scenarios
#: (name, target, what Telegram answers, observation type, whether the name gate agrees)
#:
#: The observation type is what `resolve_is_invite` reads, and it is stated explicitly rather
#: than left to `structural_is_invite` — a 16-character invite hash is sixteen alphanumerics
#: beginning with a letter, so the structural guess reads it as an ordinary username. That is
#: the exact failure CLAUDE.md records as having killed a live analyst request.
BRANCHES = [
    ("invite_already_member", "IuLh62A9WFJkNzJl", InviteAlready(AlreadyChat()),
     "PRIVATE_INVITE", True),
    ("invite_join_queued", "IuLh62A9WFJkNzJl", Invite(),
     "PRIVATE_INVITE", True),
    ("invite_skipped_off_niche", "IuLh62A9WFJkNzJl", Invite(title="Cat Pictures"),
     "PRIVATE_INVITE", False),
    ("invite_skipped_request_needed", "IuLh62A9WFJkNzJl", Invite(request_needed=True),
     "PRIVATE_INVITE", True),
    ("public_channel", "mahadevbook", channel(), "PUBLIC_USERNAME", True),
    ("public_channel_restricted", "mahadevbook",
     channel(restriction=[type("R", (), {"platform": "all", "text": "banned in India"})()]),
     "PUBLIC_USERNAME", True),
    ("public_bot", "rummypayoutbot", user(bot=True), "PUBLIC_USERNAME", True),
    ("public_user", "someperson", user(bot=False), "PUBLIC_USERNAME", True),
]


def record_branch(monkeypatch, target, answer, observation_type, niche):
    log = CallLog()

    report = progress_policy.report
    monkeypatch.setattr(progress_policy, "report",
                        lambda *a, **k: report(*a, **{**k, "now": FROZEN_NOW}))
    # The name gate is a network call to LM Studio. Its *verdict* is the input to this branch,
    # so it is stated by the scenario rather than fetched.
    monkeypatch.setattr(name_gate, "matches_niche", lambda title, description: niche)
    # SeedRegistry is not one of the recorded repositories, so it would not appear. Faked and
    # recorded explicitly, to keep its call position in the sequence.
    monkeypatch.setattr(worker, "SeedRegistry", lambda conn: _FakeRegistry(log))

    returns = {
        "ResolutionRepository.observation_type": lambda *a, **k: observation_type,
        "ResolutionRepository.task_params": lambda *a, **k: {"limit": 3000,
                                                             "requested_by": "asha"},
    }
    with recording_class(log, ResolutionRepository, returns=returns):
        asyncio.run(worker.resolve_entity(
            FakeClient(answer), RecordingConn(log), task_id=42,
            target_identifier=target, account_id=4))
    return log


class _FakeRegistry:
    """Records what the seed registry was told.

    **Both keyword arguments matter.** `resolve_entity` calls this with `channel_id=` on the
    success path and `_settle_seed` calls it with `error=` on every terminal one. A fake that
    accepts only the first raises `TypeError` on the second — and `_settle_seed` catches every
    exception by design, because a seed's bookkeeping must never fail a crawl. So the call
    vanished from the bot and user goldens with nothing but a line on stdout to say so, which
    is the same silent-hole failure the goldens exist to close.
    """

    def __init__(self, log):
        self._log = log

    def mark_by_identifier(self, identifier, status, channel_id=None, error=None):
        self._log.record("SeedRegistry.mark_by_identifier", (identifier, status),
                         {"channel_id": channel_id, "error": error})


# ------------------------------------------------------------------------------- the pins
@pytest.mark.parametrize("name,target,answer,otype,niche", BRANCHES,
                         ids=[b[0] for b in BRANCHES])
def test_each_branch_matches_its_golden(monkeypatch, name, target, answer, otype, niche):
    log = record_branch(monkeypatch, target, answer, otype, niche)
    path = os.path.join(GOLDEN_DIR, f"resolve_entity.{name}.json")

    if os.environ.get("UPDATE_GOLDEN"):
        log.dump(path)
        return

    diff = log.diff(CallLog.load(path))
    assert not diff, (f"resolve_entity/{name} changed its database sequence:\n\n"
                      + "\n".join(diff[:20]))


def test_the_branches_write_genuinely_different_sequences(monkeypatch):
    """Guards the reason there are eight goldens rather than one.

    If two branches ever record identically, one of them has stopped being reached — the
    scenario is wrong, and the pin covering it is proving nothing. That is a silent failure a
    per-branch golden cannot catch on its own, because both files would simply agree.

    **Compared on arguments, not on call names.** The two skipped-invite branches call exactly
    the same three functions in the same order and differ only in the reason written to
    `record_task_progress` — "approves join requests by hand" against "does not match the
    crawl's niche vocabulary". On names alone they are indistinguishable, which is the whole
    weakness this harness was built to remove, and asserting on names here would have
    reintroduced it one file away from the fix.
    """
    seen = {}
    for name, target, answer, otype, niche in BRANCHES:
        recorded = json.dumps(record_branch(monkeypatch, target, answer, otype, niche).calls,
                              sort_keys=True)
        assert recorded not in seen, f"{name} records exactly what {seen[recorded]} does"
        seen[recorded] = name


def test_a_flood_wait_stays_retryable(monkeypatch):
    """The one error translation in this function, and the one that must not be lost.

    A flood wait re-raised as permanent abandons the channel; re-raised without Telegram's own
    delay it retries too early and earns a longer ban. Both halves are asserted.
    """
    from telethon import errors

    from crawler.domain.errors import RetryableCrawlError

    monkeypatch.setattr(name_gate, "matches_niche", lambda t, d: True)
    monkeypatch.setattr(worker, "SeedRegistry", lambda conn: _FakeRegistry(CallLog()))
    log = CallLog()
    with recording_class(log, ResolutionRepository, returns={
            "ResolutionRepository.observation_type": lambda *a, **k: "PUBLIC_USERNAME"}):
        with pytest.raises(RetryableCrawlError) as caught:
            asyncio.run(worker.resolve_entity(
                FakeClient(errors.FloodWaitError(request=None)), RecordingConn(log),
                task_id=42, target_identifier="mahadevbook", account_id=4))
    assert caught.value.delay_seconds is not None


def test_every_write_resolve_entity_can_make_appears_in_some_golden():
    """The branch table is covered as a whole, not branch by branch.

    Each golden proves its own path unchanged; nothing in a per-branch pin says the set of
    paths is complete. This reads the writes named in `resolve_entity`'s source and requires
    each one to appear in at least one recorded sequence — so a branch that stops being
    reached, or a new one added without a scenario, fails here rather than merging unpinned.
    """
    import ast
    import inspect

    from crawler.application.crawl import resolve_entity_use_case as use_case

    tree = ast.parse(inspect.getsource(use_case.resolve_target))
    writes = {f"ResolutionRepository.{n.func.attr}" for n in ast.walk(tree)
              if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
              and isinstance(n.func.value, ast.Name) and n.func.value.id == "repo"}

    recorded = set()
    for name, *_ in BRANCHES:
        path = os.path.join(GOLDEN_DIR, f"resolve_entity.{name}.json")
        recorded.update(c["call"] for c in CallLog.load(path))

    missing = sorted(writes - recorded)
    assert writes, "the source walk found no repository calls — this guard has rotted"
    assert missing == [], (
        f"resolve_target can call {missing}, but no golden records it — either a branch lost "
        "its scenario, or a new one was added without one")
