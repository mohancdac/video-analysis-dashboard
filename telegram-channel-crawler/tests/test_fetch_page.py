"""The Fetch page: the queue has to be legible before an account is chosen.

A pin is exclusive — `claim_next_task` gates on `params.account_id` — so a task named for a
busy crawler waits behind everything else pinned to it however idle the others are. Nothing on
the page said so, and the failure was an analyst watching a queued job with no way to know that
naming a different account would have started it immediately.

Driven under AppTest with `deps.launch` replaced, so no database is involved.
"""

import pathlib
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

import pytest
from streamlit.testing.v1 import AppTest

import process_manager as pm
from crawler.presentation.streamlit import deps, launcher
from crawler.presentation.streamlit.views import fetch

HARNESS = str(pathlib.Path(__file__).parent / "apps" / "fetch_page_harness.py")


class FakeInvestigation:
    def __init__(self, pressure=(), channel=None, tasks=()):
        self._pressure, self._channel = list(pressure), channel
        self._tasks = list(tasks)
        self.pending_calls = []

    def queue_pressure(self):
        return self._pressure

    def pending_tasks(self, limit=60, human_only=True):
        self.pending_calls.append({"human_only": human_only})
        return self._tasks

    def find_channel(self, numeric_id=None, handle=None):
        return self._channel

    def message_id_range(self, channel_id):
        return None, None

    def unfinished_launches(self, requested_by=None, limit=5):
        return []

    def chain(self, launch_id):
        return []


class FakeAccounts:
    def __init__(self, readers=None, joiners=()):
        self._readers = [1] if readers is None else list(readers)
        self._joiners = [dict(j, capability="JOIN_REQUIRED") for j in joiners]

    def roster(self):
        return [{"account_id": 1, "name": "Shinchan", "session_file": "s1.session",
                 "is_active": True, "in_flood": False, "resolves_used": 0},
                {"account_id": 3, "name": "acct-three", "session_file": "s3.session",
                 "is_active": True, "in_flood": False, "resolves_used": 0}]

    def for_channel(self, channel_id, capabilities=("MEMBER", "READABLE")):
        if "JOIN_REQUIRED" in capabilities:
            # What the card asks for when nothing can read the channel: everything with any
            # relationship to it, so a JOIN_REQUIRED account can be named as the remedy.
            return [{"account_id": a, "name": f"acct-{a}", "capability": "READABLE"}
                    for a in self._readers] + [dict(a) for a in self._joiners]
        return [{"account_id": a} for a in self._readers]


def row(account_id, pending, running=0, human=0, since_minutes=None, requesters=()):
    return {"account_id": account_id,
            "label": f"Crawler {account_id} · session{account_id}" if account_id else None,
            "pending": pending, "running": running, "pending_human": human,
            "waiting_since": (datetime.now(timezone.utc) - timedelta(minutes=since_minutes)
                              if since_minutes is not None else None),
            "requesters": list(requesters)}


@pytest.fixture
def page(monkeypatch):
    def build(pressure=(), channel=None, tasks=(), readers=None, joiners=(), workers=()):
        # `workers` maps session name -> uptime in seconds. The uptime is the point:
        # a claim older than it cannot belong to the process now running.
        repo = FakeInvestigation(pressure=pressure, channel=channel, tasks=tasks)
        accounts = FakeAccounts(readers, joiners)

        @contextmanager
        def fake_launch(run):
            yield repo, accounts, object(), object()

        monkeypatch.setattr(deps, "launch", fake_launch)
        monkeypatch.setattr(launcher.deps, "launch", fake_launch)
        monkeypatch.setattr(fetch.deps, "launch", fake_launch)
        # A parameter, not a constant: whether a worker is alive for the claiming account is
        # exactly what separates "running" from "orphaned" on a CLAIMED row.
        monkeypatch.setattr(pm, "get_all_worker_statuses",
                            lambda: [{"session_name": w, "running": True, "uptime": up}
                                     for w, up in dict(workers).items()])
        monkeypatch.setattr(pm, "is_session_authorized", lambda s: True)
        monkeypatch.setattr(pm, "load_accounts", lambda: [])
        app = AppTest.from_file(HARNESS, default_timeout=30)
        app.repo = repo
        return app
    return build


def texts(app):
    parts = [m.value for m in app.markdown] + [c.value for c in app.caption]
    parts += [i.value for i in app.info] + [w.value for w in app.warning]
    parts += [e.value for e in app.error] + [s.value for s in app.success]
    parts += [h.value for h in app.subheader] + [t.value for t in app.title]
    return " ".join(parts)


# ------------------------------------------------------------------- the queue is visible
def test_a_busy_account_says_how_much_is_waiting_and_who_put_it_there(page):
    app = page(pressure=[row("3", pending=12, running=1, human=12, since_minutes=40,
                             requesters=["asha", "vedant"])]).run()
    body = texts(app)
    assert "12 waiting" in body
    assert "1 running" in body
    assert "asha" in body and "vedant" in body      # "12 from one bulk run" reads differently


def test_the_shared_pool_separates_crawl_backlog_from_human_requests(page):
    """The pool holds thousands of DISCOVERED tasks. Someone deciding where to queue a request
    needs the handful a person is waiting on, not the crawl's own backlog."""
    app = page(pressure=[row(None, pending=3290, running=6, human=3)]).run()
    body = texts(app)
    assert "3,290" in body
    assert "3 requested by a person" in body


def test_an_empty_queue_says_a_fetch_will_start_immediately(page):
    app = page(pressure=[]).run()
    assert "start immediately" in texts(app)


def test_with_nothing_pinned_the_pool_is_recommended(page):
    app = page(pressure=[row(None, pending=40, running=2, human=1)]).run()
    assert "Any available crawler" in texts(app)


def test_the_exclusivity_of_a_pin_is_stated_not_left_to_be_discovered(page):
    """The whole reason this panel exists: a pinned task does not fall back."""
    app = page(pressure=[row("3", pending=5, human=5, since_minutes=10)]).run()
    body = texts(app)
    assert "no other" in body or "and no other" in body


# ------------------------------------------------------------------------ the hand-over
def test_a_channel_named_in_the_url_prefills_by_handle_not_by_id(page):
    """Investigation hands over with `?channel=<id>`. A bare number in the target box is
    correct and unreadable, and that box is what somebody checks before spending budget."""
    app = page(pressure=[], channel={"channel_id": 42, "username": "rummyking"})
    app.query_params["channel"] = "42"
    app.run()
    assert app.text_input(key="launch_target").value == "@rummyking"


def test_a_private_channel_falls_back_to_its_id(page):
    app = page(pressure=[], channel={"channel_id": 42, "username": None})
    app.query_params["channel"] = "42"
    app.run()
    assert app.text_input(key="launch_target").value == "42"


def test_a_handle_typed_on_the_investigation_page_arrives_as_text(page):
    """The unknown-handle hand-off sends `?channel=@something`, not an id."""
    app = page(pressure=[])
    app.query_params["channel"] = "@never_seen"
    app.run()
    assert app.text_input(key="launch_target").value == "@never_seen"


def test_the_page_links_back_to_the_case_file(page):
    app = page(pressure=[], channel={"channel_id": 42, "username": "rummyking"})
    app.query_params["channel"] = "42"
    app.run()
    assert "investigation?channel=42" in texts(app)


# ------------------------------------------------------- the queue, drawn as a queue
def qtask(task_id, status="PENDING", who="asha", task_type="FETCH_HISTORY",
          channel_id=42, params=None, minutes=5):
    from datetime import datetime, timedelta, timezone
    base = {"requested_by": who}
    return {"task_id": task_id, "task_type": task_type, "status": status,
            "channel_id": channel_id, "target_identifier": None, "origin": 30, "priority": 0,
            "created_at": datetime.now(timezone.utc) - timedelta(minutes=minutes),
            "started_at": datetime.now(timezone.utc) - timedelta(minutes=1),
            "params": {**base, **(params or {})}, "progress": None, "progress_at": None,
            "assigned_to": None, "last_error": None}


def test_the_queue_lists_every_job_at_once_not_one_at_a_time(page):
    """It was a selectbox, which shows one item, hides position and hides how long anything
    has waited. A queue is a thing you scan."""
    app = page(pressure=[], tasks=[qtask(1, who="asha"), qtask(2, who="ravi"),
                                   qtask(3, who="meera")]).run()
    body = texts(app)
    for name in ("asha", "ravi", "meera"):
        assert name in body, f"{name}'s job is not on the page"


def test_each_waiting_job_has_its_own_controls(page):
    """Acting on a job must not be "find it, then select it, then act"."""
    app = page(pressure=[], tasks=[qtask(1), qtask(2)]).run()
    keys = {b.key for b in app.button}
    assert {"qm_move_1", "qm_cancel_1", "qm_move_2", "qm_cancel_2"} <= keys


def test_a_running_job_offers_no_controls(page):
    """A CLAIMED row is being written to by a worker right now."""
    app = page(pressure=[], tasks=[qtask(7, status="CLAIMED")]).run()
    keys = {b.key for b in app.button}
    assert "qm_move_7" not in keys and "qm_cancel_7" not in keys


def test_an_impossible_pin_is_explained_on_the_row(page):
    """The stall that took SQL to clear. The row can answer this itself."""
    app = page(pressure=[], tasks=[qtask(9, params={"account_id": "3",
                                                    "account_label": "acct-three"})],
               readers=[1]).run()
    assert "no read access" in texts(app)


def test_a_job_whose_channel_nobody_can_read_names_the_remedy(page):
    """"No crawler has read access" left somebody staring at an empty control. The account
    holding JOIN_REQUIRED is one join away, and that is the actionable fact."""
    app = page(pressure=[], tasks=[qtask(11)], readers=[],
               joiners=[{"account_id": 6, "name": "doremon"}]).run()
    body = texts(app)
    assert "no crawler to choose" in body
    assert "doremon" in body, "the account that can join is not named"
    assert "Control Center" in body


def test_with_nobody_able_to_join_either_it_says_to_relaunch_by_invite(page):
    """Importing an invite is what grants access; a fetch cannot grant its own."""
    app = page(pressure=[], tasks=[qtask(11)], readers=[], joiners=[]).run()
    body = texts(app)
    assert "no crawler to choose" in body
    assert "t.me/+invite" in body


def test_the_task_id_is_on_every_row(page):
    """The only durable handle on a job: what the logs print and what somebody comes back
    asking about. Position changes as the queue drains; the id does not."""
    app = page(pressure=[], tasks=[qtask(15362), qtask(14108, status="CLAIMED")]).run()
    body = texts(app)
    assert "task #15362" in body and "task #14108" in body


def test_the_crawls_own_backlog_is_not_shown(page):
    """3,434 rows nobody is waiting on would bury the handful somebody pressed a button for."""
    app = page(pressure=[], tasks=[qtask(1)]).run()
    app.repo.pending_calls  # recorded by the fake
    assert app.repo.pending_calls == [{"human_only": True}]


def test_an_empty_queue_says_everything_finished(page):
    app = page(pressure=[], tasks=[]).run()
    assert "Nothing anybody is waiting on" in texts(app)


# ----------------------------------------------------- a claim with nothing behind it
def stale(task_id, account="1", minutes=190):
    """A CLAIMED row whose worker is gone — what a console restart leaves behind."""
    from datetime import datetime, timedelta, timezone
    t = qtask(task_id, status="CLAIMED")
    t["assigned_to"] = account
    t["progress"] = {"stage": "fetching", "done": 1275, "note": "875 kept"}
    t["progress_at"] = datetime.now(timezone.utc) - timedelta(minutes=minutes)
    t["started_at"] = datetime.now(timezone.utc) - timedelta(minutes=minutes + 5)
    return t


def test_a_claim_with_no_live_worker_is_not_called_running(page):
    """It said "Running — it cannot be moved or withdrawn until it finishes", which was wrong
    on both halves: nothing was running, and it would not finish."""
    app = page(pressure=[], tasks=[stale(14108)], workers={}).run()
    body = texts(app)
    assert "This is not running" in body
    assert "blocks any replacement fetch" in body


def test_an_orphaned_claim_can_be_returned_to_the_queue(page):
    app = page(pressure=[], tasks=[stale(14108)], workers={}).run()
    assert "qm_release_14108" in {b.key for b in app.button}


def test_a_claim_held_by_a_live_worker_is_left_alone(page):
    """A worker mid-flood-wait reports nothing for hours and is perfectly healthy, so staleness
    alone must not condemn it. This worker has been up longer than the claim, so the claim is
    plausibly still its own."""
    app = page(pressure=[], tasks=[stale(14108, account="1", minutes=190)],
               workers={"s1": 200 * 60}).run()
    body = texts(app)
    assert "This is not running" not in body
    assert "qm_release_14108" not in {b.key for b in app.button}


def test_a_restarted_worker_does_not_adopt_an_older_claim(page):
    """The case that reached the page. After a restart every account has a live worker again,
    so "is a worker up for this account" answers yes — while the claim it is being asked about
    was made by a process that no longer exists. Five workers up 610 seconds were reported as
    running claims 4.7 hours old."""
    app = page(pressure=[], tasks=[stale(14108, account="1", minutes=282)],
               workers={"s1": 610}).run()
    assert "This is not running" in texts(app)
    assert "qm_release_14108" in {b.key for b in app.button}
