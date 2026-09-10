"""The logs this machine keeps, for an admin diagnosing a failure.

Transport only. What may be read is `adapters/diagnostics.STREAMS`; who may read it is
`Action.VIEW_DIAGNOSTICS`, checked in the use case.

**No request or response bodies are logged anywhere, and none are served here.** They carry
bearer tokens, login codes, 2FA passwords and the evidence itself -- see
`docs/live-logs-plan.md` §3. What these panes show is metadata: who called what, what came
back, and what the machine said while doing it.
"""

from fastapi import APIRouter, Depends, HTTPException, Query

from crawler.adapters import diagnostics as logs
from crawler.application import diagnostics_use_case as uc
from crawler.application.diagnostics_use_case import UnknownStream
from crawler.presentation.api import security

router = APIRouter(tags=["diagnostics"])


@router.get("/api/diagnostics/streams")
async def streams(principal=Depends(security.actor)):
    """What can be followed, and which question each pane answers."""
    return {"streams": uc.streams(principal, logs=logs)}


@router.get("/api/diagnostics/{stream}/log")
async def stream_log(stream: str, offset: str = Query(None, max_length=256),
                     principal=Depends(security.actor)):
    """New output since `offset`. Omit it for the tail.

    `offset` is a string because the two kinds of log number themselves differently: a byte
    position for a file, an opaque cursor for a journal unit. A client sends back what it was
    given and never reads it, so one panel follows either.

    The four flags mean what they mean for a worker log: `rotated` (the file was replaced),
    `skipped` (more arrived than one poll may carry), `missing` (there is nothing to read --
    the unit has never run, or journalctl is not available).
    """
    try:
        answer = uc.tail(principal, stream=stream, offset=offset or None, logs=logs)
    except UnknownStream as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    return {"stream": stream, **answer}
