"""Client for the Telegram channel crawler API.

Deliberately a DIFFERENT shape from the web services. That API is
callback-based (it POSTs results to us); this one is poll-based:

    POST /api/complaints              -> 202, channels queued
    GET  /api/complaints/{number}     -> where each channel has got to
    GET  /api/complaints/{number}/channels/{channel_id}/report -> HTML

So there is no callback endpoint for Telegram and never will be; results
are fetched by asking. Trying to force it into the callback model would
mean waiting forever for a push that is not coming.

Their `complaint_number` is an INTEGER, ours are strings like "194-2026"
(and "62/2026"). Agreed with their team: drop the year and send the
leading number.
"""

from __future__ import annotations

import logging
import re
from typing import Any

import httpx

from app.core.config import get_settings

logger = logging.getLogger(__name__)

_LEADING_INT_RE = re.compile(r"^\s*(\d+)")


class TelegramCrawlerError(RuntimeError):
    """Raised when the crawler API can't be reached or refuses a request."""


def complaint_number_to_int(complaint_number: str) -> int | None:
    """"194-2026" -> 194, "62/2026" -> 62, "4417" -> 4417.

    Their API keys everything on this integer -- it is how results are
    fetched back -- so a complaint whose number has no leading digits
    cannot be submitted at all, and returns None rather than being
    silently sent under a wrong number that would strand its results.
    """

    match = _LEADING_INT_RE.match(complaint_number or "")
    return int(match.group(1)) if match else None


def _client() -> httpx.Client:
    settings = get_settings()
    headers = {}
    if settings.telegram_scraper_auth_token:
        headers["Authorization"] = f"Bearer {settings.telegram_scraper_auth_token}"
    # Their deployment serves a self-signed certificate. Verification is
    # configurable rather than simply switched off: on a government
    # network the right fix is to trust their CA
    # (CMS_TELEGRAM_SCRAPER_CA_BUNDLE), and disabling verification is the
    # fallback that has to be chosen deliberately, not the default.
    verify: Any = True
    if settings.telegram_scraper_ca_bundle:
        verify = str(settings.telegram_scraper_ca_bundle)
    elif not settings.telegram_scraper_verify_tls:
        verify = False
    return httpx.Client(
        base_url=str(settings.telegram_scraper_base_url or "").rstrip("/"),
        headers=headers, verify=verify,
        timeout=settings.external_service_timeout_seconds,
    )


def submit_complaint(complaint_number_int: int, channels: list[str], note: str | None = None) -> dict:
    """POST the complaint and its channels. Their API returns 202 -- queued,
    not done -- and filing the same number again ADDS channels to it
    rather than erroring, which is what makes re-dispatch safe."""

    payload: dict[str, Any] = {"complaint_number": complaint_number_int, "channels": channels}
    if note:
        payload["note"] = note

    with _client() as client:
        response = client.post("/api/complaints", json=payload)
    _raise_for_status(response)
    return response.json()


def fetch_complaint_state(complaint_number_int: int) -> dict:
    """Where every channel on this complaint has got to. This is the poll."""

    with _client() as client:
        response = client.get(f"/api/complaints/{complaint_number_int}")
    _raise_for_status(response)
    return response.json()


def fetch_channel_report(complaint_number_int: int, channel_id: str) -> str:
    """The channel report as HTML.

    Scoped to the complaint on their side: a 404 means this complaint
    doesn't name that channel, and a 409 means the channel hasn't been
    read yet -- deliberately not an empty report, since a document with
    every section blank can't be told apart from a channel investigated
    and found clean.
    """

    with _client() as client:
        response = client.get(f"/api/complaints/{complaint_number_int}/channels/{channel_id}/report")
    _raise_for_status(response)
    return response.text


def _raise_for_status(response: httpx.Response) -> None:
    if response.is_success:
        return
    detail = (response.text or "").strip()
    if len(detail) > 800:
        detail = detail[:800] + "…"
    raise TelegramCrawlerError(
        f"Telegram crawler returned {response.status_code} for {response.request.url}: {detail or '(empty body)'}"
    )
