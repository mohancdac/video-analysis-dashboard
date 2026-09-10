"""The pull API OCR desktops talk to.

Transport and nothing else. Every decision — who may claim, how long a lease runs, what a
submission means — lives in `application/ocr_service.py` and `domain/policy/ocr_queue.py`, so
this module is request parsing, one call, and a JSON response. That split matters more here
than elsewhere in the app: this is the surface exposed to machines rather than to people, and
a rule implemented in a request handler is a rule that only applies to callers who came through
that handler.

    GET  /ocr/status                 queue counts; also the health check
    POST /ocr/claim   {"batch": 20}  lease a batch, returns the blobs to read
    GET  /ocr/blob/{sha256}          the bytes
    POST /ocr/result                 {"sha256": ..., "findings": [...]}
    POST /ocr/failed                 {"sha256": ..., "error": "..."}

Starlette rather than FastAPI because it is already a dependency, so this adds no new
package to a law-enforcement deployment. Five endpoints do not need a schema framework.

**Run it behind the existing nginx.** Bound to loopback, proxied under `/ocr/`, so it inherits
the TLS that is already terminated and Postgres stays unreachable from the network. Worker
tokens cross the wire on every claim; over plain HTTP they would be readable by anyone on the
segment, which is the same argument that put the console behind TLS.
"""

import json
import os
from datetime import datetime

from starlette.applications import Starlette
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from crawler.adapters.persistence.postgres.connection import registry_connection
from crawler.adapters.persistence.postgres.media.ocr_queue_repository import (
    OcrQueueRepository,
    OcrWorkerRepository,
)
from crawler.adapters.storage.filesystem import FilesystemMediaStore
from crawler.application import ocr_service_use_case as ocr_service
from crawler.application.ocr_service_use_case import OcrAuthFailed
from crawler.domain.policy import media as media_policy

#: Bounded so a malformed or hostile body cannot be streamed into memory. A claim or a result
#: is a few hundred bytes; OCR text is capped by the policy well below this.
MAX_BODY_BYTES = 1 * 1024 * 1024


def _store():
    import config
    return FilesystemMediaStore(config.MEDIA_ROOT)


def _bearer(request):
    """The token from an Authorization header, or "".

    Header only. A token in a query string ends up in nginx's access log and in any proxy
    between here and the desktop, which for a credential that never expires is worse than it
    sounds.
    """
    header = request.headers.get("authorization") or ""
    prefix, _, value = header.partition(" ")
    if prefix.lower() != "bearer":
        return ""
    return value.strip()


async def _json_body(request):
    """Parsed JSON body, or {} — never an exception into the handler."""
    raw = await request.body()
    if not raw or len(raw) > MAX_BODY_BYTES:
        return {}
    try:
        parsed = json.loads(raw)
    except (ValueError, UnicodeDecodeError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _client_ip(request):
    """The desktop's address, through the proxy. Recorded, never used to authorise."""
    forwarded = request.headers.get("x-real-ip") or request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[-1].strip()
    return getattr(request.client, "host", None)


# --------------------------------------------------------------------------- endpoints
async def status(request):
    """Queue counts. Unauthenticated on purpose: it is also the health check, and it reveals
    nothing but how much work is outstanding."""
    with registry_connection() as conn:
        conn.autocommit = True
        return JSONResponse(ocr_service.queue_status(queue=OcrQueueRepository(conn)))


async def claim(request):
    body = await _json_body(request)
    with registry_connection() as conn:
        conn.autocommit = True
        workers = OcrWorkerRepository(conn)
        try:
            worker = ocr_service.authenticate_worker(_bearer(request), workers=workers)
        except OcrAuthFailed as exc:
            return JSONResponse({"error": str(exc)}, status_code=401)

        tasks = ocr_service.claim_batch(
            worker, body.get("batch"), queue=OcrQueueRepository(conn), workers=workers,
            now=datetime.now(), ip_address=_client_ip(request))
    return JSONResponse({"tasks": tasks, "count": len(tasks)})


async def blob(request):
    """The bytes for a hash.

    The path parameter is checked against the hash shape before it reaches the store, and the
    store checks again. Two checks because this is the one endpoint that turns a string from
    the network into a filesystem read.
    """
    sha256 = request.path_params.get("sha256", "")
    with registry_connection() as conn:
        conn.autocommit = True
        try:
            ocr_service.authenticate_worker(_bearer(request),
                                            workers=OcrWorkerRepository(conn))
        except OcrAuthFailed as exc:
            return JSONResponse({"error": str(exc)}, status_code=401)

    if not _looks_like_hash(sha256):
        return JSONResponse({"error": "not a content hash"}, status_code=400)

    data = _store().get(sha256)
    if data is None:
        return JSONResponse({"error": "no such blob"}, status_code=404)
    return Response(data, media_type=media_policy.identify(data).mime)


async def result(request):
    body = await _json_body(request)
    sha256 = body.get("sha256") or ""
    if not _looks_like_hash(sha256):
        return JSONResponse({"error": "not a content hash"}, status_code=400)

    with registry_connection() as conn:
        conn.autocommit = True
        workers = OcrWorkerRepository(conn)
        try:
            worker = ocr_service.authenticate_worker(_bearer(request), workers=workers)
        except OcrAuthFailed as exc:
            return JSONResponse({"error": str(exc)}, status_code=401)

        accepted, detail = ocr_service.submit_result(
            worker, sha256, body.get("findings"), queue=OcrQueueRepository(conn),
            workers=workers, now=datetime.now(), engine=body.get("engine"))
    # 409, not an error: the work was done, it simply arrived after the lease lapsed and
    # another desktop owns the row. The client should drop it and claim again.
    return JSONResponse({"accepted": accepted, **detail},
                        status_code=200 if accepted else 409)


async def failed(request):
    body = await _json_body(request)
    sha256 = body.get("sha256") or ""
    if not _looks_like_hash(sha256):
        return JSONResponse({"error": "not a content hash"}, status_code=400)

    with registry_connection() as conn:
        conn.autocommit = True
        workers = OcrWorkerRepository(conn)
        try:
            worker = ocr_service.authenticate_worker(_bearer(request), workers=workers)
        except OcrAuthFailed as exc:
            return JSONResponse({"error": str(exc)}, status_code=401)

        accepted, next_state = ocr_service.report_failure(
            worker, sha256, body.get("error"), queue=OcrQueueRepository(conn),
            workers=workers, now=datetime.now())
    return JSONResponse({"accepted": accepted, "state": next_state})


def _looks_like_hash(value):
    return (isinstance(value, str) and len(value) == 64
            and all(c in "0123456789abcdef" for c in value))


app = Starlette(routes=[
    Route("/ocr/status", status, methods=["GET"]),
    Route("/ocr/claim", claim, methods=["POST"]),
    Route("/ocr/blob/{sha256}", blob, methods=["GET"]),
    Route("/ocr/result", result, methods=["POST"]),
    Route("/ocr/failed", failed, methods=["POST"]),
])


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host=os.getenv("OCR_API_HOST", "127.0.0.1"),
                port=int(os.getenv("OCR_API_PORT", "8600")))
