"""What a sister project calling the API may do, and what its credential is.

No database. The whole point of putting these rules in `domain` is that they are decidable
from role and action alone.
"""

from datetime import datetime, timedelta

import pytest

from crawler.domain.entities.analyst import Analyst, Role
from crawler.domain.entities.service import ServiceClient
from crawler.domain.policy import service_tokens as tokens
from crawler.domain.policy.permissions import (
    Action,
    NotAuthorized,
    allowed_actions,
    can,
    require,
)

NOW = datetime(2026, 8, 25, 12, 0, 0)
SVC = ServiceClient(service_id=1, name="osint-portal")

#: Actions that queue open-ended work against the shared per-account resolve budget
#: (~110/hour, and the cap on the whole crawl).
#:
#: CHANNEL_RECHECK_STATUS is *not* in this set. It spends the same budget and is granted
#: anyway: it answers one bounded question a sister project genuinely needs, and the stored
#: answer is `unchecked` until somebody looks. Paced at the endpoint instead.
BUDGET_SPENDING = {Action.CHANNEL_REFETCH, Action.CRAWL_REQUEST}


# ------------------------------------------------------------------ the grant set
def test_a_service_gets_reads_and_nothing_else():
    """A service must not outrank a person, with no exceptions.

    COMPLAINT_FILE briefly looked like one. It is not: the complaint-tracking tool is operated
    by analysts, so a filing has a person behind it either way and the token is them reaching
    us through their own tool. An action granted to the machine and withheld from the human
    driving it would have been a rule about which window they used.
    """
    granted = allowed_actions(Role.SERVICE)
    assert granted
    assert granted < allowed_actions(Role.ANALYST), "a service must not outrank a person"


def test_filing_a_complaint_does_not_carry_the_rest_of_the_crawl_with_it():
    """COMPLAINT_FILE queues work, so it is worth pinning what it did NOT unlock.

    A capped list of channels attached to a complaint number is a different thing from
    CRAWL_REQUEST, which queues whatever a caller asks for; and reading a complaint's report is
    a different thing from REPORT_GENERATE, which issues a document for any channel at all.
    Both stay withheld.
    """
    assert can(Role.SERVICE, Action.COMPLAINT_FILE)
    assert can(Role.SERVICE, Action.COMPLAINT_READ)
    assert not can(Role.SERVICE, Action.CRAWL_REQUEST)
    assert not can(Role.SERVICE, Action.REPORT_GENERATE)
    assert not can(Role.SERVICE, Action.SEED_ADD)


@pytest.mark.parametrize("action", sorted(BUDGET_SPENDING, key=lambda a: a.value))
def test_a_service_cannot_spend_the_crawl_budget(action):
    """These read like reads from outside and are not — each queues an API call."""
    assert not can(Role.SERVICE, action)


def test_a_service_may_ask_whether_a_channel_is_still_up():
    """The one budget-spending grant, and the reason the API is worth having: `bans.status`
    answers `unchecked` until somebody looks, so this cannot be served from stored data."""
    assert can(Role.SERVICE, Action.CHANNEL_RECHECK_STATUS)


def test_a_service_cannot_produce_the_report_that_gets_handed_on():
    """A read, but it is the document a recipient acts on. Those are issued by a person."""
    assert not can(Role.SERVICE, Action.REPORT_GENERATE)


@pytest.mark.parametrize("action", sorted(set(Action) - set(allowed_actions(Role.SERVICE)),
                                          key=lambda a: a.value))
def test_every_action_not_granted_is_refused(action):
    """Exhaustive, so a new Action is refused to services until somebody grants it."""
    with pytest.raises(NotAuthorized):
        require(SVC, action)


def test_a_new_action_is_not_granted_to_services_by_default():
    """The same fail-closed rule the analyst set has. Forgetting to withhold is the incident."""
    assert Action.RUN_RESET not in allowed_actions(Role.SERVICE)
    assert not (allowed_actions(Role.SERVICE) - set(Action))


@pytest.mark.parametrize("role", ["services", "svc", "SERVICE_ACCOUNT", "", None, 7])
def test_an_unrecognised_role_gets_nothing(role):
    """Fails closed. `Role.parse` does strip and lowercase, so "SERVICE " is genuinely the
    service role — these are names that are not it."""
    assert allowed_actions(role) == frozenset()
    assert not can(role, Action.VIEW_DASHBOARD)


def test_the_role_string_round_trips_through_a_database_column():
    assert Role.parse("service") is Role.SERVICE
    assert Role.parse(" SERVICE ") is Role.SERVICE


# ------------------------------------------------------------------ the principal
def test_a_service_is_never_an_analyst_row():
    """`analyst_id` is None so the audit FK stays NULL. A service has no login."""
    assert SVC.analyst_id is None
    assert not SVC.is_admin
    assert SVC.role is Role.SERVICE


def test_the_audit_name_cannot_be_read_as_a_person():
    assert SVC.username == "svc:osint-portal"
    assert SVC.label == "svc:osint-portal"


def test_a_service_name_may_not_carry_the_prefix_separator():
    """`svc:<name>` would otherwise be ambiguous to anything parsing an audit row."""
    with pytest.raises(tokens.InvalidServiceName):
        tokens.normalize_name("evil:admin")


def test_a_deactivated_service_is_refused_like_a_deactivated_analyst():
    dead = ServiceClient(service_id=2, name="gone", is_active=False)
    with pytest.raises(NotAuthorized):
        require(dead, Action.VIEW_DASHBOARD)


def test_the_principal_is_frozen():
    """An actor must not be mutated mid-request."""
    with pytest.raises(Exception):
        SVC.name = "admin"


def test_an_analyst_is_unaffected_by_the_new_role():
    a = Analyst(analyst_id=7, username="asha", role=Role.ANALYST)
    assert can(a.role, Action.CHANNEL_REFETCH)
    assert not can(a.role, Action.RUN_RESET)


# ------------------------------------------------------------------ the credential
def test_a_token_is_recognisable_as_ours():
    """So one found in a log or a repository is acted on rather than ignored."""
    t = tokens.issue(NOW)
    assert t.token.startswith(tokens.TOKEN_PREFIX)
    assert tokens.looks_like_token(t.token)
    assert not tokens.looks_like_token("tgc_short")
    assert not tokens.looks_like_token(None)


def test_two_tokens_are_never_the_same():
    assert len({tokens.issue(NOW).token for _ in range(200)}) == 200


def test_only_the_hash_is_meant_to_be_stored():
    t = tokens.issue(NOW)
    assert t.token not in t.token_hash
    assert len(t.token_hash) == 64
    assert tokens.tokens_match(t.token, t.token_hash)
    assert not tokens.tokens_match(t.token + "x", t.token_hash)
    assert not tokens.tokens_match("", t.token_hash)


def test_the_stored_form_is_the_same_one_sessions_use():
    """One definition of "the hash of a token", not two that could drift."""
    from crawler.domain.policy import sessions
    assert tokens.hash_token("abc") == sessions.hash_token("abc")


@pytest.mark.parametrize("row, why", [
    ({"revoked_at": NOW}, "revoked"),
    ({"is_active": False}, "deactivated"),
    ({"expires_at": NOW - timedelta(seconds=1)}, "expired"),
    ({"expires_at": NOW + timedelta(days=1)}, None),
    ({"expires_at": None}, None),
])
def test_why_a_credential_is_dead(row, why):
    assert tokens.is_expired(row, NOW) == why


def test_revoked_is_reported_before_expired():
    """"We turned this off" and "it aged out" are different answers to the same question."""
    both = {"revoked_at": NOW, "expires_at": NOW - timedelta(days=9)}
    assert tokens.is_expired(both, NOW) == "revoked"


def test_expiry_is_optional_but_the_default_is_not_forever():
    assert tokens.issue(NOW, lifetime_days=None).expires_at is None
    assert tokens.issue(NOW).expires_at == NOW + timedelta(days=tokens.DEFAULT_LIFETIME_DAYS)
