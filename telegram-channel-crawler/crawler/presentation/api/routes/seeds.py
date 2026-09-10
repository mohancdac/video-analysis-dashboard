"""The two ways a human names a target: a seed, and a launched investigation.

Different questions, deliberately different priorities. A seed steers the crawl at
`ADMIN_SEED` (20); a launch is somebody waiting on a page right now, at `ANALYST_REQUEST`
(30). Recording provenance and choosing a priority are separate decisions.
"""

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from crawler.adapters import crawl_fleet
from crawler.application import add_seed_use_case as add_seed_uc
from crawler.application import launch_investigation_use_case as launch_investigation
from crawler.application.launch_investigation_use_case import LaunchError
from crawler.domain.extraction.seeds import parse_target
from crawler.domain.policy import fetch_window, frontier
from crawler.domain.policy.permissions import Action, require
from crawler.presentation.api import deps, security
from crawler.presentation.api.routes.crawlers import fleet_json
from crawler.presentation.api.responses import iso

router = APIRouter(tags=["seeds"])


class Seed(BaseModel):
    """A target to add to the permanent seed registry and this dataset's queue."""

    seed: str = Field(min_length=1, max_length=500)
    note: str = Field(default="", max_length=1000)


class FetchWindowBody(BaseModel):
    """What a single fetch should read. Every field optional; omitting all of them is the
    ordinary newest-first pass.

    `everything` is separate from `limit` on purpose, and the separation is load-bearing: an
    empty box, a failed int() and a dropped key all yield None, and only one of those meant to
    spend an account on a hundred thousand messages.
    """

    limit: int | None = None
    everything: bool = False
    oldest_first: bool = False
    before_date: str | None = None
    stop_date: str | None = None
    after_id: int | None = None
    before_id: int | None = None
    search: str = Field(default="", max_length=200)
    media: str = Field(default=fetch_window.MEDIA_ANY, max_length=16)
    content: str = Field(default=fetch_window.CONTENT_ANY, max_length=16)
    download_media: bool = True


class LaunchRequest(BaseModel):
    """A target an analyst typed, and optionally how to read it and who should do it."""

    target: str = Field(min_length=1, max_length=500)
    window: FetchWindowBody | None = None
    account_id: int | None = None
    depth: int | None = None


@router.get("/api/seeds")
async def listing(status: str = Query(None, max_length=32),
                  q: str = Query(None, max_length=200),
                  limit: int = Query(500, ge=1, le=2000),
                  principal=Depends(security.actor)):
    """The permanent seed registry, newest submission first, with the status tally.

    `crawl.seeds` answers a different question from `crawl_tasks`: not whether something is
    being worked on, but **who asked for this, when, how many times, and what became of it**.
    It survives the dataset being reset and the channel being banned, which is exactly when
    reconstructing that history from live data fails.

    The counts travel with the rows so an empty list can say which kind of empty it is: no
    seeds at all, or none matching this filter.
    """
    require(principal, Action.SEED_ADD)
    with deps.seeds() as (_queue, registry, _audit):
        rows = registry.all_seeds(status=status or None, search=q or None, limit=limit)
        counts = registry.counts()
    return {
        "counts": counts,
        "count": len(rows),
        "seeds": [{
            "identifier": r.get("identifier"),
            "kind": r.get("kind"),
            "status": r.get("status"),
            "channel_id": r.get("resolved_channel_id"),
            "first_added_by": r.get("first_added_by"),
            "first_added_at": iso(r.get("first_added_at")),
            "last_added_at": iso(r.get("last_added_at")),
            "times_submitted": r.get("times_submitted") or 1,
            "campaigns": list(r.get("campaigns") or ()),
            "note": r.get("note"),
            # Named for what it usually is. Most of these are not errors: a bot handle, or a
            # channel already held, is an ordinary outcome the registry simply records.
            "why": r.get("error"),
        } for r in rows],
    }


@router.post("/api/seeds")
async def add(body: Seed, principal=Depends(security.actor)):
    """Register a seed and queue it.

    Goes through `SeedRepository.queue`, the one function a human-chosen target enters the
    queue by. The launch panel briefly called `create_resolve_task_if_new` directly and the
    copy was one line short -- it omitted `upsert_observation`, which is what tells the worker
    whether a target is an invite hash or a public handle. A 16-character invite hash reads as
    a perfectly ordinary username without it, and a real request died on
    `No user has "..." as username`.
    """
    with deps.seeds() as (repo, registry, audit):
        ok, message = add_seed_uc.add_seed(principal, deps.RUN, body.seed, seeds=repo,
                                           registry=registry, audit=audit,
                                           note=body.note or None)
    if not ok:
        raise HTTPException(status_code=400, detail=message)
    return {"queued": True, "message": message}


@router.post("/api/launches")
async def launch(body: LaunchRequest, principal=Depends(security.actor)):
    """Queue whatever this channel still needs, and return what to watch.

    `kind` says which of two waits this is: a `fetch` is minutes, a `resolve` depends on the
    shared resolve budget and a fetch follows it. Reported rather than left for the caller to
    infer, because a client showing one message for both would be wrong half the time.

    `created` is false when a job for this channel is already in flight, with the existing
    task id -- so a client follows the running job instead of telling somebody who pressed a
    button that nothing happened.
    """
    window = None
    if body.window is not None:
        try:
            window = fetch_window.build(
                body.window.limit, everything=body.window.everything,
                oldest_first=body.window.oldest_first, before_date=body.window.before_date,
                stop_date=body.window.stop_date, after_id=body.window.after_id,
                before_id=body.window.before_id, search=body.window.search,
                media=body.window.media, content=body.window.content,
                download_media=body.window.download_media)
        except fetch_window.InvalidWindow as exc:
            # Written for a person and says which field is wrong; pass it through unchanged.
            raise HTTPException(status_code=400, detail=str(exc))

    try:
        with deps.launch() as (repo, accounts, registry, audit):
            result = launch_investigation.launch(
                principal, deps.RUN, body.target, investigation=repo, window=window,
                account=({"account_id": body.account_id}
                         if body.account_id is not None else None),
                requested_depth=body.depth, registry=registry, audit=audit,
                accounts=accounts)
    except LaunchError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    return {
        "launch_id": result.launch_id,
        "kind": result.kind,
        "task_id": result.task_id,
        "identifier": result.identifier,
        "channel_id": result.channel_id,
        "account_id": result.account_id,
        "account_label": result.account_label,
        "created": result.created,
        "is_new_target": result.is_new_target,
        "message": result.message,
        "window": str(result.window) if result.window is not None else None,
    }


@router.get("/api/targets/preflight")
async def preflight(target: str = Query(min_length=1, max_length=500),
                    principal=Depends(security.actor)):
    """What launching this target would cost and who could run it, before anything is spent.

    Deliberately **not** at `/api/launches/preflight`: that path is matched by
    `/api/launches/{launch_id}`, and which of the two won would depend on router mount order.
    The same shadowing made `/api/iocs/{kind}.csv` unreachable for a week.

    Four answers, each of which the panel would otherwise have to guess at:

    - **whether a resolve is coming.** A fetch of a channel already on file spends no resolve
      budget, so a spent budget is a blocker in one case and a fact in the other.
    - **who can read it.** `null` means the target is not a known channel yet, which is not
      the same as nobody -- a resolve needs no access, so no account should be marked unable.
    - **what is already stored**, as a message-id range, so "read older than this" is a
      question somebody can answer.
    - **whether the crawl has already settled it.** `resolved_non_channels` is terminal for
      the scheduler and an analyst may override it, but being told "it resolved to a bot in
      July" before waiting for the same answer is worth the round trip.
    """
    require(principal, Action.CRAWL_REQUEST)
    try:
        parsed = parse_target(target)
    except ValueError as exc:
        # 200, not 400. Half-typed text is the ordinary state of a box somebody is typing in,
        # and a client that has to treat every keystroke as an error cannot show the plan.
        return {"target": target, "parsed": False, "problem": str(exc)}

    identifier = (parsed.seed.identifier if parsed.channel_id is None
                  else str(parsed.channel_id))
    with deps.progress() as (repo, accounts):
        known = repo.find_channel(
            numeric_id=parsed.channel_id,
            handle=None if parsed.channel_id is not None else identifier)
        oldest = newest = None
        can_read = None
        if known is not None:
            oldest, newest = repo.message_id_range(known["channel_id"])
            can_read = {a["account_id"] for a in accounts.for_channel(known["channel_id"])}
        settled = repo.settled_as(identifier) if parsed.channel_id is None else None
        fleet = crawl_fleet.with_state(accounts.roster(), processes=deps.workers())

    return {
        "target": target,
        "parsed": True,
        "identifier": identifier,
        "kind": None if parsed.channel_id is not None else parsed.seed.kind,
        "channel_id": known["channel_id"] if known else None,
        "title": known.get("title") if known else None,
        "username": known.get("username") if known else None,
        "known": known is not None,
        # An invite hash always needs one: it matches neither a username nor an alias, and only
        # CheckChatInvite can say which channel it opens.
        "needs_resolve": known is None,
        "oldest_message_id": oldest,
        "newest_message_id": newest,
        "settled": None if not settled else {
            "kind": settled.get("kind"),
            "why": frontier.settled_reason(settled.get("kind")),
            "firmly": settled.get("kind") in frontier.SETTLED_FIRMLY,
            "first_seen": iso(settled.get("first_seen")),
        },
        "crawlers": fleet_json(fleet, needs_resolve=known is None, can_read=can_read),
    }
