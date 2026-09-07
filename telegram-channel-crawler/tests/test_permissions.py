"""The permission rules.

These run with no database, no Streamlit and no Telegram — which is the reason the rules
live in `crawler.domain.policy` instead of inside the views that happen to call them. The
access rules are also checked end-to-end through the UI, but a navigation test only covers
the paths a test happens to click; this covers the rule set itself.
"""

import dataclasses

import pytest

from crawler.domain.entities.analyst import Analyst, Role
from crawler.domain.policy.permissions import (
    Action,
    NotAuthorized,
    allowed_actions,
    can,
    require,
    require_case_edit,
)

ANALYST = Analyst(analyst_id=1, username="a.sharma", role=Role.ANALYST)
ADMIN = Analyst(analyst_id=2, username="root", role=Role.ADMIN)

# Named explicitly rather than derived, so that granting one of these to analysts breaks a
# test that says why it matters. Each either destroys data, spends shared Telegram API
# budget, or changes what every other analyst sees.
DESTRUCTIVE = [
    Action.RUN_RESET,
    Action.RUN_RESET,
    Action.QUEUE_CLEAR_PENDING,
    Action.QUEUE_RETRY_FAILED,
    Action.WORKER_START,
    Action.WORKER_STOP,
    Action.TELEGRAM_ACCOUNT_MANAGE,
    Action.CONFIG_TUNE,
    Action.ANALYST_MANAGE,
    Action.SEED_ADD,
    Action.RUN_RECLASSIFY,
    Action.OCR_RESCORE,
    Action.DOMAIN_SUPPRESS,
]


# --------------------------------------------------------------------------- grants
@pytest.mark.parametrize("action", list(Action))
def test_admin_may_do_everything(action):
    assert can(Role.ADMIN, action)


@pytest.mark.parametrize("action", DESTRUCTIVE)
def test_analyst_may_not_operate_the_crawler(action):
    assert not can(Role.ANALYST, action), (
        f"{action.value} affects other analysts' data or the shared API budget "
        f"and must stay admin-only"
    )


@pytest.mark.parametrize("action", [
    Action.VIEW_DASHBOARD,
    Action.VIEW_INVESTIGATION,
    Action.VIEW_ANY_RUN,
    Action.VIEW_CASE_REGISTRY,
    Action.VIEW_ANY_CASE,
])
def test_analyst_may_view_everything(action):
    """Viewing is deliberately unrestricted — including other analysts' runs and cases."""
    assert can(Role.ANALYST, action)


@pytest.mark.parametrize("action", [
    Action.CHANNEL_REFETCH,
    Action.CHANNEL_RESCORE,
    Action.CRAWL_REQUEST,
    Action.CASE_RECORD,
    Action.CASE_UPDATE_OWN,
])
def test_analyst_may_do_their_own_work(action):
    assert can(Role.ANALYST, action)


def test_analyst_grants_are_a_strict_subset_of_admin():
    assert allowed_actions(Role.ANALYST) < allowed_actions(Role.ADMIN)


def test_control_center_is_admin_only():
    assert not can(Role.ANALYST, Action.VIEW_CONTROL_CENTER)
    assert can(Role.ADMIN, Action.VIEW_CONTROL_CENTER)


# ----------------------------------------------------------------------- fail closed
@pytest.mark.parametrize("role", [None, "", "  ", "superuser", "ADMIN ", 42, object()])
def test_unrecognised_roles_get_nothing(role):
    """A corrupted or unknown role must never read as privileged."""
    if role == "ADMIN ":
        # this one *should* parse — leading/trailing space and case are tolerated
        assert can(role, Action.RUN_RESET)
        return
    assert not can(role, Action.RUN_RESET)
    assert allowed_actions(role) == frozenset()


def test_role_parse_returns_none_for_unknown():
    assert Role.parse("analyst") is Role.ANALYST
    assert Role.parse("  Admin ") is Role.ADMIN
    assert Role.parse(Role.ADMIN) is Role.ADMIN
    assert Role.parse("root") is None
    assert Role.parse(None) is None


# --------------------------------------------------------------------------- require
def test_require_passes_for_a_permitted_actor():
    require(ADMIN, Action.RUN_RESET)  # must not raise


def test_require_refuses_an_unauthenticated_actor():
    with pytest.raises(NotAuthorized) as exc:
        require(None, Action.VIEW_DASHBOARD)
    assert "not signed in" in str(exc.value)


def test_require_refuses_a_deactivated_account_even_if_admin():
    """Revoking access has to bite someone who already holds a session."""
    suspended = dataclasses.replace(ADMIN, is_active=False)
    with pytest.raises(NotAuthorized) as exc:
        require(suspended, Action.RUN_RESET)
    assert "deactivated" in str(exc.value)


def test_notauthorized_names_the_actor_and_action_for_the_audit_log():
    with pytest.raises(NotAuthorized) as exc:
        require(ANALYST, Action.RUN_RESET)
    message = str(exc.value)
    assert "a.sharma" in message and "run_reset" in message
    assert exc.value.actor is ANALYST
    assert exc.value.action is Action.RUN_RESET


# ------------------------------------------------------------------- case ownership
def test_analyst_may_edit_their_own_case():
    require_case_edit(ANALYST, case_owner_id=ANALYST.analyst_id)


def test_analyst_may_not_edit_someone_elses_case():
    with pytest.raises(NotAuthorized):
        require_case_edit(ANALYST, case_owner_id=999)


def test_admin_may_edit_any_case():
    require_case_edit(ADMIN, case_owner_id=999)


# ---------------------------------------------------------------------- the entity
def test_actor_cannot_be_mutated_mid_request():
    """Frozen on purpose: a use case must not be able to elevate the actor it checks."""
    with pytest.raises(dataclasses.FrozenInstanceError):
        ANALYST.role = Role.ADMIN


def test_label_prefers_display_name():
    assert ANALYST.label == "a.sharma"
    assert dataclasses.replace(ANALYST, display_name="A. Sharma").label == "A. Sharma"
