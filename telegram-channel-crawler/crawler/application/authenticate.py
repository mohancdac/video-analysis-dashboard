"""Signing in.

The one use case that handles a password. Everything downstream carries the resulting
`Analyst` and never sees credential material.

Takes its repository and its clock as arguments, so the whole thing is testable against a
dict-backed fake — see `tests/test_authenticate.py`, which covers lockout escalation and
hash upgrading without a database.

What the error messages do and do not reveal: an unknown username and a wrong password
give the *same* message, so the form cannot be used to enumerate who has an account. A
lockout and a deactivated account are reported specifically, because the analyst needs to
know whether to wait or to call someone, and neither discloses anything a signed-in
colleague could not already see.
"""

from crawler.domain.entities.analyst import Analyst, Role
from crawler.domain.policy import credentials as creds


class AuthenticationFailed(Exception):
    """Sign-in was refused. `reason` is a machine-readable tag for the audit log."""

    def __init__(self, message, reason):
        super().__init__(message)
        self.reason = reason


class SignInResult:
    """A successful sign-in: the actor, and whether they must change their password.

    `must_change_password` is returned rather than enforced here — the use case cannot
    know whether the caller is a UI that can show a change-password form or a script.
    The caller is responsible for acting on it.
    """

    __slots__ = ("analyst", "must_change_password")

    def __init__(self, analyst, must_change_password):
        self.analyst = analyst
        self.must_change_password = must_change_password


_GENERIC = "Incorrect username or password."


def authenticate(username, password, *, analysts, now, audit=None):
    """Verify a password and return a `SignInResult`, or raise `AuthenticationFailed`.

    `analysts` is an AnalystRepository (or anything with the same methods), `now` a
    datetime, `audit` an optional AuditLog. Every outcome including refusals is logged
    when an audit log is supplied.
    """
    record = analysts.credentials_for(username)

    if record is None:
        # No such user. Report the generic message so the form cannot confirm which
        # usernames exist. There is no id to attribute the attempt to, so the audit row
        # carries the attempted name in `detail`.
        _log(audit, None, "denied", reason="unknown_username", attempted=username)
        raise AuthenticationFailed(_GENERIC, "unknown_username")

    actor = _actor_from(record)

    if creds.is_locked_out(record.get("locked_until"), now):
        _log(audit, actor, "denied", reason="locked_out")
        raise AuthenticationFailed(
            "Too many failed attempts. Try again later, or ask an admin to unlock the "
            "account.", "locked_out")

    if not record.get("is_active", False):
        _log(audit, actor, "denied", reason="inactive")
        raise AuthenticationFailed("This account has been deactivated.", "inactive")

    if not creds.verify_password(password, record.get("password_hash")):
        attempts, locked_until = creds.lockout_after_failure(
            record.get("failed_attempts"), now)
        analysts.record_login_failure(record["analyst_id"], attempts, locked_until)
        _log(audit, actor, "denied", reason="bad_password",
             failed_attempts=attempts, locked=locked_until is not None)
        raise AuthenticationFailed(_GENERIC, "bad_password")

    # Correct password. This is the only point at which the plaintext is available, so it
    # is the only chance to re-derive a hash stored with weaker scrypt parameters.
    upgraded = creds.hash_password(password) \
        if creds.needs_rehash(record.get("password_hash")) else None
    analysts.record_login_success(record["analyst_id"], new_password_hash=upgraded)

    _log(audit, actor, "ok", reason="signed_in", rehashed=bool(upgraded))
    return SignInResult(actor, bool(record.get("must_change_password")))


def change_password(actor, current_password, new_password, *, analysts, now, audit=None):
    """Replace the signed-in analyst's own password.

    Requires the current password even though the analyst is already signed in: it is what
    stops an unattended browser from being used to take the account over permanently.
    Clears `must_change_password`, which is how a temporary password is retired.
    """
    if actor is None:
        raise AuthenticationFailed("Not signed in.", "not_signed_in")

    record = analysts.credentials_for(actor.username)
    if record is None or not creds.verify_password(current_password,
                                                   record.get("password_hash")):
        _log(audit, actor, "denied", action="password_change",
             reason="bad_current_password")
        raise AuthenticationFailed("Current password is incorrect.", "bad_current_password")

    problems = creds.validate_password(new_password)
    if problems:
        raise AuthenticationFailed(" ".join(problems), "weak_password")

    if creds.verify_password(new_password, record.get("password_hash")):
        raise AuthenticationFailed("New password must differ from the current one.",
                                   "password_unchanged")

    analysts.set_password(record["analyst_id"], creds.hash_password(new_password),
                          must_change_password=False)
    _log(audit, actor, "ok", action="password_change")


def _actor_from(record):
    return Analyst(
        analyst_id=record["analyst_id"],
        username=record["username"],
        role=Role.parse(record.get("role")) or Role.ANALYST,
        display_name=record.get("display_name") or "",
        is_active=bool(record.get("is_active")),
    )


def _log(audit, actor, outcome, *, action="sign_in", **detail):
    if audit is not None:
        audit.record(actor, action, outcome=outcome, detail=detail)
