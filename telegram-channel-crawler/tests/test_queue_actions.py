"""Moving or withdrawing a queued task.

These exist because of a stall that took SQL against the live database to clear: a fetch pinned
to an account holding no `channel_access` for its channel, which `claim_next_task` could never
offer to that account while the pin stopped every other account taking it. PENDING, no
assignment, no error, no reason, and nothing in the console able to act on it.

Plain function calls with fake repositories — no database.
"""

import pytest

from crawler.application import queue_actions_use_case as queue_actions
from crawler.application.queue_actions_use_case import QueueActionError
from crawler.domain.entities.analyst import Analyst, Role
from crawler.domain.policy.permissions import NotAuthorized

ANALYST = Analyst(analyst_id=1, username="asha", role=Role.ANALYST)
ADMIN = Analyst(analyst_id=2, username="vedant", role=Role.ADMIN)


def task(task_id=15149, status="PENDING", channel_id=3881747052, params=None,
         task_type="FETCH_HISTORY"):
    return {"task_id": task_id, "status": status, "channel_id": channel_id,
            "task_type": task_type, "target_identifier": "VFren2eO5T41MzE1",
            "params": params if params is not None else
            {"limit": 3000, "account_id": "3", "account_label": "8703889393 · session2",
             "requested_by": "vedant"}}


class FakeTasks:
    def __init__(self, row=None):
        self._row = row if row is not None else task()
        self.calls = []

    def task(self, task_id):
        return self._row if self._row and self._row["task_id"] == task_id else None

    def set_task_params(self, task_id, params):
        self.calls.append(("set_task_params", task_id, params))
        return True

    def cancel_task(self, task_id, note):
        self.calls.append(("cancel_task", task_id, note))
        return True

    def request_stop(self, task_id, requested_by):
        self.calls.append(("request_stop", task_id, requested_by))
        return True


class FakeAccounts:
    def __init__(self, readers=(1,)):
        self._readers = list(readers)

    def for_channel(self, channel_id):
        return [{"account_id": a} for a in self._readers]


class FakeAudit:
    def __init__(self):
        self.entries = []

    def record(self, actor, action, **kwargs):
        self.entries.append({"actor": actor, "action": action, **kwargs})


# --------------------------------------------------------------- the guard fires first
@pytest.mark.parametrize("call", [
    lambda t, a: queue_actions.repoint_task(None, "default", 1, account=None, tasks=t, audit=a),
    lambda t, a: queue_actions.cancel_task(None, "default", 1, tasks=t, audit=a),
    lambda t, a: queue_actions.stop_task(None, "default", 1, tasks=t, audit=a),
])
def test_an_unauthorised_caller_never_reaches_the_repository(call):
    """A check that fires after the write is decoration. `calls == []` is the assertion."""
    tasks, audit = FakeTasks(), FakeAudit()
    with pytest.raises(NotAuthorized):
        call(tasks, audit)
    assert tasks.calls == []


def test_the_refusal_comes_before_the_task_is_even_looked_up():
    """`require` is the first line, so an unauthorised caller is told "not permitted" rather
    than "no such task" — which would imply it would otherwise have worked."""
    tasks = FakeTasks(row=None)
    with pytest.raises(NotAuthorized):
        queue_actions.repoint_task(None, "default", 999, tasks=tasks)
    assert tasks.calls == []


# ------------------------------------------------------------------------- re-pointing
def test_unpinning_clears_both_pin_fields():
    """The repair the stuck task needed. Unpinned is claimable by anything that can do it."""
    tasks, audit = FakeTasks(), FakeAudit()
    result = queue_actions.repoint_task(ANALYST, "default", 15149, account=None,
                                        tasks=tasks, audit=audit)
    (_, _, params), = [c for c in tasks.calls if c[0] == "set_task_params"]
    assert "account_id" not in params and "account_label" not in params
    assert params["limit"] == 3000            # the window is untouched
    assert result["was"] == "8703889393 · session2"


def test_pinning_stores_the_account_id_as_text():
    """JSONB `->>` yields text and the claim gate compares strings; an integer here compares
    3 against "3" and matches nothing — a task no account could ever claim."""
    tasks = FakeTasks()
    queue_actions.repoint_task(ANALYST, "default", 15149,
                               account={"account_id": 1, "label": "Shinchan"},
                               tasks=tasks, accounts=FakeAccounts(readers=(1,)))
    (_, _, params), = [c for c in tasks.calls if c[0] == "set_task_params"]
    assert params["account_id"] == "1"
    assert isinstance(params["account_id"], str)


def test_pinning_to_an_account_that_cannot_read_the_channel_is_refused():
    """The exact failure this tool repairs. Re-creating it from the repair tool would be a
    joke, so it is refused here rather than discovered as a task nothing ever claims."""
    tasks = FakeTasks()
    with pytest.raises(QueueActionError) as exc:
        queue_actions.repoint_task(ANALYST, "default", 15149,
                                   account={"account_id": 3, "label": "8703889393"},
                                   tasks=tasks, accounts=FakeAccounts(readers=(1,)))
    assert "no read access" in str(exc.value)
    assert tasks.calls == []


def test_a_resolve_needs_no_channel_access_check():
    """A RESOLVE_ENTITY has no channel yet; any logged-in account can ask Telegram who a
    handle belongs to, so the access check does not apply."""
    tasks = FakeTasks(row=task(task_type="RESOLVE_ENTITY", channel_id=None,
                               params={"limit": 500}))
    queue_actions.repoint_task(ANALYST, "default", 15149,
                               account={"account_id": 3, "label": "acct3"}, tasks=tasks)
    assert any(c[0] == "set_task_params" for c in tasks.calls)


@pytest.mark.parametrize("status", ["CLAIMED", "DONE", "FAILED"])
def test_only_a_pending_task_can_be_moved(status):
    tasks = FakeTasks(row=task(status=status))
    with pytest.raises(QueueActionError) as exc:
        queue_actions.repoint_task(ANALYST, "default", 15149, account=None, tasks=tasks)
    assert status in str(exc.value)
    assert tasks.calls == []


# ---------------------------------------------------------------------------- cancelling
def test_cancelling_records_who_and_why():
    tasks, audit = FakeTasks(), FakeAudit()
    queue_actions.cancel_task(ANALYST, "default", 15149, reason="duplicate of #15150",
                              tasks=tasks, audit=audit)
    (_, _, note), = [c for c in tasks.calls if c[0] == "cancel_task"]
    assert "asha" in note and "duplicate of #15150" in note


def test_cancelling_without_a_reason_still_names_the_person():
    tasks = FakeTasks()
    queue_actions.cancel_task(ADMIN, "default", 15149, tasks=tasks)
    (_, _, note), = [c for c in tasks.calls if c[0] == "cancel_task"]
    assert "vedant" in note


@pytest.mark.parametrize("status", ["CLAIMED", "DONE"])
def test_only_a_pending_task_can_be_withdrawn(status):
    tasks = FakeTasks(row=task(status=status))
    with pytest.raises(QueueActionError):
        queue_actions.cancel_task(ANALYST, "default", 15149, tasks=tasks)
    assert tasks.calls == []


# ------------------------------------------------------------------------- stopping a read
def test_stopping_records_who_and_why():
    tasks, audit = FakeTasks(row=task(status="CLAIMED")), FakeAudit()
    queue_actions.stop_task(ANALYST, "default", 15149, reason="taking too long",
                            tasks=tasks, audit=audit)
    (_, _, who), = [c for c in tasks.calls if c[0] == "request_stop"]
    assert who == "asha"


def test_stopping_without_a_reason_still_names_the_person():
    tasks = FakeTasks(row=task(status="CLAIMED"))
    result = queue_actions.stop_task(ADMIN, "default", 15149, tasks=tasks)
    assert "vedant" in result["note"]


@pytest.mark.parametrize("status", ["PENDING", "DONE", "FAILED"])
def test_only_a_claimed_task_can_be_stopped(status):
    """A PENDING row has nothing running to interrupt; a finished one already has an outcome."""
    tasks = FakeTasks(row=task(status=status))
    with pytest.raises(QueueActionError) as exc:
        queue_actions.stop_task(ANALYST, "default", 15149, tasks=tasks)
    assert status in str(exc.value)
    assert tasks.calls == []


def test_only_a_fetch_can_be_stopped():
    """A RESOLVE_ENTITY or JOIN_CHANNEL is one API call — over before a flag could be seen."""
    tasks = FakeTasks(row=task(status="CLAIMED", task_type="RESOLVE_ENTITY"))
    with pytest.raises(QueueActionError) as exc:
        queue_actions.stop_task(ANALYST, "default", 15149, tasks=tasks)
    assert "not a fetch" in str(exc.value)
    assert tasks.calls == []


def test_a_stop_that_arrives_after_the_task_finished_is_reported_not_silent():
    """`request_stop`'s own WHERE clause is the last-word race guard: the row may have gone
    DONE between this use case reading it and writing the flag. A silent no-op would leave the
    button looking like it worked."""
    class RacedTasks(FakeTasks):
        def request_stop(self, task_id, requested_by):
            self.calls.append(("request_stop", task_id, requested_by))
            return False

    tasks = RacedTasks(row=task(status="CLAIMED"))
    with pytest.raises(QueueActionError) as exc:
        queue_actions.stop_task(ANALYST, "default", 15149, tasks=tasks)
    assert "finished before the stop reached it" in str(exc.value)


# --------------------------------------------------------------------------------- audit
def test_a_repoint_records_the_account_it_moved_from():
    """Any analyst may move any task, so the protection is provenance rather than
    prohibition — and a record that does not say what changed provides neither."""
    audit = FakeAudit()
    queue_actions.repoint_task(ANALYST, "default", 15149, account=None,
                               tasks=FakeTasks(), audit=audit)
    entry, = audit.entries
    assert entry["detail"]["from_account"] == "3"
    assert entry["detail"]["to_account"] is None
    assert entry["target_key"] == "15149"


def test_a_cancel_records_whose_work_was_withdrawn():
    audit = FakeAudit()
    queue_actions.cancel_task(ANALYST, "default", 15149, reason="wrong channel",
                              tasks=FakeTasks(), audit=audit)
    entry, = audit.entries
    assert entry["detail"]["was_requested_by"] == "vedant"
    assert entry["detail"]["reason"] == "wrong channel"


def test_a_stop_records_who_asked_for_the_original_fetch():
    audit = FakeAudit()
    queue_actions.stop_task(ANALYST, "default", 15149, reason="too slow",
                            tasks=FakeTasks(row=task(status="CLAIMED")), audit=audit)
    entry, = audit.entries
    assert entry["detail"]["was_requested_by"] == "vedant"
    assert entry["detail"]["reason"] == "too slow"


def test_the_actions_work_without_an_audit_log():
    """`audit=None` is allowed for scripts; it must not crash the use case."""
    queue_actions.cancel_task(ADMIN, "default", 15149, tasks=FakeTasks())
    queue_actions.stop_task(ADMIN, "default", 15149, tasks=FakeTasks(row=task(status="CLAIMED")))
