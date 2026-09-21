"""Complaints filed from outside: the states, the guards, and the two refusals that matter.

No database. The states are decided by `domain/policy/complaints` from plain values, and the
use cases take repositories that record what they were asked to do.
"""

from pathlib import Path

import pytest

from crawler.application import complaint_intake_use_case as intake
from crawler.application.complaint_intake_use_case import ComplaintError, NotNamed, NotReady
from crawler.domain.entities.analyst import Analyst, Role
from crawler.domain.entities.service import ServiceClient
from crawler.domain.policy import complaints as policy
from crawler.domain.policy import frontier
from crawler.domain.policy.permissions import Action, NotAuthorized, can

ANALYST = Analyst(analyst_id=2, username="ana", role=Role.ANALYST, display_name="ana")
SERVICE = ServiceClient(service_id=1, name="complaint-tracker")


class Complaints:
    """A complaint store that records calls instead of making them."""

    def __init__(self, targets=(), case=None):
        self.calls = []
        self._targets = list(targets)
        self._case = case

    def remember(self, number, *, filed_by, note=None, complaint_date=None):
        self.calls.append(("remember", number, filed_by))
        return {"complaint_number": number, "filed_by": filed_by, "submissions": 1,
                "complaint_date": complaint_date}

    def add_target(self, number, **kw):
        self.calls.append(("add_target", number, kw))
        return dict(kw), True

    def targets(self, number):
        return list(self._targets)

    def case(self, number):
        return self._case

    def register(self, *, limit=200):
        self.calls.append(("register", limit))
        return []


class Seeds:
    def __init__(self):
        self.calls = []

    def queue(self, target, origin=None, params=None):
        self.calls.append((target.kind, target.identifier, origin))
        return True


# ------------------------------------------------------------------------------ the guards
@pytest.mark.parametrize("call", [
    lambda c, s: intake.file_complaint(None, "default", complaint_number=1,
                                       channels=["@x"], complaints=c, seeds=s),
    lambda c, s: intake.complaint_status(None, complaint_number=1, complaints=c),
    lambda c, s: intake.complaint_register(None, complaints=c),
    lambda c, s: intake.check_reportable(None, complaint_number=1, channel_id=5, complaints=c),
])
def test_an_unauthenticated_caller_never_reaches_a_repository(call):
    """A check that fires after the write is decoration."""
    complaints, seeds = Complaints(), Seeds()
    with pytest.raises(NotAuthorized):
        call(complaints, seeds)
    assert complaints.calls == [] and seeds.calls == []


def test_the_filing_tool_and_the_analyst_driving_it_hold_the_same_grants():
    """The complaint-tracking tool is operated by analysts, so an action granted to the token
    and withheld from the person would be a rule about which window they used."""
    for action in (Action.COMPLAINT_FILE, Action.COMPLAINT_READ):
        assert can(Role.SERVICE, action)
        assert can(Role.ANALYST, action)
    # The screen is a person's; a machine reads a complaint through the API.
    assert can(Role.ANALYST, Action.VIEW_COMPLAINTS)
    assert not can(Role.SERVICE, Action.VIEW_COMPLAINTS)


def test_filing_did_not_unlock_the_rest_of_the_crawl():
    assert not can(Role.SERVICE, Action.CRAWL_REQUEST)
    assert not can(Role.SERVICE, Action.REPORT_GENERATE)


# ------------------------------------------------------------------------------- the filing
def test_a_bad_number_is_refused_before_anything_is_recorded():
    complaints, seeds = Complaints(), Seeds()
    for bad in (0, -1, "4417", None, True, 1.5):
        with pytest.raises(ComplaintError):
            intake.file_complaint(ANALYST, "default", complaint_number=bad,
                                  channels=["@x"], complaints=complaints, seeds=seeds)
    assert complaints.calls == [] and seeds.calls == []


def test_too_many_channels_in_one_filing_is_refused():
    """A complaint naming five hundred channels would spend days of the resolve budget, which
    caps the whole crawl. More than the limit is a conversation, not a queue entry."""
    complaints, seeds = Complaints(), Seeds()
    with pytest.raises(ComplaintError, match="resolve budget"):
        intake.file_complaint(ANALYST, "default", complaint_number=1,
                              channels=["@x"] * (policy.MAX_CHANNELS_PER_REQUEST + 1),
                              complaints=complaints, seeds=seeds)
    assert seeds.calls == []


def test_one_unreadable_channel_does_not_lose_the_rest_of_the_filing():
    """A bad target is one `rejected` row, never a rejected complaint. Refusing the whole
    filing because one line was wrong would lose the nine that were right."""
    complaints, seeds = Complaints(), Seeds()
    _case, results = intake.file_complaint(
        ANALYST, "default", complaint_number=4417,
        channels=["@good_one", "  ", "https://t.me/also_good"],
        complaints=complaints, seeds=seeds)
    states = [r["state"] for r in results]
    assert states.count(policy.REJECTED) == 1
    assert states.count(policy.QUEUED) == 2
    assert len(seeds.calls) == 2, "the readable two are still queued"


def test_channels_are_queued_at_analyst_request():
    """Somebody filed a complaint and is waiting on it."""
    complaints, seeds = Complaints(), Seeds()
    intake.file_complaint(ANALYST, "default", complaint_number=1,
                          channels=["@mahadev_book"], complaints=complaints, seeds=seeds)
    assert seeds.calls[0][2] == frontier.ANALYST_REQUEST


def test_a_handle_too_short_to_be_real_is_rejected_not_queued():
    """Telegram usernames are at least five characters. `parse_target` already knows; this
    pins that intake takes its answer rather than queueing a resolve that cannot succeed."""
    complaints, seeds = Complaints(), Seeds()
    _case, results = intake.file_complaint(ANALYST, "default", complaint_number=1,
                                           channels=["@x"], complaints=complaints, seeds=seeds)
    assert results[0]["state"] == policy.REJECTED
    assert seeds.calls == []


def test_a_target_already_present_is_not_queued_again():
    """Re-queueing a channel already being worked spends a resolve confirming what is known,
    against the budget that caps the entire crawl."""
    complaints = Complaints(targets=[{"raw_text": "@mahadev_book",
                                      "kind": "PUBLIC_USERNAME",
                                      "identifier": "mahadev_book", "channel_id": 9,
                                      "title": "X",
                                      "last_crawled": "yesterday", "settled": None,
                                      "task_status": None, "rejected_reason": None}])
    seeds = Seeds()
    _case, results = intake.file_complaint(ANALYST, "default", complaint_number=1,
                                           channels=["@mahadev_book"],
                                           complaints=complaints, seeds=seeds)
    assert seeds.calls == []
    assert results[0]["state"] == policy.READY and results[0]["queued"] is False


def test_a_target_whose_resolve_failed_IS_queued_again():
    """The one exception, and the reason it exists.

    The queue retries a few times and then gives up; after that nothing anywhere tries again.
    Without this a complaint stays incomplete for ever and the only sign is one row reading
    `failed`. Their tool re-files a complaint to add channels as a matter of course, so this
    costs them nothing.
    """
    complaints = Complaints(targets=[{"raw_text": "@mahadev_book",
                                      "kind": "PUBLIC_USERNAME",
                                      "identifier": "mahadev_book", "channel_id": None,
                                      "title": None, "last_crawled": None,
                                      "settled": "failed", "task_status": None,
                                      "rejected_reason": None}])
    seeds = Seeds()
    _case, results = intake.file_complaint(ANALYST, "default", complaint_number=1,
                                           channels=["@mahadev_book"],
                                           complaints=complaints, seeds=seeds)
    assert len(seeds.calls) == 1, "a failed target must be retried on a re-file"
    assert results[0]["queued"] is True


# ------------------------------------------------------------------------------ the states
@pytest.mark.parametrize("row, expected", [
    ({"rejected_reason": "not a handle"}, policy.REJECTED),
    ({}, policy.QUEUED),
    ({"task_status": "PENDING"}, policy.QUEUED),
    ({"task_status": "CLAIMED"}, policy.RESOLVING),
    ({"channel_id": 9, "title": "X", "last_crawled": None}, policy.CRAWLING),
    ({"channel_id": 9, "title": "X", "last_crawled": "when"}, policy.READY),
    # Taken down by Telegram: no messages to read, so `last_crawled` is never stamped.
    ({"channel_id": 9, "title": "X", "restricted": True}, policy.READY),
    ({"channel_id": 9, "title": "X", "status_state": "banned"}, policy.READY),
    # Neither fact set is still a channel nobody has read yet.
    ({"channel_id": 9, "title": "X", "restricted": False,
      "status_state": "live"}, policy.CRAWLING),
    ({"settled": "bot"}, policy.NOT_A_CHANNEL),
    ({"settled": "user"}, policy.NOT_A_CHANNEL),
    ({"settled": "dead"}, policy.NOT_A_CHANNEL),
    ({"settled": "invite_skipped"}, policy.UNREACHABLE),
    ({"settled": "invite_join_queued"}, policy.QUEUED),
    ({"settled": "invite_member"}, policy.CRAWLING),
    ({"settled": "failed"}, policy.FAILED),
])
def test_state_of_a_row(row, expected):
    assert intake.state_of({"rejected_reason": None, "settled": None, "task_status": None,
                            "channel_id": None, "title": None, "last_crawled": None,
                            "restricted": None, "status_state": None,
                            **row}) == expected


def test_a_channel_telegram_took_down_does_not_read_as_still_crawling():
    """The bug this pins, seen live on complaint 212 with two channels and 214 with a third.

    A restricted channel serves an empty history with no error, so `fetch_history` returns
    before the write that stamps `last_crawled` — and `last_crawled` is the column
    `state_for` used to mean "a crawl completed". The targets sat in `crawling` for ever
    while the case file beside them said `banned`.

    `last_crawled` is not the fix: it means *messages were read*, and `bans.status` uses it
    as the fallback timestamp for when a ban was seen. Stamping it for a channel nobody could
    read would put a fabricated check time on the finding.
    """
    for fact in ({"restricted": True}, {"status_state": "banned"}):
        row = {"rejected_reason": None, "settled": None, "task_status": None,
               "channel_id": 9, "title": "X", "last_crawled": None,
               "restricted": None, "status_state": None, **fact}
        assert intake.state_of(row) == policy.READY, fact


def test_ready_means_a_crawl_completed_not_that_messages_were_found():
    """A restricted channel returns an empty history and is still a real finding: the report's
    "Still up?" row says it was taken down, which is often exactly what the complaint asked.
    Gating on message count would leave a banned channel reading as never-ready for ever."""
    banned = {"rejected_reason": None, "settled": None, "task_status": None,
              "channel_id": 9, "title": "gone", "last_crawled": "when"}
    assert intake.state_of(banned) == policy.READY


def test_a_failure_is_not_terminal_but_a_bot_is():
    assert policy.FAILED not in policy.TERMINAL
    for terminal in (policy.REJECTED, policy.NOT_A_CHANNEL, policy.UNREACHABLE):
        assert terminal in policy.TERMINAL


def test_a_skipped_invite_is_flagged_for_a_person():
    """`invite_skipped` covers two very different things: a channel that approves joins by
    hand, and one the NAME GATE judged off-niche. The second is a complaint quietly dropped
    because a local model did not like a title, and a person has to see it."""
    assert policy.unreachable_needs_review(policy.UNREACHABLE, "invite_skipped")
    assert not policy.unreachable_needs_review(policy.UNREACHABLE, "something_else")
    assert not policy.unreachable_needs_review(policy.READY, "invite_skipped")


# --------------------------------------------------------------------------- the two refusals
def test_a_report_is_refused_for_a_channel_the_complaint_does_not_name():
    """The scoping IS the permission. Without it a complaint token becomes a general
    report-generation credential, which is the thing `REPORT_GENERATE` is withheld to stop."""
    complaints = Complaints(targets=[{"raw_text": "@x", "channel_id": 9}])
    with pytest.raises(NotNamed):
        intake.check_reportable(SERVICE, complaint_number=1, channel_id=404,
                                complaints=complaints)


def test_a_report_is_refused_until_the_channel_has_been_read():
    """Every section empty is indistinguishable from a channel investigated and found clean,
    and these documents get handed on."""
    complaints = Complaints(targets=[{"raw_text": "@x", "channel_id": 9, "title": "X",
                                      "last_crawled": None, "settled": None,
                                      "task_status": None, "rejected_reason": None}])
    with pytest.raises(NotReady) as raised:
        intake.check_reportable(SERVICE, complaint_number=1, channel_id=9,
                                complaints=complaints)
    assert raised.value.state == policy.CRAWLING, "the caller is told what it is waiting for"


def test_a_report_is_allowed_once_the_channel_is_ready():
    complaints = Complaints(targets=[{"raw_text": "@x", "channel_id": 9, "title": "X",
                                      "last_crawled": "when", "settled": None,
                                      "task_status": None, "rejected_reason": None}])
    assert intake.check_reportable(SERVICE, complaint_number=1, channel_id=9,
                                   complaints=complaints) == policy.READY


# ------------------------------------------------------------------- the schema's own rules
def test_the_complaint_store_writes_only_to_its_own_schema():
    """It reads channels, tasks and observations; it must never write to them."""
    import ast
    import re
    source = (Path(__file__).resolve().parents[1] / "crawler" / "adapters" / "persistence"
              / "postgres" / "complaints" / "complaint_repository.py")
    sql = "\n".join(n.value for n in ast.walk(ast.parse(source.read_text()))
                    if isinstance(n, ast.Constant) and isinstance(n.value, str))
    writes = re.findall(r"\b(?:INSERT\s+INTO|UPDATE|DELETE\s+FROM)\s+([A-Za-z_][\w.]*)",
                        re.sub(r"\bDO\s+UPDATE\s+SET\b", " ", sql, flags=re.I), re.I)
    stray = {t.lower() for t in writes if not t.lower().startswith("complaints.")}
    assert stray == set(), f"the complaint store writes to {sorted(stray)}"


# ----------------------------------------------------------- their job ids, and pushing back
def test_every_state_is_either_an_answer_or_still_moving():
    """Exhaustive over all eight, which is the point: a state added later and forgotten here
    would silently mean "say nothing", and their job would stay open for ever."""
    said = {state: policy.deliverable(state) for state in policy.STATES}
    assert said[policy.READY] == policy.COMPLETED
    assert [s for s, told in said.items() if told is None] == [
        policy.QUEUED, policy.RESOLVING, policy.CRAWLING]
    for state in (policy.REJECTED, policy.NOT_A_CHANNEL, policy.UNREACHABLE, policy.FAILED):
        assert said[state] == policy.FAILED_OUT, state


def test_completed_is_said_for_exactly_the_states_a_report_is_issued_for():
    """Telling them a target is done while refusing them the document is a result they cannot
    read. The two rules must agree on every state, not only on `ready`."""
    for state in policy.STATES:
        assert (policy.deliverable(state) == policy.COMPLETED) is policy.report_available(state)


def test_a_filing_carries_their_job_id_through_to_the_target_row():
    complaints, seeds = Complaints(), Seeds()
    _case, results = intake.file_complaint(
        ANALYST, "default", complaint_number=1,
        channels=[{"target": "@mahadev_book", "job_id": "tg-8f73c2a1"}],
        complaints=complaints, seeds=seeds)
    written = [c for c in complaints.calls if c[0] == "add_target"][0][2]
    assert written["job_id"] == "tg-8f73c2a1"
    assert results[0]["job_id"] == "tg-8f73c2a1"


def test_a_plain_string_is_still_a_whole_filing():
    """Their poller and the console both send strings, and a result for one is reported on
    exactly like any other: their callback matches on the complaint number and the channel as
    filed, neither of which a job id is needed for."""
    complaints, seeds = Complaints(), Seeds()
    _case, results = intake.file_complaint(ANALYST, "default", complaint_number=1,
                                           channels=["@mahadev_book"],
                                           complaints=complaints, seeds=seeds)
    assert seeds.calls, "still queued"
    assert results[0]["job_id"] is None


def test_a_job_id_reaches_a_target_that_is_already_present():
    """They re-dispatched something we already hold. Without recording the new id the result
    can never be pushed -- and the row would look exactly like one that had been."""
    complaints = Complaints(targets=[{"raw_text": "@mahadev_book", "kind": "PUBLIC_USERNAME",
                                      "identifier": "mahadev_book", "channel_id": 9,
                                      "title": "X", "last_crawled": "yesterday",
                                      "settled": None, "task_status": None,
                                      "rejected_reason": None, "job_id": None}])
    seeds = Seeds()
    _case, results = intake.file_complaint(
        ANALYST, "default", complaint_number=1,
        channels=[{"target": "@mahadev_book", "job_id": "tg-2"}],
        complaints=complaints, seeds=seeds)
    assert seeds.calls == [], "recording ids must not spend a resolve"
    assert [c for c in complaints.calls if c[0] == "add_target"][0][2]["job_id"] == "tg-2"
    assert results[0]["job_id"] == "tg-2"


def test_a_target_our_parser_once_refused_IS_tried_again():
    """A `rejected` verdict is only as good as the parser was on the day, and the parser
    changes: a percent-encoded invite was refused as unreadable until it was taught to decode
    one. Re-reading it costs a string operation and no API budget."""
    complaints = Complaints(targets=[{"raw_text": "https://t.me/%2BpXWgfsKdWNQ5ZGRl",
                                      "kind": None, "identifier": None, "channel_id": None,
                                      "title": None, "last_crawled": None, "settled": None,
                                      "task_status": None, "job_id": None,
                                      "rejected_reason": "Could not parse it."}])
    seeds = Seeds()
    _case, results = intake.file_complaint(
        ANALYST, "default", complaint_number=1,
        channels=["https://t.me/%2BpXWgfsKdWNQ5ZGRl"], complaints=complaints, seeds=seeds)
    assert seeds.calls, "a target that parses now must reach the queue"
    assert results[0]["state"] == policy.QUEUED
    # The stale reason has to go with it: left behind, every reader keeps calling the row
    # rejected while the crawl is already working it.
    written = [c for c in complaints.calls if c[0] == "add_target"][0][2]
    assert written["kind"] == "PRIVATE_INVITE" and written.get("rejected_reason") is None
