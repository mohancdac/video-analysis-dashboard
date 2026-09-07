"""Signing a person in, out, and telling them what they may do.

A session here is the console's own kind, minted by the same use case, so an admin ending
somebody's sessions ends their API one too.
"""

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials

from pydantic import BaseModel, Field

from crawler.application import session_control
from crawler.application.authenticate import (
    AuthenticationFailed,
    authenticate,
    change_password,
)
from crawler.domain.policy import service_tokens
from crawler.domain.policy import sessions as session_policy
from crawler.presentation.api import deps, security
from crawler.presentation.api.responses import iso

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _over_https(request):
    """Whether the browser reached us over TLS.

    Read from `X-Forwarded-Proto` first: nginx terminates TLS and proxies plain HTTP to
    loopback, so the request object here says `http` on exactly the deployment where the
    cookie most needs `Secure`. Falling back to the scheme keeps a developer on
    `http://localhost` working, where a `Secure` cookie would be rejected outright and the
    session would silently never persist.
    """
    forwarded = request.headers.get("x-forwarded-proto", "")
    if forwarded:
        return forwarded.split(",")[0].strip().lower() == "https"
    return request.url.scheme == "https"


def _set_session_cookie(response, request, issued):
    """Put the session in an HttpOnly cookie the page's own script cannot read.

    **Strictly better than what the console can do.** Streamlit has no server-side cookie API,
    so its cookie is written by JavaScript and therefore readable by any script on the page;
    this one is not, which is why it carries its own name (see `sessions.API_COOKIE_NAME`).

    `SameSite=Strict` rather than `Lax`: the cookie is then never sent on a cross-site request
    at all, which is what removes CSRF from the whole write surface rather than defending each
    endpoint. It costs nothing here because the front end is served from the same origin as the
    API -- the first navigation needs no cookie (the page is static) and every call the loaded
    page makes is same-site.
    """
    response.set_cookie(
        session_policy.API_COOKIE_NAME,
        issued.token,
        max_age=issued.cookie_max_age,
        httponly=True,
        samesite="strict",
        secure=_over_https(request),
        path="/",
    )


class Credentials(BaseModel):
    """A sign-in attempt. Neither field is ever logged, echoed or audited."""

    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=1024)


class PasswordChange(BaseModel):
    """Replacing a password. Carries the username because there is no session yet."""

    username: str = Field(min_length=1, max_length=64)
    current_password: str = Field(min_length=1, max_length=1024)
    new_password: str = Field(min_length=1, max_length=1024)


@router.post("/login")
async def login(body: Credentials, request: Request, response: Response):
    """Sign an analyst in and return a session token.

    The token is the same kind the console keeps in its cookie, minted by the same use case
    and revocable the same way -- an admin ending someone's sessions ends this one too, which
    would not be true of a credential the API issued for itself.

    **An analyst holding a temporary password gets no session.** `authenticate` reports
    `must_change_password` and leaves acting on it to the caller, because it cannot know
    whether the caller can show a form. Issuing the token anyway would hand out a full-power
    session that never has to change the password, which is the whole of what the flag is
    for; `/api/auth/password` is the way out and needs no session.
    """
    security.login_limit(request)
    now = datetime.now()
    with deps.sign_in() as (analysts, sessions, audit):
        try:
            result = authenticate(body.username, body.password, analysts=analysts, now=now,
                                  audit=audit)
        except AuthenticationFailed as exc:
            # The message is `authenticate`'s to choose: an unknown username and a wrong
            # password give the same words so the endpoint cannot enumerate accounts, while a
            # lockout and a deactivation say so, because the analyst has to know whether to
            # wait or to call somebody.
            raise HTTPException(status_code=401, detail=str(exc))

        if result.must_change_password:
            # Recorded, because `authenticate` has already written an `ok` sign-in row and no
            # session exists to match it. Without this the trail claims an entry nobody got.
            audit.record(result.analyst, "sign_in", outcome="denied",
                         detail={"reason": "must_change_password", "via": "api"})
            # A body rather than `raise`, so the refusal carries a machine-readable `reason`
            # beside the sentence. A client that has to branch on prose breaks the first time
            # somebody improves the wording, and the improvement looks harmless.
            return JSONResponse(
                status_code=403,
                content={"detail": "This password is temporary. Choose a new one to continue.",
                         "reason": "must_change_password",
                         "username": result.analyst.username})

        issued = session_control.open_session(
            result.analyst, sessions=sessions, now=now, ip_address=security.client_ip(request),
            user_agent=request.headers.get("user-agent"))

    _set_session_cookie(response, request, issued)
    return {
        # Still returned in the body: a script or a CLI holding this can use it as a bearer
        # token, and the browser front end simply ignores it in favour of the cookie above.
        "token": issued.token,
        "expires_at": iso(issued.expires_at),
        # Both clocks, because a client holding only the absolute one will let a session die
        # under it and read that as a bug. Idle is the one that actually bites: 12 hours.
        "idle_seconds": session_policy.IDLE_SECONDS,
        **security.principal_json(result.analyst),
    }


@router.post("/password")
async def set_password(body: PasswordChange, request: Request):
    """Replace a password, given the current one. No session needed, and none is issued.

    Unauthenticated in the sense that no bearer token is required, and not in any other:
    `change_password` verifies the current password itself. That is what lets an analyst
    whose temporary password blocks sign-in get themselves back in, without the endpoint
    becoming a second way to obtain a session.
    """
    security.login_limit(request)
    now = datetime.now()
    with deps.sign_in() as (analysts, sessions, audit):
        try:
            result = authenticate(body.username, body.current_password, analysts=analysts,
                                  now=now, audit=audit)
            change_password(result.analyst, body.current_password, body.new_password,
                            analysts=analysts, now=now, audit=audit)
        except AuthenticationFailed as exc:
            # `weak_password` and `password_unchanged` are the caller's own fault and their
            # messages are written to be shown; the credential failures reuse the same words
            # as sign-in. 400 against 401 separates "fix your input" from "you are not in".
            code = 400 if exc.reason in ("weak_password", "password_unchanged") else 401
            raise HTTPException(status_code=code, detail=str(exc))

        # Every other session this analyst holds was opened with the password that has just
        # been replaced. A password change that leaves them alive is not a password change.
        ended = sessions.revoke_all_for(result.analyst.analyst_id, why="password_changed",
                                        now=now)
    return {"changed": True, "sessions_ended": ended}


@router.post("/logout")
async def logout(request: Request, response: Response,
                 creds: HTTPAuthorizationCredentials = Depends(security.bearer)):
    """End the session the bearer token names. Idempotent, and safe with a junk token.

    Deliberately not behind `actor`: an expired token is exactly the one a client most wants
    to discard, and making it authenticate first would refuse the request that cleans it up.
    Presenting the token is the authorization -- there is nothing here to do to somebody
    else's session.
    """
    token = (creds.credentials if creds
             else request.cookies.get(session_policy.API_COOKIE_NAME, ""))
    if service_tokens.looks_like_token(token):
        # A service credential has no session to end, and is revoked by an admin rather than
        # by whoever is holding it. Saying "ended 0" would read as a token that had already
        # expired, which is a different and much more alarming answer.
        raise HTTPException(
            status_code=400,
            detail="A service credential has no session. Ask an admin to revoke it.")
    with deps.sign_in() as (_analysts, sessions, _audit):
        ended = session_control.close_session(token, sessions=sessions, now=datetime.now())
    # Cleared whatever the revoke found. A cookie left behind after signing out is presented on
    # every page load and can only fail, and it makes a signed-out browser look signed in until
    # the first request comes back 401.
    response.delete_cookie(session_policy.API_COOKIE_NAME, path="/",
                           httponly=True, samesite="strict")
    return {"ended": ended}


@router.get("/me")
async def whoami(principal=Depends(security.actor)):
    """Who the caller is and what they may do — for a UI deciding what to draw.

    Reaching this at all proves the token is live, so a client can use it as the "am I still
    signed in" check on load and skip a separate probe.
    """
    return security.principal_json(principal)
