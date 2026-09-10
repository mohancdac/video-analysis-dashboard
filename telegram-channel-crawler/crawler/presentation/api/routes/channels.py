"""One channel: the roster it sits in, what it posted, who it points at, whether it is still up.

Read and write for the same resource live together, so Stage B's risk override lands beside
the GET that shows the score it overrides.
"""

from fastapi import APIRouter, Body, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from crawler.application import investigation_actions_use_case as investigation_actions
from crawler.application.investigation_actions_use_case import InvestigationActionError
from crawler.domain.policy.permissions import NotAuthorized
from crawler.presentation.api import deps, security
from crawler.presentation.api.responses import MAX_PAGE, iso, page
from crawler.presentation.api import wire

router = APIRouter(prefix="/api/channels", tags=["channels"])


@router.get("")
async def find_channels(q: str = Query(None, max_length=200),
                        min_risk: int = Query(None, ge=0, le=100),
                        classifier: str = Query(None, max_length=64),
                        restricted: bool = False,
                        targets_india: bool = False,
                        limit: int = Query(50, ge=1, le=MAX_PAGE),
                        offset: int = Query(0, ge=0),
                        principal=Depends(security.actor)):
    """The roster. With `q`, matches a handle, alias, id or title; otherwise filters and pages.

    The two are different questions and the response says which was answered: a search is
    capped at 50 by the query itself and reports no total, a filtered listing pages.
    """
    with deps.channels() as repo:
        if q:
            term = q.strip()
            rows = (repo.by_id(int(term.lstrip("-")))
                    if term.lstrip("-").isdigit() else repo.search(term.lstrip("@")))
            return {"query": q, "count": len(rows),
                    "channels": [wire.channel_to_json(r) for r in rows]}
        rows, total = repo.page(limit=limit, offset=offset, min_risk=min_risk,
                                classifier=classifier, restricted_only=restricted,
                                targets_india=targets_india)
    return page([wire.channel_to_json(r) for r in rows], total, limit, offset)


@router.get("/{channel_id}")
async def channel(channel_id: int, principal=Depends(security.actor)):
    with deps.channels() as repo:
        row = repo.detail(channel_id)
    if row is None:
        raise HTTPException(status_code=404, detail="no such channel in this dataset")
    return wire.channel_detail_to_json(row)


@router.get("/{channel_id}/evidence")
async def channel_evidence(channel_id: int, principal=Depends(security.actor)):
    """What the channel posted: websites, financial and contact identifiers, images."""
    with deps.channel_evidence() as repo:
        websites = repo.websites(channel_id)
        iocs = repo.iocs(channel_id)
        images = repo.images(channel_id)
    return {
        "channel_id": channel_id,
        "domains": websites["domains"],
        "urls": websites["urls"],
        "wallets": iocs["wallets"], "upi_ids": iocs["upi_ids"],
        "phones": iocs["phones"], "emails": iocs["emails"],
        # OCR text is machine-read, not evidence. The hash is included so the original blob
        # can be pulled and checked.
        "images": [{"sha256": i["sha256"], "mime": i["mime"], "size_bytes": i["size_bytes"],
                    "posted_times": i["posted_times"], "also_channels": i["also_channels"],
                    "ocr_text": i["ocr_text"], "ocr_state": i["ocr_state"]} for i in images],
    }


@router.get("/{channel_id}/messages")
async def channel_messages(channel_id: int,
                           limit: int = Query(100, ge=1, le=MAX_PAGE),
                           offset: int = Query(0, ge=0),
                           principal=Depends(security.actor)):
    """Stored posts, newest first.

    `text` is the message as the channel published it. Nothing here is enriched: the crawler
    keeps a separate extraction text carrying URLs hidden in buttons, and serving that would
    show a message the channel never posted.
    """
    with deps.messages() as repo:
        total = repo.count_for_channel(channel_id)
        rows = repo.recent(channel_id, limit + offset)[offset:]
    return page([{"message_id": r["message_id"], "date": iso(r["message_date"]),
                   "text": r["raw_text"], "has_media": r["has_media"]} for r in rows],
                 total, limit, offset)


@router.get("/{channel_id}/media")
async def channel_media(channel_id: int,
                        limit: int = Query(100, ge=1, le=MAX_PAGE),
                        principal=Depends(security.actor)):
    """Attachment descriptors for the most recent messages."""
    with deps.messages() as repo:
        ids = [r["message_id"] for r in repo.recent(channel_id, limit)]
        rows = repo.media(channel_id, ids)
    return {"channel_id": channel_id, "count": len(rows),
            "items": [{**r, "message_date": iso(r.get("message_date"))} for r in rows]}


@router.get("/{channel_id}/network")
async def channel_network(channel_id: int, include_bots: bool = False,
                          principal=Depends(security.actor)):
    """What this channel points at, and who points back.

    An outbound reference that resolved carries `target_id`; one that did not carries only
    the handle it named, which is the honest answer, the channel may not have been crawled.
    """
    with deps.graph() as repo:
        out = repo.out_edges([channel_id], include_bots)
        resolved = repo.resolve_refs([e["ref_key"] for e in out])
        for e in out:
            e["target_id"] = e["to_channel_id"] or resolved.get((e["ref_key"] or "").lower())
        # A channel signing its own posts is branding, not a reference.
        out = [e for e in out if e["target_id"] != channel_id]
        inbound = [r for r in repo.inbound_edges(channel_id)
                   if r["from_channel_id"] != channel_id]
        ids = {e["target_id"] for e in out if e["target_id"]}
        ids |= {r["from_channel_id"] for r in inbound if r["from_channel_id"]}
        nodes = repo.nodes(ids)
    return {
        "channel_id": channel_id,
        "outbound": [{"ref_key": e["ref_key"], "edge_type": e["edge_type"],
                      "target_id": e["target_id"], "count": e["cnt"],
                      "first_seen": iso(e["first_seen"]), "last_seen": iso(e["last_seen"])}
                     for e in out],
        "inbound": [{"from_channel_id": r["from_channel_id"], "edge_type": r["edge_type"],
                     "count": r["cnt"], "first_seen": iso(r["first_seen"]),
                     "last_seen": iso(r["last_seen"])} for r in inbound],
        "nodes": {str(k): wire.channel_to_json(v) for k, v in nodes.items()},
    }


@router.get("/{channel_id}/peers")
async def channel_peers(channel_id: int,
                        peer: list[int] = Query(default=[]),
                        principal=Depends(security.actor)):
    """What this channel shares with the named peers: operator, bot, domain, wallet or UPI ID.

    A shared payment identifier is the strongest evidence in the dataset that one operator
    runs several channels. Peers are named by the caller; nothing is inferred here.
    """
    with deps.channel_evidence() as repo:
        shared = repo.shared_with(channel_id, peer)
    return {"channel_id": channel_id, "peers": peer, "shared": shared}


@router.post("/{channel_id}/recheck")
async def recheck(channel_id: int, principal=Depends(security.actor)):
    """Queue a liveness check and return the status as it stands *now*.

    Not what the check will find: that answer arrives when a worker gets to it. Costs one
    resolve from the shared crawl budget, so it is rate limited per service.
    """
    remaining = security.rate_limit(principal)
    try:
        with deps.investigation() as (repo, audit):
            current, task_id = investigation_actions.recheck_channel_status(
                principal, deps.RUN, channel_id, investigation=repo, audit=audit)
    except InvestigationActionError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except NotAuthorized as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    return {
        "channel_id": channel_id,
        "queued": task_id is not None,
        "task_id": task_id,
        # The status as it stands *now*, not what the check will find -- that arrives when a
        # worker gets to it. Reporting the new state here would assert a result nobody has.
        "known_state": {"state": current.state, "label": current.label,
                        "checked_at": iso(current.checked_at),
                        "stale": current.is_stale, "age_days": current.age_days},
        "rechecks_remaining_this_hour": remaining,
    }


# --------------------------------------------------------------------------- writes
# Each of these is an action the console spends its day on. The guard is the first line of
# the use case, so a service credential is refused here without the handler saying anything
# about roles -- see `test_every_write_refuses_a_service_credential`.


class RiskOverride(BaseModel):
    """An analyst's verdict, overruling the classifier.

    `reason` is mandatory and the use case enforces it. This steers the crawl rather than a
    display setting, so it has to be attributable to a person and a stated argument.
    """

    classification: str = Field(min_length=1, max_length=64)
    score: int = Field(ge=0, le=100)
    reason: str = Field(min_length=1, max_length=2000)


class RefetchRequest(BaseModel):
    depth: int = Field(default=1000, ge=1)


def _risk_json(value):
    """A `risk.Risk` on the wire, with the provenance still attached.

    A bare number handed on is the failure CLAUDE.md describes: "the model said 12, we say 85"
    is the finding, and half of it is not reviewable.
    """
    if value is None:
        return None
    return {"score": value.score, "classification": value.classification,
            "source": value.source, "reason": value.reason, "set_by": value.set_by,
            "is_manual": value.is_manual}


@router.post("/{channel_id}/risk")
async def set_risk(channel_id: int, body: RiskOverride, principal=Depends(security.actor)):
    """Record an analyst's verdict on a channel, overruling the classifier.

    **Not a display setting.** The crawl frontier expands from channels whose classification is
    in the gambling set, so moving a channel into it makes every reference it ever posted
    eligible to become crawl work, and moving one out makes its pending references prunable.

    `crawl_effect` and `queue` are returned rather than acted on silently, for the same reason
    the page shows them: a label change quietly reshaping a 3,000-task queue is not something to
    discover afterwards.
    """
    try:
        with deps.investigation() as (repo, audit):
            previous, new, effect, promoted = investigation_actions.set_channel_risk(
                principal, deps.RUN, channel_id, body.classification, body.score, body.reason,
                investigation=repo, expand_min_risk=deps.expand_min_risk(), audit=audit)
    except InvestigationActionError as exc:
        # A bad classification, an out-of-range score or a missing reason are all the caller's
        # to fix; a channel that is not in the dataset is a 404 and reads differently.
        raise HTTPException(status_code=404 if "not in this dataset" in str(exc) else 400,
                            detail=str(exc))
    return {"channel_id": channel_id, "previous": _risk_json(previous), "current": _risk_json(new),
            "crawl_effect": effect or "none", "queue": promoted or {}}


@router.delete("/{channel_id}/risk")
async def clear_risk(channel_id: int, principal=Depends(security.actor)):
    """Drop the analyst override and fall back to the classifier.

    A channel with no override is a 409 rather than a silent success: an analyst who presses
    this and sees nothing assumes a broken button, which is the same failure the refetch path
    reports explicitly.
    """
    try:
        with deps.investigation() as (repo, audit):
            previous = investigation_actions.clear_channel_risk(
                principal, deps.RUN, channel_id, investigation=repo, audit=audit)
    except InvestigationActionError as exc:
        code = 404 if "not in this dataset" in str(exc) else 409
        raise HTTPException(status_code=code, detail=str(exc))
    return {"channel_id": channel_id, "cleared": _risk_json(previous)}


@router.post("/{channel_id}/refetch")
async def refetch(channel_id: int, body: RefetchRequest = Body(default=RefetchRequest()),
                  principal=Depends(security.actor)):
    """Queue a deeper fetch of one channel.

    `queued` is false when a fetch is already in flight for this channel. Reported rather than
    silently succeeding: somebody who presses a button and sees nothing presses it again.

    The depth is clamped by `crawl_limits`, and `depth` in the response is what was actually
    recorded -- the task must not claim a depth the worker will not honour.
    """
    try:
        with deps.investigation() as (repo, audit):
            task_id, depth, message = investigation_actions.request_refetch(
                principal, deps.RUN, channel_id, body.depth, investigation=repo, audit=audit)
    except InvestigationActionError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"channel_id": channel_id, "queued": task_id is not None, "task_id": task_id,
            "depth": depth, "message": message}


@router.post("/{channel_id}/rescore")
async def rescore(channel_id: int, principal=Depends(security.actor)):
    """Re-run the classifier over the messages already stored. Spends no API budget.

    Rewrites `risk_score` / `classifier_result` wholesale from stored evidence. It does **not**
    touch an analyst override, which lives in its own columns precisely so that this and
    `reclassify_run` cannot erase it.
    """
    try:
        with deps.investigation() as (_repo, audit):
            result = investigation_actions.rescore_channel(
                principal, deps.RUN, channel_id, rescorer=deps.rescorer(), audit=audit)
    except InvestigationActionError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"channel_id": channel_id, "result": result}
