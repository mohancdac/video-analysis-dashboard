"""Per-session state, driven with plain dicts instead of a Streamlit runtime.

The headline test is `test_two_analysts_can_view_different_runs`: that is the bug this
module exists to fix. `active_run.txt` plus the `db_pg._ACTIVE_RUN` global are shared by
every browser session in the process, so today one analyst switching runs redirects
another's queries mid-investigation.

Three tests about `active_run.txt` went on 2026-08-25 with the file itself: the stored
default, the stale-run pin, and the signed-out read. `selected_run` now answers `default`
because that is the only dataset, not because a file says so.
"""

import pytest

from crawler.domain.entities.analyst import Analyst, Role
from crawler.domain.policy.permissions import Action, NotAuthorized
from crawler.presentation.streamlit import context

ANALYST = Analyst(analyst_id=1, username="a.sharma", role=Role.ANALYST,
                  display_name="A. Sharma")
ADMIN = Analyst(analyst_id=2, username="root", role=Role.ADMIN)




# ------------------------------------------------------------------ the actual bug
def test_every_session_sees_the_one_dataset():
    """Used to assert two analysts could view different runs — a real property when runs were
    separate schemas. They were merged into `default` and the rest dropped, so there is one
    dataset and per-session divergence is no longer something to preserve.

    Sessions remain independent dicts, which is what the actor assertions below still cover.
    """
    a, b = {}, {}
    context.sign_in(ANALYST, session=a)
    context.sign_in(ADMIN, session=b)

    assert context.selected_run(session=a) == "default"
    assert context.selected_run(session=b) == "default"
    assert context.current_actor(session=a) is ANALYST
    assert context.current_actor(session=b) is ADMIN








@pytest.mark.parametrize("bad", [None, "", "   "])
def test_selecting_an_empty_run_is_refused(bad):
    with pytest.raises(ValueError):
        context.select_run(bad, session={})






# --------------------------------------------------------------------- sign in / out
def test_sign_in_records_the_actor():
    session = {}
    context.sign_in(ANALYST, session=session)
    assert context.is_signed_in(session=session)
    assert context.current_actor(session=session) is ANALYST


def test_nobody_is_signed_in_by_default():
    assert not context.is_signed_in(session={})
    assert context.current_actor(session={}) is None
    assert context.context(session={}) is None


def test_sign_out_clears_the_run_too():
    """Otherwise the next person at the same browser inherits the previous run."""
    session = {}
    context.sign_in(ANALYST, session=session)
    context.select_run("r_29th_jul", session=session)
    context.sign_out(session=session)
    assert context.current_actor(session=session) is None
    assert context.RUN_KEY not in session


def test_sign_out_is_safe_on_an_empty_session():
    context.sign_out(session={})  # must not raise


def test_must_change_password_is_carried_through_sign_in():
    session = {}
    context.sign_in(ANALYST, must_change_password=True, session=session)
    assert context.must_change_password(session=session)
    context.clear_password_change_flag(session=session)
    assert not context.must_change_password(session=session)


def test_refreshing_the_actor_applies_a_role_change():
    """An admin demoting someone must take effect without waiting for them to log out."""
    session = {}
    context.sign_in(ADMIN, session=session)
    demoted = Analyst(analyst_id=2, username="root", role=Role.ANALYST)
    context.refresh_actor(demoted, session=session)
    assert not context.current_actor(session=session).is_admin


def test_refreshing_with_a_deleted_analyst_signs_the_session_out():
    session = {}
    context.sign_in(ADMIN, session=session)
    context.refresh_actor(None, session=session)
    assert not context.is_signed_in(session=session)


# ------------------------------------------------------------------- AnalystContext
def test_context_bundles_the_actor_and_the_run():
    session = {}
    context.sign_in(ANALYST, session=session)
    ctx = context.context(session=session)
    assert ctx.actor is ANALYST
    assert ctx.run == "default"
    assert ctx.is_admin is False


def test_context_can_answers_permission_questions():
    session = {}
    context.sign_in(ANALYST, session=session)
    ctx = context.context(session=session)
    assert ctx.can(Action.VIEW_INVESTIGATION)
    assert not ctx.can(Action.RUN_RESET)
    with pytest.raises(NotAuthorized):
        ctx.require(Action.RUN_RESET)
    ctx.require(Action.VIEW_INVESTIGATION)  # must not raise


def test_an_admin_context_reports_admin():
    session = {}
    context.sign_in(ADMIN, session=session)
    assert context.context(session=session).is_admin


def test_permitted_actions_reflects_the_role():
    analyst_session, admin_session = {}, {}
    context.sign_in(ANALYST, session=analyst_session)
    context.sign_in(ADMIN, session=admin_session)
    assert (context.permitted_actions(session=analyst_session)
            < context.permitted_actions(session=admin_session))
    assert context.permitted_actions(session={}) == frozenset()
