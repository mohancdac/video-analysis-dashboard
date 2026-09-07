"""Liveness, the corpus denominators every other answer is read against, and the vocabularies
a client builds a form out of."""

from fastapi import APIRouter, Depends, Request

from crawler.domain.policy import fetch_window
from crawler.domain.policy import progress as progress_policy
from crawler.domain.policy.crawl_limits import MAX_REFETCH_MESSAGES
from crawler.presentation.api import deps, reference, security

router = APIRouter(tags=["meta"])


@router.get("/api/health")
async def health():
#this is a liveness check.
    return {"status": "ok", "dataset": deps.RUN}




@router.get("/api/stats")
async def stats(principal=Depends(security.actor)):
    """How much of each thing the corpus holds.

    The denominators matter as much as the answers: "no wallet match against 27,831
    collected" is a statement about the query, and "no APK match against 0 collected" is a
    statement about the crawl. A caller cannot tell those apart without these numbers.
    """
    with deps.stats() as (crawl, index, sight):
        snapshot = crawl.snapshot()
        with_text, stored = sight.ocr_coverage()
        return {
            "dataset": deps.RUN,
            "channels": snapshot["channel_stats"],
            "risk": dict(snapshot["risk_dist"]),
            "entities": snapshot["entity_counts"],
            "selectors_by_kind": index.counts_by_kind(),
            "images": {"stored": stored, "with_readable_text": with_text},
        }


@router.get("/api/fetch-options")
async def fetch_options(principal=Depends(security.actor)):
    """The vocabularies a fetch screen is built from: the narrowing options, and the stages.

    Served rather than copied into the client: a second list in another language drifts, and
    the form keeps offering a filter the worker stopped honouring. `max_messages` caps a
    **numbered** pass only -- `everything` has no ceiling, which is why it is its own flag.
    """
    return {
        "media": [{"value": k, "label": fetch_window.MEDIA_LABEL[k]}
                  for k in fetch_window.MEDIA_KINDS],
        "content": [{"value": k, "label": fetch_window.CONTENT_LABEL[k]}
                    for k in fetch_window.CONTENT_KINDS],
        "search_max": fetch_window.SEARCH_MAX,
        "max_messages": MAX_REFETCH_MESSAGES,
        "max_message_id": fetch_window.MAX_MESSAGE_ID,
        # The presets the console offers. Here so the two consoles cannot drift apart on what
        # a "quick depth" is while a report compares fetches from both.
        "presets": [200, 500, 1000, 3000],
        # In order. A client draws the rail from this and lights `stage_index`; inventing the
        # list would let a stage the worker reports go undrawn.
        "stages": [{"value": s, "label": progress_policy.STAGE_LABEL[s]}
                   for s in progress_policy.STAGES],
    }


@router.get("/api/reference")
async def api_reference(request: Request, principal=Depends(security.actor)):
    """Every endpoint, what it takes, and which principal may call it.

    Behind a credential, unlike the generated `/api/docs`. The schema names every
    administrative write this deployment offers, and a caller who cannot authenticate has no
    business reading the shape of them.

    Served to analysts as well as to services: the people who answer a sister project's
    integration questions are the ones sitting in the console.
    """
    return reference.build(request.app)
