"""Each crawler account's hourly ceilings, read from where they actually live.

`domain/policy/waiting.py` decides what a spent budget means; this supplies the numbers it
decides over. An adapter because the caps come from `account_manager` (a per-account override
in a JSON file) and `config` (the process-wide default), neither of which the domain may
import.
"""

from crawler.domain.policy import waiting


def with_caps(roster):
    """The roster, each row carrying `resolve_cap` and `invite_cap`.

    One definition, shared by the launch panel and the API: the two must agree about why a task
    is not moving, and a second copy would drift the moment a cap changed shape.
    """
    from crawler.adapters.telegram import account_manager
    import config

    configured_invites = getattr(config, "INVITE_CHECKS_PER_HOUR", None)
    out = []
    for account in roster:
        session = (account.get("session_file") or "").removesuffix(".session")
        resolve_cap = account_manager.get_rate_limit(session) if session else 0
        out.append({
            **account,
            "resolve_cap": resolve_cap,
            "invite_cap": waiting.invite_cap(
                resolve_cap if configured_invites is None else configured_invites,
                resolve_cap),
        })
    return out
