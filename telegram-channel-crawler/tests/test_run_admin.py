"""Reset guards.

Resetting empties `default` — 2,000+ crawled channels and all their evidence, with no undo
and no backup. So these care about one thing above all: **a refusal must not reach the
RunLifecycle at all.** The fake records every call; the refusal tests assert it stayed empty.

Create, clone and delete were removed on 2026-08-25 with the rest of the per-run machinery:
one dataset exists, and no page offered them.
"""

import dataclasses

import pytest

from crawler.application.run_admin_use_case import (
    reset_run,
)
from crawler.domain.entities.analyst import Analyst, Role
from crawler.domain.policy.permissions import NotAuthorized

ANALYST = Analyst(analyst_id=1, username="a.sharma", role=Role.ANALYST)
ADMIN = Analyst(analyst_id=2, username="root", role=Role.ADMIN)
SUSPENDED_ADMIN = dataclasses.replace(ADMIN, is_active=False)


class FakeRuns:
    """Stands in for RunLifecycle. Touches nothing; records everything."""

    def __init__(self):
        self.calls = []

    def create(self, name):
        self.calls.append(("create", name))
        return f"r_{name}"

    def reset(self, run):
        self.calls.append(("reset", run))
        return 24

    def delete(self, run):
        self.calls.append(("delete", run))

    def clone(self, src, dst):
        self.calls.append(("clone", src, dst))
        return f"r_{dst}"


class FakeAudit:
    def __init__(self):
        self.entries = []

    def record(self, actor, action, *, outcome="ok", run=None, target_platform=None,
               target_key=None, detail=None):
        self.entries.append({"action": action, "run": run, "outcome": outcome,
                             "detail": detail or {}})




def test_admin_can_reset_a_run():
    runs, audit = FakeRuns(), FakeAudit()
    assert reset_run(ADMIN, "r_29th_jul", runs=runs, audit=audit) == 24
    assert runs.calls == [("reset", "r_29th_jul")]
    assert audit.entries[0]["detail"]["tables_emptied"] == 24








def test_the_default_run_can_still_be_reset():
    """Reset is the supported way to empty it — the schema survives."""
    runs = FakeRuns()
    assert reset_run(ADMIN, "default", runs=runs) == 24
    assert runs.calls == [("reset", "default")]




@pytest.mark.parametrize("actor", [ANALYST, None, SUSPENDED_ADMIN])
def test_a_non_admin_cannot_reset_a_run(actor):
    runs = FakeRuns()
    with pytest.raises(NotAuthorized):
        reset_run(actor, "r_29th_jul", runs=runs)
    assert runs.calls == []


def test_reset_works_without_an_audit_log():
    """Audit is optional everywhere; a missing log must not refuse a legitimate action."""
    runs = FakeRuns()
    reset_run(ADMIN, "b", runs=runs)
    assert len(runs.calls) == 1
