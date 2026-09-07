"""The launch panel, driven through Streamlit.

The use case is covered by `test_launch_investigation.py` and the rules by
`test_fetch_window.py`. What can only go wrong in the view is here, and all of it is about a
person waiting on a page believing something that is not true:

- the plan shown before the button is pressed must be the plan that runs;
- a narrowed read must warn that the score will not move, because the score not moving is
  otherwise indistinguishable from the channel being clean;
- a refusal is a message, not a traceback;
- an account that cannot take the work is shown, and labelled, rather than missing.

No database and no Telegram: `deps.launch` and `process_manager` are both replaced.
"""

from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

import process_manager as pm
from crawler.domain.policy import progress as pp
from crawler.presentation.streamlit import deps, launcher

HARNESS = str(Path(__file__).parent / "apps" / "launcher_harness.py")

ROSTER = [
    {"account_id": 1, "name": "acct-one", "session_file": "one.session", "status": "healthy",
     "is_active": True, "flood_until": None, "in_flood": False, "last_activity": None,
     "resolves_used": 0},
    {"account_id": 3, "name": "acct-three", "session_file": "three.session",
     "status": "flood", "is_active": True,
     "flood_until": datetime.now() + timedelta(hours=2), "in_flood": True,
     "last_activity": None, "resolves_used": 0},
    {"account_id": 4, "name": "acct-retired", "session_file": "four.session",
     "status": "healthy", "is_active": False, "flood_until": None, "in_flood": False,
     "last_activity": None, "resolves_used": 0},
]


def spent_roster():
    """The roster with account 1 at its hourly resolve cap.

    999 rather than the exact cap: the cap comes from `account_manager`, which reads a JSON
    file this test does not own, so a number that is unambiguously over it is the stable
    assertion.
    """
    return [dict(a, resolves_used=999) if a["account_id"] == 1 else dict(a) for a in ROSTER]

KNOWN = {"channel_id": 555, "username": "rummyking", "title": "Rummy King",
         "status": "DONE", "last_crawled": None, "risk_score": 60,
         "classifier_result": "High Risk (Gambling)"}


class FakeInvestigation:
    def __init__(self, known=KNOWN, chain=(), unfinished=(), settled=None, invites=()):
        self._settled = settled
        self._invites = set(invites)
        self.known = known
        self._chain = list(chain)
        self._unfinished = list(unfinished)
        self.calls = []

    def find_channel(self, numeric_id=None, handle=None):
        return self.known

    def is_invite(self, identifier):
        return identifier in self._invites

    def open_fetch_task(self, channel_id):
        return None

    def request_refetch(self, channel_id, limit, requested_by, params=None):
        self.calls.append(("request_refetch", channel_id, limit, params))
        return 42

    def queue_resolve(self, target, origin, params=None):
        self.calls.append(("queue_resolve", target.identifier, origin, target.kind, params))
        return 77, True

    def message_id_range(self, channel_id):
        return (1200, 9800)

    def settled_as(self, identifier):
        return self._settled

    def clear_settled(self, identifier):
        self.calls.append(("clear_settled", identifier))
        self._settled = None
        return 1

    def chain(self, launch_id):
        return self._chain

    def unfinished_launches(self, requested_by=None, limit=5):
        self.calls.append(("unfinished_launches", requested_by))
        return self._unfinished


class FakeAccounts:
    def __init__(self, roster=None):
        self._roster = roster if roster is not None else ROSTER

    def roster(self):
        return self._roster

    def for_channel(self, channel_id):
        return [ROSTER[0]]


class FakeRegistry:
    """The global seed registry, which records that a human nominated a target."""

    def __init__(self, known=None):
        self._known = known
        self.remembered = []

    def lookup(self, target):
        return self._known

    def remember(self, target, *, actor=None, campaign=None, note=None):
        self.remembered.append({"kind": target.kind, "identifier": target.identifier,
                                "by": getattr(actor, "username", None),
                                "campaign": campaign, "note": note})
        return {"identifier": target.identifier}, True


class FakeAudit:
    def __init__(self):
        self.entries = []

    def record(self, actor, action, **kwargs):
        self.entries.append({"action": action, **kwargs})


@pytest.fixture
def panel(monkeypatch):
    """An AppTest over the panel, with the database and every process call replaced.

    Returns a factory so a test can supply its own repository and then read back what the
    panel asked it for.
    """
    def build(investigation=None, chain=(), workers=(), started=(True, "started"),
              unfinished=(), roster=None, settled=None, invites=()):
        repo = investigation or FakeInvestigation(chain=chain, unfinished=unfinished,
                                                  settled=settled, invites=invites)
        audit = FakeAudit()
        accounts = FakeAccounts(roster)

        seed_registry = FakeRegistry()

        @contextmanager
        def fake_launch(run):
            yield repo, accounts, seed_registry, audit

        monkeypatch.setattr(deps, "launch", fake_launch)
        monkeypatch.setattr(launcher.deps, "launch", fake_launch)
        monkeypatch.setattr(pm, "get_all_worker_statuses",
                            lambda: [{"session_name": s, "running": True} for s in workers])
        monkeypatch.setattr(pm, "is_session_authorized", lambda s: True)
        monkeypatch.setattr(pm, "load_accounts", lambda: [])
        monkeypatch.setattr(pm, "start_oneshot_worker",
                            lambda **kwargs: started)
        app = AppTest.from_file(HARNESS, default_timeout=30)
        app.repo, app.audit, app.registry = repo, audit, seed_registry
        return app
    return build


def texts(app):
    """Every rendered string, so a test can assert on what an analyst would read."""
    parts = [m.value for m in app.markdown] + [c.value for c in app.caption]
    parts += [i.value for i in app.info] + [w.value for w in app.warning]
    parts += [e.value for e in app.error] + [s.value for s in app.success]
    parts += [h.value for h in app.subheader] + [h.value for h in app.header]
    # `st.progress` has no AppTest accessor of its own; its label lives on the element.
    parts += [getattr(e, "text", "") for e in app.get("progress")]
    return "\n".join(str(p) for p in parts)


def bars(app):
    """The progress bars on the page, as (fraction, label) pairs.

    A bar with no denominator must not be drawn at all, so its *absence* is the assertion in
    half of these tests -- see `progress.fraction`.
    """
    return [(e.value / 100, getattr(e, "text", "")) for e in app.get("progress")]


# ------------------------------------------------------------------------------ the controls
def test_the_panel_renders_without_a_channel(panel):
    app = panel().run()
    assert not app.exception


def test_every_fetch_option_is_offered(panel):
    """"All the options Telethon will run" is the requirement. A control missing here is a
    capability the page claims to have and does not."""
    app = panel().run()
    keys = {w.key for w in app.number_input} | {w.key for w in app.text_input}
    keys |= {w.key for w in app.radio} | {w.key for w in app.selectbox}
    keys |= {w.key for w in app.checkbox}
    for expected in ("launch_depth", "launch_direction", "launch_search", "launch_media",
                     "launch_account", "launch_target", "launch_use_before",
                     "launch_use_stop"):
        assert expected in keys, f"{expected} is not on the page"
    # Message ids are deliberately absent. They asked an analyst for Telegram's internal
    # numbering -- unknowable, and the pair let somebody queue a provably empty window that
    # then let the classifier stamp two channels 0/100. A date and a count say the same things
    # a person actually means. The domain still parses `after_id`/`before_id` for the 31 tasks
    # already queued with them; see `tests/test_fetch_window.py`.
    for gone in ("launch_after_id", "launch_before_id"):
        assert gone not in keys, f"{gone} is back on the page"


def test_the_plan_is_shown_before_anything_is_spent(panel):
    app = panel().run()
    assert "500 messages" in texts(app)
    assert "newest first" in texts(app)


def test_the_plan_follows_the_controls(panel):
    app = panel().run()
    app.radio(key="launch_direction").set_value("Oldest first").run()
    assert "oldest first" in texts(app)


# --------------------------------------------------------------- the claim a narrowed read makes
def test_a_narrowed_read_warns_that_the_score_will_not_move(panel):
    """Otherwise a score that does not change is indistinguishable from a channel that is
    clean, and the analyst who narrowed the search is the one least able to notice."""
    app = panel().run()
    app.text_input(key="launch_search").set_value("upi").run()
    assert "not" in texts(app) and "recomputed" in texts(app)


def test_a_plain_read_carries_no_such_warning(panel):
    app = panel().run()
    assert "recomputed" not in texts(app)


def test_a_search_says_it_uses_a_different_telegram_call(panel):
    app = panel().run()
    app.text_input(key="launch_search").set_value("upi").run()
    assert "rate limit" in texts(app)


# --------------------------------------------------------------------------- the account list
def test_the_pool_is_the_default(panel):
    app = panel().run()
    assert app.selectbox(key="launch_account").value is None


def test_an_account_in_a_flood_wait_is_shown_and_labelled(panel):
    """Hiding it turns "why is this greyed out" into "why is this missing", which has no
    answer on the page."""
    app = panel().run()
    labels = " | ".join(str(o) for o in app.selectbox(key="launch_account").options)
    assert "acct-three" in labels
    assert "in a flood wait" in labels


def test_every_account_appears_including_the_inactive_one(panel):
    app = panel().run()
    labels = " | ".join(str(o) for o in app.selectbox(key="launch_account").options)
    for name in ("acct-one", "acct-three", "acct-retired"):
        assert name in labels
    assert "inactive" in labels


def test_an_account_with_no_worker_up_says_so_rather_than_looking_ready(panel):
    app = panel(workers=("one",)).run()
    labels = " | ".join(str(o) for o in app.selectbox(key="launch_account").options)
    assert "worker running" in labels
    assert "no worker up" in labels


# -------------------------------------------------------------------------------- submitting
def test_pressing_the_button_queues_the_window_the_analyst_built(panel):
    app = panel().run()
    app.text_input(key="launch_target").set_value("@rummyking").run()
    app.number_input(key="launch_depth").set_value(1200).run()
    app.radio(key="launch_direction").set_value("Oldest first").run()
    app.button(key="launch_go").click().run()

    call = next(c for c in app.repo.calls if c[0] == "request_refetch")
    assert call[2] == 1200
    assert call[3]["oldest_first"] is True




def test_the_button_is_disabled_with_no_target(panel):
    app = panel().run()
    assert app.button(key="launch_go").disabled


def test_a_refusal_is_a_message_not_a_traceback(panel):
    """An unparseable target is somebody's typo, not an exception."""
    app = panel().run()
    app.text_input(key="launch_target").set_value("!!").run()
    app.button(key="launch_go").click().run()
    assert not app.exception
    assert "!!" in texts(app) or "parse" in texts(app).lower()


def test_the_target_box_follows_the_channel_the_page_is_on(panel):
    app = panel().run()
    assert app.text_input(key="launch_target").value == ""


# --------------------------------------------------------------------------------- progress
def task(**kwargs):
    base = {"task_id": 1, "task_type": "FETCH_HISTORY", "status": "PENDING",
            "channel_id": 555, "target_identifier": None, "params": {"limit": 3000},
            "progress": None, "progress_at": None, "last_error": None, "retry_count": 0,
            "assigned_to": None, "origin": 3, "created_at": None, "started_at": None,
            "finished_at": None}
    base.update(kwargs)
    return base


def test_nothing_is_drawn_when_nothing_was_launched(panel):
    app = panel().run()
    assert "What the crawler is doing" not in texts(app)


def test_a_running_fetch_shows_a_bar_with_its_real_denominator(panel):
    app = panel(chain=[task(status="CLAIMED",
                            progress={"stage": pp.FETCHING, "done": 750, "total": 3000},
                            progress_at=datetime.now(timezone.utc))]).run()
    app.session_state["launch_active"] = {"launch_id": "abc", "task_id": 1}
    app.run()
    assert "What the crawler is doing" in texts(app)
    fraction, label = bars(app)[0]
    assert 0.2 < fraction < 0.3
    assert "750" in label and "3,000" in label


def test_a_resolve_shows_no_bar_because_it_has_no_denominator(panel):
    app = panel(chain=[task(task_type="RESOLVE_ENTITY", status="CLAIMED", channel_id=None,
                            target_identifier="brandnew",
                            progress={"stage": pp.RESOLVING},
                            progress_at=datetime.now(timezone.utc))]).run()
    app.session_state["launch_active"] = {"launch_id": "abc", "task_id": 1}
    app.run()
    assert bars(app) == []
    assert "Asking Telegram" in texts(app)


def test_a_quiet_task_is_reported_as_quiet(panel):
    """The last count must not sit on screen looking current after the worker has stopped."""
    old = datetime.now(timezone.utc) - timedelta(seconds=pp.STALE_AFTER_SECONDS + 60)
    app = panel(chain=[task(status="CLAIMED",
                            progress={"stage": pp.FETCHING, "done": 750, "total": 3000},
                            progress_at=old)]).run()
    app.session_state["launch_active"] = {"launch_id": "abc", "task_id": 1}
    app.run()
    assert "No word from this task" in texts(app)


def test_a_failure_shows_the_reason_already_recorded(panel):
    app = panel(chain=[task(status="FAILED", last_error="ChannelPrivate: needs a join")]).run()
    app.session_state["launch_active"] = {"launch_id": "abc", "task_id": 1}
    app.run()
    assert "ChannelPrivate" in texts(app)


def test_a_finished_narrowed_read_says_the_score_was_left_alone(panel):
    app = panel(chain=[task(status="DONE",
                            params={"limit": 3000, "search": "upi"})]).run()
    app.session_state["launch_active"] = {"launch_id": "abc", "task_id": 1}
    app.run()
    assert "Re-scan stored messages" in texts(app)


def test_the_whole_chain_is_shown_not_only_the_row_that_was_queued(panel):
    """A launch against an unknown handle finishes its resolve long before the work starts.
    Following only the first row would report the job as done at that moment."""
    app = panel(chain=[task(task_id=1, task_type="RESOLVE_ENTITY", status="DONE",
                            channel_id=None, target_identifier="brandnew"),
                       task(task_id=2, task_type="FETCH_HISTORY", status="CLAIMED",
                            progress={"stage": pp.FETCHING, "done": 100, "total": 3000},
                            progress_at=datetime.now(timezone.utc))]).run()
    app.session_state["launch_active"] = {"launch_id": "abc", "task_id": 1}
    app.run()
    rendered = texts(app)
    assert "Identify the channel" in rendered
    assert "Read the messages" in rendered


def test_a_chain_that_has_been_cleared_says_so(panel):
    app = panel(chain=[]).run()
    app.session_state["launch_active"] = {"launch_id": "abc", "task_id": 1}
    app.run()
    assert "no longer in the queue" in texts(app)


# ============================================================ surviving a browser reload
def test_a_reload_keeps_watching_the_job(panel):
    """A reload is a brand new Streamlit session, so anything held only in session state is
    gone while the job it was following carries on running, unwatched. The launch id lives in
    the URL for exactly this."""
    app = panel(chain=[task(status="CLAIMED",
                            progress={"stage": pp.FETCHING, "done": 10, "total": 3000},
                            progress_at=datetime.now(timezone.utc))])
    app.query_params["launch"] = "abc123"
    app.run()
    assert "What the crawler is doing" in texts(app)
    assert app.session_state["launch_active"]["launch_id"] == "abc123"


def test_launching_puts_the_id_in_the_url(panel):
    app = panel().run()
    app.text_input(key="launch_target").set_value("@rummyking").run()
    app.button(key="launch_go").click().run()
    assert app.query_params.get("launch")


def test_an_unfinished_job_is_offered_when_nothing_is_being_followed(panel):
    """Silence here would be the same claim as "nothing is running", and those differ."""
    app = panel(unfinished=[{"launch_id": "old1", "task_id": 5, "task_type": "FETCH_HISTORY",
                             "status": "CLAIMED", "channel_id": 555,
                             "target_identifier": None, "params": {"limit": 3000},
                             "progress": None, "progress_at": None, "created_at": None}]).run()
    assert "still running from an earlier visit" in texts(app)


def test_nothing_is_offered_when_nothing_is_unfinished(panel):
    app = panel(unfinished=[]).run()
    assert "still running from an earlier visit" not in texts(app)


def test_the_unfinished_list_is_scoped_to_this_analyst(panel):
    """Their own work is what they came back for. Everybody else's is the Control Center."""
    app = panel().run()
    assert ("unfinished_launches", "probe") in app.repo.calls


# ============================================================ an account that cannot take work
def test_the_resolve_budget_is_on_every_label(panel):
    """The reason a real request sat PENDING with no error on 2026-08-11: pinned to an account
    at 20/20, and a pinned task is claimable by no other."""
    app = panel().run()
    labels = " | ".join(str(o) for o in app.selectbox(key="launch_account").options)
    assert "resolves" in labels


def test_a_pinned_resolve_with_no_budget_says_why_it_is_waiting(panel):
    """The exact stall an analyst hit: pinned to an account at its hourly cap, sitting PENDING
    with no assignment, no error and no reason. "Queued" was true and useless."""
    app = panel(chain=[task(task_id=1, task_type="RESOLVE_ENTITY", status="PENDING",
                            channel_id=None, target_identifier="IuLh62A9WFJkNzJl",
                            params={"all": True, "account_id": "1",
                                    "account_label": "acct-one"})],
                roster=spent_roster()).run()
    app.session_state["launch_active"] = {"launch_id": "abc", "task_id": 1}
    app.run()
    rendered = texts(app)
    assert "resolve budget" in rendered
    assert "pinned" in rendered
    assert "rolling hour" in rendered


def test_an_unpinned_resolve_with_a_free_account_does_not_claim_to_be_stuck(panel):
    app = panel(chain=[task(task_id=1, task_type="RESOLVE_ENTITY", status="PENDING",
                            channel_id=None, target_identifier="brandnew",
                            params={"limit": 500})]).run()
    app.session_state["launch_active"] = {"launch_id": "abc", "task_id": 1}
    app.run()
    assert "Waiting because" not in texts(app)


def test_a_running_task_is_not_told_why_it_is_waiting(panel):
    """Once something has claimed it, the stage says more than any inference could."""
    app = panel(chain=[task(status="CLAIMED", params={"limit": 500, "account_id": "1"},
                            progress={"stage": pp.FETCHING, "done": 5, "total": 500},
                            progress_at=datetime.now(timezone.utc))]).run()
    app.session_state["launch_active"] = {"launch_id": "abc", "task_id": 1}
    app.run()
    assert "Waiting because" not in texts(app)


def test_a_pinned_fetch_on_a_channel_it_cannot_read_says_so(panel):
    """The stall that took a real request out of the queue entirely: pinned to an account with
    no `channel_access` row. An access_hash is issued per account, so `claim_next_task` never
    offers it the task, and the pin stops the account that *can* read it from taking over."""
    # Account 3 is in the roster (so the "unknown account" branch does not fire first) and is
    # not among the readers, which is exactly the live shape.
    row = task(task_id=1, status="PENDING", channel_id=555,
               params={"limit": 500, "account_id": "3", "account_label": "acct-three"})
    row["_readers"] = [1]
    app = panel(chain=[row]).run()
    app.session_state["launch_active"] = {"launch_id": "abc", "task_id": 1}
    app.run()
    rendered = texts(app)
    assert "no read access" in rendered
    assert "per account" in rendered


def test_a_pinned_fetch_on_a_channel_it_can_read_is_not_flagged(panel):
    row = task(task_id=1, status="PENDING", channel_id=555,
               params={"limit": 500, "account_id": "1", "account_label": "acct-one"})
    row["_readers"] = [1]
    app = panel(chain=[row]).run()
    app.session_state["launch_active"] = {"launch_id": "abc", "task_id": 1}
    app.run()
    assert "no read access" not in texts(app)


def test_an_invite_that_needs_approval_reports_that_nothing_was_read(panel):
    """The resolve succeeds and queues nothing, so "Finished" against zero messages would be
    the most misleading thing the panel could say."""
    app = panel(chain=[task(task_id=1, task_type="RESOLVE_ENTITY", status="DONE",
                            channel_id=None, target_identifier="IuLh62A9WFJkNzJl",
                            progress={"stage": pp.DONE,
                                      "note": "invite not followed: this channel approves "
                                              "join requests by hand"})]).run()
    app.session_state["launch_active"] = {"launch_id": "abc", "task_id": 1}
    app.run()
    rendered = texts(app)
    assert "Nothing was read" in rendered
    assert "approves join requests" in rendered
    assert "different account" in rendered


# ------------------------------------------------- the stricter budget, which actually binds
def invite_spent_roster():
    """Resolve budget free, invite budget spent — the state that stalled task 14831.

    The distinction is the whole point: account 3 sat at 5 resolves of 50 and looked completely
    free, while its invite budget was 5/5 and `claim_next_task` would not offer it the task.
    """
    return [dict(a, resolves_used=0, invites_used=999) for a in ROSTER]


def test_a_pinned_invite_resolve_names_the_invite_budget_not_the_resolve_budget(panel):
    """Task 14831: pinned to account 3, resolve budget 5/50 and invite budget 5/5, PENDING
    with no error and nothing on the page naming the limit that held it."""
    app = panel(chain=[task(task_id=1, task_type="RESOLVE_ENTITY", status="PENDING",
                            channel_id=None, target_identifier="VFren2eO5T41MzE1",
                            params={"limit": 3000, "account_id": "1",
                                    "account_label": "acct-one"})],
                roster=invite_spent_roster(), invites={"VFren2eO5T41MzE1"}).run()
    app.session_state["launch_active"] = {"launch_id": "abc", "task_id": 1}
    app.run()
    rendered = texts(app)
    assert "private invite" in rendered
    assert "invite-check" in rendered or "invite limit" in rendered
    # It must not blame the resolve budget, which is not what is holding it.
    assert "spent its hourly resolve budget" not in rendered


def test_a_plain_handle_resolve_is_not_blamed_on_the_invite_budget(panel):
    """A @username resolve needs only the overall budget. Reporting the invite cap for it would
    send somebody looking at the wrong number."""
    app = panel(chain=[task(task_id=1, task_type="RESOLVE_ENTITY", status="PENDING",
                            channel_id=None, target_identifier="rummyking",
                            params={"limit": 500, "account_id": "1",
                                    "account_label": "acct-one"})],
                roster=invite_spent_roster(), invites=set()).run()
    app.session_state["launch_active"] = {"launch_id": "abc", "task_id": 1}
    app.run()
    assert "private invite" not in texts(app)
