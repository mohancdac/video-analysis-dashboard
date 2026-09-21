"""Re-checking a channel's websites as the report is produced.

**Two rules, and a switch between them.** With `PROBE_BEFORE_REPORT` on -- the owner's
decision of 2026-09-21 -- every report refreshes, whoever asked for it, because a document
that leaves the building carrying last week's verdicts is the failure the column exists to
prevent. With it off, the older rule stands: a probe leaves this machine and lands in the logs
of a site under investigation, so only a caller holding `WEBSITE_PROBE` causes one.

Both are tested, because both are reachable and the switch is what makes the exposure
decision reversible.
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


@pytest.fixture
def gate_closed(monkeypatch):
    """`PROBE_BEFORE_REPORT=0`: the pre-2026-09-21 rule, where the permission decides."""
    monkeypatch.setattr(reports.config, "PROBE_BEFORE_REPORT", False)


# ------------------------------------------------------- every report refreshes (the default)
def test_the_dispatcher_refreshes_even_though_it_holds_no_permission(probed):
    """The complaint dispatcher is the path that actually sends documents out, and it built
    its cases with no actor at all — so the only reports never refreshed were the ones that
    left the building. `WEBSITE_PROBE` still gates the button; it no longer decides whether a
    document carries current facts."""
    assert not can(Role.SERVICE, Action.WEBSITE_PROBE)
    repos = {"websites": Websites(fresh={"yesspin1.com": {"verdict": "live"}})}
    out = reports.refresh_liveness(repos, DOMAINS, {}, actor=Service(), now=NOW)
    assert probed == [["yesspin1.com"]]
    assert out["yesspin1.com"]["verdict"] == "live"


def test_a_report_built_with_no_actor_still_refreshes(probed):
    repos = {"websites": Websites(fresh={"yesspin1.com": {"verdict": "live"}})}
    reports.refresh_liveness(repos, DOMAINS, {}, actor=None, now=NOW)
    assert probed == [["yesspin1.com"]]


def test_a_check_from_this_hour_is_current_enough_to_print(probed):
    """Not zero: a report regenerated twice in a morning must not probe the same hosts twice.
    An hour, not `STALE_AFTER_HOURS` — a verdict from twenty-three hours ago is yesterday's
    answer wearing today's date."""
    from crawler.domain.policy import link_liveness

    assert link_liveness.REPORT_MAX_AGE_HOURS < link_liveness.STALE_AFTER_HOURS
    stored = {"yesspin1.com": {"checked_at": NOW - timedelta(minutes=20), "verdict": "live"}}
    assert reports.refresh_liveness({"websites": Websites()}, DOMAINS, stored,
                                    actor=ANALYST, now=NOW) is stored
    assert probed == []

    older = {"yesspin1.com": {"checked_at": NOW - timedelta(hours=3), "verdict": "live"}}
    reports.refresh_liveness({"websites": Websites()}, DOMAINS, older, actor=ANALYST, now=NOW)
    assert probed == [["yesspin1.com"]], "three hours old is re-checked"


# ------------------------------------------------------------- the gate, with the switch off
def test_a_service_never_causes_an_outbound_request(probed, gate_closed):
    """The complaint dispatcher renders reports unattended. An automatic probe per delivery is
    a different decision from an analyst pressing a button, and with the switch off it is not
    one this makes."""
    assert not can(Role.SERVICE, Action.WEBSITE_PROBE)
    repos = {"websites": Websites()}
    out = reports.refresh_liveness(repos, DOMAINS, {}, actor=Service(), now=NOW)
    assert probed == [], "a service must not reach out"
    assert out == {}, "the stored verdicts are still used, each with its own date"


def test_an_analyst_re_checks_a_stale_host(probed, gate_closed):
    repos = {"websites": Websites(fresh={"yesspin1.com": {"verdict": "live"}})}
    out = reports.refresh_liveness(repos, DOMAINS, {}, actor=ANALYST, now=NOW)
    assert probed == [["yesspin1.com"]]
    assert repos["websites"].saved[0]["target"] == "yesspin1.com"
    assert out["yesspin1.com"]["verdict"] == "live"


def test_a_fresh_verdict_costs_no_request(probed, gate_closed):
    """Shared rows: one analyst's probe this hour is every analyst's answer now."""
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


def test_build_case_without_an_actor_probes_nothing(probed, gate_closed):
    """With the switch off, a caller that names nobody causes nothing."""
    repos = {"websites": Websites()}
    assert reports.refresh_liveness(repos, DOMAINS, {}, actor=None, now=NOW) == {}
    assert probed == []


def test_a_signed_out_or_deactivated_caller_probes_nothing(probed, gate_closed):
    """`require` is what decides, so the two cases it refuses beyond the role -- nobody, and a
    revoked account -- are refused here too without a second rule being written."""
    repos = {"websites": Websites()}
    assert reports.refresh_liveness(repos, DOMAINS, {}, actor=None, now=NOW) == {}
    revoked = Analyst(analyst_id=3, username="gone", role=Role.ANALYST, is_active=False)
    assert reports.refresh_liveness(repos, DOMAINS, {}, actor=revoked, now=NOW) == {}
    assert probed == []
