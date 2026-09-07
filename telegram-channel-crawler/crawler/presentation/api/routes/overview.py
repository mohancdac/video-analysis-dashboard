"""The dataset at a glance: the risk bands, the network graph, and the backup watchlist.

The graph is filtered and capped **server-side**. 10,972 channels over 91k aggregated edges is
not a response body, and the browser cannot lay it out either.
"""

from fastapi import APIRouter, Depends, HTTPException, Query

from crawler.domain.policy import bans, graph_view
from crawler.domain.policy import risk as risk_policy
from crawler.domain.policy.permissions import Action, require
from crawler.presentation.api import deps, security
from crawler.presentation.api.responses import MAX_PAGE, iso, page
from crawler.presentation.client import wire

router = APIRouter(tags=["overview"])


def _applied(rows):
    """Channel rows with the analyst's override resolved in, as every reader must."""
    return [risk_policy.applied(dict(r)) for r in rows]


@router.get("/api/overview")
async def overview(principal=Depends(security.actor)):
    """How many channels sit in each band, and what the dataset holds.

    `banned` overlaps the bands rather than replacing them, so these deliberately do not sum
    to the total: above the medium cutoff a restricted channel is genuinely high risk *and*
    banned, and dropping it from its risk tab would lose the strongest disposition there is.
    """
    require(principal, Action.VIEW_DASHBOARD)
    with deps.overview() as (channels, graph, _iocs):
        rows = _applied(channels.roster_with_links())
        references = graph.reference_count()
        edges = graph.aggregated_edge_count()
    return {
        "channels": len(rows),
        "bands": risk_policy.tally(rows),
        "references": references,
        "edges": edges,
        "targets_india": sum(1 for r in rows if r.get("targets_india")),
    }


@router.get("/api/overview/channels")
async def band_channels(band: str = Query(..., max_length=16),
                        targets_india: bool = Query(False),
                        limit: int = Query(200, ge=1, le=MAX_PAGE),
                        offset: int = Query(0, ge=0),
                        principal=Depends(security.actor)):
    """One band's channels, highest risk first.

    **Bucketed in Python, not in SQL.** The rule needs the effective verdict and whether
    Telegram restricted the channel, and writing it a second time as a WHERE clause is how a
    tab comes to disagree with its own label -- the exact failure that put an escalated
    channel in Low Risk on this page for weeks. Reading 10,974 rows to apply
    `risk_policy.bucket` costs ~0.25 s; a second definition costs a wrong answer nobody sees.

    `banned` is not one of the bands: it overlaps them above the medium cutoff, so it is asked
    for by name and returns restricted channels whatever their score.
    """
    require(principal, Action.VIEW_DASHBOARD)
    with deps.overview() as (channels, _graph, _iocs):
        rows = _applied(channels.roster_with_links())

    # Selection and ordering are `risk.select_band`'s, shared with the CSV export of this same
    # band. Written twice, a download would quietly differ from the table above the button.
    try:
        rows = risk_policy.select_band(rows, band, targets_india=targets_india)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    window = rows[offset:offset + limit]
    return page([{**wire.channel_to_json(r), "band": risk_policy.bucket(r),
                  "banned": bans.is_banned(r)} for r in window], len(rows), limit, offset)


@router.get("/api/graph")
async def graph(min_risk: int = Query(0, ge=0, le=100),
                q: str = Query("", max_length=200),
                limit: int = Query(graph_view.DEFAULT_LIMIT, ge=1, le=graph_view.MAX_LIMIT),
                channels_only: bool = Query(True),
                edge_types: str = Query(",".join(graph_view.CHANNEL_EDGE_KINDS)),
                principal=Depends(security.actor)):
    """The subgraph worth drawing, and how much was left out of it.

    `total_matching` against `len(nodes)` is the honest half: a canvas that silently draws the
    top 200 of 4,000 looks like a small network rather than a capped view of a large one.
    """
    require(principal, Action.VIEW_DASHBOARD)
    kinds = [k.strip() for k in edge_types.split(",") if k.strip() in graph_view.EDGE_KINDS]
    with deps.overview() as (channels, graph_repo, iocs):
        rows = _applied(channels.roster_with_links())
        aggregated = graph_repo.aggregated_edges()
        bots = set(iocs.bot_usernames())

    drawn, total = graph_view.visible_nodes(rows, min_risk=min_risk, search=q.strip().lower(),
                                            limit=limit)
    ids = {r["channel_id"] for r in drawn}
    edges = graph_view.visible_edges(aggregated, ids, edge_types=kinds,
                                     channels_only=channels_only)

    # Non-channel targets become their own node, but only for edges that survived above -- so
    # the extra nodes are bounded by what is actually drawn rather than by the whole corpus.
    extra = {}
    if not channels_only:
        for edge in edges:
            target = edge["target"]
            if isinstance(target, int):
                continue
            extra.setdefault(str(target), graph_view.node_kind(target, bots))

    return {
        "nodes": [{
            **wire.channel_to_json(row),
            "kind": "channel",
            "band": risk_policy.bucket(row),
            "banned": bans.is_banned(row),
        } for row in drawn],
        "other_nodes": [{"id": name, "kind": kind} for name, kind in sorted(extra.items())],
        "edges": [{"from_channel_id": e["from_channel_id"], "target": e["target"],
                   "ref_key": e["ref_key"], "edge_type": e["edge_type"], "count": e["count"],
                   "first_seen": iso(e["first_seen"]), "last_seen": iso(e["last_seen"])}
                  for e in edges],
        "total_matching": total,
        "shown": len(drawn),
        "edges_total": len(aggregated),
        "edge_kinds": list(graph_view.EDGE_KINDS),
    }


@router.get("/api/watchlist")
async def watchlist(principal=Depends(security.actor)):
    """Channels named as somebody's backup or successor -- where the audience goes after a ban.

    They score low or Unassessed by design, since most are still empty, so they never appear
    in the risk bands. Ranked by how dangerous the channel advertising them is.
    """
    require(principal, Action.VIEW_DASHBOARD)
    with deps.overview() as (channels, _graph, _iocs):
        rows = channels.backup_watchlist()
    return {
        "count": len(rows),
        # The ones that matter most: empty or never crawled, so they go live the moment a ban
        # lands and there is nothing stored to assess them by.
        "empty": sum(1 for r in rows if not (r.get("target_messages") or 0)),
        "watchlist": [{
            "identifier": r.get("ref_key"),
            "promoter_risk": r.get("top_promoter_risk") or 0,
            "promoted_by": r.get("promoted_by"),
            "promoters": r.get("promoters") or 0,
            "confidence": round(r.get("confidence") or 0, 2),
            "phrase": r.get("keyword"),
            "target_messages": r.get("target_messages") or 0,
            "target_status": r.get("target_status") or "NOT CRAWLED",
            "evidence": (r.get("snippet") or "")[:200],
        } for r in rows],
    }
