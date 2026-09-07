"""Role-based navigation.

Builds the `st.Page` list for whoever is signed in. An analyst simply does not get the
Control Center in their sidebar.

**This is navigation, not authorization.** Leaving a page out of the list stops it being
*offered*; it does not make `db_pg.delete_run` or `process_manager.stop_all` unreachable,
because those are still importable functions. The check that actually protects an operation
lives in its use case, where it applies to every caller. This module exists so the UI does
not dangle controls that would be refused anyway.

`pages/` had to be deleted for this to work at all: Streamlit's directory auto-discovery
runs alongside `st.navigation`, so while `pages/2_Control_Center.py` existed every analyst
would see it in the sidebar whatever this function returned.
"""

from dataclasses import dataclass

import streamlit as st

from crawler.domain.policy.permissions import Action, can
from crawler.presentation.streamlit.views import (
    analysts,
    control_center,
    dashboard,
    fetch,
    investigation,
    reverse_lookup,
    seeds,
)

# (action, view callable, title, icon, url_path). Order is the sidebar order.
_PAGES = [
    (Action.VIEW_DASHBOARD, dashboard.main, "Dashboard", ":material/hub:", "dashboard"),
    (Action.VIEW_INVESTIGATION, investigation.main, "Investigation",
     ":material/search:", "investigation"),
    # Gated on the same Action as the use case behind it: the page exists only to run that
    # lookup, so being able to see it and being able to use it are the same capability.
    (Action.WEBSITE_REVERSE_LOOKUP, reverse_lookup.main, "Reverse Lookup",
     ":material/travel_explore:", "reverse-lookup"),
    # Gated on CRAWL_REQUEST, the Action the launch use case itself requires — seeing the page
    # and being able to queue a fetch are the same capability. Deliberately NOT SEED_ADD: that
    # is admin-only and queues at ADMIN_SEED to steer the crawl permanently, while this is an
    # analyst asking for one channel to be read now. Gating this on SEED_ADD would lock every
    # analyst out of their own tool.
    (Action.CRAWL_REQUEST, fetch.main, "Fetch", ":material/download:", "fetch"),
    # Gated on SEED_ADD: the page exists to nominate crawl targets and review what has
    # been nominated, so seeing it and using it are the same capability.
    (Action.SEED_ADD, seeds.main, "Seeds", ":material/eco:", "seeds"),
    (Action.VIEW_CONTROL_CENTER, control_center.main, "Control Center",
     ":material/settings:", "control-center"),
    # Gated on ANALYST_MANAGE rather than a separate view permission: the page exists to
    # manage logins, so being able to see it and being able to use it are the same thing.
    (Action.ANALYST_MANAGE, analysts.main, "Analysts",
     ":material/group:", "analysts"),
]


@dataclass(frozen=True)
class PageSpec:
    """What a navigation entry will become, before `st.Page` is involved.

    Split out so the decision — which pages, in what order, which one is default — is
    testable on its own. `st.Page` objects are not: in Streamlit 1.60 their `url_path`
    is only populated once a script is actually running, so asserting on them outside a
    session means reaching for private attributes that shift between versions.
    """

    view: object
    title: str
    icon: str
    url_path: str
    default: bool


def specs_for(actor):
    """The navigation entries this actor may see, first one marked default.

    Returns nothing for an actor with no view permissions, rather than falling back to
    showing everything — the failure mode of a permission bug should be an empty app, not
    an open one.
    """
    if actor is None:
        return []

    specs = []
    for action, view, title, icon, url_path in _PAGES:
        if not can(actor.role, action):
            continue
        specs.append(PageSpec(view=view, title=title, icon=icon, url_path=url_path,
                              default=not specs))
    return specs


def pages_for(actor):
    """The `st.Page` list for this actor — a direct map over `specs_for`."""
    return [
        st.Page(s.view, title=s.title, icon=s.icon, url_path=s.url_path,
                default=s.default)
        for s in specs_for(actor)
    ]


def titles_for(actor):
    """Just the titles an actor would see."""
    return [s.title for s in specs_for(actor)]
