"""Telegram channel/group health checker.

IMPORTANT — READ BEFORE TRUSTING THIS IN PRODUCTION:

This is an INDEPENDENT implementation, not the other team member's existing
Telegram tool -- that script and its shared database were never provided
despite being requested. Per explicit instruction ("if you didn't find the
telegram script, think on your own and write"), this checks the PUBLIC
t.me/<name> web preview page instead of using the Telegram Bot API or
MTProto (Telethon/Pyrogram) -- deliberately, since the latter requires API
credentials, a phone-verified user session, and flood-wait handling that
were never available to set up here. The tradeoff: this can only observe
what an anonymous, logged-out visitor sees, which does not distinguish
"channel is fine, just doesn't allow public preview" from "channel does
not exist" -- both look the same to this method. See classify() for
exactly what is and is not distinguishable this way.

THIS COULD NOT BE TESTED AGAINST A LIVE t.me REQUEST -- t.me is not in
this environment's network allowlist. The HTML markers below (og:title,
tgme_page_title, tgme_action_button_new) are based on generally-documented
t.me preview-page structure, not a verified live response. Test this
against a handful of real channels (a known-live one, a known-deleted
one, a private-invite one) before relying on it.
"""

import re
import time
from concurrent.futures import ThreadPoolExecutor

import requests
from requests.exceptions import ConnectionError as ReqConnectionError, ReadTimeout

HEADERS = {
    "User-Agent": ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/125.0 Safari/537.36"),
    "Accept": "text/html,application/xhtml+xml",
    "Accept-Language": "en-US,en;q=0.9",
}

CONNECT_TIMEOUT = 5
READ_TIMEOUT = 8
TIMEOUT = (CONNECT_TIMEOUT, READ_TIMEOUT)
MAX_WORKERS = 8  # deliberately lower than the website checker's 12 -- a single
                 # host (t.me) receiving many concurrent requests is far more
                 # likely to rate-limit than many different websites are.

VERDICTS = ("live", "not_found", "unknown")

_TITLE_RE = re.compile(r'<meta property="og:title" content="([^"]*)"', re.I)
_PAGE_TITLE_RE = re.compile(r'<div class="tgme_page_title"[^>]*>\s*(?:<span[^>]*>)?\s*([^<]+)', re.I)
_ACTION_BUTTON_RE = re.compile(r'tgme_action_button_new', re.I)
_PREVIEW_UNAVAILABLE_RE = re.compile(r'tgme_page_(?:info_hidden|not_found)|If you have Telegram, you can contact', re.I)


def _extract_channel_name(url_or_handle: str) -> str | None:
    """'https://t.me/examplechannel' / 't.me/+AbCdEf' / '@examplechannel'
    -> 'examplechannel' / '+AbCdEf'. Returns None if nothing recognizable
    is found -- callers must not guess a channel name that isn't there."""

    value = (url_or_handle or "").strip()
    if not value:
        return None
    m = re.search(r"(?:t(?:elegram)?\.me/|^@)(\+?[A-Za-z0-9_]{3,})", value, re.I)
    return m.group(1) if m else None


def _classify(html: str) -> tuple[str, str]:
    """Classify a t.me preview page's HTML.

    'live': the page shows a genuine channel title -- something is really
    there, and it presents itself as a real channel/group.

    'not_found': the page shows no channel-specific title at all, or an
    explicit 'not found'/generic contact marker -- best available signal
    that the username does not resolve to anything, but this is NOT the
    same guarantee an authenticated API call would give (a private
    channel a logged-out visitor cannot preview would ALSO look like
    this -- see the module docstring).

    'unknown': the page structure did not match anything recognized --
    never silently reported as either of the above.
    """

    title_match = _TITLE_RE.search(html) or _PAGE_TITLE_RE.search(html)
    has_action_button = bool(_ACTION_BUTTON_RE.search(html))
    looks_unavailable = bool(_PREVIEW_UNAVAILABLE_RE.search(html))

    if title_match and has_action_button and not looks_unavailable:
        title = title_match.group(1).strip()
        return "live", f"Channel preview found: \"{title}\""
    if looks_unavailable or not title_match:
        return "not_found", "No channel preview available for this username"
    return "unknown", "Page structure not recognized"


def check(target: str) -> dict:
    """Probes one Telegram target. Always returns a dict; never raises.

    Keys: target, channel_name, verdict (live/not_found/unknown), detail,
    http_status, elapsed_ms.
    """

    base = {"target": target, "channel_name": None, "verdict": "unknown",
            "detail": "", "http_status": None, "elapsed_ms": None}

    channel_name = _extract_channel_name(target)
    if not channel_name:
        return {**base, "detail": "could not extract a Telegram username/invite code from this value"}

    if channel_name.startswith("+"):
        # An invite-link code, not a public username -- t.me's preview
        # page for these has a genuinely different structure ("You've
        # been invited...") that this checker does not attempt to parse
        # confidently. Reported honestly as unknown rather than guessed.
        return {**base, "channel_name": channel_name,
                "detail": "invite-link codes are not reliably checkable via the public preview page — manual verification required"}

    url = f"https://t.me/{channel_name}"
    started = time.monotonic()
    try:
        resp = requests.get(url, headers=HEADERS, timeout=TIMEOUT, allow_redirects=True)
    except ReadTimeout:
        return {**base, "channel_name": channel_name, "verdict": "unknown",
                "detail": f"no response within {READ_TIMEOUT}s"}
    except ReqConnectionError as exc:
        return {**base, "channel_name": channel_name, "verdict": "unknown",
                "detail": f"could not connect: {exc}"[:200]}
    except Exception as exc:  # noqa: BLE001 - never raise out of a health check
        return {**base, "channel_name": channel_name, "verdict": "unknown",
                "detail": f"{type(exc).__name__}: {exc}"[:200]}

    elapsed_ms = int((time.monotonic() - started) * 1000)

    if resp.status_code == 429:
        return {**base, "channel_name": channel_name, "http_status": 429, "elapsed_ms": elapsed_ms,
                "detail": "rate limited by t.me (HTTP 429) — back off before retrying this or any other Telegram check"}
    if resp.status_code >= 400:
        return {**base, "channel_name": channel_name, "verdict": "unknown", "http_status": resp.status_code,
                "elapsed_ms": elapsed_ms, "detail": f"HTTP {resp.status_code} — unexpected for a t.me preview page"}

    verdict, detail = _classify(resp.text)
    return {**base, "channel_name": channel_name, "verdict": verdict, "detail": detail,
            "http_status": resp.status_code, "elapsed_ms": elapsed_ms}


def check_many(targets, on_result=None) -> list[dict]:
    """Probes targets concurrently, at a deliberately lower concurrency
    than the website checker (see MAX_WORKERS). Calls
    on_result(done, total, result) as each lands."""

    targets = list(dict.fromkeys(t for t in targets if t))
    results = []
    if not targets:
        return results
    with ThreadPoolExecutor(max_workers=min(MAX_WORKERS, len(targets))) as pool:
        for done, res in enumerate(pool.map(check, targets), start=1):
            results.append(res)
            if on_result:
                on_result(done, len(targets), res)
    return results
