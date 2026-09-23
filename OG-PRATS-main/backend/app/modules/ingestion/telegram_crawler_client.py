"""Client for the Telegram channel crawler API.

Poll-based: we submit channels, then poll for status and fetch each
channel's report ourselves -- the crawler never calls us back. Filing
the same complaint_number again is how status is checked (their API adds
already-queued channels as `already_present` rather than erroring), so
there is no separate status endpoint -- `submit_complaint` doubles as
the poll call.

Their `complaint_number` is an INTEGER, ours are strings like "194-2026"
(and "62/2026"). Agreed with their team: drop the year and send the
leading number.

Auth: every call sends `Authorization: Bearer <token>` from
CMS_TELEGRAM_SCRAPER_AUTH_TOKEN.
"""

from __future__ import annotations

import datetime as dt

import logging
import re
from typing import Any

import httpx

from app.core.config import get_settings

logger = logging.getLogger(__name__)

_LEADING_INT_RE = re.compile(r"^\s*(\d+)")

# Their cap. Enforced here so an oversized complaint fails fast and
# clearly, rather than as an opaque 400 from their side.
MAX_CHANNELS_PER_REQUEST = 50


class TelegramCrawlerError(RuntimeError):
    """Raised when the crawler API can't be reached or refuses a request."""

    def __init__(self, message: str, *, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code


class TelegramAuthError(TelegramCrawlerError):
    """401 -- no/expired token. Distinct so a poll loop can stop and flag
    this instead of silently retrying forever."""


class TelegramForbiddenError(TelegramCrawlerError):
    """403 -- token doesn't cover this action."""


class TelegramNotReadyError(TelegramCrawlerError):
    """404/409 on a report fetch -- the channel hasn't been processed (or
    doesn't exist) yet. The ONE case a poller should treat as "try again
    later" rather than a real failure."""


class TelegramValidationError(TelegramCrawlerError):
    """400 -- malformed filing: bad complaint number, >50 channels, or an
    unparseable target. The response body names which."""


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
        # Their nginx front-end 301-redirects (commonly http -> https).
        # Without this, httpx raises on the redirect instead of following
        # it, and every single request fails identically regardless of
        # the channels sent -- which is exactly what happened before this
        # was added.
        follow_redirects=True,
    )


#: The key the complaint's received date is sent under, as the Telegram
#: service's API contract names it. One constant, so a future rename is a
#: one-line change.
RECEIVED_DATE_FIELD = "complaint_date"


def format_received_date(value: dt.date | dt.datetime | None) -> str | None:
    """A complaint's received date in the Telegram service's wire format:
    ISO 8601 YYYY-MM-DD, zero-padded -- 10 Sep 2026 -> "2026-09-10",
    5 Sep 2026 -> "2026-09-05". This is the format in the service's own
    request example, so it is what the service parses.

    None when the complaint has no received date (the field is optional
    on a complaint). The caller then OMITS the key entirely rather than
    sending an empty string or a placeholder date the service would store
    as if it were real.
    """

    if value is None:
        return None
    if isinstance(value, dt.datetime):
        value = value.date()
    return value.strftime("%Y-%m-%d")


def submit_complaint(
    complaint_number_int: int, channels: list[str], note: str | None = None,
    *, received_date: dt.date | dt.datetime | None = None,
) -> dict:
    """POST the complaint and its channels. Their API returns 202 -- queued,
    not done -- and filing the same number again ADDS channels to it
    rather than erroring, which is also how this doubles as a status
    check: re-POST the same channels and read back their current `state`.

    `received_date` is the complaint's received date, sent as
    `complaint_date` in YYYY-MM-DD (see format_received_date).

    `channels` are sent as plain strings -- one of the three forms the
    service accepts. The object form ({"target": ..., "job_id": ...})
    carries a PER-CHANNEL job id, but OG-PRATS keys its Telegram jobs per
    COMPLAINT (tg-complaint-<n>) and matches the service's response back
    by channel URL, so there is no per-channel id to send. EVERY caller passes it -- the initial
    dispatch, the status poller's re-POST, and retry -- so a repeat
    submission never reaches the service without it.
    """

    if len(channels) > MAX_CHANNELS_PER_REQUEST:
        raise TelegramValidationError(
            f"{len(channels)} channels exceeds their {MAX_CHANNELS_PER_REQUEST}-per-request cap.",
            status_code=400,
        )

    payload: dict[str, Any] = {"complaint_number": complaint_number_int, "channels": channels}
    if note:
        payload["note"] = note
    formatted_date = format_received_date(received_date)
    if formatted_date is not None:
        payload[RECEIVED_DATE_FIELD] = formatted_date

    with _client() as client:
        response = client.post("/api/complaints", json=payload)
    _raise_for_status(response)
    return response.json()


def fetch_channel_report(complaint_number_int: int, channel_id: str, *, format: str = "html") -> str:
    """GET the report for one channel. Raises TelegramNotReadyError on
    404/409 -- the one case a poller should treat as "check again next
    cycle" rather than a real, loggable failure."""

    with _client() as client:
        response = client.get(
            f"/api/complaints/{complaint_number_int}/channels/{channel_id}/report",
            params={"format": format},
        )
    _raise_for_status(response)
    return response.text


def fetch_channel_evidence(channel_id: str) -> dict:
    """GET the Evidence API for one channel: {{baseUrl}}/api/channels/{channel_id}/evidence.

    A separate service from the crawler's own report/complaint endpoints,
    but reached through the same base client -- same base URL, same
    auth, same TLS trust and redirect handling.
    """

    with _client() as client:
        response = client.get(f"/api/channels/{channel_id}/evidence")
    _raise_for_status(response)
    return response.json()


def _raise_for_status(response: httpx.Response) -> None:
    if response.is_success:
        return
    detail = (response.text or "").strip()
    if len(detail) > 800:
        detail = detail[:800] + "…"
    message = f"Telegram crawler returned {response.status_code} for {response.request.url}: {detail or '(empty body)'}"

    if response.status_code == 401:
        raise TelegramAuthError(message, status_code=401)
    if response.status_code == 403:
        raise TelegramForbiddenError(message, status_code=403)
    if response.status_code in (404, 409):
        raise TelegramNotReadyError(message, status_code=response.status_code)
    if response.status_code == 400:
        raise TelegramValidationError(message, status_code=400)
    raise TelegramCrawlerError(message, status_code=response.status_code)