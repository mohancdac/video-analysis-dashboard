"""Re-checking a channel's websites as the report is produced.

The gate is the point: a probe leaves this machine and lands in the logs of a site the crawl
is investigating, so who may cause one is a permission and not a convenience.
"""

from datetime import datetime, timedelta, timezone

import pytest

from crawler.domain.entities.analyst import Analyst
from crawler.domain.policy.permissions import Action, Role, can
from crawler.presentation.api.routes import reports

NOW = datetime(2026, 9, 16, 12, 0, tzinfo=timezone.utc)
ANALYST = Analyst(analyst_id=2, username="asha", role=Role.ANALYST)


class Websites:
    """The websites repository, recording what it was asked to store."""

    def __init__(self, fresh=None):
        self.saved = []
        self._fresh = fresh or {}

    def save_probe_results(self, results):
        self.saved.extend(results)

    def probe_results(self, targets):
        return {t: self._fresh[t] for t in targets if t in self._fresh}


class Service:
    """A service principal: holds what a service holds, which is not `WEBSITE_PROBE`."""

    role = Role.SERVICE
    username = "complaint-dispatcher"
    is_active = True


@pytest.fixture
def probed(monkeypatch):
    calls = []

    def check_many(targets):
        calls.append(list(targets))
        return [{"target": t, "verdict": "live", "http_status": 200} for t in targets]

    monkeypatch.setattr(reports.link_check, "check_many", check_many)
    return calls


DOMAINS = [{"value": "yesspin1.com", "mentions": 9}]


# --------------------------------------------------------------------------- the gate
def test_a_service_never_causes_an_outbound_request(probed):
    """The complaint dispatcher renders reports unattended. An automatic probe per delivery is
    a different decision from an analyst pressing a button, and it is not one this makes."""
    assert not can(Role.SERVICE, Action.WEBSITE_PROBE)
    repos = {"websites": Websites()}
    out = reports.refresh_liveness(repos, DOMAINS, {}, actor=Service(), now=NOW)
    assert probed == [], "a service must not reach out"
    assert out == {}, "the stored verdicts are still used, each with its own date"


def test_an_analyst_re_checks_a_stale_host(probed):
    repos = {"websites": Websites(fresh={"yesspin1.com": {"verdict": "live"}})}
    out = reports.refresh_liveness(repos, DOMAINS, {}, actor=ANALYST, now=NOW)
    assert probed == [["yesspin1.com"]]
    assert repos["websites"].saved[0]["target"] == "yesspin1.com"
    assert out["yesspin1.com"]["verdict"] == "live"


def test_a_fresh_verdict_costs_no_request(probed):
    """Shared rows: one analyst's probe this morning is every analyst's answer today."""
    stored = {"yesspin1.com": {"checked_at": NOW - timedelta(minutes=10), "verdict": "live"}}
    repos = {"websites": Websites()}
    out = reports.refresh_liveness(repos, DOMAINS, stored, actor=ANALYST, now=NOW)
    assert probed == []
    assert out is stored


# --------------------------------------------------------------------------- never a lost report
def test_a_probe_that_blows_up_costs_the_column_and_not_the_document(monkeypatch):
    """A probe improves one section. A connection error while gathering it must not take the
    whole report with it -- the stored verdicts are still perfectly good evidence."""
    def explode(_targets):
        raise OSError("the network is on fire")

    monkeypatch.setattr(reports.link_check, "check_many", explode)
    stored = {"yesspin1.com": {"checked_at": NOW - timedelta(days=90), "verdict": "live"}}
    out = reports.refresh_liveness({"websites": Websites()}, DOMAINS, stored,
                                   actor=ANALYST, now=NOW)
    assert out is stored


def test_build_case_without_an_actor_probes_nothing(probed):
    """The default. Only the report handler passes one, so every other caller of `build_case`
    keeps the behaviour it had."""
    repos = {"websites": Websites()}
    assert reports.refresh_liveness(repos, DOMAINS, {}, actor=None, now=NOW) == {}
    assert probed == []


def test_a_signed_out_or_deactivated_caller_probes_nothing(probed):
    """`require` is what decides, so the two cases it refuses beyond the role -- nobody, and a
    revoked account -- are refused here too without a second rule being written."""
    repos = {"websites": Websites()}
    assert reports.refresh_liveness(repos, DOMAINS, {}, actor=None, now=NOW) == {}
    revoked = Analyst(analyst_id=3, username="gone", role=Role.ANALYST, is_active=False)
    assert reports.refresh_liveness(repos, DOMAINS, {}, actor=revoked, now=NOW) == {}
    assert probed == []
