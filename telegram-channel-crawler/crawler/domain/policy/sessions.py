"""Sign-in sessions that survive a browser refresh.

Streamlit keeps `st.session_state` per websocket connection, so F5, a laptop waking, or a
wifi drop all lose the signed-in analyst and land back on the login form. That was tolerable
while one person ran this on their own machine and became a daily complaint the moment it was
hosted. This module holds the rules for a session that outlives the connection.

**The token is not a password, and must not be hashed like one.** `credentials.py` uses
scrypt at ~32ms a go, because a human-chosen password has maybe 30 bits of entropy and the
cost is what makes offline guessing expensive. A session token here is 256 bits from
`secrets.token_urlsafe` — there is nothing to guess, so stretching buys nothing and would add
32ms to *every page load* rather than to one login. SHA-256 is the right tool: fast, and
still means a leaked database yields no usable tokens.

**Two clocks, not one.** `idle_seconds` expires a session that has not been used, so a laptop
left open in a shared room stops being a way in overnight. `absolute_seconds` expires it
regardless of use, so a stolen token has a fixed shelf life however busy the thief is. Both
are checked on every restore.

**What this deliberately does not do.** It does not bind a session to an IP address: the LAN
is DHCP and analysts move between wifi and ethernet, so binding would sign people out for
changing desk while stopping an attacker who is on the same subnet anyway. It does not bind to
a user agent either — that is trivially forged and would only catch an attacker who was not
trying. The real containment is the two clocks plus revocation.

**The cookie cannot be HttpOnly.** Streamlit has no server-side cookie API, so the value is
written from the browser, which means script on the page can read it. Everything above is
sized for that: short idle window, revocable server-side, and the analyst is re-read from the
database on every restore so a deactivation takes effect on the next page load rather than
whenever the holder happens to sign out.
"""

import hashlib
import hmac
import secrets
from dataclasses import dataclass
from datetime import timedelta

#: 256 bits. `token_urlsafe(32)` yields 43 characters, all cookie-safe.
TOKEN_BYTES = 32

#: Unused for this long and the session is dead. One working day, so an analyst who starts at
#: nine is still signed in after lunch but an unattended browser is not a way in tomorrow.
IDLE_SECONDS = 12 * 60 * 60

#: Alive for at most this long regardless of activity, so a stolen token has a shelf life.
ABSOLUTE_SECONDS = 7 * 24 * 60 * 60

#: Name of the cookie carrying the token. Prefixed to make it obvious in a browser inspector
#: which application owns it.
COOKIE_NAME = "crawler_session"

#: The same token, for the HTTP API, under a **different name on purpose**.
#:
#: The console's cookie above is written by JavaScript, because Streamlit has no server-side
#: cookie API -- so it cannot be `HttpOnly`. The API has one, and sets this cookie `HttpOnly`,
#: which is strictly better. Sharing one name would put those two rules on the same cookie:
#: whichever set it last wins, and an `HttpOnly` cookie is invisible to `document.cookie`, so
#: the console would silently lose its ability to read or refresh its own session.
#:
#: They are the same *kind* of token against the same table, so revoking a session ends it in
#: both places. Only the transport differs.
API_COOKIE_NAME = "crawler_api_session"

#: How long the browser should keep the cookie. Matched to the absolute lifetime: a cookie
#: outliving its session is just a guaranteed-useless round trip on every page load.
COOKIE_MAX_AGE_SECONDS = ABSOLUTE_SECONDS


class SessionExpired(Exception):
    """A token was well-formed and known, but is no longer valid.

    Separate from "unknown token" so the caller can tell an ordinary timeout apart from a
    token that was never issued here — the second is worth noticing.
    """

    def __init__(self, reason):
        self.reason = reason
        super().__init__(reason)


@dataclass(frozen=True)
class NewSession:
    """A freshly minted session: what to store, and what to hand the browser.

    The plaintext `token` exists only here and in the cookie. Nothing persists it, which is
    the point — `token_hash` is what goes in the database.
    """

    token: str
    token_hash: str
    expires_at: object

    @property
    def cookie_max_age(self):
        return COOKIE_MAX_AGE_SECONDS


def issue(now, *, absolute_seconds=ABSOLUTE_SECONDS, token=None):
    """A new session token plus the hash to store against it.

    `token` is injectable for tests only. Callers in the application never pass it — a
    predictable session token is the whole ballgame.
    """
    raw = token or secrets.token_urlsafe(TOKEN_BYTES)
    return NewSession(token=raw, token_hash=hash_token(raw),
                      expires_at=now + timedelta(seconds=absolute_seconds))


def hash_token(token):
    """The stored form of a token. SHA-256, hex — see the module docstring on why not scrypt."""
    return hashlib.sha256((token or "").encode("utf-8")).hexdigest()


def tokens_match(token, stored_hash):
    """Constant-time comparison of a presented token against a stored hash.

    `compare_digest` rather than `==` because the comparison happens on every page load, which
    is exactly the repetition a timing attack needs. Cheap insurance either way.
    """
    if not token or not stored_hash:
        return False
    return hmac.compare_digest(hash_token(token), stored_hash)


def is_expired(session, now, *, idle_seconds=IDLE_SECONDS):
    """Why this session is dead, or None if it is alive.

    `session` is a mapping as stored: `expires_at`, `last_seen_at`, `revoked_at`. Returns the
    reason rather than a bool so the caller can log *why* someone was signed out — "idle" and
    "revoked" mean very different things when an analyst reports being logged out.
    """
    if session is None:
        return "unknown"
    if session.get("revoked_at") is not None:
        return "revoked"

    expires_at = session.get("expires_at")
    if expires_at is not None and now >= expires_at:
        return "expired"

    last_seen = session.get("last_seen_at") or session.get("created_at")
    if last_seen is not None and now - last_seen > timedelta(seconds=idle_seconds):
        return "idle"
    return None


def validate(session, token, now, *, idle_seconds=IDLE_SECONDS):
    """Assert a presented token is valid for this stored session, or raise SessionExpired.

    Order matters: the token is checked *first*. Reporting "expired" for a token that was
    never issued would tell an attacker probing with random values that they had found a real
    session id, which is a distinction worth not giving away.
    """
    if session is None or not tokens_match(token, session.get("token_hash")):
        raise SessionExpired("unknown")
    reason = is_expired(session, now, idle_seconds=idle_seconds)
    if reason:
        raise SessionExpired(reason)
    return session




def looks_like_token(value):
    """Whether a cookie value is even shaped like one of ours.

    Lets the caller skip a database round trip for the cookie left behind by another app on
    the same host, or a truncated value. Deliberately loose — it is a cheap filter, not a
    check; `validate` is the check.
    """
    if not value or not isinstance(value, str):
        return False
    if not (32 <= len(value) <= 128):
        return False
    return all(c.isalnum() or c in "-_" for c in value)
