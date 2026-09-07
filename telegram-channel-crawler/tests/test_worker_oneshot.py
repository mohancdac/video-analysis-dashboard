"""One-shot worker path (the Investigation page's "fetch now").

Guards the regression where an analyst re-fetch discovered references but never queued them:
run_single_task recorded the observations and edges, then main returned without ticking the
scheduler, so every t.me link found by the re-fetch sat unresolved until some later crawl
pass happened to run. For an analyst-driven investigation that pass may never come.
"""

import asyncio
import contextlib

import pytest

import worker


class _FakeClient:
    """Stands in for TelegramClient: connected, authorized, and makes no network calls."""

    def __init__(self, *args, **kwargs):
        self.disconnected = False

    async def connect(self):
        return None

    async def is_user_authorized(self):
        return True

    async def get_me(self):
        class _Me:
            username = "tester"
            id = 1
        return _Me()

    async def disconnect(self):
        self.disconnected = True


@pytest.fixture
def oneshot(monkeypatch):
    """Isolates worker.main from Telegram and Postgres, recording what it calls."""
    calls = {"ran_task": [], "scheduled": 0}

    monkeypatch.setattr(worker, "TelegramClient", _FakeClient)
    monkeypatch.setattr(worker.account_manager, "get_credentials", lambda s: (1, "hash"))

    @contextlib.contextmanager
    def _fake_get_db(*args, **kwargs):
        class _Conn:
            autocommit = False
        yield _Conn()

    monkeypatch.setattr(worker.db, "init_db", lambda *a, **k: None)
    monkeypatch.setattr(worker.db, "get_db", _fake_get_db)
    monkeypatch.setattr(worker.db, "get_or_create_account", lambda *a, **k: 1)

    def _schedule(conn):
        calls["scheduled"] += 1
        return 9  # as if the re-fetch's links promoted

    monkeypatch.setattr(worker.db, "schedule_new_targets", _schedule)

    async def _run_single_task(client, conn, session_name, account_id, task_id):
        calls["ran_task"].append(task_id)
        return True

    monkeypatch.setattr(worker, "run_single_task", _run_single_task)
    return calls


def test_oneshot_refetch_ticks_the_scheduler(oneshot):
    """The whole point of the fix: references found by a re-fetch must get queued.

    schedule_new_targets only INSERTs rows, so ticking it costs no Telegram budget — the
    one-shot process still exits without claiming anything else.
    """
    asyncio.run(worker.main("sess", None, "testrun", task_id=76))

    assert oneshot["ran_task"] == [76], "the named task should be the only one executed"
    assert oneshot["scheduled"] == 1, (
        "one-shot mode must tick the scheduler after its task, otherwise references "
        "discovered by an analyst re-fetch are never promoted to resolve tasks"
    )


def test_oneshot_does_not_start_a_crawl_pass(oneshot, monkeypatch):
    """The tick must not turn the one-shot into a full pass; it still claims nothing more."""
    claimed = []
    monkeypatch.setattr(worker.db, "claim_next_task",
                        lambda *a, **k: claimed.append(1) or None)
    monkeypatch.setattr(worker, "load_seeds", lambda *a, **k: pytest.fail(
        "one-shot mode must not load seeds"))

    asyncio.run(worker.main("sess", None, "testrun", task_id=76))

    assert claimed == [], "one-shot mode must not claim further tasks from the queue"
