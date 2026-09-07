"""Per-session state: who is signed in, and which run they are looking at.

**Why this module exists.** Streamlit runs every browser session in one Python process, so
anything kept in a module global is shared by everyone connected. Two globals currently
carry per-user state:

- `db_pg._ACTIVE_RUN` plus `active_run.txt` — the selected run. One analyst switching runs
  silently switches it under another, mid-investigation.
- `config.MESSAGES_PER_CHANNEL` and friends, rewritten from `runtime_overrides.json`.

Everything here goes in `st.session_state` instead, which is per-connection.

Every function takes an optional `session` mapping. In the app it defaults to
`st.session_state`; in tests it is a plain dict, so the whole module is unit-testable
without a Streamlit runtime. That is also why `st.session_state` is only touched inside
`_session()` and never at import time — importing this module outside a script run must
not fail.
"""

from dataclasses import dataclass

from crawler.adapters.persistence.postgres.connection import DEFAULT_RUN
from crawler.domain.entities.analyst import Analyst
from crawler.domain.policy.permissions import NotAuthorized, allowed_actions, can

ACTOR_KEY = "_crawler_actor"
RUN_KEY = "_crawler_run"
PENDING_PASSWORD_CHANGE_KEY = "_crawler_must_change_password"


@dataclass(frozen=True)
class AnalystContext:
    """Who is asking, and about which run — the two things every view needs.

    A bundle for views' convenience. Use cases take `actor` and `run` as explicit
    arguments instead, so each one states which of the two it actually needs rather than
    accepting a grab-bag it might quietly grow a dependency on.
    """

    actor: Analyst
    run: str

    @property
    def is_admin(self):
        return self.actor is not None and self.actor.is_admin

    def can(self, action):
        return self.actor is not None and can(self.actor.role, action)

    def require(self, action):
        """Guard a *view* — hide or disable something. Not the enforcement point.

        The check that actually protects an operation lives in its use case, where it
        applies to every caller. This one only decides what to draw.
        """
        if not self.can(action):
            raise NotAuthorized(self.actor, action)


def _session(session=None):
    """The session mapping: an injected dict in tests, `st.session_state` in the app."""
    if session is not None:
        return session
    import streamlit as st
    return st.session_state


# ------------------------------------------------------------------------ the actor
def current_actor(session=None):
    """The signed-in Analyst, or None."""
    return _session(session).get(ACTOR_KEY)


def is_signed_in(session=None):
    return current_actor(session) is not None


def sign_in(analyst, must_change_password=False, session=None):
    """Record a successful sign-in in this session only.

    `must_change_password` is held here rather than acted on, so the login gate can insist
    on a change before letting the analyst reach any other view.
    """
    state = _session(session)
    state[ACTOR_KEY] = analyst
    state[PENDING_PASSWORD_CHANGE_KEY] = bool(must_change_password)
    # One dataset, so this is fixed rather than seeded from `active_run.txt`. That file held
    # `r_29th_jul` after the merge dropped it, which meant every new sign-in started on a
    # schema that no longer existed.
    state[RUN_KEY] = DEFAULT_RUN
    return analyst


def sign_out(session=None):
    """Clear everything this session held. Sign-out must not leave the run behind: the
    next person at the same browser would inherit it."""
    state = _session(session)
    for key in (ACTOR_KEY, RUN_KEY, PENDING_PASSWORD_CHANGE_KEY):
        state.pop(key, None)


def must_change_password(session=None):
    return bool(_session(session).get(PENDING_PASSWORD_CHANGE_KEY))


def clear_password_change_flag(session=None):
    _session(session)[PENDING_PASSWORD_CHANGE_KEY] = False


def refresh_actor(analyst, session=None):
    """Replace the held actor with a freshly loaded one.

    Role changes and deactivations are applied to the database, not to whatever object a
    long-lived session is carrying. Re-reading it means an admin revoking access does not
    have to wait for the analyst to close their browser.
    """
    state = _session(session)
    if analyst is None:
        sign_out(session=state)
        return None
    state[ACTOR_KEY] = analyst
    return analyst


# -------------------------------------------------------------------------- the run
def selected_run(session=None):
    """The dataset. There is one, so this is a constant with a function around it.

    It deliberately no longer consults session state or `active_run.txt`. Both could hold the
    name of a run that has since been dropped, and `SET search_path TO gone_run, public` does
    not error — it silently resolves to `public`. The page then showed `default`'s data under
    a dead run's name, which is the exact failure this project treats as worse than a crash.
    Reading the constant means a stale session heals itself on the next rerun.

    Kept as a function because every repository and use case takes `run`. Removing that
    parameter would be a large mechanical change through working code for no behavioural
    gain, and keeping it is what leaves a second dataset possible later.
    """
    state = _session(session)
    state[RUN_KEY] = DEFAULT_RUN
    return DEFAULT_RUN


def select_run(run, session=None):
    """Switch the run for *this session only*.

    No permission check: viewing any run is deliberately open to every analyst. Changing
    There is no stored default any more: one dataset exists, and `active_run.txt` went with
    the rest of the per-run machinery on 2026-08-25.
    """
    if not run or not str(run).strip():
        raise ValueError("Run name is required.")
    _session(session)[RUN_KEY] = str(run).strip()
    return _session(session)[RUN_KEY]




# ------------------------------------------------------------------------- assembly
def context(session=None):
    """The AnalystContext for this session, or None if nobody is signed in."""
    actor = current_actor(session)
    if actor is None:
        return None
    return AnalystContext(actor=actor, run=selected_run(session))


def permitted_actions(session=None):
    """What the signed-in analyst may do — for building the navigation list."""
    actor = current_actor(session)
    return allowed_actions(actor.role) if actor is not None else frozenset()
