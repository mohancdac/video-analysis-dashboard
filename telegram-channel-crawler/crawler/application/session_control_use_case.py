"""Opening, restoring and ending sign-in sessions.

Sits beside `authenticate.py`: that module decides whether a password is right, this one
decides whether a returning browser is still someone we already let in.

**The analyst is re-read on every restore, never cached in the session row.** A session
carrying a copy of the role and the active flag would mean an admin demoting someone, or
deactivating them, had no effect until that person happened to sign out — and the whole
argument for `require()` refusing a deactivated account is that revoking access takes effect
for someone already holding a session. So a restore costs one extra read, and
`set_active(False)` is felt on the next page load.

**Restore is not audited.** It happens on every page load, and an audit log with a row per
refresh is one nobody reads. Opening a session is already covered by the `sign_in` entry
`authenticate` writes; revocations are audited because they are decisions.
"""

from crawler.application.authenticate_use_case import _actor_from
from crawler.domain.entities.analyst import Analyst
from crawler.domain.policy import sessions as policy
from crawler.domain.policy.permissions import Action, require


class SessionRestoreFailed(Exception):
    """A cookie did not get its holder back in. Carries why, for the sign-in screen."""

    def __init__(self, reason):
        self.reason = reason
        super().__init__(reason)


def open_session(analyst, *, sessions, now, ip_address=None, user_agent=None):
    """Mint a session for an analyst who has just authenticated.

    Returns the `NewSession`; its `.token` is what goes in the cookie and is the only place
    the plaintext will ever exist. Takes an already-authenticated `analyst` rather than
    credentials — deciding *whether* to let someone in is `authenticate`'s job, and this must
    not become a second way to do it.
    """
    if analyst is None or getattr(analyst, "analyst_id", None) is None:
        raise ValueError("open_session needs an authenticated analyst")

    issued = policy.issue(now)
    sessions.create(analyst.analyst_id, issued.token_hash, issued.expires_at,
                    now=now, ip_address=ip_address, user_agent=user_agent)
    return issued


def restore_session(token, *, sessions, analysts, now):
    """The Analyst this token belongs to, or raise SessionRestoreFailed.

    Every refusal revokes on the way out where revoking is meaningful, so a cookie that has
    gone stale for any reason stops being presented and stops costing a database round trip
    on every page load.
    """
    if not policy.looks_like_token(token):
        raise SessionRestoreFailed("unknown")

    token_hash = policy.hash_token(token)
    stored = sessions.find(token_hash)

    try:
        policy.validate(stored, token, now)
    except policy.SessionExpired as exc:
        # Only revoke a session we actually matched. An unknown token has nothing to revoke,
        # and calling revoke() on its hash would be a write triggered by an unauthenticated
        # guess.
        if exc.reason not in ("unknown",):
            sessions.revoke(token_hash, why=exc.reason, now=now)
        raise SessionRestoreFailed(exc.reason) from None

    record = analysts.get(stored["analyst_id"])
    if record is None:
        sessions.revoke(token_hash, why="analyst_missing", now=now)
        raise SessionRestoreFailed("unknown")

    analyst = _to_analyst(record)
    if not analyst.is_active:
        # The reason this is a re-read and not a cached copy.
        sessions.revoke(token_hash, why="deactivated", now=now)
        raise SessionRestoreFailed("deactivated")

    sessions.touch(stored["session_id"], now=now)
    return analyst


def close_session(token, *, sessions, now=None, why="signed_out"):
    """End the session a cookie names. Safe to call with a junk or absent token."""
    if not policy.looks_like_token(token):
        return 0
    return sessions.revoke(policy.hash_token(token), why=why, now=now)


def revoke_all_sessions(actor, analyst_id, *, sessions, audit=None, now=None,
                        why="revoked_by_admin"):
    """Sign an analyst out everywhere. Admin-only.

    Guarded on ANALYST_MANAGE rather than getting its own Action: it is exactly as powerful as
    deactivating an account and belongs to whoever can already do that. Audited, because
    unlike a restore this is a decision someone made about someone else.
    """
    require(actor, Action.ANALYST_MANAGE)
    ended = sessions.revoke_all_for(analyst_id, why=why, now=now)
    if audit is not None:
        audit.record(actor, Action.ANALYST_MANAGE, outcome="ok",
                     target_platform="registry", target_key=str(analyst_id),
                     detail={"operation": "revoke_sessions", "sessions_ended": ended,
                             "reason": why})
    return ended


def _to_analyst(record):
    """A registry row as an Analyst.

    Reuses `authenticate`'s conversion rather than keeping a second copy. A restored session
    and a fresh sign-in must produce an identical actor — two converters would drift, and the
    drift would show up as a subtle difference in what someone may do depending on whether
    they had just typed their password or come back to an open tab.
    """
    if isinstance(record, Analyst):
        return record
    return _actor_from(record)
