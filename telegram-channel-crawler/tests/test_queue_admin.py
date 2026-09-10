"""Queue administration and seed-adding use cases.

The reason these exist as use cases rather than bare repository calls: the permission
check applies to every caller. A guard in the Control Center page protects the Control
Center; a guard here protects the CLI, a future API, and whatever view gets written next.

Each test asserts the *refusal does not write*, which is the part that actually matters — a
check that raises after the delete has already happened is decoration.
"""

import pytest

from crawler.application.add_seed_use_case import add_seed
from crawler.application.queue_admin_use_case import clear_pending_queue, retry_failed_tasks
from crawler.domain.entities.analyst import Analyst, Role
from crawler.domain.extraction.seeds import PRIVATE_INVITE, PUBLIC_USERNAME
from crawler.domain.policy.permissions import Action, NotAuthorized

ANALYST = Analyst(analyst_id=1, username="a.sharma", role=Role.ANALYST)
ADMIN = Analyst(analyst_id=2, username="root", role=Role.ADMIN)
RUN = "r_29th_jul"


class FakeTasks:
    def __init__(self):
        self.calls = []

    def retry_failed(self):
        self.calls.append("retry_failed")
        return 7

    def clear_pending(self):
        self.calls.append("clear_pending")
        return 23


class FakeSeeds:
    def __init__(self, created=True):
        self.created = created
        self.queued = []

    def queue(self, target):
        self.queued.append(target)
        return self.created


class FakeAudit:
    def __init__(self):
        self.entries = []

    def record(self, actor, action, *, outcome="ok", run=None, target_platform=None,
               target_key=None, detail=None):
        self.entries.append({"actor": actor, "action": action, "outcome": outcome,
                             "run": run, "target_key": target_key,
                             "detail": detail or {}})


# ------------------------------------------------------------------- retry failed
def test_admin_can_retry_failed_tasks():
    tasks, audit = FakeTasks(), FakeAudit()
    assert retry_failed_tasks(ADMIN, RUN, tasks=tasks, audit=audit) == 7
    assert tasks.calls == ["retry_failed"]
    entry = audit.entries[0]
    assert entry["action"] is Action.QUEUE_RETRY_FAILED
    assert entry["run"] == RUN
    assert entry["detail"]["tasks_reset"] == 7


def test_an_analyst_cannot_retry_failed_tasks_and_nothing_is_written():
    tasks = FakeTasks()
    with pytest.raises(NotAuthorized):
        retry_failed_tasks(ANALYST, RUN, tasks=tasks)
    assert tasks.calls == []


# ------------------------------------------------------------------ clear pending
def test_admin_can_clear_the_pending_queue():
    tasks, audit = FakeTasks(), FakeAudit()
    assert clear_pending_queue(ADMIN, RUN, tasks=tasks, audit=audit) == 23
    assert tasks.calls == ["clear_pending"]
    assert audit.entries[0]["detail"]["tasks_deleted"] == 23


def test_an_analyst_cannot_clear_the_queue_and_nothing_is_deleted():
    """The destructive one. A guard that fires after the DELETE would be useless."""
    tasks = FakeTasks()
    with pytest.raises(NotAuthorized):
        clear_pending_queue(ANALYST, RUN, tasks=tasks)
    assert tasks.calls == []


def test_an_unauthenticated_caller_cannot_clear_the_queue():
    tasks = FakeTasks()
    with pytest.raises(NotAuthorized):
        clear_pending_queue(None, RUN, tasks=tasks)
    assert tasks.calls == []


def test_a_deactivated_admin_cannot_clear_the_queue():
    import dataclasses
    tasks = FakeTasks()
    with pytest.raises(NotAuthorized):
        clear_pending_queue(dataclasses.replace(ADMIN, is_active=False), RUN, tasks=tasks)
    assert tasks.calls == []


# ---------------------------------------------------------------------- add seed
def test_admin_can_add_a_seed():
    seeds, audit = FakeSeeds(), FakeAudit()
    ok, message = add_seed(ADMIN, RUN, "@agnesodds1", seeds=seeds, audit=audit)
    assert ok
    assert "queued" in message
    assert seeds.queued[0].kind == PUBLIC_USERNAME
    assert seeds.queued[0].identifier == "agnesodds1"
    entry = audit.entries[0]
    assert entry["target_key"] == "agnesodds1"
    assert entry["detail"]["queued"] is True


def test_an_already_known_seed_is_reported_as_such():
    """Distinguishable from 'queued', otherwise a no-op looks like a bug to the operator."""
    seeds = FakeSeeds(created=False)
    ok, message = add_seed(ADMIN, RUN, "@agnesodds1", seeds=seeds)
    assert ok
    assert "already known" in message


def test_an_invite_link_seed_keeps_its_hash_case():
    seeds = FakeSeeds()
    add_seed(ADMIN, RUN, "https://t.me/joinchat/AbCdEf", seeds=seeds)
    assert seeds.queued[0].kind == PRIVATE_INVITE
    assert seeds.queued[0].identifier == "AbCdEf"


def test_an_analyst_cannot_add_a_seed_and_nothing_is_queued():
    seeds = FakeSeeds()
    with pytest.raises(NotAuthorized):
        add_seed(ANALYST, RUN, "@agnesodds1", seeds=seeds)
    assert seeds.queued == []


def test_permission_is_checked_before_the_seed_is_even_parsed():
    """An unauthorised caller must be refused, not handed a parse error that implies the
    operation would otherwise have been allowed."""
    seeds = FakeSeeds()
    with pytest.raises(NotAuthorized):
        add_seed(ANALYST, RUN, "!!! nonsense !!!", seeds=seeds)
    assert seeds.queued == []


@pytest.mark.parametrize("bad", ["", "   ", "abc", "not a username!"])
def test_an_unparseable_seed_is_reported_not_raised(bad):
    """It is the operator's typo, so it comes back as a message they can act on."""
    seeds, audit = FakeSeeds(), FakeAudit()
    ok, message = add_seed(ADMIN, RUN, bad, seeds=seeds, audit=audit)
    assert ok is False
    assert message
    assert seeds.queued == []
    assert audit.entries == [], "a rejected input is not an event worth auditing"


# ------------------------------------------------------------------ audit optional
def test_the_use_cases_work_without_an_audit_log():
    """Audit is optional so a CLI or a test can call these without wiring the registry."""
    assert retry_failed_tasks(ADMIN, RUN, tasks=FakeTasks()) == 7
    assert clear_pending_queue(ADMIN, RUN, tasks=FakeTasks()) == 23
    assert add_seed(ADMIN, RUN, "@agnesodds1", seeds=FakeSeeds())[0] is True
