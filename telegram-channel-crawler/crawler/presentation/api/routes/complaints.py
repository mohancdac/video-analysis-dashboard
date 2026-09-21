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
from datetime import date

from pydantic import BaseModel

from crawler.application import complaint_intake_use_case as complaint_intake
from crawler.application.complaint_intake_use_case import ComplaintError, NotNamed, NotReady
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

    **The id is theirs and cannot be invented here.** It names their dispatch attempt, and it
    is passed back on the callback when a filing carried one. It is not what a result is
    matched on -- their callback resolves that from the complaint number and the channel as
    filed -- so a target without one is reported on exactly like any other.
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
    #: adds the job id their dispatcher minted; the two mix freely in one list.
    channels: list[str | NamedChannel]
    note: str | None = None

    #: The date the complaint reached the office that filed it -- **theirs, not ours.**
    #: `ISO 8601`, `YYYY-MM-DD`. It is printed on the report as the date of complaint and is
    #: the fourth segment of the document identifier, so a filing that omits it produces a
    #: report identifier with that segment left out rather than a guessed date.
    #:
    #: Optional, because complaints filed before this existed carry none and a caller that
    #: only polls has no reason to send one.
    complaint_date: date | None = None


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
                complaint_date=body.complaint_date,
                complaints=complaints, seeds=seeds, registry=registry, audit=audit)
        except ComplaintError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    counts = {
        "accepted": sum(1 for t in targets if t["queued"]),
        "already_present": sum(1 for t in targets
                               if not t["queued"] and t["state"] != policy.REJECTED),
        "rejected": sum(1 for t in targets if t["state"] == policy.REJECTED),
    }
    return {"complaint_number": case["complaint_number"],
            "received_at": iso(case.get("received_at")),
            "submissions": case.get("submissions"),
            "counts": counts,
            "targets": [{"raw": t["raw"], "kind": t["kind"], "identifier": t["identifier"],
                         "channel_id": t["channel_id"], "state": t["state"],
                         "queued": t["queued"], "reason": t["reason"],
                         "job_id": t["job_id"]}
                        for t in targets]}


@router.get("/api/complaints")
async def register(limit: int = Query(200, ge=1, le=1000),
                   principal=Depends(security.actor)):
    """Every complaint, newest first, with how its channels are going. The work queue.

    `states` and `deliveries` are counts derived from the same reading every other caller
    uses, so the listing and a complaint's own page cannot disagree about what is finished.
    """
    with deps.complaint_console() as (complaints, deliveries, _audit):
        rows = complaint_intake.complaint_register(principal, complaints=complaints,
                                                   deliveries=deliveries, limit=limit)
    return {"complaints": [{**_case_json(r), "states": r.get("states") or {},
                            "deliveries": r.get("deliveries") or {}} for r in rows]}


@router.get("/api/complaints/{complaint_number}")
async def status(complaint_number: int, principal=Depends(security.actor)):
    """What the tool polls: every channel named, and where each has got to.

    `counts` by state as well as the list, so the tool can decide whether to poll again
    without walking it.
    """
    with deps.complaint_console() as (complaints, deliveries, _audit):
        answer = complaint_intake.complaint_status(
            principal, complaint_number=complaint_number, complaints=complaints,
            deliveries=deliveries)
    if answer is None:
        raise HTTPException(status_code=404, detail="no such complaint")
    return {**_case_json(answer["case"]),
            "counts": answer["counts"],
            "targets": [_target_json(t) for t in answer["targets"]]}


class Resend(BaseModel):
    """Which target to send again, or none of them meaning all.

    The channel exactly as it was filed, which is the key the outbox holds and the string
    their callback matches on. **Omitted means every settled target on the complaint** -- the
    one button an analyst presses after a crawl has added to several of its channels, rather
    than a row at a time.
    """

    channel: str | None = None


@router.post("/api/complaints/{complaint_number}/resend", status_code=202)
async def resend(complaint_number: int, body: Resend, principal=Depends(security.actor)):
    """Push a result again, with the report as it stands now. 202: the dispatcher sends it.

    A button that posted to their callback directly would be a second sender, with its own
    error handling and outside the advisory lock the timer runs under. This only moves the
    row back into the queue the dispatcher already drains -- and the dispatcher renders the
    document at the moment it sends, so what lands is the current case file and not a copy of
    whatever went the first time.

    404 when nothing was re-queued: either no delivery row exists for that target, or every
    row on the complaint is already on its way. Both mean there is nothing to send *again*.
    """
    with deps.complaint_console() as (_complaints, deliveries, audit):
        rows = complaint_intake.resend_result(
            principal, deps.RUN, complaint_number=complaint_number, channel=body.channel,
            complaints=_complaints, deliveries=deliveries, audit=audit)
    if not rows:
        raise HTTPException(
            status_code=404,
            detail=("nothing has been sent for that target yet" if body.channel
                    else "nothing on this complaint has been sent yet, or every result is "
                         "already queued to go"))
    if body.channel is not None:
        return {"complaint_number": complaint_number, "channel": body.channel,
                "attempts": rows[0].get("attempts"), "queued": True}
    return {"complaint_number": complaint_number, "queued": len(rows),
            "channels": [r["raw_text"] for r in rows]}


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
                # The actor rides along so an analyst opening this gets the websites
                # re-checked first, exactly as the console's own report does. Their tool
                # holds a service token and `refresh_liveness` refuses it, so a polled
                # report never makes this machine call out on its own.
                build_case=lambda: build_case(repos, channel_id, actor=principal),
                renderer=renderer if format != "html" else None, audit=audit,
                logos=reports.letterhead())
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
        # What we have told their tool about this target, and how that went. Present on every
        # row, `not_sent` included: a missing key reads as "no information" on a screen whose
        # job is to say whether the result got there.
        "delivery": row.get("delivery"),
        "delivery_attempts": row.get("delivery_attempts"),
        "delivery_error": row.get("delivery_error"),
        "delivery_status": row.get("delivery_status"),
        "delivered_at": iso(row.get("delivered_at")),
        "delivery_next_attempt_at": iso(row.get("delivery_next_attempt_at")),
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
