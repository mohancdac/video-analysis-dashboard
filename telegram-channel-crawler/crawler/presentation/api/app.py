"""The HTTP API sister projects and the console call.

Assembly only: the application object, the routers mounted on it, and the one exception
handler that must span all of them. **No route is defined here.** Handlers live in `routes/`,
one module per resource, because this file is the thing every stage adds to and a front door
that grows an endpoint per feature stops being readable at about the size of a page.

    routes/meta.py       health, stats
    routes/auth.py       login, password, logout, me
    routes/channels.py   the roster, one channel, its evidence, posts, media, network, peers,
                         the liveness recheck, and the analyst's verdict on it
    routes/corpus.py     one identifier kind, the reverse lookup, message and OCR search,
                         domain suppression, and the image / APK hash uploads
    routes/reports.py    the channel report, and the CSV exports -- bytes, not JSON
    routes/progress.py   where a task or a launch has got to; polled, not re-run
    routes/crawlers.py   which crawler account could take a job, and what would stop it
    routes/overview.py   the risk bands, the network graph, the backup watchlist
    routes/case.py       one channel's websites, promotions, cluster and stored images
    routes/control.py    what the crawl is doing, the queue, the tunables, the OCR desktops
    routes/complaints.py complaints filed from outside, and the reports they entitle
    routes/diagnostics.py this machine's own logs -- nginx, the journal -- admin only
    routes/research.py   the labelling study's gold set -- temporary, and self-contained

    spa.py               the built React console, served at / from this same process
    routes/seeds.py      adding a seed, launching an investigation
    routes/queue.py      cancel, release, stop, repoint, and the whole-queue sweeps
    routes/analysts.py   analyst accounts and sister-project credentials
    routes/operations.py workers, Telegram accounts, crawl tuning, whole-run re-score

    security.py          the bearer token to actor step, and the two rate limits
    responses.py         paging and timestamp rendering
    deps.py              the composition root: one connection per request

Transport and nothing else, the same rule `ocr_api.py` states: request parsing, one use-case
call, a response. A rule implemented in a handler is a rule that applies only to callers who
came through that handler, which is why every decision lives in `crawler/application/` and
`crawler/domain/policy/`.

**Everything that can be large is paged.** 366,533 URLs and 1,275,737 messages are not a
response body; a caller is given a slice and the total the filter matched, because twenty of
six hundred has to say it is twenty of six hundred.

**Two kinds of caller, one header.** A `tgc_` bearer token is a sister project; anything else
shaped like a token is an analyst holding a session opened at `/api/auth/login`. They differ in
what `require()` grants them -- an analyst holds eleven actions a service does not, and every
one of them writes or steers the crawl -- and in how the audit reads: a person gets an
`analyst_id`, a machine gets NULL and a `svc:` username. `deps.actor_for` is where the two
paths meet; nothing downstream of it needs to know which arrived.

Bind to loopback and proxy under /api/, so it inherits the TLS the console already
terminates. Bearer tokens cross the wire on every call.
"""

import uuid

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from crawler.adapters import request_context
from crawler.domain.policy.permissions import NotAuthorized
from crawler.presentation.api import spa
from crawler.presentation.api.routes import (
    analysts,
    auth,
    case,
    channels,
    complaints,
    control,
    corpus,
    crawlers,
    diagnostics,
    meta,
    overview,
    operations,
    progress,
    queue,
    reports,
    research,
    seeds,
)

app = FastAPI(
    title="Telegram channel crawler API",
    summary="Read access to the channel corpus for sister projects.",
    version="1.0",
    docs_url="/api/docs",
    openapi_url="/api/openapi.json",
)

# Mount order sets the order of the generated OpenAPI page, not the matching: every path here
# is distinct, so no router can shadow another's route.
app.include_router(meta.router)
app.include_router(auth.router)
app.include_router(channels.router)
app.include_router(corpus.router)
app.include_router(seeds.router)
app.include_router(queue.router)
app.include_router(analysts.router)
app.include_router(operations.router)
app.include_router(reports.router)
app.include_router(progress.router)
app.include_router(crawlers.router)
app.include_router(overview.router)
app.include_router(case.router)
app.include_router(control.router)
app.include_router(diagnostics.router)


@app.middleware("http")
async def name_the_request(request: Request, call_next):
    """Give every request an id, and hand it back in `X-Request-Id`.

    **The one thing three logs cannot be tied together without.** nginx records the line, the
    journal records the traceback, `registry.audit_log` records what was written -- and until
    now nothing said those three were the same call. The id is echoed on the response so the
    caller can quote it, and read by the audit log from a ContextVar so no use case has to
    thread it through its signature.

    A caller's own `X-Request-Id` is honoured when it sends one, which is what lets the
    complaint-tracking tool's id and ours name the same exchange. It is bounded and stripped of
    anything but plain text first: it lands in a log line and a header, and a caller must not be
    able to write a newline into either.
    """
    given = (request.headers.get("x-request-id") or "")[:64]
    clean = "".join(c for c in given if c.isalnum() or c in "-_") or uuid.uuid4().hex[:12]
    token = request_context.set_request_id(clean)
    try:
        response = await call_next(request)
    finally:
        # Reset, or a background task started by this request inherits its id and an audit row
        # written later is filed under a call that has already finished.
        request_context.reset(token)
    response.headers["X-Request-Id"] = clean
    return response
app.include_router(complaints.router)
# The labelling study. Contained deliberately: it reads `public` and writes only
# `research`, and removing this line plus `routes/research.py` removes it whole.
app.include_router(research.router)


# Last, after every router: the console's catch-all must never shadow an endpoint.
spa.mount(app)


@app.exception_handler(NotAuthorized)
async def _not_authorized(request: Request, exc: NotAuthorized):
    """A guard that fires inside a use case must not surface as a 500.

    Registered on the application rather than on a router: `require()` is called from every
    one of them, and a handler mounted per router would be four copies of one rule.
    """
    return JSONResponse(status_code=403, content={"detail": str(exc)})
