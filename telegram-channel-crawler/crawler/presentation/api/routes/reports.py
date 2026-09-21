"""Documents and exports: the channel report, the channel CSV, and the IOC CSVs.

These return bytes rather than JSON, which is the whole of what makes them their own stage.
The report's format is `application/channel_report`'s and the container is the renderer's --
`generate_channel_report(..., renderer=...)` -- so a PDF and a Word file are the same report
differing only in what a recipient can do with them.
"""

import io
import json
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response

import config

from crawler.adapters import branding, link_check
from crawler.adapters.reporting import ReportRenderError
from crawler.application import channel_case, channel_report_use_case as channel_report, exports
from crawler.domain.extraction import extractors
from crawler.domain.policy import link_liveness, risk as risk_policy
from crawler.domain.policy.permissions import Action, NotAuthorized, require
from crawler.presentation.api import deps, security

router = APIRouter(tags=["documents"])


def letterhead():
    """The two logos every report carries, as data URIs, or `{}`.

    The composition root for `adapters/branding`: `channel_report` owns the format but may not
    open a file, so the images arrive in `meta`. Every path that produces a document goes
    through here -- the console's own report, a complaint's, and the dispatcher's.

    **A missing asset does not fail the report.** It is a letterhead, not evidence, and losing
    the document over it would be the wrong trade; the running header says the images are
    unavailable, which puts the problem on the page where somebody sees it.
    """
    try:
        return branding.logos()
    except branding.BrandingUnavailable:
        return {}

#: What `format=` accepts. `json` and `html` are the case file itself; `pdf` and `docx` are
#: renderers over one HTML string, so the three documents cannot describe different facts.
FORMATS = ("json", "html", "pdf", "docx")


def build_case(repos, channel_id, *, with_images=True, actor=None):
    """Assemble the case file for one channel from the repositories `deps.case_file` yields.

    The loading half of what the Investigation page does; the assembly is
    `channel_case.build_case_file`, shared with it. That split is what lets "the report the API
    serves is the report the console serves" be a checkable claim rather than an intention.

    `actor` is what decides whether the websites are re-checked first -- see `refresh_liveness`.
    Omitted, nothing is probed and the stored verdicts are used as they stand.
    """
    channel = repos["channels"].detail(channel_id)
    if channel is None:
        raise HTTPException(status_code=404, detail="no such channel in this dataset")

    websites = repos["evidence"].websites(channel_id)
    stored = repos["messages"].count_for_channel(channel_id)
    messages = repos["messages"].recent(channel_id,
                                        min(deps.message_window(), max(stored, 1)))
    media = repos["messages"].media(channel_id, [m["message_id"] for m in messages])
    media_rows, media_counts = channel_case.media_rows_and_counts(media)
    suppressed = repos["investigation"].domain_suppressions()
    statuses = repos["websites"].probe_results(
        [d["value"] for d in websites["domains"]] + [u["value"] for u in websites["urls"]])
    # Unconditional, including for a caller with no actor at all: the complaint dispatcher
    # builds cases that way, and it is the path that actually sends documents out. Leaving it
    # out meant the reports that left the building were the only ones never refreshed.
    statuses = refresh_liveness(repos, websites["domains"], statuses, actor=actor)

    images = []
    if with_images:
        from crawler.adapters.storage.filesystem import FilesystemMediaStore
        from crawler.adapters.thumbnails import contact_sheet
        import config
        images = contact_sheet(repos["evidence"].images(channel_id),
                               FilesystemMediaStore(config.MEDIA_ROOT),
                               channel_report.IMAGE_LIMIT)

    return channel_case.build_case_file(
        channel, websites, statuses, media_rows, media_counts, messages, suppressed,
        iocs=_iocs(repos, channel_id), network=_network(repos, channel_id), images=images)


def refresh_liveness(repos, domains, statuses, *, actor, now=None):
    """Re-check the operator's hosts before the document is built. Returns the statuses.

    **A report states whether the sites a channel promotes are up, and that claim is dated.**
    A verdict from June printed on a document issued in September is the same failure as a
    channel report that never says whether the channel still exists -- it reads as current
    because nothing on the page says it is not.

    **With `PROBE_BEFORE_REPORT` on, every report refreshes, whoever asked for it.** That is
    the owner's decision of 2026-09-21 and it is about exposure, not convenience: the probe
    leaves this machine and puts its address in the logs of a site under investigation, and
    the complaint dispatcher issues reports unattended. `WEBSITE_PROBE` still gates the
    *button* an analyst presses; it no longer decides whether a document carries current
    facts, because a stale document is the failure this exists to prevent.

    With the switch off, the previous rule stands: only a caller holding `WEBSITE_PROBE`
    refreshes, and anyone else gets the stored verdicts, each printed with its own date.

    `link_liveness` decides which hosts are worth the round trip -- most-mentioned first,
    mainstream platforms never, and nothing that was already checked inside
    `REPORT_MAX_AGE_HOURS`.

    Never fails the report. A probe is an improvement to one section; a connection error while
    gathering it must not cost the document.
    """
    if not config.PROBE_BEFORE_REPORT:
        try:
            # `require`, caught, rather than a second reading of the rule: it also refuses an
            # unauthenticated caller and a deactivated account, and a hand-rolled `can(...)`
            # here would be the copy that forgets one of those.
            require(actor, Action.WEBSITE_PROBE)
        except NotAuthorized:
            return statuses

    targets = link_liveness.due_for_probe(
        [{"value": d["value"], "mentions": d.get("mentions"),
          "mainstream": extractors.is_noise_domain((d["value"] or "").lower())}
         for d in domains],
        statuses, now=now or datetime.now(timezone.utc),
        max_age_hours=link_liveness.REPORT_MAX_AGE_HOURS)
    if not targets:
        return statuses

    try:
        results = link_check.check_many(targets)
        repos["websites"].save_probe_results(results)
    except Exception:  # noqa: BLE001 - a failed refresh is a stale column, never a lost report
        return statuses
    return {**statuses, **repos["websites"].probe_results(targets)}


def _iocs(repos, channel_id):
    return repos["evidence"].iocs(channel_id)


def _network(repos, channel_id):
    """The reference neighbourhood: what this channel points at, and who points back."""
    graph = repos["graph"]
    out = graph.out_edges([channel_id], False)
    resolved = graph.resolve_refs([e["ref_key"] for e in out])
    for edge in out:
        edge["target_id"] = (edge["to_channel_id"]
                             or resolved.get((edge["ref_key"] or "").lower()))
    # A channel signing its own posts is branding, not a reference.
    out = [e for e in out if e["target_id"] != channel_id]
    inbound = [r for r in graph.inbound_edges(channel_id)
               if r["from_channel_id"] != channel_id]
    ids = {e["target_id"] for e in out if e["target_id"]}
    ids |= {r["from_channel_id"] for r in inbound if r["from_channel_id"]}
    return {"out": out, "in": inbound, "nodes": graph.nodes(ids),
            "secondary": {}, "resolve": {}}


@router.get("/api/channels/{channel_id}/report")
async def channel_report_document(channel_id: int,
                                  format: str = Query("pdf", max_length=8),
                                  principal=Depends(security.actor)):
    """The channel report, in one of four containers.

    `REPORT_GENERATE` is withheld from services deliberately: this is the document that gets
    handed to a recipient, `FORMAT_VERSION` exists because two reports on the same channel must
    be comparable, and those are issued by a named person.

    **`html` is the report, with its contact sheet.** It is the same string the PDF is printed
    from, so the two carry the same sections in the same order -- a report is never allowed to
    drop a section depending on its container. Only `json` omits the images: the console's JSON
    download has never carried them, and adding megabytes of base64 to it would be a regression
    rather than a feature.
    """
    if format not in FORMATS:
        raise HTTPException(status_code=400,
                            detail=f"format must be one of {', '.join(FORMATS)}")
    # Before the case is read or a single tag is written: an unauthorised caller must be told
    # "not permitted", not handed a partly-built document.
    require(principal, Action.REPORT_GENERATE)

    with deps.case_file() as repos:
        # The actor goes in so the websites are re-checked before the document is written --
        # `refresh_liveness` decides whether that is allowed and which hosts are worth it.
        case = build_case(repos, channel_id, with_images=format != "json", actor=principal)

        if format == "json":
            # `default=str` and these exact arguments, because the console's JSON download
            # uses them: a case file carries datetimes, and two serialisers would produce two
            # files that an analyst diffing them would see disagree about every timestamp.
            body = json.dumps(case, indent=2, ensure_ascii=False, default=str)
            return Response(
                content=body, media_type="application/json",
                headers=_attachment(
                    channel_report.report_filename(case, extension="json")))

        renderer = renderer_for(format)
        try:
            with deps.audit() as audit:
                body = channel_report.generate_channel_report(
                    principal, deps.RUN, case, renderer=renderer, audit=audit,
                    logos=letterhead())
        except ReportRenderError as exc:
            # 503, and the renderer's own words. The message names the remedy -- "install
            # Chrome, or set REPORT_CHROME" -- and says which exports still work; letting it
            # escape as a bare 500 threw all of that away and told the reader nothing.
            raise HTTPException(status_code=503, detail=str(exc))

    name = channel_report.report_filename(
        case, extension=getattr(renderer, "EXTENSION", format))
    return Response(content=body, media_type=getattr(renderer, "MIME", "application/pdf"),
                    headers=_attachment(name))


@router.get("/api/reports/formats")
async def formats(principal=Depends(security.actor)):
    """Which containers this machine can actually produce, and why not when it cannot.

    Asked before the button is drawn rather than after it is pressed. PDF needs a browser on
    the box and the deployment may not have one; a link that answers 503 on click is a worse
    answer than a control that says so up front.
    """
    require(principal, Action.REPORT_GENERATE)
    out = []
    for name in FORMATS:
        if name == "json":
            out.append({"format": name, "available": True, "why": None})
            continue
        renderer = renderer_for(name)
        available = bool(getattr(renderer, "available", True))
        out.append({
            "format": name,
            "available": available,
            "why": None if available else _WHY.get(name, "not available on this machine"),
        })
    return {"formats": out}


#: Said in one line here, in the words a person reading the screen needs. The renderer's own
#: message is longer and names the remedy; it is what the 503 carries.
_WHY = {"pdf": "no Chrome or Chromium on this machine"}


def renderer_for(format):
    """The container for this format. `html` is the report's own bytes, unrendered."""
    if format == "html":
        return _HtmlRenderer()
    if format == "docx":
        from crawler.adapters.docx_report import DocxRenderer
        return DocxRenderer()
    from crawler.adapters.reporting import ChromePdfRenderer
    return ChromePdfRenderer()


class _HtmlRenderer:
    """Hands back the report's HTML unchanged.

    A renderer rather than a special case in the handler, so the HTML travels the same path as
    the PDF and the DOCX -- through `generate_channel_report`, which is where the audit row and
    `FORMAT_VERSION` come from. A shortcut here would produce a document nothing recorded.
    """

    FORMAT = "html"
    EXTENSION = "html"
    MIME = "text/html; charset=utf-8"

    def render(self, document):
        return document.encode("utf-8")


def _attachment(filename):
    return {"Content-Disposition": f'attachment; filename="{filename}"'}


@router.get("/api/exports/channels.csv")
async def channels_csv(band: str = Query(None, max_length=16),
                       min_risk: int = Query(None, ge=0, le=100),
                       classifier: str = Query(None, max_length=64),
                       restricted: bool = False, targets_india: bool = False,
                       limit: int = Query(5000, ge=1, le=50000),
                       principal=Depends(security.actor)):
    """The channel roster as CSV, using the fourteen shared columns.

    One definition, in `application/exports.py`. A page with extra columns appends them *after*
    these and never between: analysts diff and concatenate these files, and a column inserted in
    the middle makes two exports that look comparable and are not.

    **`band` is the Dashboard's tabs, and it is not a score filter.** It resolves through
    `risk.select_band`, the same call the tab itself makes, so the file a person downloads
    holds exactly the rows they were looking at. Two of the bands cannot be expressed as a
    score range at all: `unassessed` is a statement about whether the channel could be *read*,
    and `banned` overlaps every band above the medium cutoff. Approximating either as
    `min_risk` would produce a file that looks right and is not.

    That is also why `band` refuses to combine with `min_risk`, `classifier` or `restricted`.
    The intersection would usually be empty and would read as a band with nothing in it, which
    is the one answer an export must never give by accident. `targets_india` does combine --
    it is the checkbox sitting beside the tabs, and it narrows a band rather than redefining
    one.
    """
    if band:
        conflicting = [name for name, value in
                       (("min_risk", min_risk), ("classifier", classifier),
                        ("restricted", restricted or None)) if value is not None]
        if conflicting:
            raise HTTPException(
                status_code=400,
                detail=f"band cannot be combined with {', '.join(conflicting)}. A band is "
                       f"resolved from the effective verdict and whether Telegram restricted "
                       f"the channel, so a score or classifier filter on top of it returns "
                       f"an intersection that reads as an empty band.")
        with deps.overview() as (channels, _graph, _iocs):
            rows = [risk_policy.applied(dict(r)) for r in channels.roster_with_links()]
        try:
            rows = risk_policy.select_band(rows, band, targets_india=targets_india)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        return Response(content=exports.channels_csv(rows[:limit]), media_type="text/csv",
                        headers=_attachment(f"channels-{band.strip().lower()}.csv"))

    with deps.channels() as repo:
        rows, _total = repo.page(limit=limit, offset=0, min_risk=min_risk,
                                 classifier=classifier, restricted_only=restricted,
                                 targets_india=targets_india)
    return Response(content=exports.channels_csv(rows), media_type="text/csv",
                    headers=_attachment("channels.csv"))


@router.get("/api/exports/iocs/{kind}.csv")
async def iocs_csv(kind: str, q: str = Query(None, max_length=200),
                   limit: int = Query(10000, ge=1, le=100000),
                   principal=Depends(security.actor)):
    """Every value of one identifier kind, with mention and distinct-channel counts.

    Under `/api/exports/` rather than beside the JSON at `/api/iocs/{kind}`, because
    `/api/iocs/wallets.csv` matches `{kind}` as the literal string `wallets.csv` -- so the JSON
    route answers first, reports an unknown kind, and the CSV is unreachable. Which one wins
    depends on the order the routers were mounted in, which is not something a URL should
    depend on.
    """
    import csv

    from crawler.adapters.persistence.postgres.ioc_rollup_repository import KINDS
    if kind not in KINDS:
        raise HTTPException(status_code=404,
                            detail=f"unknown kind; one of {', '.join(KINDS)}")
    with deps.iocs() as repo:
        rows, _total = repo.by_kind(kind, limit=limit, offset=0, search=q)

    buffer = io.StringIO()
    if rows:
        writer = csv.DictWriter(buffer, fieldnames=list(rows[0].keys()),
                                extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    return Response(content=buffer.getvalue(), media_type="text/csv",
                    headers=_attachment(f"{kind}.csv"))
