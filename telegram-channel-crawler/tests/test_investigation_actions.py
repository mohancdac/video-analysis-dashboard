"""Analyst actions on the Investigation page.

Different emphasis from the Control Center guard tests. Most of these are things an analyst
is *supposed* to do, so the tests check that they are permitted — and that two things which
look harmless are not:

- **Domain suppression is admin-only.** It reads like a personal view filter and is not: a
  suppressed domain stops contributing to risk scores for every analyst and every future
  classification, so it can quietly lower a channel's score inside someone else's case.
- **Attribution is real now.** `requested_by` used to come from os.environ["USER"], which on
  a hosted box is the same string for everyone. These assert the actor's username reaches
  the repository.
"""

import dataclasses

import pytest

from crawler.application.investigation_actions_use_case import (
    InvestigationActionError,
    request_refetch,
    rescore_channel,
    suppress_domains,
    unsuppress_domains,
)
from crawler.domain.entities.analyst import Analyst, Role
from crawler.domain.policy.crawl_limits import MAX_REFETCH_MESSAGES
from crawler.domain.policy.permissions import Action, NotAuthorized

ANALYST = Analyst(analyst_id=1, username="a.sharma", role=Role.ANALYST)
ADMIN = Analyst(analyst_id=2, username="root", role=Role.ADMIN)
SUSPENDED = dataclasses.replace(ANALYST, is_active=False)
RUN = "r_29th_jul"
CHANNEL = 1899364938


class FakeInvestigation:
    def __init__(self, task_id=76, suppressed=3, unsuppressed=2):
        self.calls = []
        self._task_id = task_id
        self._suppressed = suppressed
        self._unsuppressed = unsuppressed

    def request_refetch(self, channel_id, limit, requested_by):
        self.calls.append(("refetch", channel_id, limit, requested_by))
        return self._task_id

    def suppress_domains(self, domains, reason, by):
        self.calls.append(("suppress", tuple(domains), reason, by))
        return self._suppressed

    def unsuppress_domains(self, domains):
        self.calls.append(("unsuppress", tuple(domains)))
        return self._unsuppressed


class FakeAudit:
    def __init__(self):
        self.entries = []

    def record(self, actor, action, *, outcome="ok", run=None, target_platform=None,
               target_key=None, detail=None):
        self.entries.append({"action": action, "outcome": outcome, "run": run,
                             "target_key": target_key, "detail": detail or {}})


# ------------------------------------------------------------------------- refetch
def test_an_analyst_can_request_a_refetch():
    """Investigating is the job — this must not need an admin."""
    repo, audit = FakeInvestigation(), FakeAudit()
    task_id, depth, message = request_refetch(ANALYST, RUN, CHANNEL, 500,
                                              investigation=repo, audit=audit)
    assert (task_id, depth) == (76, 500)
    assert "76" in message
    assert audit.entries[0]["action"] is Action.CHANNEL_REFETCH
    assert audit.entries[0]["target_key"] == str(CHANNEL)


def test_the_requesting_analysts_username_reaches_the_repository():
    """This is the whole point — requested_by was os.environ['USER'] before."""
    repo = FakeInvestigation()
    request_refetch(ANALYST, RUN, CHANNEL, 500, investigation=repo)
    assert repo.calls[0] == ("refetch", CHANNEL, 500, "a.sharma")


def test_an_excessive_depth_is_clamped_and_the_analyst_is_told():
    """The worker clamps too, but only after a task claiming a depth it will not honour."""
    repo = FakeInvestigation()
    _, depth, message = request_refetch(ANALYST, RUN, CHANNEL, 99999, investigation=repo)
    assert depth == MAX_REFETCH_MESSAGES
    assert "clamped" in message
    assert repo.calls[0][2] == MAX_REFETCH_MESSAGES


def test_a_depth_within_bounds_produces_no_clamp_notice():
    _, _, message = request_refetch(ANALYST, RUN, CHANNEL, 500,
                                    investigation=FakeInvestigation())
    assert "clamped" not in message


def test_an_already_queued_fetch_is_reported_rather_than_silently_succeeding():
    """An analyst who clicks and sees nothing assumes a broken button and clicks again."""
    repo, audit = FakeInvestigation(task_id=None), FakeAudit()
    task_id, _, message = request_refetch(ANALYST, RUN, CHANNEL, 500,
                                          investigation=repo, audit=audit)
    assert task_id is None
    assert "already queued" in message
    assert audit.entries[0]["detail"]["already_queued"] is True


def test_a_non_numeric_depth_is_refused_before_anything_is_queued():
    repo = FakeInvestigation()
    with pytest.raises(InvestigationActionError, match="whole number"):
        request_refetch(ANALYST, RUN, CHANNEL, "lots", investigation=repo)
    assert repo.calls == []


def test_the_audit_records_both_requested_and_actual_depth():
    repo, audit = FakeInvestigation(), FakeAudit()
    request_refetch(ANALYST, RUN, CHANNEL, 99999, investigation=repo, audit=audit)
    detail = audit.entries[0]["detail"]
    assert detail["requested_depth"] == 99999
    assert detail["depth"] == MAX_REFETCH_MESSAGES


@pytest.mark.parametrize("actor", [None, SUSPENDED])
def test_an_unauthenticated_or_suspended_actor_cannot_refetch(actor):
    repo = FakeInvestigation()
    with pytest.raises(NotAuthorized):
        request_refetch(actor, RUN, CHANNEL, 500, investigation=repo)
    assert repo.calls == []


# ------------------------------------------------------------------------ rescore
def test_an_analyst_can_rescore_a_single_channel():
    """Local only, no Telegram calls, one channel — unlike RUN_RECLASSIFY.

    The fake returns the shape rescore_channels.rescore_channel actually returns:
    (old_risk, old_result, new_risk, new_result). An earlier version of this test used a
    dict, which meant it exercised a branch production never reaches.
    """
    calls, audit = [], FakeAudit()

    def rescorer(run, channel_id):
        calls.append((run, channel_id))
        return 30, "Medium Risk", 72, "High Risk (Gambling)"

    result = rescore_channel(ANALYST, RUN, CHANNEL, rescorer=rescorer, audit=audit)
    assert result == (30, "Medium Risk", 72, "High Risk (Gambling)")
    assert calls == [(RUN, CHANNEL)]
    detail = audit.entries[0]["detail"]["result"]
    assert detail["risk_before"] == 30 and detail["risk_after"] == 72
    assert detail["changed"] is True


def test_an_unchanged_rescore_is_recorded_as_unchanged():
    """The question the audit exists to answer is whether the score moved."""
    audit = FakeAudit()
    rescore_channel(ANALYST, RUN, CHANNEL,
                    rescorer=lambda r, c: (72, "High Risk (Gambling)", 72,
                                           "High Risk (Gambling)"),
                    audit=audit)
    assert audit.entries[0]["detail"]["result"]["changed"] is False


def test_the_rescore_audit_detail_survives_an_unexpected_result_shape():
    """This shape has changed before; a crash mid-rescore is worse than a coarse entry."""
    audit = FakeAudit()
    rescore_channel(ANALYST, RUN, CHANNEL, rescorer=lambda r, c: "done", audit=audit)
    assert audit.entries[0]["detail"]["result"] == {"result": "done"}


def test_a_missing_channel_passes_the_falsy_result_through():
    assert rescore_channel(ANALYST, RUN, CHANNEL, rescorer=lambda r, c: None) is None


@pytest.mark.parametrize("actor", [None, SUSPENDED])
def test_an_unauthenticated_or_suspended_actor_cannot_rescore(actor):
    calls = []
    with pytest.raises(NotAuthorized):
        rescore_channel(actor, RUN, CHANNEL,
                        rescorer=lambda r, c: calls.append((r, c)))
    assert calls == []


# ----------------------------------------------------------- domain suppression
def test_suppressing_a_domain_is_admin_only():
    """It looks like a personal view filter but changes scoring for everyone."""
    repo = FakeInvestigation()
    with pytest.raises(NotAuthorized):
        suppress_domains(ANALYST, RUN, ["example.com"], "news site", investigation=repo)
    assert repo.calls == []


def test_unsuppressing_is_also_admin_only():
    repo = FakeInvestigation()
    with pytest.raises(NotAuthorized):
        unsuppress_domains(ANALYST, RUN, ["example.com"], investigation=repo)
    assert repo.calls == []


def test_an_admin_can_suppress_domains():
    repo, audit = FakeInvestigation(), FakeAudit()
    assert suppress_domains(ADMIN, RUN, ["Example.COM", "b.net"], "news",
                            investigation=repo, audit=audit) == 3
    assert repo.calls[0] == ("suppress", ("example.com", "b.net"), "news", "root")
    assert audit.entries[0]["detail"]["operation"] == "suppress"


def test_domains_are_lowercased_deduplicated_and_order_preserved():
    """Domains are stored lowercase; a duplicate would otherwise be inserted twice."""
    repo = FakeInvestigation()
    suppress_domains(ADMIN, RUN, ["B.net", "a.com", "b.NET", " a.com ", ""],
                     None, investigation=repo)
    assert repo.calls[0][1] == ("b.net", "a.com")


def test_an_admin_can_restore_domains():
    repo, audit = FakeInvestigation(), FakeAudit()
    assert unsuppress_domains(ADMIN, RUN, ["a.com"], investigation=repo, audit=audit) == 2
    assert repo.calls[0] == ("unsuppress", ("a.com",))
    assert audit.entries[0]["detail"]["operation"] == "unsuppress"


@pytest.mark.parametrize("empty", [[], None, ["", "   "]])
def test_suppressing_nothing_is_refused_rather_than_a_silent_no_op(empty):
    repo = FakeInvestigation()
    with pytest.raises(InvestigationActionError, match="at least one domain"):
        suppress_domains(ADMIN, RUN, empty, None, investigation=repo)
    assert repo.calls == []


@pytest.mark.parametrize("empty", [[], None, ["  "]])
def test_restoring_nothing_is_refused(empty):
    repo = FakeInvestigation()
    with pytest.raises(InvestigationActionError, match="at least one domain"):
        unsuppress_domains(ADMIN, RUN, empty, investigation=repo)
    assert repo.calls == []


def test_the_suppressing_admin_is_recorded_on_the_row():
    repo = FakeInvestigation()
    suppress_domains(ADMIN, RUN, ["a.com"], "why", investigation=repo)
    assert repo.calls[0][3] == "root"


# ------------------------------------------------------------------ audit optional
def test_everything_works_without_an_audit_log():
    repo = FakeInvestigation()
    assert request_refetch(ANALYST, RUN, CHANNEL, 100, investigation=repo)[0] == 76
    assert rescore_channel(ANALYST, RUN, CHANNEL, rescorer=lambda r, c: {"risk_score": 1})
    assert suppress_domains(ADMIN, RUN, ["a.com"], None, investigation=repo) == 3
