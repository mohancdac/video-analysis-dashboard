"""Turning a bearer token into an actor, and pacing what a caller may spend.

Shared by every router. Kept out of `app.py` so a route module depends on the security rules
rather than on the application object, which is what lets the routers be imported in any order.
"""

import threading
from datetime import datetime, timezone

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from crawler.application.service_admin_use_case import ServiceAuthFailed
from crawler.application.session_control_use_case import SessionRestoreFailed
from crawler.domain.policy import api_limits, permissions
from crawler.domain.policy import sessions as session_policy
from crawler.presentation.api import deps

#: 401 with no WWW-Authenticate challenge: this is a machine caller with a provisioned
#: credential, not a browser that should be prompted.
bearer = HTTPBearer(auto_error=False)

#: Per-service recheck counters. In-process, so they reset on restart and are not shared if
#: this is ever run with more than one worker — stated rather than hidden. The crawl's own
#: per-account budget is the real backstop; this exists so one caller cannot eat it.
_recheck_lock = threading.Lock()
_recheck_state = {}

#: Sign-in attempts per source address. Same in-process caveat as above, and the same reason
#: it is acceptable: this paces scrypt, and the per-account lockout in `authenticate` is what
#: actually stops a password being guessed.
_login_lock = threading.Lock()
_login_state = {}


async def actor(request: Request, creds: HTTPAuthorizationCredentials = Depends(bearer)):
    """The principal behind the Authorization header or the session cookie, or 401.

    One message for every cause. Which of malformed, unknown, revoked, expired or idle
    applies is in the audit log, not the response: telling a caller would say whether a
    guessed token exists, and the analyst path adds "and whether it recently did".
    """
    # The header first, the cookie second. A sister project always sends a header; the console
    # never does, because its token is `HttpOnly` and script on the page cannot read it to put
    # one there. Checking the header first keeps a machine caller's explicit credential from
    # being shadowed by whatever cookie the same browser happens to be carrying.
    token = (creds.credentials if creds
             else request.cookies.get(session_policy.API_COOKIE_NAME, ""))
    try:
        with deps.actor_for(token) as principal:
            return principal
    except (ServiceAuthFailed, SessionRestoreFailed):
        raise HTTPException(status_code=401, detail="invalid or revoked credential")


def principal_key(principal):
    """What a per-caller counter is keyed on.

    `username` rather than an id: the two principals number themselves independently, so
    service 3 and analyst 3 would share a bucket. `ServiceClient.username` carries the `svc:`
    prefix precisely so it cannot collide with a login.
    """
    return principal.username


def rate_limit(principal):
    """Spend one recheck from this caller's window, or raise 429."""
    now = datetime.now(timezone.utc)
    key = principal_key(principal)
    with _recheck_lock:
        used, started = _recheck_state.get(key, (0, None))
        decision = api_limits.check(used, started, now)
        if not decision.allowed:
            raise HTTPException(
                status_code=429,
                detail=f"{api_limits.RECHECKS_PER_HOUR} status rechecks per hour per caller.",
                headers={"Retry-After": str(decision.retry_after_seconds)})
        fresh = started is None or (now - started).total_seconds() >= api_limits.WINDOW_SECONDS
        _recheck_state[key] = (1 if fresh else used + 1, now if fresh else started)
    return decision.remaining






def client_ip(request):
    """The source address to pace sign-ins against.

    `X-Forwarded-For` is trusted **only** when the immediate peer is loopback, because the
    only thing that can be on loopback here is the nginx this is deployed behind. Trusting the
    header unconditionally would let any caller set their own rate-limit bucket, which is the
    same as having no limit; ignoring it entirely would put every analyst behind the proxy in
    one bucket and lock the whole console out after ten attempts by anybody.
    """
    peer = getattr(request.client, "host", None) or "unknown"
    if peer in ("127.0.0.1", "::1"):
        forwarded = request.headers.get("x-forwarded-for", "")
        first = forwarded.split(",")[0].strip()
        if first:
            return first[:64]
    return peer


def login_limit(request):
    """Spend one sign-in attempt from this source's window, or raise 429."""
    now = datetime.now(timezone.utc)
    key = client_ip(request)
    with _login_lock:
        used, started = _login_state.get(key, (0, None))
        decision = api_limits.check(used, started, now, cap=api_limits.LOGINS_PER_WINDOW,
                                    window=api_limits.LOGIN_WINDOW_SECONDS)
        if not decision.allowed:
            raise HTTPException(
                status_code=429, detail="Too many sign-in attempts. Try again shortly.",
                headers={"Retry-After": str(decision.retry_after_seconds)})
        fresh = (started is None
                 or (now - started).total_seconds() >= api_limits.LOGIN_WINDOW_SECONDS)
        _login_state[key] = (1 if fresh else used + 1, now if fresh else started)


def principal_json(principal):
    """Who the caller is and what they may do.

    `allowed_actions` is a courtesy for a UI deciding what to draw, exactly as
    `nav.specs_for` is in the console. **It is not the enforcement point** -- `require()`
    inside each use case is, and a client that omits this call must still be refused.

    `kind` is explicit rather than inferred from the `svc:` prefix by whoever reads this:
    the two principals differ in what an audit row means, and a consumer should not have to
    parse a username to find that out.
    """
    role = getattr(principal, "role", None)
    return {
        "kind": "service" if getattr(principal, "service_id", None) is not None else "analyst",
        "username": principal.username,
        "analyst_id": getattr(principal, "analyst_id", None),
        "display_name": getattr(principal, "display_name", "") or "",
        "role": getattr(role, "value", role),
        "is_active": bool(getattr(principal, "is_active", False)),
        "allowed_actions": sorted(a.value for a in permissions.allowed_actions(role)),
    }

