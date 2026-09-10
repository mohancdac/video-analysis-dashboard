"""The recorded shape of `main`'s crawl loop.

The last unpinned part of `worker.py`, and the one where a mistake is least visible: these
branches decide whether a task is completed, retried, failed, skip-listed or left PENDING, and
whether the pass keeps going. A task quietly failed here is a channel nobody reads again.

Startup and shutdown are faked — a client, credentials and the runtime file are not what this
pins. The loop is.

    UPDATE_GOLDEN=1 .venv/bin/pytest tests/test_differential_crawl_pass.py
"""

import asyncio
import contextlib
import json
import os
from datetime import datetime, timezone

import pytest

import config
from crawler.adapters.llm import name_gate
from crawler.presentation.cli import crawl_worker as worker
from crawler.adapters.persistence.postgres.account_repository import AccountRepository
from crawler.adapters.persistence.postgres.crawl_task_repository import CrawlTaskRepository
from crawler.adapters.persistence.postgres.task_run_repository import TaskRunRepository
from crawler.domain.entities.task import ClaimedTask
from crawler.domain.policy import progress as progress_policy
from crawler.domain.errors import FloodWait, PermanentCrawlError, RetryableCrawlError
from tests.differential import CallLog, RecordingConn, recording_class

GOLDEN_DIR = os.path.join(os.path.dirname(__file__), "golden")
FROZEN_NOW = datetime(2026, 9, 9, 12, 0, tzinfo=timezone.utc)


def claim(task_type, *, task_id=42, channel_id=555, target="mahadevbook", origin=10):
    return ClaimedTask(task_id=task_id, task_type=task_type, channel_id=channel_id,
                       target_identifier=target, origin=origin)


class Me:
    username, id = "crawler_a", 11


class Client:
    def __init__(self):
        self.disconnected = False

    async def connect(self):
        return None

    async def is_user_authorized(self):
        return True

    async def get_me(self):
        return Me()

    async def disconnect(self):
        self.disconnected = True


def run_pass(monkeypatch, *, claims, raises=None, settled=True, resolves_used=0,
             invites_used=0, pending_resolves=False, max_channels=10, max_idle=2):
    """Drive one `main` pass over `claims` (a list, exhausted then None forever)."""
    log = CallLog()
    remaining = list(claims)
    failures = dict(raises or {})

    report = progress_policy.report
    monkeypatch.setattr(progress_policy, "report",
                        lambda *a, **k: report(*a, **{**k, "now": FROZEN_NOW}))

    async def handler(*args, **kwargs):
        log.record("handler", args[2:], kwargs)
        exc = failures.pop("once", None)
        if exc is not None:
            raise exc

    for name in ("fetch_history", "recheck_status", "join_channel", "resolve_entity"):
        monkeypatch.setattr(worker, name, handler)
    monkeypatch.setattr(worker, "refresh_intel_index",
                        lambda conn, run, **k: log.record("refresh_intel_index"))
    monkeypatch.setattr(name_gate, "name_judge", lambda: None)
    monkeypatch.setattr(worker, "TelegramClient", lambda *a, **k: Client())
    monkeypatch.setattr(worker.account_manager, "get_credentials", lambda s: (1, "hash"))
    monkeypatch.setattr(worker.account_manager, "get_rate_limit", lambda s: 50)
    monkeypatch.setattr(worker.process_manager, "write_worker_runtime",
                        lambda s, payload: log.record("write_worker_runtime"))
    monkeypatch.setattr(worker, "SeedRegistry", lambda conn: _Seeds(log))

    # Never actually wait. The pass sleeps between tasks and while a budget refills, and a
    # test that sleeps for real is a test nobody runs.
    async def no_sleep(seconds):
        log.record("sleep", (round(seconds) if seconds else seconds,))
    monkeypatch.setattr(worker.asyncio, "sleep", no_sleep)

    monkeypatch.setattr(config, "MAX_CHANNELS_PER_RUN", max_channels)
    monkeypatch.setattr(config, "MAX_FLOOD_SLEEP_SECONDS", 300)
    monkeypatch.setattr(config, "RETRY_DELAY_SECONDS", 30)
    monkeypatch.setattr(config, "REQUEST_DELAY_MIN", 2)
    monkeypatch.setattr(config, "REQUEST_DELAY_MAX", 2)
    monkeypatch.setattr(config, "INVITE_CHECKS_PER_HOUR", 5)

    conn = RecordingConn(log)

    @contextlib.contextmanager
    def get_db(run=None):
        # Recorded by hand: nothing else logs the connection open, and "main opened exactly
        # one connection, for this run" belongs in the sequence.
        log.record("run_connection", (run,))
        yield conn

    # Everything `main` touches is a repository or a named module, so there is one boundary
    # to record.
    # `main` opens its connection through `run_connection`.
    monkeypatch.setattr(worker, "run_connection", get_db)
    monkeypatch.setattr(worker.schema, "init_db",
                        lambda **kw: log.record("init_db", (), kw))

    loop_returns = {
        # `main`'s own startup and shutdown reach repositories too now: the account row, the
        # one-shot scheduler tick and the claim release.
        "AccountRepository.get_or_create": lambda *a, **k: 4,
        "CrawlTaskRepository.schedule_new_targets": lambda *a, **k: 0,
        "CrawlTaskRepository.release_claim": lambda *a, **k: False,
        "TaskRunRepository.claim_next": lambda *a, **k: remaining.pop(0) if remaining else None,
        "TaskRunRepository.resolves_in_last_hour": lambda *a, **k: resolves_used,
        "TaskRunRepository.invite_checks_in_last_hour": lambda *a, **k: invites_used,
        "TaskRunRepository.has_pending_resolves": lambda *a, **k: pending_resolves,
        "TaskRunRepository.is_identifier_settled": lambda *a, **k: settled,
        "TaskRunRepository.schedule_new_targets": lambda *a, **k: 0,
    }
    with recording_class(log, TaskRunRepository, AccountRepository,
                         CrawlTaskRepository, returns=loop_returns):
        asyncio.run(worker.main("crawler-a", None, "default"))
    return log


class _Seeds:
    def __init__(self, log):
        self._log = log

    def load_into_observations(self):
        self._log.record("load_seeds")

    def mark_by_identifier(self, identifier, status, channel_id=None, error=None):
        self._log.record("SeedRegistry.mark_by_identifier", (identifier, status),
                         {"channel_id": channel_id, "error": error})


#: (name, kwargs for run_pass)
PASS_BRANCHES = [
    ("two_tasks_then_empty", dict(claims=[claim("FETCH_HISTORY"), claim("RESOLVE_ENTITY")])),
    ("nothing_to_claim", dict(claims=[])),
    ("resolve_budget_spent_with_resolves_waiting",
     dict(claims=[], resolves_used=50, pending_resolves=True)),
    ("invite_budget_spent_with_resolves_waiting",
     dict(claims=[], invites_used=5, pending_resolves=True)),
    ("loop_guard_skip_lists_an_unsettled_resolve",
     dict(claims=[claim("RESOLVE_ENTITY")], settled=False)),
    ("permanent_failure_on_a_resolve",
     dict(claims=[claim("RESOLVE_ENTITY")],
          raises={"once": PermanentCrawlError("could not resolve mahadevbook")})),
    ("retryable_failure_sleeps_and_continues",
     dict(claims=[claim("FETCH_HISTORY")],
          raises={"once": RetryableCrawlError("temporary", 30)})),
    ("short_flood_wait_sleeps_it_off",
     dict(claims=[claim("FETCH_HISTORY")], raises={"once": FloodWait(120)})),
    ("long_flood_wait_ends_the_pass",
     dict(claims=[claim("FETCH_HISTORY")], raises={"once": FloodWait(4000)})),
    ("unexpected_error_is_retried",
     dict(claims=[claim("FETCH_HISTORY")], raises={"once": ValueError("a sticker")})),
    ("unknown_task_type", dict(claims=[claim("DEFENESTRATE")])),
    ("max_channels_stops_the_pass",
     dict(claims=[claim("FETCH_HISTORY"), claim("FETCH_HISTORY")], max_channels=1)),
]


@pytest.mark.parametrize("name,kwargs", PASS_BRANCHES, ids=[b[0] for b in PASS_BRANCHES])
def test_each_branch_matches_its_golden(monkeypatch, name, kwargs):
    log = run_pass(monkeypatch, **kwargs)
    path = os.path.join(GOLDEN_DIR, f"crawl_pass.{name}.json")
    if os.environ.get("UPDATE_GOLDEN"):
        log.dump(path)
        return
    diff = log.diff(CallLog.load(path))
    assert not diff, f"crawl_pass/{name} changed:\n\n" + "\n".join(diff[:25])


def test_a_permanently_failed_resolve_is_skip_listed_and_the_seed_told(monkeypatch):
    """Where most wasted API budget came from, and the half that was missing for years.

    A dead username must never be re-resolved, and the seed registry must hear about it —
    only the success path told it, so 101 of 151 seeds sat at "waiting" with nothing saying why.
    """
    log = run_pass(monkeypatch, claims=[claim("RESOLVE_ENTITY")],
                   raises={"once": PermanentCrawlError("dead")})
    marks = [c for c in log.calls if c["call"] == "TaskRunRepository.mark_non_channel"]
    assert marks and marks[0]["args"][1] == "dead", marks
    assert "SeedRegistry.mark_by_identifier" in log.names


def test_the_loop_guard_fires_only_when_the_resolve_left_nothing_settled(monkeypatch):
    """The bug class that has bitten twice — private invites, then bot handles.

    A RESOLVE_ENTITY that "succeeds" without leaving the target settled gets re-promoted by
    the scheduler on the very next tick, forever.
    """
    fired = run_pass(monkeypatch, claims=[claim("RESOLVE_ENTITY")], settled=False)
    quiet = run_pass(monkeypatch, claims=[claim("RESOLVE_ENTITY")], settled=True)
    assert "TaskRunRepository.mark_non_channel" in fired.names
    assert "TaskRunRepository.mark_non_channel" not in quiet.names


def test_only_a_flood_wait_is_reported_to_the_budget(monkeypatch):
    for name, kwargs in PASS_BRANCHES:
        log = run_pass(monkeypatch, **kwargs)
        is_flood = name in ("short_flood_wait_sleeps_it_off", "long_flood_wait_ends_the_pass")
        assert ("TaskRunRepository.report_flood_wait" in log.names) is is_flood, name


def test_a_long_flood_wait_leaves_the_task_pending_rather_than_sleeping(monkeypatch):
    """Above MAX_FLOOD_SLEEP_SECONDS the pass ends cleanly instead of freezing the worker."""
    log = run_pass(monkeypatch, claims=[claim("FETCH_HISTORY")], raises={"once": FloodWait(4000)})
    slept = [c["args"][0] for c in log.calls if c["call"] == "sleep"]
    assert 4000 not in slept, f"the worker slept off a 4000s flood wait: {slept}"


def test_the_branches_partition_the_way_they_are_expected_to(monkeypatch):
    groups = {}
    for name, kwargs in PASS_BRANCHES:
        recorded = json.dumps(run_pass(monkeypatch, **kwargs).calls, sort_keys=True)
        groups.setdefault(recorded, set()).add(name)
    collisions = [sorted(g) for g in groups.values() if len(g) > 1]
    assert collisions == [], f"these branches are indistinguishable: {collisions}"


def test_an_unknown_task_type_is_failed_rather_than_completed(monkeypatch):
    """The behaviour this slice deliberately changed.

    The loop printed "Unknown task type" and then fell through to `complete_task`, so a row
    this worker does not recognise left the queue marked DONE with nothing run and nothing
    recorded. The one-shot dispatcher always failed it. The loop is the path a rolling restart
    takes — a worker still on old code drains every new-type row it claims — so the loop was
    the half that mattered.
    """
    log = run_pass(monkeypatch, claims=[claim("DEFENESTRATE")])
    assert "TaskRunRepository.complete" not in log.names
    fails = [c for c in log.calls if c["call"] == "TaskRunRepository.fail"]
    assert fails, "an unrecognised task type was not failed"
    assert fails[0]["kwargs"]["retry"] is False
    assert "older than whatever queued it" in fails[0]["kwargs"]["reason"]


def test_both_dispatchers_refuse_an_unknown_type_the_same_way(monkeypatch):
    """One wording, checked rather than assumed.

    The two paths recorded different things for the same finding, which is how the bug above
    survived: reading either one alone looked correct. `unknown_task_reason` is now the single
    definition, and this holds the loop to it.
    """
    from crawler.application.crawl.run_task_use_case import unknown_task_reason

    log = run_pass(monkeypatch, claims=[claim("DEFENESTRATE")])
    reason = next(c["kwargs"]["reason"] for c in log.calls
                  if c["call"] == "TaskRunRepository.fail")
    assert reason == unknown_task_reason("DEFENESTRATE")
