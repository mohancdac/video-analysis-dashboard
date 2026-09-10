"""The recorded shape of `run_single_task`, the one-shot dispatcher.

Its branches decide whether a task is completed, retried, failed permanently or left for a
normal worker, and getting one wrong is how work disappears from the queue without anyone
seeing it. The four handlers are stubbed: what is pinned here is the dispatch and the task
lifecycle around it, not what the handlers do — each of those has its own goldens.

    UPDATE_GOLDEN=1 .venv/bin/pytest tests/test_differential_run_task.py
"""

import asyncio
import json
import os
from datetime import datetime, timezone

import pytest

from crawler.presentation.cli import crawl_worker as worker
from crawler.adapters.persistence.postgres.task_run_repository import TaskRunRepository
from crawler.domain.entities.task import ClaimedTask
from crawler.domain.policy import progress as progress_policy
from crawler.domain.errors import FloodWait, PermanentCrawlError, RetryableCrawlError
from tests.differential import CallLog, RecordingConn, recording_class

GOLDEN_DIR = os.path.join(os.path.dirname(__file__), "golden")
FROZEN_NOW = datetime(2026, 9, 9, 12, 0, tzinfo=timezone.utc)

#: What the repository's `claim` answers. It builds the `ClaimedTask` from the query's
#: five-tuple, so a scenario recorded at this boundary states the value, not the row.
def claim(task_type, *, channel_id=555, target="mahadevbook", origin=10):
    return ClaimedTask(task_id=42, task_type=task_type, channel_id=channel_id,
                       target_identifier=target, origin=origin)


#: (name, the claim, what the handler does)
RUN_BRANCHES = [
    ("fetch_history", claim("FETCH_HISTORY"), None),
    ("recheck_status", claim("RECHECK_STATUS"), None),
    ("join_channel", claim("JOIN_CHANNEL"), None),
    ("resolve_entity", claim("RESOLVE_ENTITY"), None),
    ("not_claimable", None, None),
    ("unknown_task_type", claim("DEFENESTRATE"), None),
    ("handler_failed_permanently", claim("FETCH_HISTORY"),
     PermanentCrawlError("channel is private; queued JOIN_CHANNEL")),
    ("handler_failed_retryably", claim("FETCH_HISTORY"),
     RetryableCrawlError("temporary failure", 30)),
    ("handler_hit_a_flood_wait", claim("FETCH_HISTORY"), FloodWait(900)),
    ("handler_raised_something_unexpected", claim("FETCH_HISTORY"),
     ValueError("a sticker with a string file id")),
]


def record_run(monkeypatch, claimed, raises):
    log = CallLog()
    report = progress_policy.report
    monkeypatch.setattr(progress_policy, "report",
                        lambda *a, **k: report(*a, **{**k, "now": FROZEN_NOW}))

    async def handler(*args, **kwargs):
        log.record("handler", args[2:], kwargs)
        if raises is not None:
            raise raises

    for name in ("fetch_history", "recheck_status", "join_channel", "resolve_entity"):
        monkeypatch.setattr(worker, name, handler)

    returns = {"TaskRunRepository.claim": lambda *a, **k: claimed}
    with recording_class(log, TaskRunRepository, returns=returns):
        done = asyncio.run(worker.run_single_task(
            object(), RecordingConn(log), "crawler-a", 4, 42))
    return log, done


@pytest.mark.parametrize("name,claimed,raises", RUN_BRANCHES,
                         ids=[b[0] for b in RUN_BRANCHES])
def test_each_branch_matches_its_golden(monkeypatch, name, claimed, raises):
    log, _done = record_run(monkeypatch, claimed, raises)
    path = os.path.join(GOLDEN_DIR, f"run_task.{name}.json")
    if os.environ.get("UPDATE_GOLDEN"):
        log.dump(path)
        return
    diff = log.diff(CallLog.load(path))
    assert not diff, f"run_single_task/{name} changed:\n\n" + "\n".join(diff[:20])


def test_only_a_clean_run_reports_success(monkeypatch):
    """The return value is what the caller reports to the analyst, so it has to be honest."""
    for name, claimed, raises in RUN_BRANCHES:
        _log, done = record_run(monkeypatch, claimed, raises)
        expected = (raises is None and claimed is not None
                    and claimed.task_type != "DEFENESTRATE")
        assert done is expected, f"{name} returned {done}"


def test_a_retryable_failure_is_left_for_a_normal_worker(monkeypatch):
    """`retry=True`, not a permanent failure.

    A one-shot process must not sit sleeping off a flood wait the analyst cannot see, and it
    must not mark the task FAILED either — it goes back to PENDING with the reason recorded,
    which is what stops it sitting in the pending total looking like work nobody started.
    """
    for name in ("handler_failed_retryably", "handler_hit_a_flood_wait",
                 "handler_raised_something_unexpected"):
        claimed, raises = next((c, r) for n, c, r in RUN_BRANCHES if n == name)
        log, _done = record_run(monkeypatch, claimed, raises)
        fails = [c for c in log.calls if c["call"] == "TaskRunRepository.fail"]
        assert fails and fails[0]["kwargs"].get("retry") is True, f"{name}: {fails}"
        assert fails[0]["kwargs"].get("reason"), f"{name} recorded no reason"


def test_only_a_flood_wait_reports_one(monkeypatch):
    """`report_flood_wait` feeds the account's budget; a plain retry must not touch it."""
    for name, claimed, raises in RUN_BRANCHES:
        log, _done = record_run(monkeypatch, claimed, raises)
        reported = "TaskRunRepository.report_flood_wait" in log.names
        assert reported is (name == "handler_hit_a_flood_wait"), f"{name} reported {reported}"


def test_an_unclaimable_task_writes_nothing_at_all(monkeypatch):
    """Not claimable means another account has it, or it is already done. Touching it would
    overwrite whoever does own it."""
    log, done = record_run(monkeypatch, None, None)
    assert done is False
    assert log.names == ["TaskRunRepository.claim"], log.names


def test_the_branches_partition_the_way_they_are_expected_to(monkeypatch):
    groups = {}
    for name, claimed, raises in RUN_BRANCHES:
        recorded = json.dumps(record_run(monkeypatch, claimed, raises)[0].calls, sort_keys=True)
        groups.setdefault(recorded, set()).add(name)
    collisions = [sorted(g) for g in groups.values() if len(g) > 1]
    assert collisions == [], f"these branches are indistinguishable: {collisions}"
