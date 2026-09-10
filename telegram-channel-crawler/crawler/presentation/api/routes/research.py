"""The labelling study's endpoints. Contained, and removable whole.

Everything here reads `public` and writes `research`. No route in this module queues crawl
work, spends Telegram budget, or touches a column the frontier reads — see
`research/schema.py` for why that separation is the important decision in the experiment.
"""

from fastapi import APIRouter, Body, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from crawler.application import channel_labelling_use_case as channel_labelling
from crawler.application.channel_labelling_use_case import CohortExists
from crawler.domain.policy import labelling
from crawler.presentation.api import deps, security
from crawler.presentation.api.responses import iso

router = APIRouter(tags=["research"])


class Verdict(BaseModel):
    """One analyst's judgement of one channel, and where they stopped reading."""

    channel_id: int
    verdict: str = Field(max_length=16)
    #: How long the card was open. Optional, and never trusted for anything but reporting the
    #: distribution — a browser tab left open overnight would otherwise read as deep thought.
    seconds: float | None = None
    protocol: str = Field(default=labelling.PROGRESSIVE, max_length=16)
    #: The budget the reader was standing on. `messages_seen` is what the channel could
    #: actually supply there; they differ whenever it ran out, and the analysis needs both.
    rung: int | None = None
    messages_seen: int | None = None
    words_seen: int | None = None


@router.get("/api/research/labelling/next")
async def next_card(protocol: str = Query(labelling.PROGRESSIVE, max_length=16),
                    principal=Depends(security.actor)):
    """The next channel to judge, opened at the first rung, with no machine verdict on it.

    Every analyst walks the same cohort in the same order. There is no queue to split and
    nothing is handed out exclusively: the study wants each of them to judge every channel.
    """
    if protocol not in labelling.PROTOCOLS:
        raise HTTPException(status_code=400,
                            detail=f"protocol must be one of {', '.join(labelling.PROTOCOLS)}")
    with deps.label_study() as study:
        card = channel_labelling.next_card(principal, study=study, protocol=protocol)
    if card is None:
        return {"done": True, "card": None}
    return {"done": False, "card": _card_json(card)}


def _card_json(card):
    """One rendering, used by both the queue and the review walk.

    Two copies would drift, and the half that would drift is the redaction — a review card
    quietly carrying `risk_score` would corrupt exactly the judgements being revised.
    """
    channel = card["channel"]
    return {
        "channel_id": channel["channel_id"],
        "username": channel.get("username"),
        "title": channel.get("title"),
        "description": channel.get("description"),
        "member_count": channel.get("member_count"),
        "language": channel.get("language"),
        "is_broadcast": channel.get("is_broadcast"),
        "first_seen": iso(channel.get("first_seen")),
        "last_crawled": iso(channel.get("last_crawled")),
        # `.get`, not `[...]`: /posts serves more of a channel the caller already holds, so
        # it carries no queue position. Requiring one made stepping up a 500.
        "position": card.get("position"),
        "previous": card.get("previous"),
        "rung": card.get("rung"),
        "next_rung": card.get("next_rung"),
        "counts": {
            "messages": card["counts"]["total"],
            "with_text": card["counts"]["with_text"],
            "words": int(card["counts"]["words"] or 0),
        },
        "posts": [
            {"message_id": p["message_id"], "at": iso(p["message_date"]),
             "text": p["raw_text"] or "", "has_media": bool(p["has_media"])}
            for p in card["posts"]
        ],
    }


@router.get("/api/research/labelling/review")
async def review_card(after: int = Query(-1, ge=-1, le=100000),
                      principal=Depends(security.actor)):
    """A channel this analyst already judged, so they can change their mind about it.

    `after` is a cohort position, walked forwards by the client. A cursor rather than a page
    number because the set being walked is the caller's own labels, which they are editing as
    they go.
    """
    with deps.label_study() as study:
        card = channel_labelling.review_card(principal, study=study, after_position=after)
    if card is None:
        return {"done": True, "card": None}
    return {"done": False, "card": _card_json(card)}


@router.get("/api/research/labelling/posts")
async def posts(channel_id: int = Query(...), rung: int = Query(...),
                principal=Depends(security.actor)):
    """More of one channel, to the next rung — the reader asked to see further.

    Deliberately not a re-serve of the card: stepping up must not be able to change which
    channel is on screen.
    """
    with deps.label_study() as study:
        try:
            card = channel_labelling.posts_at(
                principal, study=study, channel_id=channel_id, rung=rung)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
    if card is None:
        raise HTTPException(status_code=404, detail="no such channel in the cohort")
    return {"card": _card_json(card)}


@router.post("/api/research/labelling/verdict")
async def record(body: Verdict, principal=Depends(security.actor)):
    """Store a verdict and release the claim. A second press on the same channel corrects it."""
    with deps.label_study() as study:
        try:
            channel_labelling.record_label(
                principal, study=study, channel_id=body.channel_id,
                verdict=body.verdict, seconds=body.seconds, protocol=body.protocol,
                rung=body.rung, messages_seen=body.messages_seen,
                words_seen=body.words_seen)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        return {"ok": True,
                "progress": _progress_json(channel_labelling.progress(
                    principal, study=study, protocol=body.protocol))}


@router.post("/api/research/labelling/undo")
async def undo(principal=Depends(security.actor)):
    """Take back this analyst's most recent verdict. Only ever their own."""
    with deps.label_study() as study:
        removed = channel_labelling.undo_label(principal, study=study)
        return {"undone": dict(removed) if removed else None,
                "progress": _progress_json(channel_labelling.progress(principal, study=study))}


@router.get("/api/research/labelling/progress")
async def progress(principal=Depends(security.actor)):
    """Cohort size, how many are judged, each labeller's tally, the disagreement count — and
    the criterion every labeller is answering against.

    **The criterion is served from `domain/policy/labelling`, never written into the page.**
    Several people answer this question independently, and a screen carrying its own copy of
    the wording is a second definition of the study's central variable. The first pass over
    this cohort was made against an unwritten criterion and produced 46 labels that contradict
    the one now stated; that is the failure this indirection exists to prevent repeating.
    """
    with deps.label_study() as study:
        return _progress_json(channel_labelling.progress(principal, study=study))


def _progress_json(answer):
    """Progress plus the rules the page renders, in one shape.

    One function because the page reads progress from two places -- the poll and the reply to
    a verdict -- and a reply missing the rungs left the reveal control with nothing to step
    through the moment a verdict landed.
    """
    answer = dict(answer)
    answer["criterion"] = labelling.CRITERION
    answer["not_money_gaming"] = list(labelling.NOT_MONEY_GAMING)
    answer["language_note"] = labelling.LANGUAGE_IS_NOT_THE_QUESTION
    answer["rungs"] = list(labelling.REVEAL_RUNGS)
    answer["min_rung_for_no"] = labelling.MIN_RUNG_FOR_NO
    return answer


@router.get("/api/research/labelling/assignments")
async def assignments(principal=Depends(security.actor)):
    """Who holds how many channels, and how far each of them has got."""
    with deps.label_study() as study:
        return {"assignments": channel_labelling.assignment_summary(principal, study=study)}


@router.post("/api/research/labelling/cohort")
async def build(total: int = Body(1000, embed=True, ge=50, le=5000),
                force: bool = Body(False, embed=True),
                principal=Depends(security.actor)):
    """Draw the sample. Admin-only, and refuses to redraw over existing labels."""
    with deps.label_study_admin() as (study, audit):
        try:
            tally = channel_labelling.build_cohort(
                principal, study=study, audit=audit, total=total, force=force)
        except CohortExists as exc:
            raise HTTPException(status_code=409, detail=str(exc))
    return {"ok": True, "strata": tally}
