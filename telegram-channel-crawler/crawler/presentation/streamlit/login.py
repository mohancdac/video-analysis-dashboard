"""The login gate.

`gate()` returns the signed-in Analyst, or renders a form and returns None. The caller
stops the script when it gets None:

    actor = login.gate()
    if actor is None:
        st.stop()

An analyst holding a temporary password gets the change-password form instead of the app,
and `gate()` keeps returning None until they replace it — which is how
`must_change_password` is actually enforced rather than merely recorded.

**What this is and is not.** It gives you authentication and role separation. It is not a
hardened web application: Streamlit was not built as one. On anything beyond a trusted LAN
this belongs behind a reverse proxy terminating TLS, with the Streamlit port bound to
localhost. Also note session state is per-connection, so a browser refresh signs the
analyst out again — persisting that needs a signed cookie, which is a follow-up.

Dependencies are acquired through `registry_scope`, a module attribute, so a test can
replace it with a fake and drive the whole flow without a database.
"""

import sys
from contextlib import contextmanager
from datetime import datetime

import streamlit as st

from crawler.adapters.persistence.postgres.connection import registry_connection
from crawler.adapters.persistence.postgres.registry.analysts import AnalystRepository
from crawler.adapters.persistence.postgres.registry.audit import AuditLog
from crawler.adapters.persistence.postgres.registry.sessions import SessionRepository
from crawler.application import session_control
from crawler.application.authenticate import (
    AuthenticationFailed,
    authenticate,
    change_password,
)
from crawler.application.session_control import SessionRestoreFailed
from crawler.domain.policy import credentials as creds
from crawler.presentation.streamlit import context, cookies


@contextmanager
def _default_registry_scope():
    """Open a registry connection for the duration of one attempt.

    Not held across reruns: Streamlit re-executes the whole script on every interaction, so
    a connection stored in session state would outlive its usefulness and leak.
    """
    with registry_connection() as conn:
        conn.autocommit = True
        yield AnalystRepository(conn), AuditLog(conn)


registry_scope = _default_registry_scope


@contextmanager
def _default_session_scope():
    """(SessionRepository, AnalystRepository) on one connection, for a cookie restore."""
    with registry_connection() as conn:
        conn.autocommit = True
        yield SessionRepository(conn), AnalystRepository(conn)


#: A module attribute for the same reason `registry_scope` is: a test replaces it and drives
#: the whole restore path without a database.
session_scope = _default_session_scope


def gate(session=None):
    """The signed-in Analyst, or None having rendered whatever form is needed."""
    if not context.is_signed_in(session):
        # Before drawing anything: a returning browser may already be signed in, and the
        # cookie is readable synchronously on this first script run. Doing it here rather
        # than after `_render_sign_in` is what stops a refresh flashing the login form.
        _restore_from_cookie(session)

    if context.is_signed_in(session):
        if context.must_change_password(session):
            _render_forced_password_change(session)
            return None
        return context.current_actor(session)

    _render_sign_in(session)
    return None


# ------------------------------------------------------------------ session persistence
def _restore_from_cookie(session):
    """Sign in from a valid session cookie, if the browser sent one.

    Silent by design. Every outcome except success ends with the login form, which is the
    correct thing to show; an analyst whose session went idle overnight does not need an
    error, they need the form. The *reason* is worth surfacing only when it is not the
    ordinary one, so an expired session says so and everything else says nothing.
    """
    token = cookies.read_token()
    if not token:
        return None

    try:
        with session_scope() as (store, analysts):
            analyst = session_control.restore_session(
                token, sessions=store, analysts=analysts, now=datetime.now())
    except SessionRestoreFailed as exc:
        # The cookie is dead. Clear it so it stops being presented — otherwise every page
        # load pays for a database lookup that can only fail.
        cookies.clear_token()
        if exc.reason in ("idle", "expired"):
            st.info("You were signed out because the session had been idle. "
                    "Please sign in again.")
        elif exc.reason == "deactivated":
            st.warning("This account has been deactivated.")
        return None
    except Exception as exc:  # noqa: BLE001
        # A registry that is unreachable must not wedge the login screen; fall through to
        # the form, which reports the same problem properly when it is used.
        print(f"[login] could not restore a session: {exc}", file=sys.stderr)
        return None

    context.sign_in(analyst, must_change_password=False, session=session)
    return analyst


# ---------------------------------------------------------------------- sign-in form
def _render_sign_in(session):
    st.title("Telegram Channel Crawler")
    st.caption("Sign in to continue.")

    with st.form("sign_in"):
        username = st.text_input("Username", key="login_username")
        password = st.text_input("Password", type="password", key="login_password")
        submitted = st.form_submit_button("Sign in")

    if not submitted:
        return

    if not username or not password:
        st.error("Enter a username and password.")
        return

    try:
        with registry_scope() as (analysts, audit):
            result = authenticate(username, password, analysts=analysts,
                                  now=datetime.now(), audit=audit)
    except AuthenticationFailed as exc:
        _render_failure(exc, username)
        return
    except Exception as exc:  # noqa: BLE001
        # A registry that is unreachable or not yet created must say so plainly. The
        # alternative is a bare traceback on the login screen, which reads as "wrong
        # password" to whoever is standing there.
        st.error(f"Could not reach the analyst registry: {exc}")
        st.caption("If this is a new deployment, create the schema and first admin with: "
                   "python -m crawler.presentation.cli.bootstrap_admin --username <name>")
        return

    context.sign_in(result.analyst, must_change_password=result.must_change_password,
                    session=session)
    # Not for an analyst still holding a temporary password: the forced-change form is the
    # only thing they may reach, and a cookie would let them come back to it on a refresh
    # having skipped nothing but also having achieved nothing. Issue it once they are through.
    if not result.must_change_password:
        _issue_cookie(result.analyst)
    st.rerun()


def _issue_cookie(analyst):
    """Mint a persistent session and hand the token to the browser.

    Best-effort: if this fails the analyst is still signed in for the life of this websocket,
    which is exactly how the app behaved before sessions existed. Failing the login over it
    would be trading a working sign-in for a convenience.
    """
    try:
        with session_scope() as (store, _):
            issued = session_control.open_session(
                analyst, sessions=store, now=datetime.now(),
                ip_address=_client_ip(), user_agent=_user_agent())
        cookies.write_token(issued.token)
    except Exception as exc:  # noqa: BLE001 - see the docstring
        print(f"[login] could not persist the session: {exc}", file=sys.stderr)


def _client_ip():
    """The analyst's address, for the session record. Never fails a login.

    Behind the reverse proxy `st.context.ip_address` is None — Streamlit only ever sees the
    loopback connection from nginx — so the real address has to come from the header nginx
    sets. That was measured, not assumed: every session opened before this read `created_ip
    = NULL` while claiming in its docstring to record where it came from.

    `X-Real-IP` is preferred over `X-Forwarded-For` because our own nginx sets it from
    `$remote_addr`, the actual TCP peer. `X-Forwarded-For` arrives as a client-supplied list
    that nginx *appends* to, so its leftmost entries are whatever the caller claimed; only
    the last hop is trustworthy. Neither is used for anything but the record.
    """
    try:
        headers = st.context.headers or {}
        real = headers.get("X-Real-IP") or headers.get("x-real-ip")
        if real:
            return real.strip()
        forwarded = headers.get("X-Forwarded-For") or headers.get("x-forwarded-for")
        if forwarded:
            # Last entry: the hop nginx itself observed, rather than anything upstream claimed.
            return forwarded.split(",")[-1].strip()
        return st.context.ip_address
    except Exception:  # noqa: BLE001
        return None


def _user_agent():
    try:
        return (st.context.headers or {}).get("User-Agent")
    except Exception:  # noqa: BLE001
        return None


def _render_failure(exc, username):
    st.error(str(exc))
    if exc.reason == "bad_password":
        # Warn before the lockout rather than after it. The count comes from a fresh read
        # because the failure we just caused has already been persisted.
        try:
            with registry_scope() as (analysts, _):
                record = analysts.credentials_for(username)
            if record is not None:
                left = creds.remaining_attempts(record.get("failed_attempts"))
                if 0 < left <= 2:
                    st.warning(f"{left} attempt(s) left before the account is locked "
                               f"for {creds.LOCKOUT_SECONDS // 60} minutes.")
        except Exception:  # noqa: BLE001
            pass  # a warning is a courtesy; never let it break the login screen


# ------------------------------------------------------- forced password change form
def _render_forced_password_change(session):
    actor = context.current_actor(session)
    st.title("Choose a new password")
    st.info(f"Signed in as **{actor.label}**. This account still has its issued "
            f"temporary password and must be changed before you continue.")

    with st.form("forced_password_change"):
        current = st.text_input("Temporary password", type="password")
        new = st.text_input("New password", type="password",
                            help=f"At least {creds.MIN_PASSWORD_LENGTH} characters.")
        confirm = st.text_input("Confirm new password", type="password")
        submitted = st.form_submit_button("Set password")

    if st.button("Sign out instead"):
        context.sign_out(session=session)
        st.rerun()

    if not submitted:
        return

    if new != confirm:
        st.error("The two new passwords do not match.")
        return

    try:
        with registry_scope() as (analysts, audit):
            change_password(actor, current, new, analysts=analysts,
                            now=datetime.now(), audit=audit)
    except AuthenticationFailed as exc:
        st.error(str(exc))
        return
    except Exception as exc:  # noqa: BLE001
        st.error(f"Could not change the password: {exc}")
        return

    context.clear_password_change_flag(session=session)
    # Now that the temporary password is gone, the session is worth persisting.
    _issue_cookie(actor)
    st.success("Password updated.")
    st.rerun()


# --------------------------------------------------------------------------- sidebar
def render_account_sidebar(session=None):
    """Who is signed in, plus a sign-out button. Called by the entrypoint on every page."""
    actor = context.current_actor(session)
    if actor is None:
        return
    with st.sidebar:
        st.caption(f"Signed in as **{actor.label}** · {actor.role.value}")
        if st.button("Sign out", use_container_width=True, key="sidebar_sign_out"):
            _end_persistent_session()
            context.sign_out(session=session)
            st.rerun()


def _end_persistent_session():
    """Revoke the stored session and drop the cookie.

    Server-side revocation first, then the cookie. If only the cookie were cleared, the token
    would remain valid for anyone who had copied it — "sign out" has to mean the session is
    dead, not merely forgotten by this browser.
    """
    token = cookies.read_token()
    if token:
        try:
            with session_scope() as (store, _):
                session_control.close_session(token, sessions=store, now=datetime.now())
        except Exception as exc:  # noqa: BLE001
            print(f"[login] could not revoke the session: {exc}", file=sys.stderr)
    cookies.clear_token()
