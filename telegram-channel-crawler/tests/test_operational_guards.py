"""Guards on worker control, crawl tuning and reclassification.

Same shape as the other guard tests, same priority: a refusal must not reach the thing being
guarded. The fakes record every call and the refusal tests assert they stayed empty.

Why each is admin-only:
  - workers spend a rate-limited Telegram account's budget, and stop_all kills the process
    running someone else's in-flight re-fetch
  - tuning is process-wide, so one person retunes the crawler for everyone
  - reclassify overwrites every risk score in a run, with no record of the previous values
  - OCR rescore is the same shape as reclassify, scoped to channels with new image text
"""

import dataclasses

import pytest

from crawler.application.crawl_settings_use_case import save_crawl_tuning
from crawler.application.ocr_rescore_use_case import rescore_stale_ocr
from crawler.application.reclassify_use_case import reclassify_run
from crawler.application.worker_control_use_case import (
    start_all_workers,
    start_worker,
    stop_all_workers,
    stop_worker,
)
from crawler.domain.entities.analyst import Analyst, Role
from crawler.domain.policy.permissions import Action, NotAuthorized

ANALYST = Analyst(analyst_id=1, username="a.sharma", role=Role.ANALYST)
ADMIN = Analyst(analyst_id=2, username="root", role=Role.ADMIN)
SUSPENDED = dataclasses.replace(ADMIN, is_active=False)
REFUSED = [ANALYST, None, SUSPENDED]
RUN = "r_29th_jul"


class FakeWorkers:
    """Stands in for process_manager. Spawns nothing."""

    def __init__(self):
        self.calls = []

    def start_worker(self, session_name, phone, run):
        self.calls.append(("start", session_name, phone, run))
        return True, f"started {session_name}"

    def stop_worker(self, session_name):
        self.calls.append(("stop", session_name))
        return True, f"stopped {session_name}"

    def start_all(self, run):
        self.calls.append(("start_all", run))
        return [("s1", True, "started s1"), ("s2", False, "s2 not authorised")]

    def stop_all(self):
        self.calls.append(("stop_all",))
        return [("s1", True, "stopped s1")]


class FakeStore:
    def __init__(self, existing=None):
        self.saved = []
        self._existing = existing or {}

    def load(self):
        return dict(self._existing)

    def save(self, values):
        self.saved.append(dict(values))


class FakeAudit:
    def __init__(self):
        self.entries = []

    def record(self, actor, action, *, outcome="ok", run=None, target_platform=None,
               target_key=None, detail=None):
        self.entries.append({"action": action, "outcome": outcome, "run": run,
                             "detail": detail or {}})


# ------------------------------------------------------------------ worker control
def test_admin_can_start_a_worker():
    workers, audit = FakeWorkers(), FakeAudit()
    ok, msg = start_worker(ADMIN, "crawler_session", RUN, workers=workers,
                           phone="+91", audit=audit)
    assert ok and "started" in msg
    assert workers.calls == [("start", "crawler_session", "+91", RUN)]
    assert audit.entries[0]["action"] is Action.WORKER_START
    assert audit.entries[0]["run"] == RUN


def test_admin_can_stop_all_workers_and_the_list_is_audited():
    """Whoever's re-fetch just died should be able to find out who stopped it."""
    workers, audit = FakeWorkers(), FakeAudit()
    assert stop_all_workers(ADMIN, workers=workers, audit=audit) == [
        ("s1", True, "stopped s1")]
    assert audit.entries[0]["detail"]["stopped"] == ["s1"]


def test_start_all_records_both_successes_and_failures():
    workers, audit = FakeWorkers(), FakeAudit()
    start_all_workers(ADMIN, RUN, workers=workers, audit=audit)
    detail = audit.entries[0]["detail"]
    assert detail["started"] == ["s1"]
    assert detail["failed"] == ["s2"]


def test_a_failed_start_is_audited_as_an_error_not_a_success():
    class Failing(FakeWorkers):
        def start_worker(self, session_name, phone, run):
            self.calls.append(("start", session_name, phone, run))
            return False, "session not authorised"

    audit = FakeAudit()
    ok, _ = start_worker(ADMIN, "s", RUN, workers=Failing(), audit=audit)
    assert ok is False
    assert audit.entries[0]["outcome"] == "error"


@pytest.mark.parametrize("actor", REFUSED)
def test_a_non_admin_cannot_start_a_worker(actor):
    workers = FakeWorkers()
    with pytest.raises(NotAuthorized):
        start_worker(actor, "crawler_session", RUN, workers=workers)
    assert workers.calls == []


@pytest.mark.parametrize("actor", REFUSED)
def test_a_non_admin_cannot_stop_workers(actor):
    workers = FakeWorkers()
    with pytest.raises(NotAuthorized):
        stop_worker(actor, "crawler_session", workers=workers)
    with pytest.raises(NotAuthorized):
        stop_all_workers(actor, workers=workers)
    assert workers.calls == []


@pytest.mark.parametrize("actor", REFUSED)
def test_a_non_admin_cannot_start_all_workers(actor):
    workers = FakeWorkers()
    with pytest.raises(NotAuthorized):
        start_all_workers(actor, RUN, workers=workers)
    assert workers.calls == []


# -------------------------------------------------------------------- crawl tuning
def test_admin_can_save_tuning():
    store, audit = FakeStore(), FakeAudit()
    cleaned, problems = save_crawl_tuning(
        ADMIN, {"MESSAGES_PER_CHANNEL": 500}, store=store, audit=audit)
    assert cleaned == {"MESSAGES_PER_CHANNEL": 500}
    assert problems == []
    assert store.saved == [{"MESSAGES_PER_CHANNEL": 500}]


def test_the_audit_entry_records_what_the_value_was_before():
    """'Who set resolves/hour to 200' is only answerable with the previous value present."""
    store, audit = FakeStore({"RESOLVES_PER_HOUR": 10}), FakeAudit()
    save_crawl_tuning(ADMIN, {"RESOLVES_PER_HOUR": 200}, store=store, audit=audit)
    changed = audit.entries[0]["detail"]["changed"]
    assert changed["RESOLVES_PER_HOUR"] == {"from": 10, "to": 200}


def test_an_unchanged_value_is_not_reported_as_a_change():
    store, audit = FakeStore({"RESOLVES_PER_HOUR": 10}), FakeAudit()
    save_crawl_tuning(ADMIN, {"RESOLVES_PER_HOUR": 10}, store=store, audit=audit)
    assert audit.entries[0]["detail"]["changed"] == {}


def test_out_of_range_values_are_saved_clamped_with_a_warning():
    store, audit = FakeStore(), FakeAudit()
    cleaned, problems = save_crawl_tuning(
        ADMIN, {"MESSAGES_PER_CHANNEL": 999999}, store=store, audit=audit)
    assert cleaned["MESSAGES_PER_CHANNEL"] == 10000
    assert problems
    assert store.saved[0]["MESSAGES_PER_CHANNEL"] == 10000


def test_nothing_recognised_means_nothing_written():
    store, audit = FakeStore(), FakeAudit()
    cleaned, problems = save_crawl_tuning(
        ADMIN, {"NONSENSE_KEY": 1}, store=store, audit=audit)
    assert cleaned == {}
    assert problems
    assert store.saved == [], "an unrecognised payload must not overwrite the file"
    assert audit.entries == []


@pytest.mark.parametrize("actor", REFUSED)
def test_a_non_admin_cannot_tune_the_crawler(actor):
    store = FakeStore()
    with pytest.raises(NotAuthorized):
        save_crawl_tuning(actor, {"MESSAGES_PER_CHANNEL": 9000}, store=store)
    assert store.saved == []


# --------------------------------------------------------------------- reclassify
def test_admin_can_reclassify_a_run():
    called, audit = [], FakeAudit()

    def reclassifier(run):
        called.append(run)
        return 2031, {"High Risk (Gambling)": 118, "Low Risk / Clean": 1913}

    updated, tiers = reclassify_run(ADMIN, RUN, reclassifier=reclassifier, audit=audit)
    assert (updated, called) == (2031, [RUN])
    detail = audit.entries[0]["detail"]
    assert detail["channels_updated"] == 2031
    assert detail["tiers"]["High Risk (Gambling)"] == 118


@pytest.mark.parametrize("actor", REFUSED)
def test_a_non_admin_cannot_reclassify_and_nothing_is_rescored(actor):
    called = []
    with pytest.raises(NotAuthorized):
        reclassify_run(actor, RUN, reclassifier=lambda run: called.append(run) or (0, {}))
    assert called == [], "the refusal must fire before any score is overwritten"


# --------------------------------------------------------------------- OCR rescore
# Found while migrating rescore_channels.py off the repository root: control_center.py
# called rescore_channels.rescore_stale_ocr(run) directly, with no require() anywhere in
# the call chain. Control Center is itself admin-only navigation, so no admin lost anything
# by this guard landing -- but the function was importable and callable with no check at
# all, the exact "merely hidden is not a permission boundary" case this file's other guards
# already cover for workers, tuning and reclassify.
def test_admin_can_rescore_stale_ocr_channels():
    called, audit = [], FakeAudit()

    def rescorer(run):
        called.append(run)
        return 42, [(1, 10, "Low Risk / Clean", 85, "High Risk (Gambling)")]

    total, changed = rescore_stale_ocr(ADMIN, RUN, rescorer=rescorer, audit=audit)
    assert (total, called) == (42, [RUN])
    assert len(changed) == 1
    detail = audit.entries[0]["detail"]
    assert detail == {"channels_checked": 42, "channels_changed": 1}


@pytest.mark.parametrize("actor", REFUSED)
def test_a_non_admin_cannot_trigger_an_ocr_rescore_and_nothing_is_rescored(actor):
    called = []
    with pytest.raises(NotAuthorized):
        rescore_stale_ocr(actor, RUN, rescorer=lambda run: called.append(run) or (0, []))
    assert called == [], "the refusal must fire before any score is overwritten"


def test_reclassify_tolerates_an_empty_tier_map():
    updated, tiers = reclassify_run(ADMIN, RUN, reclassifier=lambda run: (0, None),
                                    audit=FakeAudit())
    assert (updated, tiers) == (0, None)


# ------------------------------------------------------------------ audit optional
def test_all_three_work_without_an_audit_log():
    workers = FakeWorkers()
    assert start_worker(ADMIN, "s", RUN, workers=workers)[0] is True
    assert stop_worker(ADMIN, "s", workers=workers)[0] is True
    assert save_crawl_tuning(ADMIN, {"MESSAGES_PER_CHANNEL": 5}, store=FakeStore())[0]
    assert reclassify_run(ADMIN, RUN, reclassifier=lambda r: (1, {}))[0] == 1
