"""Free-text target extraction for the Historical Complaint Migration engine.

The source register does not have clean, structured URL columns — targets
show up as full URLs, bare domains inside filenames, @handles, or t.me
links buried in free-text remarks. This scans any text blob for every
plausible target rather than assuming one column format.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_URL_RE = re.compile(r"https?://[^\s,;\n'\"<>]+", re.IGNORECASE)
_TELEGRAM_LINK_RE = re.compile(r"(?:https?://)?(?:t(?:elegram)?\.me/)(\+?[A-Za-z0-9_]{3,})", re.IGNORECASE)
_AT_HANDLE_RE = re.compile(r"(?<![A-Za-z0-9_./])@([A-Za-z0-9_]{4,})")
_DOMAIN_RE = re.compile(
    r"\b((?:[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?\.)+[a-zA-Z]{2,24})\b"
)
_STRIP_EXTENSIONS_RE = re.compile(r"\.(pdf|docx?|xlsx?|jpe?g|png|zip)\b", re.IGNORECASE)
_LEADING_INDEX_PREFIX_RE = re.compile(r"^\s*\d+[-_]\d{4}[-_\s]*", re.IGNORECASE)

# Filename/text tokens that look domain-shaped but never denote a real target.
# 'https'/'http' appear here because text like "Link:i.https://site.com" makes
# the domain regex read "i.https" as a domain — the real URL is still captured
# separately by the URL pattern above.
_DOMAIN_FALSE_POSITIVE_SUFFIXES = {
    "pdf", "doc", "docx", "xlsx", "xls", "jpg", "jpeg", "png", "zip", "http", "https",
}
_DOMAIN_STOPLIST = {"t.me", "telegram.me", "www.t.me"}

# Document-reference abbreviations whose second part collides with a real
# ccTLD, so the domain regex would otherwise read them as domains:
# "S.No" -> the .no (Norway) TLD, "Sl.No", "Fig.in", etc.
_ABBREVIATION_STOPLIST = {
    "s.no", "sl.no", "sr.no", "sno.no", "no.no", "fig.in", "pg.in", "ref.no", "doc.no", "acc.no",
}


@dataclass(frozen=True, slots=True)
class ClassifiedTarget:
    indicator_type: str  # "website" | "telegram"
    raw_value: str
    role: str  # "primary" | "evidence" — evidence is never a Work Item, only kept for audit


# Known Telegram channels the source register lists as bare names with no
# URL/@ marker at all (see task spec §5) — these must still be recognized
# as Telegram targets. Matched case-insensitively.
KNOWN_TELEGRAM_CHANNEL_NAMES = frozenset(
    name.lower() for name in (
        "SacTrader", "Cricadda", "RahulsCricketPrediction", "TenStar", "WicketNotCricket",
        "TheRaghavCricket", "Betting", "CricketTrader", "IPLPrediction", "KalyanDPBoss",
        "BetCity", "LudoBetting", "ValueBets", "VivekBhai", "SureTips", "Raibetcom", "IPLBetting",
    )
)

# Domains that only ever wrap another URL (security/tracking scanners) —
# the real target lives in a query parameter, never the wrapper itself.
_TRACKING_WRAPPER_DOMAIN_HINTS = (
    "trendmicro.com", "clicktime", "safelinks.protection.outlook.com",
    "urldefense.", "proofpoint.com", "mimecast.com", "barracudanetworks.com",
)

# Document/reference storage — never an investigation target.
_DOCUMENT_DOMAIN_HINTS = ("drive.google.com", "docs.google.com", "forms.google.com")

# A Telegram evidence/post URL has a numeric path segment after the channel
# (t.me/channel/899, t.me/c/2573227107/11636) — already correctly reduced
# to just the channel/id by _TELEGRAM_LINK_RE's capture group, but flagged
# here as "evidence" (not "primary") so callers can keep or discard it
# without it ever becoming a second Work Item for the same channel.

_MARKDOWN_LINK_RE = re.compile(r"\[([^\]]*)\]\((https?://[^\s)]+)\)")

_TRACKING_URL_PARAM_RE = re.compile(r"[?&](?:url|u|target|dest|redirect)=([^&\s]+)", re.IGNORECASE)


def _unwrap_markdown(text: str) -> str:
    """[label](url) -> url — never store the Markdown wrapper as a target."""

    return _MARKDOWN_LINK_RE.sub(lambda m: m.group(2), text)


def _unwrap_tracking_url(url: str) -> str | None:
    """If `url` is a known tracking/security-scanner wrapper carrying the
    real target in a query parameter, return the decoded real target.
    Otherwise return None (not a wrapper)."""

    lowered = url.lower()
    if not any(hint in lowered for hint in _TRACKING_WRAPPER_DOMAIN_HINTS):
        return None
    match = _TRACKING_URL_PARAM_RE.search(url)
    if not match:
        return None
    from urllib.parse import unquote

    decoded = unquote(match.group(1))
    # Tracking systems sometimes double-encode (%3a%2f%2f -> :// after one
    # pass still shows as %3a%2f%2f) — decode twice defensively.
    if "%3a" in decoded.lower() or "%2f" in decoded.lower():
        decoded = unquote(decoded)
    return decoded or None


_TRACKING_WRAPPER_URL_RE = re.compile(r"https?://[^\s,;\n'\"<>]+", re.IGNORECASE)


_TELEGRAM_PRIMARY_SECTION_RE = re.compile(r"\b(channel|primary\s*target|target\s*channel)\s*:", re.IGNORECASE)
_TELEGRAM_OPERATOR_SECTION_RE = re.compile(
    r"\b(linked\s*account|operator|admin|owner|linked\s*to|contact)s?\s*:", re.IGNORECASE
)
_TELEGRAM_EVIDENCE_SECTION_RE = re.compile(r"\b(evidence|post|screenshot|proof)s?\s*:", re.IGNORECASE)


def _telegram_section_roles(text: str) -> dict[str, str]:
    """Scan the text line by line, tracking which labeled section we're in
    (Channel: / Linked accounts: / Evidence:) — the structure the source
    register's own complaint text actually uses — and return {handle:
    role} for every Telegram mention found. A handle with no section
    context at all defaults to "primary" (safer than silently dropping a
    channel that just wasn't under a labeled header)."""

    roles: dict[str, str] = {}
    current_role = "primary"

    for line in text.splitlines():
        if _TELEGRAM_PRIMARY_SECTION_RE.search(line):
            current_role = "primary"
        elif _TELEGRAM_OPERATOR_SECTION_RE.search(line):
            current_role = "operator"
        elif _TELEGRAM_EVIDENCE_SECTION_RE.search(line):
            current_role = "evidence"

        for hit in extract_from_text(line, "line"):
            if hit.indicator_type != "telegram":
                continue
            handle = hit.raw_value.rsplit("/", 1)[-1].lstrip("@").lower()
            # First role assigned to a handle wins — if it was ever named as
            # the primary channel anywhere, it stays primary even if it's
            # also referenced later under an evidence/operator heading.
            if handle not in roles or roles[handle] == "operator":
                roles[handle] = current_role

    return roles


def classify_targets_from_text(
    text: str | None, source_column: str, *, platform_hint: str | None = None
) -> list[ClassifiedTarget]:
    """The semantic layer: distinguishes a PRIMARY investigation target from
    evidence, tracking wrappers, and document links. Never treats a
    Google Drive/Docs link as a target. Never treats a security-scanner
    wrapper URL as the target — extracts the real target from its query
    parameter instead. Never creates a second Telegram Work Item for an
    evidence/post URL belonging to an already-identified channel.
    """

    if not text or not isinstance(text, str):
        return []

    cleaned = _unwrap_markdown(text)

    # Replace every tracking-wrapper URL with its decoded real target BEFORE
    # the base extractor runs — otherwise its domain regex scans the raw
    # percent-encoded wrapper text directly (e.g. "...%2fwww.example.com"
    # reads as the domain-shaped garbage "2fwww.example.com").
    def _replace_wrapper(match: re.Match) -> str:
        unwrapped = _unwrap_tracking_url(match.group(0))
        return f" {unwrapped} " if unwrapped else " "

    cleaned = _TRACKING_WRAPPER_URL_RE.sub(
        lambda m: _replace_wrapper(m) if any(h in m.group(0).lower() for h in _TRACKING_WRAPPER_DOMAIN_HINTS) else m.group(0),
        cleaned,
    )

    raw_hits = extract_from_text(cleaned, source_column)
    telegram_roles = _telegram_section_roles(cleaned)

    results: list[ClassifiedTarget] = []
    seen: set[tuple[str, str]] = set()

    def _add(indicator_type: str, value: str, role: str) -> None:
        # Normalize before dedup so https://www.x.com/, www.x.com, x.com
        # all collapse to one primary target instead of three.
        from app.modules.historical_migration.normalization import normalize_indicator

        key = (indicator_type, normalize_indicator(indicator_type, value))
        if key in seen or not key[1]:
            return
        seen.add(key)
        results.append(ClassifiedTarget(indicator_type, value.strip(), role))

    for hit in raw_hits:
        lowered_value = hit.raw_value.lower()

        if hit.indicator_type == "website":
            if any(hint in lowered_value for hint in _DOCUMENT_DOMAIN_HINTS):
                continue  # Google Drive/Docs — never a target
            if any(hint in lowered_value for hint in _TRACKING_WRAPPER_DOMAIN_HINTS):
                continue  # a wrapper with no usable query param — drop, not a target
            _add("website", hit.raw_value, "primary")

        elif hit.indicator_type == "telegram":
            handle = hit.raw_value.rsplit("/", 1)[-1].lstrip("@").lower()
            role = telegram_roles.get(handle, "primary")
            _add("telegram", hit.raw_value, role)

    # Known bare Telegram channel names with no URL/@ marker at all.
    for line in cleaned.splitlines():
        candidate = line.strip()
        if candidate.lower() in KNOWN_TELEGRAM_CHANNEL_NAMES:
            _add("telegram", candidate, "primary")

    return results


@dataclass(frozen=True, slots=True)
class ExtractedTarget:
    indicator_type: str  # "website" | "telegram"
    raw_value: str
    source_column: str


# "i.www.example.com" is never a real domain — "i." immediately followed by
# "www." is a leading extraction-prefix artifact (confirmed against a real
# historical entry: "i.www.goldensattamatka.com" -> "goldensattamatka.com").
# Narrow on purpose: only strips when followed by "www.", so a domain that
# legitimately starts with "i." (e.g. i.ytimg.com) is never touched.
_LEADING_I_PREFIX_RE = re.compile(r"^i\.(?=www\.)", re.IGNORECASE)


def extract_from_text(text: str | None, source_column: str) -> list[ExtractedTarget]:
    """Scan one cell's text for every plausible website/Telegram target."""

    if not text or not isinstance(text, str):
        return []

    found: list[ExtractedTarget] = []
    seen: set[tuple[str, str]] = set()

    def _add(indicator_type: str, raw_value: str) -> None:
        key = (indicator_type, raw_value.strip().lower())
        if key in seen or not key[1]:
            return
        seen.add(key)
        found.append(ExtractedTarget(indicator_type, raw_value.strip(), source_column))

    for match in _URL_RE.finditer(text):
        url = match.group(0).rstrip(".,;)\u2022")
        if "t.me/" in url.lower() or "telegram.me/" in url.lower():
            handle_match = _TELEGRAM_LINK_RE.search(url)
            _add("telegram", f"t.me/{handle_match.group(1)}" if handle_match else url)
        else:
            _add("website", url)

    for match in _TELEGRAM_LINK_RE.finditer(text):
        _add("telegram", f"t.me/{match.group(1)}")

    for match in _AT_HANDLE_RE.finditer(text):
        _add("telegram", f"@{match.group(1)}")

    # Domains: strip a leading "N-2026-" filename index and known file
    # extensions first, so e.g. "5-2026-EZ777.com.pdf" yields "EZ777.com"
    # and "5-2026-EZ777.com.pdf" alone doesn't falsely read "pdf" as a TLD.
    cleaned = _LEADING_INDEX_PREFIX_RE.sub("", text)
    cleaned = _STRIP_EXTENSIONS_RE.sub("", cleaned)
    for match in _DOMAIN_RE.finditer(cleaned):
        domain = _LEADING_I_PREFIX_RE.sub("", match.group(1))
        lowered = domain.lower()
        tld = lowered.rsplit(".", 1)[-1]
        if tld in _DOMAIN_FALSE_POSITIVE_SUFFIXES:
            continue
        if lowered in _DOMAIN_STOPLIST or lowered in _ABBREVIATION_STOPLIST:
            continue
        _add("website", domain)

    return found
