"""Who may hand out an OCR desktop's credential.

The distinction this pins: a *desktop* has no Action — it is authenticated by its token and
has one capability, and giving a machine a role would put a service credential in the same
space as a person's. *Issuing* that credential is a person's decision, and it is admin-only.

Every guard test asserts the repository was never reached. A check that fires after the write
is decoration.
"""

import dataclasses

import pytest

from crawler.application import ocr_service_use_case as ocr_service
from crawler.application.ocr_service_use_case import OcrAuthFailed
from crawler.domain.entities.analyst import Analyst, Role
from crawler.domain.policy import ocr_queue as policy
from crawler.domain.policy import sessions as token_policy
from crawler.domain.policy.permissions import Action, NotAuthorized, can

ANALYST = Analyst(analyst_id=1, username="a.sharma", role=Role.ANALYST)
ADMIN = Analyst(analyst_id=2, username="root", role=Role.ADMIN)
SUSPENDED = dataclasses.replace(ADMIN, is_active=False)


class FakeWorkers:
    def __init__(self, existing=(), record=None):
        self.calls = []
        self._existing = set(existing)
        self._record = record
        self.rows = {}

    def exists(self, name):
        self.calls.append(("exists", name))
        return name in self._existing

    def create(self, name, token_hash, created_by=None):
        self.calls.append(("create", name, created_by))
        self.rows[token_hash] = {"worker_id": 7, "name": name, "is_active": True}
        return 7

    def by_token_hash(self, token_hash):
        self.calls.append(("by_token_hash",))
        return self._record if self._record is not None else self.rows.get(token_hash)

    def list_all(self):
        self.calls.append(("list_all",))
        return []

    def set_active(self, worker_id, is_active):
        self.calls.append(("set_active", worker_id, is_active))
        return True

    def touch(self, *a, **k):
        self.calls.append(("touch",))

    def names(self):
        return [c[0] for c in self.calls]


class ExplodingWorkers(FakeWorkers):
    def create(self, *a, **k):
        raise AssertionError("the repository was written to despite an unauthorised actor")

    def list_all(self):
        raise AssertionError("the repository was read despite an unauthorised actor")

    def set_active(self, *a, **k):
        raise AssertionError("the repository was written to despite an unauthorised actor")


class FakeQueue:
    def __init__(self):
        self.calls = []

    def requeue_failed(self, limit=None):
        self.calls.append(("requeue_failed", limit))
        return 4

    def counts(self):
        return {policy.PENDING: 3, policy.DONE: 10}


class RecordingAudit:
    def __init__(self):
        self.entries = []

    def record(self, actor, action, **kwargs):
        self.entries.append({"actor": actor, "action": action, **kwargs})


# ================================================================================ the guard
def test_issuing_a_token_is_admin_only():
    assert can(Role.ADMIN, Action.OCR_WORKER_MANAGE)
    assert not can(Role.ANALYST, Action.OCR_WORKER_MANAGE)


def test_an_analyst_cannot_issue_a_desktop_credential():
    workers = ExplodingWorkers()
    with pytest.raises(NotAuthorized):
        ocr_service.issue_worker_token(ANALYST, "desk-01", workers=workers)
    assert workers.calls == []


def test_a_deactivated_admin_cannot_issue_one():
    workers = ExplodingWorkers()
    with pytest.raises(NotAuthorized):
        ocr_service.issue_worker_token(SUSPENDED, "desk-01", workers=workers)
    assert workers.calls == []


@pytest.mark.parametrize("call", [
    lambda a, w: ocr_service.list_workers(a, workers=w),
    lambda a, w: ocr_service.set_worker_active(a, 7, False, workers=w),
])
def test_the_rest_of_the_roster_is_admin_only_too(call):
    workers = ExplodingWorkers()
    with pytest.raises(NotAuthorized):
        call(ANALYST, workers)
    assert workers.calls == []


def test_requeueing_failed_work_is_admin_only():
    queue = FakeQueue()
    with pytest.raises(NotAuthorized):
        ocr_service.requeue_failed(ANALYST, queue=queue)
    assert queue.calls == []


# ================================================================================ issuing
def test_an_admin_gets_a_token_back_exactly_once():
    workers = FakeWorkers()
    worker_id, token = ocr_service.issue_worker_token(ADMIN, "desk-01", workers=workers)
    assert worker_id == 7
    assert token_policy.looks_like_token(token)


def test_only_the_hash_is_stored():
    workers = FakeWorkers()
    _, token = ocr_service.issue_worker_token(ADMIN, "desk-01", workers=workers)
    assert token not in workers.rows
    assert token_policy.hash_token(token) in workers.rows


def test_the_token_never_appears_in_the_audit_entry():
    """Same rule as login codes and api_hash: record that a credential was issued and to
    which machine, never what it was."""
    workers, audit = FakeWorkers(), RecordingAudit()
    _, token = ocr_service.issue_worker_token(ADMIN, "desk-01", workers=workers, audit=audit)
    blob = repr(audit.entries)
    assert token not in blob
    assert audit.entries[0]["detail"]["worker"] == "desk-01"
    assert audit.entries[0]["action"] is Action.OCR_WORKER_MANAGE


def test_the_issuing_admin_is_recorded_against_the_machine():
    workers = FakeWorkers()
    ocr_service.issue_worker_token(ADMIN, "desk-01", workers=workers)
    created = next(c for c in workers.calls if c[0] == "create")
    assert created[2] == "root"


def test_a_duplicate_machine_name_is_refused():
    workers = FakeWorkers(existing={"desk-01"})
    with pytest.raises(policy.OcrQueueError):
        ocr_service.issue_worker_token(ADMIN, "desk-01", workers=workers)


def test_a_bad_machine_name_is_refused_before_the_repository():
    workers = FakeWorkers()
    with pytest.raises(policy.OcrQueueError):
        ocr_service.issue_worker_token(ADMIN, "has space", workers=workers)
    assert "create" not in workers.names()


# ========================================================================== authenticating
def test_a_valid_token_authenticates():
    workers = FakeWorkers()
    _, token = ocr_service.issue_worker_token(ADMIN, "desk-01", workers=workers)
    assert ocr_service.authenticate_worker(token, workers=workers)["name"] == "desk-01"


def test_a_deactivated_desktop_stops_authenticating_immediately():
    """Its token is re-checked on every claim rather than cached, which is what makes
    disabling a compromised machine take effect at once."""
    workers = FakeWorkers(record={"worker_id": 7, "name": "desk-01", "is_active": False})
    with pytest.raises(OcrAuthFailed):
        ocr_service.authenticate_worker("A" * 43, workers=workers)


def test_unknown_and_deactivated_give_the_same_error():
    """A machine probing tokens must not learn that one of its guesses named a real worker."""
    unknown = FakeWorkers(record=None)
    disabled = FakeWorkers(record={"worker_id": 7, "name": "d", "is_active": False})
    messages = set()
    for workers in (unknown, disabled):
        with pytest.raises(OcrAuthFailed) as caught:
            ocr_service.authenticate_worker("A" * 43, workers=workers)
        messages.add(str(caught.value))
    assert len(messages) == 1


@pytest.mark.parametrize("junk", [None, "", "short", "has spaces", "x" * 500])
def test_a_malformed_token_is_refused_without_a_database_round_trip(junk):
    workers = FakeWorkers()
    with pytest.raises(OcrAuthFailed):
        ocr_service.authenticate_worker(junk, workers=workers)
    assert workers.calls == []
