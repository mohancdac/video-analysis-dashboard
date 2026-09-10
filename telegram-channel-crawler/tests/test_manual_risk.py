"""An analyst overruling the classifier.

Two things make this more than a settable field, and both are what the tests are about:

* **A reclassification must not erase it.** `reclassify_run` and the re-scan button rewrite
  `risk_score`/`classifier_result` wholesale from stored evidence, and both get pressed
  routinely. An override written into those columns would vanish with no trace.
* **It steers the crawl.** The frontier expands from channels whose *classification* is in
  the gambling set, so moving one in makes every reference it ever posted eligible to become
  crawl work. That consequence has to be reported before it happens, not discovered in a
  3,000-task queue afterwards.
"""

import pytest

from crawler.application import investigation_actions_use_case as A
from crawler.application.investigation_actions_use_case import InvestigationActionError
from crawler.domain.entities.analyst import Analyst
from crawler.domain.policy import frontier, risk
from crawler.domain.policy.permissions import Action, NotAuthorized, Role, can

ANALYST = Analyst(analyst_id=2, username="asha", role=Role.ANALYST)

CLASSIFIER_ROW = {"risk_score": 5, "classifier_result": "Low Risk / Clean",
                  "manual_risk_score": None, "manual_classifier_result": None,
                  "manual_risk_reason": None, "manual_risk_by": None, "manual_risk_at": None}


class FakeInvestigation:
    def __init__(self, row=None):
        self.row = dict(row) if row is not None else dict(CLASSIFIER_ROW)
        self.calls = []

    def channel_risk(self, channel_id):
        return None if self.row is None else dict(self.row)

    def set_manual_risk(self, channel_id, classification, score, reason, username):
        self.calls.append(("set", channel_id, classification, score, reason, username))

    def promote_references(self, channel_id, origin):
        self.calls.append(("promote", channel_id, origin))
        return {"raised": 12, "created": 3, "fetches_raised": 1, "skipped": 0}

    def clear_manual_risk(self, channel_id):
        self.calls.append(("clear", channel_id))


class FakeAudit:
    def __init__(self):
        self.entries = []

    def record(self, actor, action, **kwargs):
        self.entries.append((action, kwargs))


# --------------------------------------------------------------------------- resolution
def test_the_classifier_applies_when_nobody_has_overruled_it():
    value = risk.effective(CLASSIFIER_ROW)
    assert value.classification == "Low Risk / Clean"
    assert value.score == 5
    assert value.source == "classifier"
    assert not value.is_manual


def test_an_override_wins_and_says_who_set_it():
    row = {**CLASSIFIER_ROW, "manual_classifier_result": "High Risk (Gambling)",
           "manual_risk_score": 90, "manual_risk_reason": "clear satta bazaar content",
           "manual_risk_by": "asha"}
    value = risk.effective(row)
    assert value.classification == "High Risk (Gambling)"
    assert value.score == 90
    assert value.is_manual
    assert "asha" in value.label


def test_a_human_verdict_is_never_presented_as_a_computed_one():
    """These documents get handed on. "a person decided this" and "a model scored this" are
    different claims and must not render identically."""
    computed = risk.effective(CLASSIFIER_ROW).label
    manual = risk.effective({**CLASSIFIER_ROW,
                             "manual_classifier_result": "Low Risk / Clean",
                             "manual_risk_by": "asha"}).label
    assert computed != manual


def test_an_override_without_a_score_gets_the_class_default():
    """An override is a statement about which class a channel is in. Inventing a precise
    number to go with it would dress a judgement up as a measurement."""
    row = {**CLASSIFIER_ROW, "manual_classifier_result": "High Risk (Gambling)",
           "manual_risk_score": None}
    assert risk.effective(row).score == risk.DEFAULT_SCORES["High Risk (Gambling)"]


# --------------------------------------------------------------------------- validation
def test_a_reason_is_mandatory_and_must_say_something():
    for bad in ("", "   ", "x", "asdf"):
        with pytest.raises(risk.InvalidOverride):
            risk.validate("High Risk (Gambling)", 90, bad)


def test_an_unknown_classification_is_refused():
    """The frontier only recognises its own vocabulary; a parallel scale would be invisible
    to it."""
    with pytest.raises(risk.InvalidOverride):
        risk.validate("Very Naughty", 90, "a perfectly good reason here")


def test_the_score_must_be_a_number_in_range():
    for bad in ("high", 101, -1):
        with pytest.raises(risk.InvalidOverride):
            risk.validate("Medium Risk", bad, "a perfectly good reason here")


# --------------------------------------------------------------------------- the guard
def test_analysts_may_overrule_the_classifier():
    """The people who read the messages are the ones who spot a misclassification."""
    assert can(Role.ANALYST, Action.CHANNEL_RISK_OVERRIDE)


def test_a_refusal_never_reaches_the_repository():
    investigation = FakeInvestigation()
    with pytest.raises(NotAuthorized):
        A.set_channel_risk(None, "default", 1, "High Risk (Gambling)", 90,
                           "a perfectly good reason here", investigation=investigation)
    assert investigation.calls == []


def test_a_bad_reason_never_reaches_the_repository():
    investigation = FakeInvestigation()
    with pytest.raises(InvestigationActionError):
        A.set_channel_risk(ANALYST, "default", 1, "High Risk (Gambling)", 90, "no",
                           investigation=investigation)
    assert investigation.calls == []


# --------------------------------------------------------------------------- the crawl
def test_moving_a_channel_into_the_gambling_set_reports_that_it_opens_the_crawl():
    """The consequential half. This makes every reference the channel ever posted eligible
    to become crawl work, and the analyst has to be told before it happens."""
    investigation = FakeInvestigation()
    previous, new, effect, queue = A.set_channel_risk(
        ANALYST, "default", 1, "High Risk (Gambling)", 90,
        "posts satta matka results daily", investigation=investigation)
    assert previous.classification == "Low Risk / Clean"
    assert new.classification == "High Risk (Gambling)"
    assert effect == "opened"
    assert queue == {"raised": 12, "created": 3, "fetches_raised": 1, "skipped": 0}


def test_moving_a_channel_out_reports_that_it_closes_the_crawl():
    investigation = FakeInvestigation(
        {**CLASSIFIER_ROW, "manual_classifier_result": "High Risk (Gambling)"})
    _prev, _new, effect, queue = A.set_channel_risk(
        ANALYST, "default", 1, "Crypto (non-gambling)", 5,
        "trades tokens, no betting content", investigation=investigation)
    assert effect == "closed"
    # Downgrading must not queue anything. Pruning its references is destructive and is a
    # separate, confirmed decision — not a side effect of relabelling.
    assert queue == {}
    assert not any(c[0] == "promote" for c in investigation.calls)


def test_a_change_within_the_same_side_reports_no_crawl_effect():
    investigation = FakeInvestigation(
        {**CLASSIFIER_ROW, "manual_classifier_result": "High Risk (Gambling)"})
    _prev, _new, effect, _queue = A.set_channel_risk(
        ANALYST, "default", 1, "Medium Risk", 50,
        "some betting vocabulary but no deposits", investigation=investigation)
    assert effect == ""
    assert not any(c[0] == "promote" for c in investigation.calls)


def test_the_expansion_set_is_the_frontier_s_own():
    """If these drift, the warning describes a crawl that is not the one that will run."""
    expandable = frontier.expandable_classes(30)
    assert risk.expands_the_crawl("Low Risk / Clean", "High Risk (Gambling)",
                                  expandable) == "opened"
    assert risk.expands_the_crawl("Low Risk / Clean", "Crypto (non-gambling)",
                                  expandable) == ""


# --------------------------------------------------------------------------- audit
def test_the_audit_records_what_it_was_before():
    """An override that records only what it became cannot be reviewed, and reviewing these
    is the point of allowing them."""
    investigation, audit = FakeInvestigation(), FakeAudit()
    A.set_channel_risk(ANALYST, "default", 77, "High Risk (Gambling)", 90,
                       "posts satta matka results daily",
                       investigation=investigation, audit=audit)
    action, kwargs = audit.entries[0]
    assert action is Action.CHANNEL_RISK_OVERRIDE
    assert kwargs["target_key"] == "77"
    detail = kwargs["detail"]
    assert detail["from"]["classification"] == "Low Risk / Clean"
    assert detail["to"]["classification"] == "High Risk (Gambling)"
    assert detail["reason"] == "posts satta matka results daily"
    assert detail["crawl_effect"] == "opened"


# --------------------------------------------------------------------------- clearing
def test_clearing_restores_the_classifier():
    investigation = FakeInvestigation(
        {**CLASSIFIER_ROW, "manual_classifier_result": "High Risk (Gambling)",
         "manual_risk_score": 90})
    previous = A.clear_channel_risk(ANALYST, "default", 1, investigation=investigation)
    assert previous.classification == "High Risk (Gambling)"
    assert investigation.calls == [("clear", 1)]


def test_clearing_nothing_is_refused_rather_than_silently_doing_nothing():
    investigation = FakeInvestigation()
    with pytest.raises(InvestigationActionError):
        A.clear_channel_risk(ANALYST, "default", 1, investigation=investigation)
    assert investigation.calls == []


def test_an_unknown_channel_is_refused():
    investigation = FakeInvestigation(None)
    investigation.row = None
    with pytest.raises(InvestigationActionError):
        A.set_channel_risk(ANALYST, "default", 999, "Medium Risk", 50,
                           "a perfectly good reason here", investigation=investigation)
    assert investigation.calls == []


# --------------------------------------------------------------------------- the queue
def test_an_upgrade_promotes_the_channel_s_network_to_the_front():
    """A human found something the crawl missed, so this channel's neighbourhood is the best
    place to spend the next resolves. ANALYST_REQUEST is the top origin and origin is the
    first ORDER BY term in the claim, so this is literally "move to the front"."""
    investigation = FakeInvestigation()
    A.set_channel_risk(ANALYST, "default", 42, "High Risk (Gambling)", 90,
                       "runs a satta bazaar with deposits", investigation=investigation)
    promote = [c for c in investigation.calls if c[0] == "promote"]
    assert promote == [("promote", 42, frontier.ANALYST_REQUEST)]


def test_what_moved_is_audited():
    """Queue changes an analyst did not ask for by name still have to be reviewable."""
    investigation, audit = FakeInvestigation(), FakeAudit()
    A.set_channel_risk(ANALYST, "default", 42, "High Risk (Gambling)", 90,
                       "runs a satta bazaar with deposits",
                       investigation=investigation, audit=audit)
    _action, kwargs = audit.entries[0]
    assert kwargs["detail"]["queue"]["raised"] == 12


def test_the_promotion_origin_outranks_an_admin_seed():
    """Otherwise "front of the queue" is not the front."""
    assert frontier.ANALYST_REQUEST > frontier.ADMIN_SEED > frontier.DISCOVERED


# --------------------------------------------------------------- the liveness re-check
class FakeStatusRepo:
    """Stands in for InvestigationRepository's liveness half."""

    def __init__(self, row=None, task_id=7):
        self.row = row
        self.task_id = task_id
        self.calls = []

    def channel_status(self, channel_id):
        self.calls.append(("read", channel_id))
        return dict(self.row) if self.row is not None else None

    def request_status_recheck(self, channel_id, requested_by):
        self.calls.append(("queue", channel_id, requested_by))
        return self.task_id

    def open_status_task(self, channel_id):
        return None


LIVE_ROW = {"channel_id": 5, "username": "x", "restricted": False, "status": "DONE",
            "restriction_reason": None, "status_state": "live",
            "status_checked_at": None, "last_crawled": None}


def test_a_refusal_never_queues_a_status_check():
    """The check spends one resolve from the budget that caps the whole crawl."""
    repo = FakeStatusRepo(LIVE_ROW)
    with pytest.raises(NotAuthorized):
        A.recheck_channel_status(None, "default", 5, investigation=repo)
    assert repo.calls == []


def test_analysts_may_ask_whether_a_channel_is_still_up():
    assert can(Role.ANALYST, Action.CHANNEL_RECHECK_STATUS)


def test_an_unknown_channel_is_refused_before_anything_is_queued():
    repo = FakeStatusRepo(None)
    with pytest.raises(InvestigationActionError):
        A.recheck_channel_status(ANALYST, "default", 999, investigation=repo)
    assert [c for c in repo.calls if c[0] == "queue"] == []


def test_the_check_is_queued_and_the_current_state_returned():
    """The state returned is what is known *now*, not what the check will find — a page that
    showed the new answer immediately would assert a result nobody has obtained."""
    repo = FakeStatusRepo(LIVE_ROW)
    status, task_id = A.recheck_channel_status(ANALYST, "default", 5, investigation=repo)
    assert task_id == 7
    assert status.state == "live"
    assert ("queue", 5, "asha") in repo.calls


def test_a_second_press_reports_that_one_is_already_queued():
    repo = FakeStatusRepo(LIVE_ROW, task_id=None)
    _status, task_id = A.recheck_channel_status(ANALYST, "default", 5, investigation=repo)
    assert task_id is None


def test_the_check_is_audited_with_what_was_known_before_it_ran():
    """A re-check that confirms the previous answer is still new information, and reviewing it
    later needs the state it started from."""
    repo, audit = FakeStatusRepo(LIVE_ROW), FakeAudit()
    A.recheck_channel_status(ANALYST, "default", 5, investigation=repo, audit=audit)
    action, kwargs = audit.entries[0]
    assert action is Action.CHANNEL_RECHECK_STATUS
    assert kwargs["detail"]["known_state"] == "live"
    assert kwargs["detail"]["task_id"] == 7


def test_an_already_queued_check_is_audited_as_such_rather_than_as_a_new_one():
    """The distinction goes in `detail`, not `outcome`.

    This test used to assert `outcome == "already_queued"` and passed, because FakeAudit does
    not enforce the CHECK on registry.audit_log — `outcome IN ('ok','denied','error')`. Against
    the real table Postgres rejected every such row and AuditLog swallowed the failure by
    design, so the press was never recorded at all. Found by running the API against live
    Postgres: 23 calls, 5 audit rows.
    """
    repo, audit = FakeStatusRepo(LIVE_ROW, task_id=None), FakeAudit()
    A.recheck_channel_status(ANALYST, "default", 5, investigation=repo, audit=audit)
    entry = audit.entries[0][1]
    assert entry["outcome"] == "ok"
    assert entry["detail"]["already_queued"] is True
    assert entry["detail"]["task_id"] is None
