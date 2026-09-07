"""Role-based navigation.

The rule being protected: an analyst must not be offered the Control Center, which is where
runs get deleted, workers get stopped and crawl parameters get retuned.

These assert on the page list rather than on rendered output, so they do not need a
database. Rendering the Control Center would try to reach Postgres and count 2000 channels;
what matters here is only which pages are on offer.

Note what this does *not* prove. Navigation is a UI affordance — the real protection is
require(actor, Action.X) inside each use case, covered in tests/test_queue_admin.py. A
future view that forgot to ask would still be stopped there.
"""

import pytest

from crawler.domain.entities.analyst import Analyst, Role
from crawler.domain.policy.permissions import Action, can
from crawler.presentation.streamlit import nav

ANALYST = Analyst(analyst_id=1, username="a.sharma", role=Role.ANALYST)
ADMIN = Analyst(analyst_id=2, username="root", role=Role.ADMIN)


def test_an_analyst_does_not_see_the_control_center():
    titles = nav.titles_for(ANALYST)
    assert "Control Center" not in titles
    assert titles == ["Dashboard", "Investigation", "Reverse Lookup", "Fetch"]


def test_an_analyst_does_not_see_the_analysts_admin_page():
    """The page where roles are granted — an analyst seeing it would be an escalation
    invitation, even though set_role would refuse them anyway."""
    assert "Analysts" not in nav.titles_for(ANALYST)


def test_an_admin_sees_everything():
    assert nav.titles_for(ADMIN) == [
        "Dashboard", "Investigation", "Reverse Lookup", "Fetch", "Seeds", "Control Center",
        "Analysts"]


def test_an_analyst_still_sees_the_investigation_tools():
    """Investigation is the analyst's whole job; gating it would defeat the point."""
    assert "Investigation" in nav.titles_for(ANALYST)


def test_an_analyst_sees_the_reverse_lookup():
    """Working a domain lead backwards to the channels pushing it is analyst work, not an
    admin capability. WEBSITE_REVERSE_LOOKUP is in _ANALYST_ACTIONS for that reason, and this
    pins it — a new Action is admin-only by default, so the grant is the easy thing to
    forget."""
    assert "Reverse Lookup" in nav.titles_for(ANALYST)


def test_nobody_signed_in_gets_no_pages():
    assert nav.titles_for(None) == []
    assert nav.pages_for(None) == []


def test_a_deactivated_analyst_is_not_handled_here():
    """Deactivation is enforced by require() and by the login gate, not by navigation —
    stated as a test so the omission is deliberate rather than an oversight."""
    import dataclasses
    suspended = dataclasses.replace(ANALYST, is_active=False)
    assert nav.titles_for(suspended) == ["Dashboard", "Investigation", "Reverse Lookup",
                                         "Fetch"]


def test_the_page_table_and_the_permission_table_agree():
    """Every page is gated on an action the permission policy actually knows about."""
    for action, _, title, _, _ in nav._PAGES:
        assert isinstance(action, Action), f"{title} is gated on a non-Action"
        assert can(Role.ADMIN, action), f"admin cannot reach {title}"


@pytest.mark.parametrize("actor", [ANALYST, ADMIN])
def test_exactly_one_page_is_marked_default(actor):
    """st.navigation needs exactly one default page; none or two is a runtime error."""
    specs = nav.specs_for(actor)
    assert specs, f"{actor.role.value} should have pages"
    assert sum(1 for s in specs if s.default) == 1


@pytest.mark.parametrize("actor", [ANALYST, ADMIN])
def test_the_default_page_is_the_first_one_offered(actor):
    specs = nav.specs_for(actor)
    assert specs[0].default
    assert not any(s.default for s in specs[1:])


@pytest.mark.parametrize("actor", [ANALYST, ADMIN])
def test_url_paths_are_unique_and_non_empty(actor):
    """URL paths end up in bookmarks and in links analysts send each other."""
    url_paths = [s.url_path for s in nav.specs_for(actor)]
    assert len(url_paths) == len(set(url_paths))
    assert all(url_paths)


def test_every_page_has_a_callable_view():
    for spec in nav.specs_for(ADMIN):
        assert callable(spec.view), f"{spec.title} has no callable view"


def test_pages_for_builds_one_st_page_per_spec():
    """The st.Page layer is a plain map; the decisions above are what carry the rules."""
    assert len(nav.pages_for(ADMIN)) == len(nav.specs_for(ADMIN)) == 7
    assert len(nav.pages_for(ANALYST)) == len(nav.specs_for(ANALYST)) == 4


def test_an_analyst_can_reach_the_fetch_page():
    """Fetch is gated on CRAWL_REQUEST — the Action `launch_investigation` itself requires — and
    deliberately not on SEED_ADD. Seeds is admin-only because a seed steers the crawl
    permanently and is re-fed on every worker start; a fetch is one analyst asking for one
    channel to be read now. Gating the page on SEED_ADD would hide it from every analyst while
    leaving the use case behind it callable, which is the split `nav` exists to avoid."""
    titles = nav.titles_for(ANALYST)
    assert "Fetch" in titles
    assert "Seeds" not in titles
