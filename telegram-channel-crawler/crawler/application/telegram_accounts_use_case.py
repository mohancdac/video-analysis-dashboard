"""Managing the Telegram accounts the crawler uses.

Not the analysts who sign in — the phone numbers that do the crawling. Admin-only, and the
most sensitive operational surface in the tool:

- Signing a number in creates a `.session` file that grants full access to that Telegram
  account, and `send_login_code` is itself rate-limited: repeated attempts earn a flood wait
  on the number before it has crawled anything.
- Removing an account can delete its session file, which means logging in again from a code
  sent to the physical phone.
- The per-account resolve cap is what keeps a fresh number from being banned. Raising it is
  a quiet way to get an account limited.

**No credential ever reaches the audit log.** The login code, the 2FA password and the
api_hash are arguments here and are deliberately never placed in an audit `detail` — an
audit trail that records the secret defeats the point of having one. Only the fact of the
attempt, the session name, and the outcome are recorded.

`accounts` is `account_manager` (duck-typed). The multi-step login flow keeps a connected
Telethon client alive in a background thread across the requests of one login; that machinery stays
exactly where it is. These use cases add the permission check and the audit entry around it.
"""

from crawler.domain.policy.crawl_limits import TUNABLES
from crawler.domain.policy.permissions import Action, require

_RESOLVE_CAP = TUNABLES["RESOLVES_PER_HOUR"]


class TelegramAccountError(Exception):
    """An account operation was refused for a reason that is not about permissions."""


# ------------------------------------------------------------------------ login flow
def begin_login(actor, session_name, phone, *, accounts, api_id=None, api_hash=None,
                crawler_accounts=None, audit=None):
    """Step 1: send the login code. Returns (status, message) from account_manager.

    status is 'already' | 'code_sent' | 'error'. `already` restores a hidden account: the
    session was signed in the whole time, so there was never anything to hide it for.
    """
    require(actor, Action.TELEGRAM_ACCOUNT_MANAGE)
    session_name = (session_name or "").strip()
    phone = (phone or "").strip()
    if not session_name or not phone:
        raise TelegramAccountError("A phone number and session name are both required.")

    status, message = accounts.send_login_code(session_name, phone, api_id, api_hash)
    if status == "already":
        _restore_on_sign_in(session_name, crawler_accounts)
    _audit(audit, actor, {"operation": "send_login_code", "session": session_name,
                          "status": status},
           session_name, outcome="ok" if status != "error" else "error")
    return status, message


def complete_login(actor, session_name, code, *, accounts, crawler_accounts=None,
                   audit=None):
    """Step 2: sign in with the code. Returns (status, message).

    status is 'ok' | 'need_2fa' | 'error'. The code itself is never audited. A successful
    sign-in restores the account if it had been removed from the list.
    """
    require(actor, Action.TELEGRAM_ACCOUNT_MANAGE)
    if not (code or "").strip():
        raise TelegramAccountError("Enter the code Telegram sent.")

    status, message = accounts.submit_login_code(session_name, str(code).strip())
    if status == "ok":
        _restore_on_sign_in(session_name, crawler_accounts)
    _audit(audit, actor, {"operation": "submit_login_code", "session": session_name,
                          "status": status},
           session_name, outcome="ok" if status == "ok" else "error")
    return status, message


def complete_2fa(actor, session_name, password, *, accounts, crawler_accounts=None,
                 audit=None):
    """Step 3 (only when 2FA is enabled). Returns (status, message).

    The password is passed straight through and never audited or logged. A successful
    sign-in restores the account if it had been removed from the list.
    """
    require(actor, Action.TELEGRAM_ACCOUNT_MANAGE)
    if not password:
        raise TelegramAccountError("Enter the account's two-factor password.")

    status, message = accounts.submit_2fa_password(session_name, password)
    if status == "ok":
        _restore_on_sign_in(session_name, crawler_accounts)
    _audit(audit, actor, {"operation": "submit_2fa", "session": session_name,
                          "status": status},
           session_name, outcome="ok" if status == "ok" else "error")
    return status, message


def cancel_login(actor, session_name, *, accounts, audit=None):
    """Abort a pending login and disconnect its client.

    Guarded like the rest: it disconnects a live client, so an unprivileged caller could
    otherwise interrupt an admin mid-login.
    """
    require(actor, Action.TELEGRAM_ACCOUNT_MANAGE)
    accounts.cancel_login(session_name)
    _audit(audit, actor, {"operation": "cancel_login", "session": session_name},
           session_name)


# --------------------------------------------------------------------------- roster
def save_account(actor, name, phone, session_name, *, accounts, api_id=None,
                 api_hash=None, resolves_per_hour=None, audit=None):
    """Add or update a roster entry. Returns (ok, message) from account_manager."""
    require(actor, Action.TELEGRAM_ACCOUNT_MANAGE)

    if resolves_per_hour is not None:
        resolves_per_hour = _validated_cap(resolves_per_hour)

    ok, message = accounts.add_account(name, phone, session_name, api_id, api_hash,
                                       resolves_per_hour=resolves_per_hour)
    # api_hash deliberately absent from the detail; only whether one was supplied.
    _audit(audit, actor, {"operation": "save_account", "session": session_name,
                          "name": name, "own_api_credentials": bool(api_id and api_hash),
                          "resolves_per_hour": resolves_per_hour, "ok": bool(ok)},
           session_name, outcome="ok" if ok else "error")
    return ok, message


def remove_account(actor, session_name, *, accounts, crawler_accounts=None,
                   delete_session_file=False, audit=None):
    """Take an account off the console's list, on **both** sides that know one.

    The Control Center lists the union of `accounts.json` and the database `accounts` table,
    and they disagree — measured on this deployment, four in the file and five in the
    database, overlapping in four. Removing only from the file therefore did nothing at all
    for the one account that was in the database alone, reported "removed", and let it come
    straight back on the next load. That was `vedant_session`: the account somebody actually
    wanted gone was the only one this could not touch.

    **Nothing is deleted.** The database row is hidden and deactivated. It owns the account's
    `channel_access`, and of the 1,777 channels `vedant_session` can address, 1,622 are
    addressable by no other account at all — a delete would take those with it and there is
    no way back short of re-resolving every one from a live session. Hidden costs nothing and
    keeps every option: `restore_account`, which a successful sign-in calls by itself, puts
    the row back exactly as it was.

    Deleting the session file means the next sign-in needs a fresh code sent to the physical
    phone, so it is recorded separately.

    Returns (ok, message). `ok` is False when neither side knew the account — a removal that
    changed nothing must not report success, which is the failure being fixed here.
    """
    require(actor, Action.TELEGRAM_ACCOUNT_MANAGE)
    from_file, file_message = accounts.remove_account(
        session_name, delete_session_file=delete_session_file)

    in_database = hidden = False
    if crawler_accounts is not None:
        in_database = crawler_accounts.knows(session_name)
        if in_database:
            hidden = crawler_accounts.hide(session_name)

    ok = bool(from_file or in_database)
    message = _removal_message(session_name, from_file, in_database, hidden, file_message)
    _audit(audit, actor, {"operation": "remove_account", "session": session_name,
                          "removed_from_roster_file": bool(from_file),
                          "hidden_in_database": bool(hidden),
                          "known_to_database": bool(in_database),
                          "session_file_deleted": bool(delete_session_file)},
           session_name, outcome="ok" if ok else "error")
    return ok, message


def _removal_message(session_name, from_file, in_database, hidden, file_message):
    """Say which sides changed. "Removed" alone hides a half that did nothing."""
    if not (from_file or in_database):
        return file_message
    parts = []
    if from_file:
        parts.append("taken off the roster file")
    if hidden:
        parts.append("hidden in the database, keeping its channel access")
    elif in_database:
        parts.append("already hidden in the database")
    return f"{session_name}: {', '.join(parts)}."


def restore_account(actor, session_name, *, crawler_accounts, audit=None):
    """Put a hidden account back on the list and into use.

    Called on its own to undo a removal, and automatically whenever a sign-in for that session
    succeeds — which is what makes removing safe to do on a hunch. Signing the account in is
    the same thing somebody would do anyway to start using it again, so the undo needs no
    button to be found.
    """
    require(actor, Action.TELEGRAM_ACCOUNT_MANAGE)
    if not crawler_accounts.knows(session_name):
        raise TelegramAccountError(f"The database holds no account for '{session_name}'.")
    changed = crawler_accounts.restore(session_name)
    _audit(audit, actor, {"operation": "restore_account", "session": session_name,
                          "changed": bool(changed)},
           session_name)
    return changed


def set_account_active(actor, session_name, is_active, *, crawler_accounts, audit=None):
    """Put a crawler account back into use, or take it out. Returns whether a row changed.

    The undo for `remove_account`'s database half. It exists because that half is the one
    that cannot be redone by hand: re-adding a roster entry is typing, restoring an account's
    `channel_access` is re-resolving every channel it ever read from a live session.
    """
    require(actor, Action.TELEGRAM_ACCOUNT_MANAGE)
    if not crawler_accounts.knows(session_name):
        raise TelegramAccountError(f"The database holds no account for '{session_name}'.")
    changed = crawler_accounts.set_active(session_name, bool(is_active))
    _audit(audit, actor, {"operation": "set_account_active", "session": session_name,
                          "to": bool(is_active), "changed": bool(changed)},
           session_name)
    return changed


def set_rate_limit(actor, session_name, resolves_per_hour, *, accounts, audit=None):
    """Change one account's hourly resolve cap.

    Validated against the same bounds as the global setting: this cap is the main thing
    keeping a fresh number from being banned, and it was previously written straight from a
    number_input with no check on the value that reached the roster file.
    """
    require(actor, Action.TELEGRAM_ACCOUNT_MANAGE)

    previous = accounts.get_rate_limit(session_name)
    validated = None if resolves_per_hour in (None, "") else _validated_cap(resolves_per_hour)

    ok, message = accounts.set_rate_limit(session_name, validated)
    _audit(audit, actor, {"operation": "set_rate_limit", "session": session_name,
                          "from": previous, "to": validated},
           session_name, outcome="ok" if ok else "error")
    return ok, message


# ------------------------------------------------------------------------ internals
def _restore_on_sign_in(session_name, crawler_accounts):
    """Undo a removal because the account just signed in.

    Deliberately **not** guarded and deliberately silent on failure. The permission was
    already checked by the login step that called this, and a sign-in that succeeded must not
    be reported as failed because a bookkeeping flag could not be cleared — the session file
    is written by then either way. The row reappears on the next load if it does not now.
    """
    if crawler_accounts is None:
        return
    try:
        crawler_accounts.restore(session_name)
    except Exception as exc:  # noqa: BLE001 - see the docstring
        print(f"  [accounts] {session_name} signed in but stayed hidden: {exc}")


def _validated_cap(value):
    """Coerce and clamp a resolves-per-hour value to the permitted range."""
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise TelegramAccountError(
            f"Resolves/hour must be a whole number, got {value!r}.") from None
    return max(int(_RESOLVE_CAP.minimum), min(number, int(_RESOLVE_CAP.maximum)))


def _audit(audit, actor, detail, session_name, outcome="ok"):
    if audit is not None:
        audit.record(actor, Action.TELEGRAM_ACCOUNT_MANAGE, outcome=outcome,
                     target_platform="telegram", target_key=session_name, detail=detail)
