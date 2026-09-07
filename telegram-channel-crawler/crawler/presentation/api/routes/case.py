"""One channel's case file, in the pieces a screen loads separately.

`/api/channels/{id}` already serves the channel. These are the four panels around it: the
websites and whether they still answer, who calls this channel a backup, the community it
sits in, and the images OCR has read.
"""

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field

from crawler.adapters import clustering, link_check, thumbnails
from crawler.domain.extraction import extractors
from crawler.domain.policy import bans
from crawler.domain.policy import media as media_policy
from crawler.domain.policy import risk as risk_policy
from crawler.domain.policy.permissions import Action, require
from crawler.presentation.api import deps, security
from crawler.application import channel_case
from crawler.presentation.api.responses import iso

#: How many recent messages the attachment tally reads. The same window the Attachments tab
#: uses, so the header count and the tab cannot disagree about one channel.
MEDIA_WINDOW = 300

router = APIRouter(tags=["case"])

#: Formats served as images, and the type each is served as. A allow-list rather than a
#: prefix test: the store holds videos and APKs under the same kind of hash, and this endpoint
#: must never hand one back with an image content type.
_IMAGE_TYPES = {"jpeg": "image/jpeg", "png": "image/png", "gif": "image/gif",
                "webp": "image/webp", "bmp": "image/bmp", "heic": "image/heic"}


class ProbeRequest(BaseModel):
    """Websites to check right now. Results are saved, so the whole team sees the same answer."""

    targets: list[str] = Field(min_length=1, max_length=200)


def _status(target, row):
    """One website's last probe, or the honest absence of one."""
    if not row:
        return {"target": target, "verdict": None, "checked_at": None,
                "detail": None, "http_status": None, "final_host": None}
    return {
        "target": target,
        # live | blocked | dead. `blocked` is up but refusing *our* request -- bot protection,
        # which is evidence the site is alive, not that it is gone.
        "verdict": row.get("verdict"),
        "checked_at": iso(row.get("checked_at")),
        "detail": row.get("detail"),
        "http_status": row.get("http_status"),
        "final_host": row.get("final_host"),
    }


@router.get("/api/channels/{channel_id}/websites")
async def websites(channel_id: int, principal=Depends(security.actor)):
    """Every website this channel linked to, with its last probe and why it may be hidden.

    **Hidden is not deleted.** A mainstream platform or a team-suppressed domain stays in the
    database and keeps counting towards the risk score; it is simply not evidence about this
    operator. The reason travels per row so a screen can offer to show them rather than
    silently dropping them.
    """
    require(principal, Action.VIEW_INVESTIGATION)
    with deps.case() as repos:
        found = repos["evidence"].websites(channel_id)
        suppressed = set(repos["investigation"].domain_suppressions())
        targets = [d["value"] for d in found["domains"]] + [u["value"] for u in found["urls"]]
        probes = repos["websites"].probe_results(targets)

    def hidden_for(value):
        low = (value or "").lower()
        if low in suppressed:
            return "suppressed by the team"
        return "mainstream platform" if extractors.is_noise_domain(low) else None

    return {
        "channel_id": channel_id,
        "domains": [{
            "value": d["value"],
            "mentions": d.get("mentions") or 0,
            "also_channels": d.get("also_channels") or 0,
            "hidden": hidden_for(d["value"]),
            # A channel routing every link through a shortener is hiding its destination.
            # That is a finding, so it is tagged and never dropped.
            "shortener": (d["value"] or "").lower() in extractors.LINK_SHORTENERS,
            "status": _status(d["value"], probes.get(d["value"])),
        } for d in found["domains"]],
        "urls": [{
            "value": u["value"],
            "mentions": u.get("mentions") or 0,
            "status": _status(u["value"], probes.get(u["value"])),
        } for u in found["urls"]],
        "suppressed": sorted(suppressed),
    }


@router.get("/api/channels/{channel_id}/overview")
async def overview(channel_id: int, principal=Depends(security.actor)):
    """The six numbers a case file opens with: members, stored posts, websites, live
    websites, file attachments and scored signals.

    **Computed here rather than in the page, and that is the point of the endpoint.** Two of
    these are not counts of rows. "Websites" excludes mainstream platforms and team-suppressed
    domains -- `extractors.is_noise_domain` plus `domain_suppressions` -- because "this channel
    promotes 40 websites" must not be 38 links to YouTube. "Websites live" counts probe
    verdicts, and an unprobed domain is not a dead one. Both rules already exist in the domain
    layer; a screen re-deriving them in TypeScript would be a second definition, and the
    divergence would show up as the console and the report disagreeing about the same channel.

    `attachments` is the `file` kind specifically -- documents and APKs -- not every payload.
    Photos and stickers are counted separately and are a different claim.
    """
    require(principal, Action.VIEW_INVESTIGATION)
    with deps.case() as repos:
        channel = repos["channels"].detail(channel_id)
        if channel is None:
            raise HTTPException(status_code=404, detail="no such channel")
        stored = repos["messages"].count_for_channel(channel_id)
        found = repos["evidence"].websites(channel_id)
        suppressed = set(repos["investigation"].domain_suppressions())
        targets = [d["value"] for d in found["domains"]]
        probes = repos["websites"].probe_results(
            targets + [u["value"] for u in found["urls"]])
        # The media window matches what the Attachments tab reads, so the header and the tab
        # cannot disagree about how many files a channel posted.
        ids = [r["message_id"] for r in repos["messages"].recent(channel_id, MEDIA_WINDOW)]
        _rows, kinds = channel_case.media_rows_and_counts(
            repos["messages"].media(channel_id, ids))

    signal = [d for d in found["domains"]
              if (d["value"] or "").lower() not in suppressed
              and not extractors.is_noise_domain((d["value"] or "").lower())]
    live = sum(1 for d in signal
               if (probes.get(d["value"]) or {}).get("verdict") == "live")
    checked = sum(1 for d in signal if probes.get(d["value"]))

    return {
        "channel_id": channel_id,
        "members": channel.get("member_count"),
        "messages_stored": stored,
        "websites": len(signal),
        # Stated rather than silently dropped: "40 websites, 12 not counted" and "40 websites"
        # are different claims, and the reader is entitled to the second number.
        "websites_hidden": len(found["domains"]) - len(signal),
        "websites_live": live,
        "websites_checked": checked,
        "attachments": kinds.get("file", 0),
        "media_by_kind": kinds,
        "media_window": MEDIA_WINDOW,
        "signals_scored": len(channel_case.reasons_norm(channel.get("classifier_reasons"))),
    }


@router.post("/api/websites/probe")
async def probe(body: ProbeRequest, principal=Depends(security.actor)):
    """Check these websites now, and save what they answered.

    One ordinary HTTP request each, sent from this machine. Saved rather than returned only,
    because the next person to open the channel must see the same answer instead of spending
    the requests again.

    `WEBSITE_PROBE`, not `VIEW_INVESTIGATION`: a service holds the latter, and this reaches
    OUTWARD -- the request leaves this machine and puts its address in the logs of a site the
    crawl is investigating.
    """
    require(principal, Action.WEBSITE_PROBE)
    targets = [t.strip() for t in body.targets if t and t.strip()]
    results = link_check.check_many(targets)
    with deps.case() as repos:
        repos["websites"].save_probe_results(results)
    tally = {"live": 0, "blocked": 0, "dead": 0, "unknown": 0}
    for r in results:
        tally[r.get("verdict") or "unknown"] = tally.get(r.get("verdict") or "unknown", 0) + 1
    return {"checked": len(results), "tally": tally,
            "results": [_status(r["target"], r) for r in results]}


@router.get("/api/channels/{channel_id}/promotions")
async def promotions(channel_id: int, principal=Depends(security.actor)):
    """Backup and successor claims involving this channel, in both directions.

    Inbound is the one that matters most: a channel advertised as somebody's fallback goes
    active the moment they are taken down, and is worth watching while it is still empty.
    """
    require(principal, Action.VIEW_INVESTIGATION)
    with deps.case() as repos:
        channel = repos["channels"].detail(channel_id)
        if channel is None:
            raise HTTPException(status_code=404, detail="no such channel in this dataset")
        idents = sorted({i.lower() for i in
                         ([channel.get("username")] if channel.get("username") else [])
                         + list(channel.get("aliases") or []) if i})
        out, inbound = repos["investigation"].promotions(channel_id, tuple(idents))
    return {
        "channel_id": channel_id,
        "outbound": [dict(p) | {"snippet": (p.get("snippet") or "")[:220]} for p in out],
        "inbound": [dict(p) | {"snippet": (p.get("snippet") or "")[:220]} for p in inbound],
    }


@router.get("/api/channels/{channel_id}/cluster")
async def cluster(channel_id: int, principal=Depends(security.actor)):
    """The community this channel sits in, and what concretely ties it to the others.

    A cluster on its own is a claim about references. `shared` is the evidence behind it: the
    same operator, bot, domain, wallet or UPI ID on both sides. A shared payment identifier is
    the strongest same-owner evidence this dataset holds.
    """
    require(principal, Action.VIEW_INVESTIGATION)
    with deps.case() as repos:
        graph = repos["graph"]
        out = graph.out_edges([channel_id], False)
        resolved = graph.resolve_refs([e["ref_key"] for e in out])
        ids = {channel_id} | {e["to_channel_id"] or resolved.get((e["ref_key"] or "").lower())
                              for e in out}
        ids = sorted(i for i in ids if i)
        found = clustering.EMPTY
        peers = []
        shared = {}
        weights = []
        if len(ids) > 1:
            rows = graph.out_edges(ids, False)
            resolve = graph.resolve_refs([r["ref_key"] for r in rows])
            weights = clustering.ego_weights(rows, resolve, ids)
            found = clustering.cluster(channel_id, weights)
            peers = [i for i in found["community"] if i != channel_id]
            if peers:
                shared = repos["evidence"].shared_with(channel_id, tuple(sorted(peers)))
        # Every channel the drawing needs, not only the community: an edge from a peer out to
        # a neighbour that fell in a different community is still part of what this channel
        # sits in, and drawing it to an unnamed stub would be worse than not drawing it.
        drawn = {channel_id} | set(found["community"]) | {a for a, _b, _w in weights} \
            | {b for _a, b, _w in weights}
        nodes = graph.nodes(drawn)
    return {
        "channel_id": channel_id,
        "size": found["size"],
        "community": found["community"],
        "density": round(found["density"], 4),
        # A two-way reference is far stronger than a one-way shout-out: the operators know
        # each other.
        "mutual": [list(pair) for pair in found["mutual"] if channel_id in pair],
        "peers": [{"channel_id": i,
                   "title": (nodes.get(i) or {}).get("title"),
                   "username": (nodes.get(i) or {}).get("username"),
                   "risk_score": (nodes.get(i) or {}).get("risk_score")} for i in peers],
        # The induced subgraph, so a client can DRAW the neighbourhood rather than only list
        # it. A star of "what this channel points at" is a different picture entirely: it
        # cannot show that two of the peers reference each other, which is the whole reason
        # the cluster is a cluster.
        "edges": [{"from_channel_id": a, "target": b, "count": w} for a, b, w in weights],
        "nodes": {str(i): {
            "channel_id": i,
            "title": (row or {}).get("title"),
            "username": (row or {}).get("username"),
            "risk_score": risk_policy.effective(row or {}).score,
            "band": risk_policy.bucket(row or {}),
            "banned": bans.is_banned(row or {}),
            "member_count": (row or {}).get("member_count"),
            "last_crawled": iso((row or {}).get("last_crawled")),
        } for i, row in nodes.items()},
        "shared": {label: [{"value": r["value"], "peers": list(r.get("peers") or ())}
                           for r in rows] for label, rows in (shared or {}).items()},
    }


@router.get("/api/blobs/{sha256}")
async def image(sha256: str, box: int = Query(None, ge=32, le=2048),
                principal=Depends(security.actor)):
    """One stored image, by content hash.

    **Not `/api/images/{sha256}`.** `/api/images/search` already exists, and which of the two
    matched "search" would depend on router mount order -- the shadowing that made
    `/api/iocs/{kind}.csv` unreachable. `blobs` is the truer name anyway: the store holds
    every attachment, not only pictures.

    The hash is the whole address: the store is content-addressed, so the same picture posted
    in eleven channels is one blob and one URL. The type is **sniffed from the bytes**, never
    taken from anything the channel declared -- trusting a declared type is how a crafted
    attachment chooses how it is rendered.
    """
    require(principal, Action.VIEW_INVESTIGATION)
    if len(sha256) != 64 or not all(c in "0123456789abcdef" for c in sha256.lower()):
        raise HTTPException(status_code=400, detail="not a sha256")
    data = deps.blobs().get(sha256.lower())
    if data is None:
        raise HTTPException(status_code=404, detail="no such blob in the store")
    fmt = media_policy.sniff_format(data)
    if fmt not in _IMAGE_TYPES:
        raise HTTPException(status_code=415,
                            detail=f"that blob is {fmt or 'unrecognised'}, not an image")
    kind = _IMAGE_TYPES[fmt]
    if box:
        # A gallery asking for 475 originals at ~190 kB each is 90 MB over the wire for
        # pictures shown 128 px wide. Scaled here rather than by the browser, which downloads
        # the whole thing first and then shrinks it.
        smaller = thumbnails.scaled(data, box=box)
        if smaller is not None:
            data, kind = smaller, "image/jpeg"
    # Immutable by construction: the hash IS the content, so a cached copy can never be stale.
    # `box` is in the URL, so two sizes are two cache entries rather than one that flip-flops.
    return Response(content=data, media_type=kind,
                    headers={"Cache-Control": "private, max-age=86400, immutable"})


@router.get("/api/domains/suppressed")
async def suppressed(limit: int = Query(1000, ge=1, le=5000),
                     principal=Depends(security.actor)):
    """Domains the team has taken out of the website views, run-wide."""
    require(principal, Action.VIEW_INVESTIGATION)
    with deps.case() as repos:
        rows = repos["investigation"].domain_suppressions()
    return {"count": len(rows), "domains": sorted(rows)[:limit]}
