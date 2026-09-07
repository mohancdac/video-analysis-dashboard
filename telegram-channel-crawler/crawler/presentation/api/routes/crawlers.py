"""Which crawler account can take a job, and what would stop it.

Gated on `CRAWL_REQUEST`, not `WORKER_START`: it serves only what the launch panel already
shows an analyst, and neither the `phone` column nor a pid.
"""

from fastapi import APIRouter, Depends, Query

from crawler.adapters import crawl_fleet
from crawler.domain.policy import waiting
from crawler.domain.policy.permissions import Action, require
from crawler.presentation.api import deps, security

router = APIRouter(tags=["crawlers"])


def fleet_json(fleet, *, needs_resolve=False, can_read=None):
    """The fleet as a client needs it: the raw numbers, and the rule's own verdict on them.

    Both travel. A client re-deriving `blockers` gets it subtly different; a blocker with no
    number behind it cannot be argued with.
    """
    return [{
        "account_id": a["account_id"],
        "name": a.get("name") or f"account {a['account_id']}",
        "session": a.get("session") or None,
        "is_active": bool(a.get("is_active")),
        "in_flood": bool(a.get("in_flood")),
        "authorized": bool(a.get("authorized")),
        "worker_running": bool(a.get("worker_running")),
        "worker_uptime": a.get("worker_uptime"),
        "resolves_used": a.get("resolves_used") or 0,
        "resolve_cap": a.get("resolve_cap") or 0,
        "invites_used": a.get("invites_used") or 0,
        "invite_cap": a.get("invite_cap") or 0,
        "can_read": None if can_read is None else a["account_id"] in can_read,
        "blockers": waiting.account_blockers(a, needs_resolve=needs_resolve,
                                             can_read=can_read),
    } for a in fleet]


@router.get("/api/crawlers")
async def listing(channel_id: int = Query(None),
                  needs_resolve: bool = Query(False),
                  principal=Depends(security.actor)):
    """Every crawler account, and whether it could take a job right now.

    `channel_id` narrows `can_read`: an `access_hash` is per account, so an account without
    one cannot address the channel even to try. `needs_resolve` decides whether a spent
    resolve budget is a blocker or merely a fact.
    """
    require(principal, Action.CRAWL_REQUEST)
    with deps.progress() as (_repo, accounts):
        fleet = crawl_fleet.with_state(accounts.roster(), processes=deps.workers())
        can_read = (None if channel_id is None
                    else {a["account_id"] for a in accounts.for_channel(channel_id)})
    return {"crawlers": fleet_json(fleet, needs_resolve=needs_resolve, can_read=can_read)}
