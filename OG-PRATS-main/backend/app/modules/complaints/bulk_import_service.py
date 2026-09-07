"""Bulk Investigation Target Import.

Lets an Admin upload a spreadsheet of dozens of targets (mixed Website /
Telegram / APK links) instead of creating each Work Item by hand. This is a
new, additive capability — it does not touch Report Intelligence, Complaint
Intelligence (`intelligence_search_service.py` is only ever called here,
never modified), or RBAC.

Pipeline: parse file -> auto-detect the URL column -> detect each URL's
platform -> resolve redirects concurrently -> group by final destination ->
(at commit time) create one Work Item per group.
"""

from __future__ import annotations

import csv
import io
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field

import httpx

from app.modules.complaints.intelligence_search_service import normalize_target

# --------------------------------------------------------------------- #
# File parsing
# --------------------------------------------------------------------- #

MAX_ROWS = 1000  # sanity guard against pathological uploads


class BulkImportError(Exception):
    """Raised for any problem parsing the uploaded file — never a 500."""


def read_rows(filename: str, content: bytes) -> list[dict[str, str]]:
    """Read an uploaded .csv / .xlsx / .xls file into a list of row-dicts."""

    ext = (filename.rsplit(".", 1)[-1] if "." in filename else "").lower()

    if ext == "csv":
        text = content.decode("utf-8-sig", errors="replace")
        reader = csv.DictReader(io.StringIO(text))
        rows = [dict(row) for row in reader]
    elif ext == "xlsx":
        rows = _read_xlsx(content)
    elif ext == "xls":
        rows = _read_xls(content)
    else:
        raise BulkImportError("Unsupported file type. Please upload a .csv, .xlsx, or .xls file.")

    if not rows:
        raise BulkImportError("The file appears to be empty (no data rows found).")
    if len(rows) > MAX_ROWS:
        raise BulkImportError(f"Too many rows ({len(rows)}). This import supports up to {MAX_ROWS} rows at a time.")
    return rows


def _read_xlsx(content: bytes) -> list[dict[str, str]]:
    from openpyxl import load_workbook

    workbook = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    sheet = workbook.active
    rows_iter = sheet.iter_rows(values_only=True)
    try:
        header_row = next(rows_iter)
    except StopIteration:
        return []
    headers = [str(h).strip() if h is not None else f"column_{i}" for i, h in enumerate(header_row)]
    result = []
    for row in rows_iter:
        if row is None or all(cell is None for cell in row):
            continue
        result.append({headers[i]: ("" if cell is None else str(cell)) for i, cell in enumerate(row) if i < len(headers)})
    return result


def _read_xls(content: bytes) -> list[dict[str, str]]:
    import xlrd

    book = xlrd.open_workbook(file_contents=content)
    sheet = book.sheet_by_index(0)
    if sheet.nrows == 0:
        return []
    headers = [str(sheet.cell_value(0, c)).strip() or f"column_{c}" for c in range(sheet.ncols)]
    result = []
    for r in range(1, sheet.nrows):
        row = {headers[c]: str(sheet.cell_value(r, c)) for c in range(sheet.ncols)}
        if any(v.strip() for v in row.values()):
            result.append(row)
    return result


# --------------------------------------------------------------------- #
# URL column auto-detection (no fixed column name required)
# --------------------------------------------------------------------- #

_URL_COLUMN_NAME_HINTS = ("link", "url", "website", "telegram", "apk", "domain", "target")
_URL_LIKE_RE = re.compile(r"(https?://|t\.me/|telegram\.me/|www\.|\.[a-z]{2,}(/|$))", re.IGNORECASE)


def is_valid_target_value(value: str) -> bool:
    """A non-empty cell counts as 'invalid' if it doesn't look like a target
    at all (no domain-like shape, no t.me/telegram pattern)."""

    return bool(_URL_LIKE_RE.search(value.strip()))


def extract_targets(rows: list[dict[str, str]], url_column: str) -> tuple[list[str], list[dict[str, str]]]:
    """Split the detected column's values into (valid_urls, invalid_rows).

    Blank cells are silently skipped (not counted as invalid — just no data
    in that row). A non-empty cell that doesn't look like a target at all
    is reported as an invalid row instead of silently dropped or crashing
    the import.
    """

    valid: list[str] = []
    invalid: list[dict[str, str]] = []
    seen: set[str] = set()
    for row in rows:
        value = str(row.get(url_column, "") or "").strip()
        if not value:
            continue
        if not is_valid_target_value(value):
            invalid.append({"value": value, "reason": "Does not look like a website, Telegram, or app link."})
            continue
        if value not in seen:
            seen.add(value)
            valid.append(value)
    return valid, invalid


def detect_url_column(rows: list[dict[str, str]]) -> str:
    """Pick the column most likely to contain target URLs.

    Prefers a header name matching common hints; falls back to whichever
    column has the highest fraction of URL-shaped values.
    """

    if not rows:
        raise BulkImportError("No rows to inspect.")
    columns = list(rows[0].keys())

    for hint in _URL_COLUMN_NAME_HINTS:
        for col in columns:
            if hint in col.strip().lower():
                return col

    best_col, best_score = None, 0.0
    for col in columns:
        values = [str(row.get(col, "")).strip() for row in rows]
        non_empty = [v for v in values if v]
        if not non_empty:
            continue
        url_like = sum(1 for v in non_empty if _URL_LIKE_RE.search(v))
        score = url_like / len(non_empty)
        if score > best_score:
            best_col, best_score = col, score

    if best_col is None or best_score == 0:
        raise BulkImportError(
            "Couldn't find a column containing URLs. Expected a header like "
            "'Link', 'URL', 'Website', 'Telegram', 'APK', 'Domain', or 'Target'."
        )
    return best_col


# --------------------------------------------------------------------- #
# Platform detection
# --------------------------------------------------------------------- #

def detect_platform(url: str) -> str:
    u = url.lower()
    if "t.me/" in u or "telegram.me/" in u or "telegram" in u:
        return "telegram"
    if u.endswith(".apk") or "apk" in u or "play.google.com" in u:
        return "android"
    if "apps.apple.com" in u or u.endswith(".ipa"):
        return "ios"
    return "website"


# --------------------------------------------------------------------- #
# Redirect resolution + website availability check
#
# Betting/gambling sites are frequently Cloudflare-fronted, reject HEAD
# requests, require JavaScript, or return a 403 to automated clients while
# working fine in a real browser. A single failed automated request is NOT
# strong evidence a site is actually down — so this never jumps straight to
# "confirmed offline." Only a genuine DNS resolution failure (the domain
# doesn't exist at all) counts as strong-enough evidence for that; every
# other uncertain case (403, challenge, timeout, TLS error, connection
# reset, or any other non-2xx/3xx result) is "needs manual verification" —
# an Analyst gets assigned to actually check it, which is the correct next
# step, not a guess.
#
# Telegram channels and APK/app-store links are NEVER checked (no download,
# no HTTP call) — only normalized and used to create the Work Item. Only
# "website" targets are actually reached over the network.
# --------------------------------------------------------------------- #

AVAILABILITY_REACHABLE = "reachable"
AVAILABILITY_NEEDS_MANUAL_VERIFICATION = "needs_manual_verification"
AVAILABILITY_CONFIRMED_OFFLINE = "confirmed_offline"
AVAILABILITY_NOT_CHECKED = "not_checked"  # Telegram / APK / iOS — by design, never checked

# Only a confirmed-offline website is excluded from automatic assignment —
# "needs manual verification" is exactly what assigning an Analyst achieves,
# so it stays eligible (never discarded, never silently skipped).
ELIGIBLE_FOR_AUTO_ASSIGN = {AVAILABILITY_REACHABLE, AVAILABILITY_NEEDS_MANUAL_VERIFICATION, AVAILABILITY_NOT_CHECKED}

# Strong evidence only: the domain itself doesn't resolve at all.
_DNS_ERROR_HINTS = (
    "name or service not known", "getaddrinfo failed", "nodename nor servname",
    "temporary failure in name resolution", "no address associated", "nxdomain",
)

_CLOUDFLARE_CHALLENGE_HINTS = (
    "checking your browser", "just a moment", "attention required", "cf-browser-verification",
    "cloudflare", "ddos protection by",
)


@dataclass
class ResolvedUrl:
    original_url: str
    final_url: str
    redirect_chain: list[str] = field(default_factory=list)
    availability: str = AVAILABILITY_REACHABLE


def _looks_like_challenge(response: httpx.Response) -> bool:
    """Cloudflare (or similar) challenge/anti-bot page, not a real outage."""

    server_header = (response.headers.get("server") or "").lower()
    is_cloudflare_fronted = "cloudflare" in server_header or "cf-ray" in response.headers
    if is_cloudflare_fronted and response.status_code in (403, 429, 503):
        return True
    try:
        sample = response.text[:2000].lower()
    except Exception:  # noqa: BLE001 - body may not be decodable text; that's fine, just skip the sniff
        return False
    return any(hint in sample for hint in _CLOUDFLARE_CHALLENGE_HINTS)


def _classify_response(response: httpx.Response) -> str:
    if response.status_code < 400:
        return AVAILABILITY_REACHABLE
    # Any 4xx/5xx — including a plain 403 — is uncertain, not proof of an
    # outage: plenty of working betting sites return 403 to automated
    # clients while loading fine in a real browser. Never classify this as
    # a hard failure from a single request.
    return AVAILABILITY_NEEDS_MANUAL_VERIFICATION


def _classify_exception(exc: Exception) -> str:
    if isinstance(exc, httpx.ConnectError):
        text = f"{exc}".lower()
        if any(hint in text for hint in _DNS_ERROR_HINTS):
            # The domain itself doesn't resolve — this is the "strong
            # evidence" case the spec calls out for Confirmed Offline.
            return AVAILABILITY_CONFIRMED_OFFLINE
        return AVAILABILITY_NEEDS_MANUAL_VERIFICATION  # connection refused/reset — could be transient/geo-blocked
    # Timeouts, TLS failures, redirect loops, and anything else uncertain —
    # never treated as strong-enough evidence for Confirmed Offline.
    return AVAILABILITY_NEEDS_MANUAL_VERIFICATION


def _resolve_one(url: str, *, timeout: float, platform: str) -> ResolvedUrl:
    if platform != "website":
        # Telegram / Android / iOS: normalize only, never reach the network.
        return ResolvedUrl(original_url=url, final_url=url, redirect_chain=[url], availability=AVAILABILITY_NOT_CHECKED)

    candidate = url if re.match(r"^https?://", url, re.IGNORECASE) else f"https://{url}"
    try:
        with httpx.Client(follow_redirects=True, timeout=timeout) as http_client:
            # GET, not HEAD — Cloudflare-fronted sites frequently reject HEAD
            # requests outright, which would otherwise look like a failure.
            response = http_client.get(candidate)
            chain = [str(r.url) for r in response.history]
            final_url = str(response.url)
            if not chain or chain[-1] != final_url:
                chain.append(final_url)

            availability = _classify_response(response)
            if availability == AVAILABILITY_REACHABLE and _looks_like_challenge(response):
                availability = AVAILABILITY_NEEDS_MANUAL_VERIFICATION

            return ResolvedUrl(original_url=url, final_url=final_url, redirect_chain=chain, availability=availability)
    except Exception as exc:  # noqa: BLE001 - classify, never crash the import
        return ResolvedUrl(
            original_url=url, final_url=url, redirect_chain=[url], availability=_classify_exception(exc)
        )


def resolve_many(
    urls: list[str], platform_by_url: dict[str, str], *, timeout: float = 4.0, max_workers: int = 10
) -> dict[str, ResolvedUrl]:
    """Resolve redirects for many URLs concurrently. Never raises — a failure
    just comes back as a classified availability status, and the target is
    still created (never discarded)."""

    results: dict[str, ResolvedUrl] = {}
    if not urls:
        return results
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = {
            executor.submit(_resolve_one, url, timeout=timeout, platform=platform_by_url.get(url, "website")): url
            for url in urls
        }
        for future in as_completed(futures):
            url = futures[future]
            results[url] = future.result()
    return results


# --------------------------------------------------------------------- #
# Grouping
# --------------------------------------------------------------------- #

# Priority when merging multiple resolutions into one group's overall
# availability: an actually-reachable result always wins; confirmed-offline
# only applies if every original URL in the group agreed it's offline.
_AVAILABILITY_PRIORITY = {
    AVAILABILITY_REACHABLE: 0,
    AVAILABILITY_NEEDS_MANUAL_VERIFICATION: 1,
    AVAILABILITY_NOT_CHECKED: 1,
    AVAILABILITY_CONFIRMED_OFFLINE: 2,
}


@dataclass
class ImportGroup:
    platform: str
    final_url: str
    normalized_key: str
    original_urls: list[str] = field(default_factory=list)
    redirect_chains: dict[str, list[str]] = field(default_factory=dict)
    availability: str = AVAILABILITY_REACHABLE


def group_by_final_destination(
    platform_by_url: dict[str, str], resolved: dict[str, ResolvedUrl]
) -> list[ImportGroup]:
    """Group original URLs whose redirects converge on the same final
    destination into one group each — a group always becomes ONE Work Item,
    never split across analysts. An uncertain/offline target is still
    created as its own group — it is never discarded."""

    groups: dict[tuple[str, str], ImportGroup] = {}
    for original_url, platform in platform_by_url.items():
        r = resolved.get(original_url)
        if r is None:
            continue
        key = normalize_target(platform, r.final_url) or r.final_url.strip().lower()
        group_key = (platform, key)
        group = groups.get(group_key)
        if group is None:
            group = ImportGroup(platform=platform, final_url=r.final_url, normalized_key=key, availability=r.availability)
            groups[group_key] = group
        group.original_urls.append(original_url)
        group.redirect_chains[original_url] = r.redirect_chain
        # Take the most optimistic availability among all original URLs that
        # converge on this one destination (reachable > needs-verification > offline).
        if _AVAILABILITY_PRIORITY[r.availability] < _AVAILABILITY_PRIORITY[group.availability]:
            group.availability = r.availability
    return list(groups.values())


