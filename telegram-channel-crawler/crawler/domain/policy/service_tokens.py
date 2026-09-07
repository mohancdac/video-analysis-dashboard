"""Credentials for a sister project calling the API: issue, recognise, expire.

Hashing is `sessions.hash_token` rather than a second copy — same threat model (256 random
bits, nothing to guess, so SHA-256 not scrypt) and one definition of the stored form.
"""

import secrets
from dataclasses import dataclass
from datetime import timedelta

from crawler.domain.policy.sessions import hash_token, tokens_match

#: Re-exported so a caller verifying a service token never reaches into `sessions` for it.
__all__ = ["InvalidServiceName", "NewToken", "TOKEN_PREFIX", "hash_token", "is_expired",
           "issue", "looks_like_token", "normalize_name", "tokens_match"]

#: 256 bits, like a session token.
TOKEN_BYTES = 32

#: Marks a string as one of ours, so a token in a log, a ticket or a repository is
#: recognisable as a credential to revoke rather than an opaque blob nobody acts on.
TOKEN_PREFIX = "tgc_"

#: Suggested lifetime when the issuer does not name one. A year: long enough that an
#: integration is not woken at 3am, short enough that a forgotten credential does not
#: outlive the project that used it.
DEFAULT_LIFETIME_DAYS = 365

#: What a service may be called. Kept to the character set that survives a URL, a header and
#: a log line unquoted.
NAME_MAX = 40


class InvalidServiceName(ValueError):
    """The name is empty, too long, or holds something other than [a-z0-9-]."""


@dataclass(frozen=True)
class NewToken:
    """A freshly issued credential. `token` exists once and is never stored."""

    token: str
    token_hash: str
    expires_at: object      # datetime, or None for no expiry


def normalize_name(name):
    """A service name, or raise. Lowercase, digits and hyphens.

    No colon in particular: `ServiceClient.username` is `svc:<name>`, and a name carrying a
    colon of its own would make that prefix ambiguous to anything parsing an audit row.
    """
    slug = (name or "").strip().lower()
    if not slug or len(slug) > NAME_MAX:
        raise InvalidServiceName(
            f"A service name must be 1 to {NAME_MAX} characters; got {len(slug)}.")
    if not all(c.isalnum() or c == "-" for c in slug) or not slug[0].isalnum():
        raise InvalidServiceName(
            "A service name may hold only letters, digits and hyphens, and must start with "
            f"a letter or digit; got {name!r}.")
    return slug


def issue(now, *, lifetime_days=DEFAULT_LIFETIME_DAYS, token=None):
    """A new token plus the hash to store. `token` is injectable for tests only."""
    raw = token or (TOKEN_PREFIX + secrets.token_urlsafe(TOKEN_BYTES))
    expires_at = now + timedelta(days=lifetime_days) if lifetime_days else None
    return NewToken(token=raw, token_hash=hash_token(raw), expires_at=expires_at)


def looks_like_token(value):
    """Whether `value` has the shape of one of our tokens.

    A cheap pre-check so a malformed Authorization header is refused without a database
    round trip. It proves nothing about validity.
    """
    return (isinstance(value, str)
            and value.startswith(TOKEN_PREFIX)
            and len(value) > len(TOKEN_PREFIX) + 20)


def is_expired(client_row, now):
    """Why this credential is dead, or None if it is live.

    Order matters: revoked is reported before expired, because "we turned this off" and
    "it aged out" are different answers to the person asking why their job stopped.
    """
    if client_row.get("revoked_at"):
        return "revoked"
    if not client_row.get("is_active", True):
        return "deactivated"
    expires_at = client_row.get("expires_at")
    if expires_at and expires_at <= now:
        return "expired"
    return None
