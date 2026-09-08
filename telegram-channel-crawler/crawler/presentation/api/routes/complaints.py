"""Complaints from the complaint-tracking tool, and the reports they entitle it to.

Their tool files a complaint number and the channels named in it, polls until each is worked,
and pulls a report per channel. Analysts read the same complaints in the console.

Transport only, the rule this whole package keeps: parse the request, call one use case,
render the answer. Every decision here -- what a complaint may contain, what state a target is
in, whether a report may be issued -- is in `domain/policy/complaints.py` and
`application/complaint_intake.py`, because a rule written in a handler applies only to callers
who arrived through that handler.
"""

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel

from crawler.application import complaint_intake
from crawler.application.complaint_intake import ComplaintError, NotNamed, NotReady
from crawler.domain.policy import complaints as policy
from crawler.presentation.api import deps, security
from crawler.presentation.api.responses import iso
from crawler.presentation.api.routes import reports
from crawler.presentation.api.routes.reports import build_case

router = APIRouter(tags=["complaints"])

#: What a complaint report may be asked for. A subset of the console's four, on purpose: `json`
#: is a case file rather than a document, and `pdf` needs a browser on the box that a headless
#: deployment may not have -- a container that answers 503 on a delivery is worse than one that
#: was never offered. `docx` is what a callback attaches and what their analysts annotate.
FORMATS = ("html", "docx")


class NamedChannel(BaseModel):
    """One channel a complaint names, with the job id their dispatcher minted for it.

    **The id is theirs and cannot be invented here.** Their callback resolves a job on it, so a
    target filed without one is crawled exactly like any other and can only ever be polled for
    -- the filing response says which, per target.
    """

    #: A public username, a `t.me` link, a join link or a bare channel id.
    target: str
    job_id: str | None = None


class Filing(BaseModel):
    """One complaint, and the channels it names.

    `complaint_number` is theirs. We record the number we were handed and never mint one --
    validating a format we invented would reject their real numbers the first time their
    sequence changed.

    **The shape only, and no limits.** The cap on channels, the note length and what counts as
    a complaint number are all in `domain/policy/complaints.py`, and stating them here as well
    would be two copies of one rule -- the failure this feature has already been bitten by
    once. It would also answer the wrong thing: pydantic refuses an over-long list with a
    schema error, where the use case says which limit was passed and that it exists because
    the resolve budget caps the entire crawl. The second is what the filing officer needs to
    read.
    """

    complaint_number: int
    #: Public usernames, `t.me` links, join links, or bare channel ids. Never a display title:
    #: `parse_target` refuses anything it cannot resolve, and that refusal is reported per
    #: target rather than failing the filing.
    #:
    #: **A plain string is still a whole filing.** It means "crawl this, I will ask you about
    #: it", which is what their poller does today and what the console sends. The object form
    #: adds the job id a push needs; the two mix freely in one list.
    channels: list[str | NamedChannel]
    note: str | None = None


@router.post("/api/complaints", status_code=202)
async def file_complaint(body: Filing, principal=Depends(security.actor)):
    """Record a complaint and queue the channels it names. 202, never 200.

    **"Okay" means recorded and queued, not done.** A 200 invites the tool to ask for a report
    immediately, receive nothing, and record that we hold nothing on the channel.

    Filing the same number again adds channels to it -- the normal way a complaint grows, not
    an error. A target already present comes back with its current state and is not queued
    again, except one whose resolve failed.

    **A channel we cannot parse is one `rejected` row, never a 400.** Refusing the whole filing
    because one line was malformed loses the nine that were right, and turns our parsing
    problem into their mystery.
    """
    with deps.complaint_intake() as (complaints, seeds, registry, audit):
        try:
            case, targets = complaint_intake.file_complaint(
                principal, deps.RUN, complaint_number=body.complaint_number,
                channels=body.channels, note=body.note,
                complaints=complaints, seeds=seeds, registry=registry, audit=audit)
        except ComplaintError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    counts = {
        "accepted": sum(1 for t in targets if t["queued"]),
        "already_present": sum(1 for t in targets
                               if not t["queued"] and t["state"] != policy.REJECTED),
        "rejected": sum(1 for t in targets if t["state"] == policy.REJECTED),
        # Filed with a job id, so a finished result can be pushed rather than polled for.
        "deliverable": sum(1 for t in targets if t["deliverable"]),
    }
    return {"complaint_number": case["complaint_number"],
            "received_at": iso(case.get("received_at")),
            "submissions": case.get("submissions"),
            "counts": counts,
            "targets": [{"raw": t["raw"], "kind": t["kind"], "identifier": t["identifier"],
                         "channel_id": t["channel_id"], "state": t["state"],
                         "queued": t["queued"], "reason": t["reason"],
                         "job_id": t["job_id"],
                         # Said per target and at filing time. A target we can never push a
                         # result for must not leave a job of theirs open waiting on one.
                         "deliverable": t["deliverable"],
                         "delivery_note": t["delivery_note"]}
                        for t in targets]}


@router.get("/api/complaints")
async def register(limit: int = Query(200, ge=1, le=1000),
                   principal=Depends(security.actor)):
    """Every complaint, newest first. The console's work queue reads this."""
    with deps.complaints() as complaints:
        rows = complaint_intake.complaint_register(principal, complaints=complaints,
                                                   limit=limit)
    return {"complaints": [_case_json(r) for r in rows]}


@router.get("/api/complaints/{complaint_number}")
async def status(complaint_number: int, principal=Depends(security.actor)):
    """What the tool polls: every channel named, and where each has got to.

    `counts` by state as well as the list, so the tool can decide whether to poll again
    without walking it.
    """
    with deps.complaints() as complaints:
        answer = complaint_intake.complaint_status(
            principal, complaint_number=complaint_number, complaints=complaints)
    if answer is None:
        raise HTTPException(status_code=404, detail="no such complaint")
    return {**_case_json(answer["case"]),
            "counts": answer["counts"],
            "targets": [_target_json(t) for t in answer["targets"]]}


@router.get("/api/complaints/{complaint_number}/channels/{channel_id}/report")
async def report(complaint_number: int, channel_id: int,
                 format: str = Query("html", max_length=8),
                 principal=Depends(security.actor)):
    """The channel report: HTML **inline** so it opens in a tab, or Word to keep.

    No `Content-Disposition` on the HTML. The console's report route sets `attachment`, which
    makes a browser save the file instead of rendering it; their backend fetches this with its
    own token and shows the HTML to their analysts, so saving it would be the wrong half. The
    Word file is the other case and is sent as an attachment: nothing renders a `.docx` in a
    tab, and it is the container their analysts annotate and file.

    **Both come from one HTML string**, through `build_report_html`, so the two cannot describe
    different facts and neither can drop a section the other carries.

    **404 when the complaint does not name the channel.** That scoping is the permission, not
    a lookup: it is what stops `COMPLAINT_READ` becoming a general report-generation
    credential, which is why `REPORT_GENERATE` itself stays withheld from services.

    **409 when the channel has not been read yet**, carrying the state it is in. Never an
    empty report -- a document with every section empty cannot be told apart from a channel
    investigated and found clean, and these get handed on.
    """
    if format not in FORMATS:
        raise HTTPException(status_code=400,
                            detail=f"format must be one of {', '.join(FORMATS)}")
    renderer = reports.renderer_for(format)

    with deps.complaint_report() as (complaints, repos, audit):
        try:
            body = complaint_intake.complaint_report(
                principal, deps.RUN, complaint_number=complaint_number,
                channel_id=channel_id, complaints=complaints,
                build_case=lambda: build_case(repos, channel_id),
                renderer=renderer if format != "html" else None, audit=audit)
        except NotNamed as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        except NotReady as exc:
            raise HTTPException(status_code=409,
                                detail={"state": exc.state, "message": str(exc)})

    if format == "html":
        return Response(content=body, media_type="text/html; charset=utf-8")
    return Response(
        content=body, media_type=renderer.MIME,
        headers={"Content-Disposition":
                 f'attachment; filename="complaint-{complaint_number}-channel-'
                 f'{channel_id}.{renderer.EXTENSION}"'})


def _case_json(case):
    """One complaint's own row. Shared by the register and the status response, so a console
    listing and a polled status cannot come to describe the same complaint differently."""
    return {"complaint_number": case["complaint_number"],
            "filed_by": case.get("filed_by"),
            "received_at": iso(case.get("received_at")),
            "last_added_at": iso(case.get("last_added_at")),
            "submissions": case.get("submissions"),
            "note": case.get("note"),
            "targets": case.get("targets")}


def _target_json(row):
    """One named channel: what was filed, what it resolved to, and the headline verdict.

    **`raw` travels beside `identifier`.** Their tool quotes its own string back at us, and an
    identifier we normalised wrongly is unrecoverable without the text as filed.
    """
    return {
        "raw": row["raw_text"],
        "kind": row.get("kind"),
        "identifier": row.get("identifier"),
        "channel_id": row.get("channel_id"),
        "state": row["state"],
        "report_available": row["report_available"],
        "job_id": row.get("job_id"),
        "deliverable": row["deliverable"],
        "delivery_note": row["delivery_note"],
        # An `unreachable` target the crawl set aside on its own judgement, which for a
        # complaint is a person's request quietly dropped. Flagged rather than reported as a
        # settled fact about the world -- see `policy.unreachable_needs_review`.
        "needs_review": row["needs_review"],
        "rejected_reason": row.get("rejected_reason"),
        "title": row.get("title"),
        "username": row.get("username"),
        "risk_score": row.get("risk_score"),
        "classifier_result": row.get("classifier_result"),
        "restricted": row.get("restricted"),
        "restriction_reason": row.get("restriction_reason"),
        "status_state": row.get("status_state"),
        "status_checked_at": iso(row.get("status_checked_at")),
        "messages": row.get("messages"),
        "member_count": row.get("member_count"),
        "last_crawled": iso(row.get("last_crawled")),
        "added_at": iso(row.get("added_at")),
    }
