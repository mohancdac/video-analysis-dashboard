"""Managing analyst logins.

Admin-only, and carrying three invariants that exist to stop an admin locking the tool —
or themselves — out of it. None of them are UI preferences; each is enforced here so a
script or a future view cannot bypass them:

1. **You cannot deactivate or demote yourself.** The click that would do it is the click
   that removes your ability to undo it.
2. **The last active admin cannot be removed or demoted.** With no active admin nobody can
   create logins or operate the crawler, and recovery means editing SQL by hand — the
   bootstrap CLI deliberately refuses to run on a non-empty registry.
3. **A new or reset password is temporary.** It is returned to the caller once, never
   stored in plaintext, and `must_change_password` forces its replacement at first sign-in.

Passwords are generated rather than chosen by the admin: an admin who types a colleague's
initial password knows that colleague's credential, which makes the audit trail ambiguous
about who actually performed a later action.
"""

from crawler.domain.entities.analyst import Role
from crawler.domain.policy import credentials as creds
from crawler.domain.policy.permissions import Action, require


class AnalystAdminError(Exception):
    """A management action was refused for a reason that is not about permissions."""


def list_analysts(actor, *, analysts):
    """Every analyst, for the admin screen. Never includes password material."""
    require(actor, Action.ANALYST_MANAGE)
    return analysts.list_all()


def create_analyst(actor, username, role, *, analysts, audit=None,
                   display_name=None, email=None):
    """Create a login. Returns (analyst_id, temporary_password).

    The password is shown to the admin once and never stored in plaintext. The new analyst
    must replace it at first sign-in.
    """
    require(actor, Action.ANALYST_MANAGE)

    username = (username or "").strip()
    if not username:
        raise AnalystAdminError("A username is required.")
    if len(username) < 3:
        raise AnalystAdminError("Username must be at least 3 characters.")
    if analysts.exists(username):
        raise AnalystAdminError(f"'{username}' is already taken.")

    resolved = Role.parse(role)
    if resolved is None:
        raise AnalystAdminError(f"'{role}' is not a valid role.")

    temporary = creds.generate_temporary_password()
    analyst_id = analysts.create(
        username,
        creds.hash_password(temporary),
        resolved,
        display_name=(display_name or "").strip() or username,
        email=(email or "").strip() or None,
        created_by=getattr(actor, "username", None),
        must_change_password=True,
    )
    _audit(audit, actor, Action.ANALYST_MANAGE,
           {"operation": "create", "username": username, "role": resolved.value},
           target_key=username)
    return analyst_id, temporary


def reset_password(actor, analyst_id, *, analysts, audit=None):
    """Issue a new temporary password. Returns it; it is shown once.

    Also clears any lockout: a deliberate reset should let the owner straight back in rather
    than making them wait out a timer they can no longer trigger.
    """
    require(actor, Action.ANALYST_MANAGE)
    target = _require_target(analysts, analyst_id)

    temporary = creds.generate_temporary_password()
    analysts.set_password(analyst_id, creds.hash_password(temporary),
                          must_change_password=True)
    _audit(audit, actor, Action.ANALYST_MANAGE,
           {"operation": "reset_password", "username": target["username"]},
           target_key=target["username"])
    return temporary


def set_active(actor, analyst_id, is_active, *, analysts, audit=None):
    """Activate or deactivate a login."""
    require(actor, Action.ANALYST_MANAGE)
    target = _require_target(analysts, analyst_id)

    if not is_active:
        _refuse_self(actor, analyst_id, "deactivate your own account")
        _refuse_last_admin(analysts, target, "Deactivating")

    analysts.set_active(analyst_id, is_active)
    _audit(audit, actor, Action.ANALYST_MANAGE,
           {"operation": "activate" if is_active else "deactivate",
            "username": target["username"]},
           target_key=target["username"])


def set_role(actor, analyst_id, role, *, analysts, audit=None):
    """Change an analyst's role."""
    require(actor, Action.ANALYST_MANAGE)
    target = _require_target(analysts, analyst_id)

    resolved = Role.parse(role)
    if resolved is None:
        raise AnalystAdminError(f"'{role}' is not a valid role.")

    if resolved is not Role.ADMIN:
        _refuse_self(actor, analyst_id, "remove your own admin role")
        _refuse_last_admin(analysts, target, "Demoting")

    analysts.set_role(analyst_id, resolved)
    _audit(audit, actor, Action.ANALYST_MANAGE,
           {"operation": "set_role", "username": target["username"],
            "from": target.get("role"), "to": resolved.value},
           target_key=target["username"])


def unlock(actor, analyst_id, *, analysts, audit=None):
    """Clear a failed-attempt lockout without changing the password."""
    require(actor, Action.ANALYST_MANAGE)
    target = _require_target(analysts, analyst_id)
    analysts.unlock(analyst_id)
    _audit(audit, actor, Action.ANALYST_MANAGE,
           {"operation": "unlock", "username": target["username"]},
           target_key=target["username"])


# ------------------------------------------------------------------------- internals
def _require_target(analysts, analyst_id):
    """The target's stored row, or an error naming the problem.

    Looked up by id through list_all rather than credentials_for, so no password hash is
    pulled into a management operation that has no business seeing one.
    """
    for row in analysts.list_all():
        if row["analyst_id"] == analyst_id:
            return row
    raise AnalystAdminError(f"No analyst with id {analyst_id}.")


def _refuse_self(actor, analyst_id, what):
    if getattr(actor, "analyst_id", None) == analyst_id:
        raise AnalystAdminError(
            f"You cannot {what} — you would not be able to undo it. Ask another admin.")


def _refuse_last_admin(analysts, target, verb):
    """Refuse if `target` is the only active admin left."""
    if Role.parse(target.get("role")) is not Role.ADMIN or not target.get("is_active"):
        return
    if analysts.count_active_admins() <= 1:
        raise AnalystAdminError(
            f"{verb} the only active admin would leave nobody able to manage logins or "
            f"operate the crawler. Promote another admin first.")


def _audit(audit, actor, action, detail, target_key=None):
    if audit is not None:
        audit.record(actor, action, outcome="ok", target_platform="registry",
                     target_key=target_key, detail=detail)
