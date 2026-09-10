"""Issuing, listing and revoking the credentials sister projects call the API with.

Admin-only. Authenticating one of those credentials is the other half and is deliberately
not gated — it is authentication, and there is no actor yet to check.
"""

from crawler.domain.entities.service import ServiceClient
from crawler.domain.policy import service_tokens as tokens
from crawler.domain.policy.permissions import Action, require


class ServiceAdminError(Exception):
    """Refused for a reason that is not about permissions."""


class ServiceAuthFailed(Exception):
    """A presented token is absent, malformed, unknown, revoked or expired.

    One exception for all five on purpose: telling a caller which of them applies tells an
    attacker whether a guessed token exists. `reason` is for the log, not the response.
    """

    def __init__(self, reason):
        self.reason = reason
        super().__init__("service authentication failed")


def _audit(audit, actor, detail, *, outcome="ok", target_key=None):
    if audit is not None:
        audit.record(actor, Action.SERVICE_CLIENT_MANAGE, outcome=outcome,
                     target_key=target_key, detail=detail)


def issue_credential(actor, name, *, services, now, audit=None, description=None,
                     lifetime_days=tokens.DEFAULT_LIFETIME_DAYS):
    """Create a credential. Returns (row, token); the token is shown once and never stored.

    The name is normalized before anything else so two spellings cannot become two clients.
    """
    require(actor, Action.SERVICE_CLIENT_MANAGE)
    try:
        slug = tokens.normalize_name(name)
    except tokens.InvalidServiceName as exc:
        _audit(audit, actor, {"operation": "issue", "name": str(name)[:64],
                              "error": str(exc)}, outcome="error")
        raise ServiceAdminError(str(exc)) from exc

    fresh = tokens.issue(now, lifetime_days=lifetime_days)
    row = services.create(name=slug, token_hash=fresh.token_hash,
                          created_by=getattr(actor, "username", None),
                          description=description, expires_at=fresh.expires_at)
    if row is None:
        _audit(audit, actor, {"operation": "issue", "name": slug, "error": "name in use"},
               outcome="error", target_key=slug)
        raise ServiceAdminError(
            f"A service called {slug!r} already exists. Revoke it, or choose another name.")

    # The token itself is never recorded — the same rule that keeps login codes and api_hash
    # out of every other audit entry.
    _audit(audit, actor, {"operation": "issue", "name": slug,
                          "expires_at": fresh.expires_at.isoformat() if fresh.expires_at else None},
           target_key=slug)
    return row, fresh.token


def list_credentials(actor, *, services):
    """Every credential ever issued, including revoked ones. No token material."""
    require(actor, Action.SERVICE_CLIENT_MANAGE)
    return services.listing()


def revoke_credential(actor, name, *, services, audit=None, reason=None):
    """Turn a credential off. Returns True if this call was the one that did it."""
    require(actor, Action.SERVICE_CLIENT_MANAGE)
    slug = tokens.normalize_name(name)
    done = services.revoke(slug, by=getattr(actor, "username", None), why=reason)
    _audit(audit, actor,
           {"operation": "revoke", "name": slug, "reason": reason,
            "already_revoked": not done},
           outcome="ok" if done else "error", target_key=slug)
    return done


def authenticate(token, *, services, now, audit=None):
    """The ServiceClient a token names, or raise ServiceAuthFailed.

    Not permission-gated: this is where an actor comes from, so there is none to check yet.
    The shape check runs first so a malformed header costs no database round trip.
    """
    if not tokens.looks_like_token(token):
        raise ServiceAuthFailed("malformed")

    row = services.by_token_hash(tokens.hash_token(token))
    if row is None:
        raise ServiceAuthFailed("unknown")

    dead = tokens.is_expired(row, now)
    if dead:
        # Logged with no actor: the credential is exactly what is in question.
        if audit is not None:
            audit.record(None, Action.SERVICE_CLIENT_MANAGE, outcome="denied",
                         target_key=row["name"],
                         detail={"operation": "authenticate", "reason": dead})
        raise ServiceAuthFailed(dead)

    services.touch(row["service_id"], now)
    return ServiceClient(service_id=row["service_id"], name=row["name"],
                         is_active=row["is_active"])
