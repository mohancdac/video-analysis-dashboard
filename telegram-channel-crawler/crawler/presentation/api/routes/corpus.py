"""Questions asked of the whole corpus rather than of one channel.

The reverse lookup, the substring searches, and every value of one identifier kind.
"""

import hashlib

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field

from crawler.application import investigation_actions_use_case as investigation_actions, universal_search_use_case as universal_search
from crawler.application.investigation_actions_use_case import InvestigationActionError
from crawler.domain.policy import selectors
from crawler.application.lookup_selector_use_case import SelectorQueryError
from crawler.domain.policy.permissions import NotAuthorized
from crawler.presentation.api import deps, security
from crawler.presentation.api.responses import MAX_PAGE, iso, page
from crawler.presentation.api import wire

router = APIRouter(tags=["corpus"])


@router.get("/api/iocs/{kind}")
async def iocs(kind: str, q: str = Query(None, max_length=200),
               limit: int = Query(100, ge=1, le=MAX_PAGE),
               offset: int = Query(0, ge=0),
               principal=Depends(security.actor)):
    """Every value of one identifier kind, with mention and distinct-channel counts."""
    from crawler.adapters.persistence.postgres.ioc_rollup_repository import KINDS
    if kind not in KINDS:
        raise HTTPException(status_code=404,
                            detail=f"unknown kind; one of {', '.join(KINDS)}")
    with deps.iocs() as repo:
        rows, total = repo.by_kind(kind, limit=limit, offset=offset, search=q)
    return page(rows, total, limit, offset)



@router.get("/api/messages/search")
async def message_search(q: str = Query(min_length=2, max_length=200),
                         limit: int = Query(100, ge=1, le=MAX_PAGE),
                         principal=Depends(security.actor)):
    """Substring search over stored message text. A sequential scan — measured ~0.9s."""
    with deps.sightings() as repo:
        rows, total = repo.for_text(q, limit=limit)
    return {"query": q, "total": total, "limit": limit,
            "items": [{**r, "message_date": iso(r.get("message_date"))} for r in rows]}


@router.get("/api/images/search")
async def image_search(q: str = Query(min_length=2, max_length=200),
                       limit: int = Query(100, ge=1, le=MAX_PAGE),
                       principal=Depends(security.actor)):
    """Substring search over OCR text.

    OCR is **derived, not evidence**: it is machine-read. The sha256 comes with every hit so
    the original image can be pulled and checked.
    """
    with deps.sightings() as repo:
        rows, total = repo.images_with_text(q, limit=limit)
        with_text, stored = repo.ocr_coverage()
    return {"query": q, "total": total, "limit": limit,
            "note": f"machine-read text from {with_text} of {stored} stored images",
            "items": [{**r, "message_date": iso(r.get("message_date"))} for r in rows]}


@router.get("/api/search")
async def search(q: str = Query(min_length=1, max_length=500),
                 kind: str = Query(None, max_length=32),
                 include_subdomains: bool = True,
                 include_message_text: bool = False,
                 full: bool = False,
                 principal=Depends(security.actor)):
    """The reverse lookup: every selector kind at once, with the tier each match came from.

    `full=true` returns the complete result — every section, including the empty ones and the
    ones that were not searched. That is not verbosity: a search that looked across nine kinds
    and found nothing in seven is a finding, and a body listing only the hits cannot be told
    apart from one where those kinds were never searched. It is also what the UI needs, which
    is how the flat form was found to be too thin to serve a page.
    """
    try:
        with deps.search() as (index, sightings, audit):
            found = universal_search.search(
                principal, deps.RUN, q, index=index, sightings=sightings, kind=kind,
                include_subdomains=include_subdomains,
                include_message_text=include_message_text, audit=audit)
    except SelectorQueryError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except NotAuthorized as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    if full:
        return wire.search_to_json(found)
    return {
        "query": found.raw,
        "readings": [{"kind": g.kind, "value": g.value} for g in found.readings],
        # The tier is part of the finding, not decoration: exact > subdomain > contains >
        # message_text, and one of these gets quoted in a report.
        "matches": [dict(m) for m in found.matches],
        "channels": [wire.channel_to_json(c) for c in found.channels],
        "shared": [dict(s) for s in found.shared],
        "notes": list(found.notes),
        "searched": found.searched,
    }


# --------------------------------------------------------------------------- writes


class DomainList(BaseModel):
    """Domains to suppress or restore, and why."""

    domains: list[str] = Field(min_length=1, max_length=500)
    reason: str = Field(default="", max_length=2000)


@router.post("/api/domains/suppress")
async def suppress(body: DomainList, principal=Depends(security.actor)):
    """Stop a domain counting toward scoring, for everyone.

    **Admin-only, and not a personal view filter even though it looks like one.** Suppressing
    a domain changes scoring for every analyst and every future classification, which is why
    `DOMAIN_SUPPRESS` is withheld from the analyst set while the rest of the investigation
    actions are granted.
    """
    try:
        with deps.investigation() as (repo, audit):
            count = investigation_actions.suppress_domains(
                principal, deps.RUN, body.domains, body.reason, investigation=repo, audit=audit)
    except InvestigationActionError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"suppressed": count}


@router.post("/api/domains/unsuppress")
async def unsuppress(body: DomainList, principal=Depends(security.actor)):
    """Let a domain count toward scoring again."""
    try:
        with deps.investigation() as (repo, audit):
            count = investigation_actions.unsuppress_domains(
                principal, deps.RUN, body.domains, investigation=repo, audit=audit)
    except InvestigationActionError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"restored": count}


# ------------------------------------------------------------------------------ uploads
#: A file is read into memory to be hashed, so the cap is what stops one request costing the
#: whole process. Generous next to `ocr_api.MAX_BODY_BYTES` (1MB) because an APK is genuinely
#: tens of megabytes, and refusing a real one would make the endpoint useless.
MAX_UPLOAD_BYTES = 64 * 1024 * 1024


async def _digest(upload):
    """The SHA-256 of an uploaded file, read in chunks and capped.

    **The file is hashed and discarded.** Nothing is stored, unpacked or executed -- an APK in
    particular is never opened, only measured. Chunked rather than `await upload.read()` so a
    caller cannot make the process hold a gigabyte before the size check runs.
    """
    digest, seen = hashlib.sha256(), 0
    while chunk := await upload.read(1024 * 1024):
        seen += len(chunk)
        if seen > MAX_UPLOAD_BYTES:
            raise HTTPException(
                status_code=413,
                detail=f"file is larger than {MAX_UPLOAD_BYTES // (1024 * 1024)}MB")
        digest.update(chunk)
    if not seen:
        raise HTTPException(status_code=400, detail="the uploaded file is empty")
    return digest.hexdigest(), seen


async def _search_by_hash(principal, upload, kind, note):
    """Hash the upload and look the digest up as a selector of `kind`."""
    digest, size = await _digest(upload)
    with deps.search() as (index, sightings, audit):
        found = universal_search.search(principal, deps.RUN, digest, index=index,
                                        sightings=sightings, kind=kind, audit=audit)
    body = wire.search_to_json(found)
    body["sha256"] = digest
    body["bytes"] = size
    body["note"] = note
    return body


#: Both searches match the **exact file**, and both say so. A re-encoded, cropped or
#: watermarked copy of the same creative hashes differently, so "no match" means this exact
#: file is not in the corpus -- never that the picture has never been posted. Stated in the
#: response rather than left to the client, because an absence nobody can read is worse than
#: no answer: these operators rebuild APKs per affiliate with the referral code baked in, so
#: two affiliates of one operator ship the same app under different hashes by design.
_IMAGE_NOTE = ("Matches the exact file. A re-encoded, cropped or watermarked copy of the same "
               "creative hashes differently and will not be found, so no match means this "
               "exact file is not in the corpus, not that the picture has never been posted.")
_APK_NOTE = ("Matches the exact file. These operators rebuild per affiliate with the referral "
             "code baked in, so the same app from a different affiliate hashes differently: "
             "no match means this exact build is not in the corpus, not that the app was "
             "never promoted.")


@router.post("/api/search/image")
async def search_image(file: UploadFile = File(...), principal=Depends(security.actor)):
    """Which channels posted this exact image. The file is hashed and discarded."""
    return await _search_by_hash(principal, file, selectors.IMAGE_SHA256, _IMAGE_NOTE)


@router.post("/api/search/apk")
async def search_apk(file: UploadFile = File(...), principal=Depends(security.actor)):
    """Which channels handed out this exact APK. The file is hashed and never opened."""
    return await _search_by_hash(principal, file, selectors.APK_SHA256, _APK_NOTE)
