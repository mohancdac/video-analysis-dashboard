"""Analyst logins — create, deactivate, change role, reset a password.

Fills the gap that made this a single-user deployment in practice: `bootstrap_admin`
refuses to run on a non-empty registry, so before this view existed there was no interface
for adding a second analyst at all.

Temporary passwords are shown exactly once, in the response to the click that created them.
They are never stored in plaintext and never re-displayed — session state would put them in
memory for the rest of the session, and re-reading is impossible by design.
"""

from datetime import datetime, timezone

import streamlit as st

from crawler.application import analyst_admin
from crawler.application.analyst_admin import AnalystAdminError
from crawler.domain.entities.analyst import Role
from crawler.domain.policy import credentials as creds
from crawler.domain.policy.permissions import NotAuthorized
from crawler.presentation.streamlit import context, deps

_CSS = """
<style>
    .main .block-container { padding-top: 1.2rem; max-width: 96%; }
    .analyst-row { background:#1e293b; border:1px solid #334155; border-radius:6px;
                   padding:10px 14px; margin-bottom:6px; }
    .pill { display:inline-block; padding:2px 10px; border-radius:999px;
            font-size:0.72rem; font-weight:700; }
    .pill-admin    { background:#172554; color:#93c5fd; border:1px solid #3b82f6; }
    .pill-analyst  { background:#1e293b; color:#cbd5e1; border:1px solid #475569; }
    .pill-off      { background:#451a1a; color:#fca5a5; border:1px solid #7f1d1d; }
    .pill-locked   { background:#3b2c14; color:#fde68a; border:1px solid #78350f; }
    .pill-temp     { background:#422006; color:#fdba74; border:1px solid #b45309; }
</style>
"""


def main():
    st.markdown(_CSS, unsafe_allow_html=True)
    st.title("Analysts")
    st.caption("Who can sign in, and what they may do. Analysts investigate and file "
               "reports; admins additionally operate the crawler.")

    actor = context.current_actor()

    try:
        with deps.registry() as (analysts, _):
            rows = analyst_admin.list_analysts(actor, analysts=analysts)
    except NotAuthorized as exc:
        st.error(str(exc))
        return
    except Exception as exc:  # noqa: BLE001
        st.error(f"Could not read the analyst registry: {exc}")
        return

    _render_new_analyst_form(actor)
    st.divider()
    _render_roster(actor, rows)


# ------------------------------------------------------------------------ create
def _render_new_analyst_form(actor):
    st.subheader("Add an analyst")
    with st.form("new_analyst", clear_on_submit=True):
        c1, c2, c3 = st.columns([2, 2, 1])
        username = c1.text_input("Username", placeholder="a.sharma")
        display_name = c2.text_input("Display name", placeholder="A. Sharma")
        role = c3.selectbox("Role", [Role.ANALYST.value, Role.ADMIN.value])
        email = st.text_input("Email (optional)", placeholder="a.sharma@example.gov.in")
        submitted = st.form_submit_button("Create login")

    if not submitted:
        return

    try:
        with deps.registry() as (analysts, audit):
            _, temporary = analyst_admin.create_analyst(
                actor, username, role, analysts=analysts, audit=audit,
                display_name=display_name, email=email)
    except (NotAuthorized, AnalystAdminError) as exc:
        st.error(str(exc))
        return
    except Exception as exc:  # noqa: BLE001
        st.error(f"Could not create the login: {exc}")
        return

    st.success(f"Created **{username}** ({role}).")
    _show_temporary_password(username, temporary)


def _show_temporary_password(username, temporary):
    """Display a one-time password with an unmistakable warning.

    st.code rather than st.write so it is selectable without picking up surrounding markup,
    which is how a trailing space ends up in someone's first login attempt.
    """
    st.warning("Shown once. It is not stored in plaintext and cannot be retrieved — if it "
               "is lost, issue a reset instead.", icon="⚠️")
    st.code(temporary, language=None)
    st.caption(f"Give this to {username} over a channel you trust. They must change it at "
               f"first sign-in.")


# ------------------------------------------------------------------------ roster
def _render_roster(actor, rows):
    st.subheader(f"Current logins ({len(rows)})")
    if not rows:
        st.info("No analysts yet.")
        return

    for row in rows:
        _render_analyst(actor, row)


def _render_analyst(actor, row):
    analyst_id = row["analyst_id"]
    username = row["username"]
    role = Role.parse(row.get("role")) or Role.ANALYST
    is_active = bool(row.get("is_active"))
    is_self = getattr(actor, "analyst_id", None) == analyst_id
    locked = creds.is_locked_out(row.get("locked_until"), _now())

    pills = [f'<span class="pill pill-{role.value}">{role.value}</span>']
    if not is_active:
        pills.append('<span class="pill pill-off">deactivated</span>')
    if locked:
        pills.append('<span class="pill pill-locked">locked</span>')
    if row.get("must_change_password"):
        pills.append('<span class="pill pill-temp">temporary password</span>')

    info, controls = st.columns([3, 2])
    with info:
        label = row.get("display_name") or username
        st.markdown(
            f'<div class="analyst-row"><b>{label}</b> '
            f'<code>{username}</code>{" · you" if is_self else ""}<br>'
            f'{" ".join(pills)}</div>',
            unsafe_allow_html=True)
        last = row.get("last_login_at")
        st.caption(f"Last sign-in: {last:%Y-%m-%d %H:%M}" if last else "Never signed in."
                   + (f" · {row['failed_attempts']} failed attempt(s)"
                      if row.get("failed_attempts") else ""))

    with controls:
        b1, b2, b3 = st.columns(3)

        with b1:
            if is_active:
                if st.button("Deactivate", key=f"deact_{analyst_id}",
                             use_container_width=True, disabled=is_self,
                             help="You cannot deactivate yourself." if is_self else None):
                    _act(lambda a, au: analyst_admin.set_active(
                        actor, analyst_id, False, analysts=a, audit=au),
                        f"{username} deactivated.")
            else:
                if st.button("Reactivate", key=f"react_{analyst_id}",
                             use_container_width=True):
                    _act(lambda a, au: analyst_admin.set_active(
                        actor, analyst_id, True, analysts=a, audit=au),
                        f"{username} reactivated.")

        with b2:
            target_role = Role.ANALYST if role is Role.ADMIN else Role.ADMIN
            if st.button(f"Make {target_role.value}", key=f"role_{analyst_id}",
                         use_container_width=True, disabled=is_self and role is Role.ADMIN,
                         help="You cannot remove your own admin role."
                              if is_self and role is Role.ADMIN else None):
                _act(lambda a, au: analyst_admin.set_role(
                    actor, analyst_id, target_role, analysts=a, audit=au),
                    f"{username} is now {target_role.value}.")

        with b3:
            if st.button("Reset password", key=f"pw_{analyst_id}",
                         use_container_width=True):
                temporary = _act(lambda a, au: analyst_admin.reset_password(
                    actor, analyst_id, analysts=a, audit=au),
                    None, rerun=False)
                if temporary:
                    _show_temporary_password(username, temporary)

        if locked:
            if st.button("Unlock", key=f"unlock_{analyst_id}"):
                _act(lambda a, au: analyst_admin.unlock(
                    actor, analyst_id, analysts=a, audit=au),
                    f"{username} unlocked.")


# ----------------------------------------------------------------------- internals
def _act(call, success_message, rerun=True):
    """Run an analyst_admin use case, reporting refusals as messages.

    Returns the use case's result, or None if it was refused. `rerun` is skipped when the
    result has to stay on screen — a re-run would discard a one-time password before it
    could be read.
    """
    try:
        with deps.registry() as (analysts, audit):
            result = call(analysts, audit)
    except (NotAuthorized, AnalystAdminError) as exc:
        st.error(str(exc))
        return None
    except Exception as exc:  # noqa: BLE001
        st.error(f"Failed: {exc}")
        return None

    if success_message:
        st.success(success_message)
    if rerun:
        st.rerun()
    return result if result is not None else True


def _now():
    return datetime.now(timezone.utc)
