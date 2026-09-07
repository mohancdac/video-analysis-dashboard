"""What a *running* worker's budget is, versus what the roster says it should be.

The resolve cap is read once at worker startup, so editing it in the Account Manager changes
the next start and nothing about the live process. Until the runtime file existed those two
were indistinguishable in the UI and the effective value was only findable by reading a log,
so a worker could sit on a stale budget for days looking correctly configured.
"""


import pytest

import process_manager as pm
from crawler.presentation.streamlit.views import control_center as cc


@pytest.fixture
def run_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(pm, "RUN_DIR", tmp_path)
    return tmp_path


# --------------------------------------------------------------------------- the sidecar
def test_runtime_round_trips(run_dir):
    pm.write_worker_runtime("s1", {"resolves_per_hour": 40, "invite_checks_per_hour": 5})
    assert pm.read_worker_runtime("s1") == {"resolves_per_hour": 40,
                                            "invite_checks_per_hour": 5}


def test_a_worker_that_never_wrote_one_reads_empty_not_an_error(run_dir):
    assert pm.read_worker_runtime("never-started") == {}


def test_a_corrupt_runtime_file_does_not_break_the_page(run_dir):
    """It is read on every Control Center rerun; a half-written file must not raise."""
    (run_dir / "crawler_worker_s1.runtime.json").write_text("{not json")
    assert pm.read_worker_runtime("s1") == {}


def test_writing_never_raises(run_dir, monkeypatch):
    """Best-effort by contract: this runs inside a crawl, which is worth far more."""
    monkeypatch.setattr(pm, "RUN_DIR", run_dir / "nope" / "deeper")
    pm.write_worker_runtime("s1", {"resolves_per_hour": object()})  # unserializable


# --------------------------------------------------------------------------- what is shown
def _st_info(**runtime):
    return {"session_name": "s1", "runtime": dict(runtime)}


def test_a_stopped_worker_claims_no_budget():
    line, warning = cc._budget_lines(_st_info(resolves_per_hour=40), running=False)
    assert line == "" and warning == ""


def test_the_live_budget_is_shown(monkeypatch):
    monkeypatch.setattr(cc, "_configured_rph", lambda _s: 40)
    line, warning = cc._budget_lines(
        _st_info(resolves_per_hour=40, invite_checks_per_hour=5), running=True)
    assert "40/hr" in line and "invites 5/hr" in line
    assert warning == ""


def test_drift_from_the_roster_is_stated_outright(monkeypatch):
    """The whole point. Two small numbers differing is not something to leave to be noticed."""
    monkeypatch.setattr(cc, "_configured_rph", lambda _s: 50)
    line, warning = cc._budget_lines(_st_info(resolves_per_hour=20), running=True)
    assert "20/hr" in line
    assert "20/hr" in warning and "50/hr" in warning
    assert "restart" in warning.lower()


def test_a_worker_predating_the_file_says_unknown_rather_than_guessing(monkeypatch):
    """Showing the configured value here would assert something unverified — exactly the
    confusion this exists to remove."""
    monkeypatch.setattr(cc, "_configured_rph", lambda _s: 50)
    line, warning = cc._budget_lines(_st_info(), running=True)
    assert "unknown" in line
    assert warning == ""
