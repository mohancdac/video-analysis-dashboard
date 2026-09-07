"""Bulk Work Item entry from pasted text.

Reuses the existing semantic target extractor (target_extraction.py) for
parsing/platform-identification, the shared resolve_new_work_item service
for exact-match duplicate/report resolution, and the same
normalize_indicator function everything else already normalizes URLs
with -- no parallel extraction, normalization, or duplicate-detection
logic is introduced here.

Two distinct, deliberately separate notions of "duplicate" apply:

- CROSS-complaint duplicate (resolve_new_work_item, unchanged): the same
  site/channel already being investigated under a DIFFERENT complaint.
  This is never rejected or discarded -- it always becomes a real Work
  Item on this complaint too, just classified "duplicate" so the two
  investigations stay linked.

- SAME-complaint re-paste (this module's own pre-check, added
  specifically for Bulk Add): pasting a link that's already an ACTIVE
  Work Item on THIS SAME complaint -- via Bulk Add before, Manual Add, or
  any other path, and regardless of its current status. This one IS
  skipped entirely before any row is created -- re-pasting the complete,
  growing link list for a complaint every time it's updated must be safe
  and never inflate the Work Item count with redundant rows of the exact
  thing already there.
"""

from __future__ import annotations

import io
import logging
import re
from dataclasses import dataclass, field
from urllib.parse import urlparse
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.complaint import Complaint
from app.models.indicator import Indicator
from app.models.investigation_target import InvestigationTarget
from app.modules.historical_migration.normalization import normalize_indicator
from app.modules.historical_migration.target_extraction import ClassifiedTarget
from app.modules.resolution.new_work_item_resolution import resolve_new_work_item

logger = logging.getLogger(__name__)

_SEPARATOR_RE = re.compile(r"[,\n;]+")

_HEADER_LINE_VALUES = {
    "target channel url", "permanent chat/channel id", "permanent chat / channel id",
    "direct evidence pointer url", "threat category / violation", "threat category",
    "violation", "channel url", "chat/channel id", "chat / channel id", "evidence pointer url",
}

_TELEGRAM_CHANNEL_URL_RE = re.compile(
    r"^(?:https?://)?t(?:elegram)?\.me/(\+?[A-Za-z0-9_]{3,})/?$", re.IGNORECASE
)

_TELEGRAM_EVIDENCE_URL_RE = re.compile(
    r"^(?:https?://)?t(?:elegram)?\.me/(?:c/)?[A-Za-z0-9_+]+/\d+/?$", re.IGNORECASE
)

_TELEGRAM_CHANNEL_ID_RE = re.compile(r"^-?\d{9,15}$")

_WEBSITE_URL_RE = re.compile(
    r"^(?:https?://)?(?:[a-zA-Z0-9](?:[a-zA-Z0-9-]*[a-zA-Z0-9])?\.)+[a-zA-Z]{2,}(?:/\S*)?/?$"
)

_TRACKING_WRAPPER_URL_RE = re.compile(r"[?&](?:url|u)=([^&\s]+)", re.IGNORECASE)


def _unwrap_tracking_url(line: str) -> str | None:
    match = _TRACKING_WRAPPER_URL_RE.search(line)
    if not match:
        return None
    from urllib.parse import unquote

    candidate = unquote(match.group(1))
    return candidate if _WEBSITE_URL_RE.match(candidate) and "." in candidate else None


_TELEGRAM_HOSTNAMES = frozenset({
    "t.me", "telegram.me", "telegram.dog",
    # The web client -- a completely different URL shape (the channel/user
    # identity lives in a URL FRAGMENT after /k/, /a/, or /z/, e.g.
    # web.telegram.org/k/#@channelname), but it's still Telegram and must
    # still be recognized as such. See normalize_indicator for how the
    # fragment gets turned into the same canonical identity as a t.me link
    # to the exact same channel.
    "web.telegram.org", "web.telegram.com",
})


def _is_telegram_url(line: str) -> bool:
    """The AUTHORITATIVE Telegram check: parse the actual URL and compare
    its hostname, rather than pattern-matching the whole URL/path shape
    the way _TELEGRAM_CHANNEL_URL_RE below does. That regex's character
    class rejected perfectly valid Telegram invite links containing a
    hyphen (t.me/+GIWmn8-zPydlMWE1) or a percent-encoded '+'
    (t.me/%2BpXWgfsKdWNQ5ZGRl), silently falling through to Website.
    Per spec: ANY URL whose hostname is t.me or telegram.me (with or
    without "www.") is Telegram, unconditionally -- no exception for
    unusual characters, "+", "%2B", underscores, or invite-link format.
    This is checked in ADDITION to (never instead of) the existing regex
    below, so this only ever WIDENS what counts as Telegram, never
    narrows it.
    """

    if " " in line or "\t" in line:
        # A real, single URL never contains unencoded whitespace --
        # urlparse is lenient enough to still resolve a hostname out of a
        # string like "https://t.me/one https://t.me/two", which would
        # otherwise make this whole messy line look like one valid
        # Telegram URL and swallow a second, distinct link entirely.
        # Rejecting it here lets it fall through to the embedded-URL
        # fallback further down the pipeline, which correctly finds and
        # separates every URL actually present.
        return False

    candidate = line if re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", line) else f"https://{line}"
    try:
        hostname = (urlparse(candidate).hostname or "").lower()
    except ValueError:
        return False
    if hostname.startswith("www."):
        hostname = hostname[4:]
    return hostname in _TELEGRAM_HOSTNAMES


_MARKDOWN_LINK_RE = re.compile(r"^\[([^\]]*)\]\((https?://\S+)\)$")


def _unwrap_markdown_link(line: str) -> str:
    """`[label](url)` -> `url`. The label and destination are two parts of
    ONE link, never treated as two separate pasted links. A line that
    isn't a Markdown link is returned completely unchanged."""

    match = _MARKDOWN_LINK_RE.match(line.strip())
    return match.group(2) if match else line


# Every structured-format check above this point requires a line to BE a
# link (the whole trimmed string matches a specific shape) -- correct for
# a clean, deliberately-formatted list, but real pasted content (a chat
# message, a paragraph copied from a report, extracted PDF text) very
# often has links sitting INSIDE ordinary sentences: "check this out
# https://t.me/foo, it's active" or "(https://example.com/page)." A line
# like that matches none of the checks above and used to be silently
# absorbed as a remarks note (or dropped) -- this is the fallback that
# finds every URL-shaped substring ANYWHERE in the line instead of
# requiring the whole line to be one, used only once nothing more
# specific has already matched.
_EMBEDDED_URL_RE = re.compile(r"(?:https?://|www\.)[^\s<>\"')\]]+", re.IGNORECASE)
_TRAILING_PUNCTUATION = ".,;:!?)\"'\u201d\u2019]"


def _clean_trailing_punctuation(url: str) -> str:
    """Strips sentence punctuation that naturally follows a URL
    ("...check t.me/foo." or "(t.me/foo)") but was never part of it."""

    return url.rstrip(_TRAILING_PUNCTUATION)


def _extract_embedded_urls(line: str) -> list[tuple[str, str]]:
    """Every URL-shaped substring anywhere in `line`, cleaned of trailing
    sentence punctuation and classified telegram/website by hostname --
    reusing the exact same _is_telegram_url / _WEBSITE_URL_RE checks
    every other path already classifies with, never a second
    classification system. A substring that doesn't look like a real
    website once cleaned (e.g. a stray "www." with nothing after it) is
    silently skipped rather than creating a garbage record."""

    found: list[tuple[str, str]] = []
    for match in _EMBEDDED_URL_RE.findall(line):
        url = _clean_trailing_punctuation(match)
        if not url:
            continue
        if _TELEGRAM_EVIDENCE_URL_RE.match(url):
            continue  # a message/post link (t.me/channel/12345) is evidence, never a new channel target
        if _TELEGRAM_CHANNEL_URL_RE.match(url) or _is_telegram_url(url):
            found.append(("telegram", url))
        elif _WEBSITE_URL_RE.match(url) and "." in url:
            found.append(("website", url))
    return found


_INLINE_LABEL_RE = re.compile(
    r"^(channel|evidence|linked accounts?|operators?|operator\s*bot)\s*:\s*(.*)$", re.IGNORECASE
)

_NUMBERED_RECORD_TITLE_RE = re.compile(r"^\[\d+\]")
_NUMBERED_PIPE_LINE_RE = re.compile(r"^\d+\s*\|\s*(.+)$")


def _join_continuation_lines(raw_lines: list[str]) -> list[str]:
    joined: list[str] = []
    buffer = ""
    for raw in raw_lines:
        stripped = raw.strip()
        if not stripped:
            if buffer:
                joined.append(buffer)
                buffer = ""
            continue
        buffer = f"{buffer} {stripped}" if buffer else stripped
        if buffer.rstrip().endswith(","):
            continue
        joined.append(buffer)
        buffer = ""
    if buffer:
        joined.append(buffer)
    return joined


_TELEGRAM_BARE_HANDLE_RE = re.compile(r"^@[A-Za-z0-9_]{4,}$")


def _normalize_header_line(line: str) -> str:
    return " ".join(line.strip().lower().rstrip(":").split())


@dataclass
class _StructuredRecord:
    platform: str
    channel_url: str
    channel_id: str | None = None
    evidence_url: str | None = None
    threat_category_lines: list[str] = field(default_factory=list)

    def build_remarks(self) -> str | None:
        parts = []
        if self.channel_id:
            parts.append(f"Permanent Chat/Channel ID: {self.channel_id}")
        if self.evidence_url:
            parts.append(f"Direct Evidence Pointer URL: {self.evidence_url}")
        if self.threat_category_lines:
            parts.append(f"Threat Category / Violation: {' '.join(self.threat_category_lines)}")
        return "\n".join(parts) if parts else None


def parse_structured_bulk_records(text: str) -> list[_StructuredRecord]:
    records: list[_StructuredRecord] = []
    current: _StructuredRecord | None = None

    physical_lines = [line.strip() for line in text.splitlines()]
    logical_lines = _join_continuation_lines(physical_lines)
    # Unwrap [label](url) -> url BEFORE anything else looks at the line --
    # a Markdown-formatted link must never be treated as two separate
    # pasted values (the bracketed label text, and the URL).
    logical_lines = [_unwrap_markdown_link(line) for line in logical_lines]

    raw_lines: list[tuple[str, bool]] = []
    for line in logical_lines:
        pipe_match = _NUMBERED_PIPE_LINE_RE.match(line)
        if pipe_match:
            segments = pipe_match.group(1).split("|")
            target_segment = segments[0].strip()
            if target_segment:
                raw_lines.append((target_segment, True))
            continue

        inline_label_match = _INLINE_LABEL_RE.match(line)
        if inline_label_match:
            raw_lines.append((line, True))
        elif _TELEGRAM_BARE_HANDLE_RE.match(line):
            raw_lines.append((line, True))
        else:
            raw_lines.extend((part.strip(), False) for part in re.split(r"[,;]+", line) if part.strip())

    for line, is_atomic in raw_lines:
        if not line:
            continue

        if _NUMBERED_RECORD_TITLE_RE.match(line):
            current = None
            continue

        inline_label_match = _INLINE_LABEL_RE.match(line)
        if inline_label_match:
            label = inline_label_match.group(1).lower()
            remainder = inline_label_match.group(2).strip()

            if label == "channel":
                if _TELEGRAM_CHANNEL_URL_RE.match(remainder):
                    current = _StructuredRecord(platform="telegram", channel_url=remainder)
                    records.append(current)
                elif _WEBSITE_URL_RE.match(remainder) and "." in remainder:
                    current = _StructuredRecord(platform="website", channel_url=remainder)
                    records.append(current)
                continue

            if label == "evidence":
                if current is not None:
                    items = [item.strip().rstrip(",") for item in remainder.split(",") if item.strip()]
                    if items and current.evidence_url is None:
                        current.evidence_url = items[0]
                    if len(items) > 1:
                        current.threat_category_lines.append(f"(+{len(items) - 1} more evidence link(s))")
                continue
            continue

        if _normalize_header_line(line) in _HEADER_LINE_VALUES:
            continue

        if _TELEGRAM_EVIDENCE_URL_RE.match(line):
            if current is not None:
                current.evidence_url = line
            continue

        if _TELEGRAM_CHANNEL_URL_RE.match(line) or _is_telegram_url(line):
            current = _StructuredRecord(platform="telegram", channel_url=line)
            records.append(current)
            continue

        if is_atomic and _TELEGRAM_BARE_HANDLE_RE.match(line):
            current = _StructuredRecord(platform="telegram", channel_url=line)
            records.append(current)
            continue

        if _TELEGRAM_CHANNEL_ID_RE.match(line):
            if current is not None:
                current.channel_id = line
            continue

        if _WEBSITE_URL_RE.match(line) and "." in line:
            current = _StructuredRecord(platform="website", channel_url=line)
            records.append(current)
            continue

        unwrapped = _unwrap_tracking_url(line)
        if unwrapped is not None:
            current = _StructuredRecord(platform="website", channel_url=unwrapped)
            records.append(current)
            continue

        embedded = _extract_embedded_urls(line)
        if embedded:
            for platform, url in embedded:
                current = _StructuredRecord(platform=platform, channel_url=url)
                records.append(current)
            continue

        if current is not None:
            current.threat_category_lines.append(line)

    return records


@dataclass(frozen=True, slots=True)
class BulkEntryResult:
    target_id: UUID | None
    platform: str
    target_name: str
    classification: str
    duplicate_of_target_id: UUID | None
    duplicate_of_complaint_number: str | None
    website_status: str | None = None
    error: str | None = None


@dataclass
class BulkEntrySummary:
    total_submitted: int = 0
    created: int = 0
    new_investigation: int = 0
    duplicates: int = 0
    previously_not_available: int = 0
    existing_report_found: int = 0
    invalid: int = 0
    # Already an active Work Item on THIS complaint -- skipped entirely,
    # no row created. Distinct from `duplicates` above (a Work Item that
    # WAS created, just flagged as investigating an already-known site
    # under a different complaint).
    already_existing: int = 0
    # The exact same normalized link appeared more than once in THIS
    # pasted batch -- only the first occurrence is processed.
    duplicate_in_input: int = 0
    results: list[BulkEntryResult] = field(default_factory=list)


def find_or_create_indicator(session: Session, indicator_type: str, raw_value: str) -> Indicator:
    normalized_value = normalize_indicator(indicator_type, raw_value)
    indicator = session.scalar(
        select(Indicator).where(
            Indicator.indicator_type == indicator_type, Indicator.normalized_value == normalized_value
        )
    )
    if indicator is None:
        indicator = Indicator(indicator_type=indicator_type, normalized_value=normalized_value)
        session.add(indicator)
        session.flush()
    return indicator


def _check_website_availability(url: str) -> tuple[str, str | None]:
    """Reuses the exact same reachability check the spreadsheet Bulk Import
    path already uses (bulk_import_service._resolve_one) -- same HTTP
    client, same Cloudflare-challenge detection, same
    reachable/needs_manual_verification/confirmed_offline/not_checked
    vocabulary -- rather than a second, parallel implementation with its
    own different status values. Returns (availability_status, remarks)
    exactly like bulk_create_targets does for the spreadsheet path, so
    both paths populate the same two fields the same way."""

    from app.modules.complaints import bulk_import_service, repository

    resolved = bulk_import_service._resolve_one(url, timeout=4.0, platform="website")
    return resolved.availability, repository._AVAILABILITY_LABELS.get(resolved.availability)


def _process_one_target(
    session: Session,
    complaint_id: UUID,
    item: ClassifiedTarget,
    remarks: str | None = None,
    assigned_to_user_id: UUID | None = None,
) -> BulkEntryResult:
    indicator = find_or_create_indicator(session, item.indicator_type, item.raw_value)

    # Website targets get a real, live reachability check here -- exactly
    # what the spreadsheet Bulk Import path already does, applied to this
    # paste-based entry point too. Telegram/Android/iOS are NEVER probed
    # (detect_platform / item.indicator_type already correctly identifies
    # them; a Telegram link containing "https://" is never treated as a
    # website here, so it never reaches this check at all).
    if item.indicator_type == "website":
        availability_status, availability_remarks = _check_website_availability(item.raw_value)
    else:
        from app.modules.complaints.bulk_import_service import AVAILABILITY_NOT_CHECKED

        availability_status, availability_remarks = AVAILABILITY_NOT_CHECKED, None

    target = InvestigationTarget(
        complaint_id=complaint_id,
        platform=item.indicator_type,
        target_name=item.raw_value,
        target_url=item.raw_value if item.indicator_type in ("website", "telegram") else None,
        status="pending",
        indicator_id=indicator.id,
        remarks=remarks,
        assigned_to_user_id=assigned_to_user_id,
        website_status=None,
        availability_status=availability_status,
        availability_remarks=availability_remarks,
    )
    session.add(target)
    session.flush()

    classification = resolve_new_work_item(session, target)
    session.flush()

    duplicate_of_complaint_number = None
    if target.duplicate_of_target_id is not None:
        original = session.get(InvestigationTarget, target.duplicate_of_target_id)
        if original is not None:
            original_complaint = session.get(Complaint, original.complaint_id)
            duplicate_of_complaint_number = original_complaint.complaint_number if original_complaint else None

    return BulkEntryResult(
        target_id=target.id,
        platform=target.platform,
        target_name=target.target_name,
        classification=classification,
        duplicate_of_target_id=target.duplicate_of_target_id,
        duplicate_of_complaint_number=duplicate_of_complaint_number,
        website_status=target.website_status or target.availability_status or "not_checked",
    )


def create_work_items_from_bulk_text(
    session: Session,
    complaint_id: UUID,
    text: str,
    assignments_by_index: dict[int, str | None] | None = None,
    assigned_to_user_id: UUID | None = None,
) -> BulkEntrySummary:
    summary = BulkEntrySummary()
    records = parse_structured_bulk_records(text)
    summary.total_submitted = len(records)

    # Every indicator already an ACTIVE Work Item on THIS complaint --
    # regardless of how it got there (Bulk Add, Manual Add, any other
    # path) or its current status (pending/completed/not_available/
    # duplicate all count equally; status never affects this check).
    # Checked ONCE up front, not per-row -- re-pasting the same list
    # twice in one request is already covered by seen_this_batch below,
    # so this only needs what existed BEFORE this request started.
    existing_indicator_ids: set[UUID] = set(
        session.scalars(
            select(InvestigationTarget.indicator_id).where(
                InvestigationTarget.complaint_id == complaint_id,
                InvestigationTarget.deleted_at.is_(None),
                InvestigationTarget.indicator_id.is_not(None),
            )
        ).all()
    )

    seen_this_batch: set[tuple[str, str]] = set()

    for idx, record in enumerate(records):
        platform = record.platform
        raw_value = record.channel_url

        key = (platform, normalize_indicator(platform, raw_value))
        if key in seen_this_batch:
            summary.duplicate_in_input += 1
            summary.results.append(BulkEntryResult(
                target_id=None, platform=platform, target_name=raw_value,
                classification="duplicate_in_input", duplicate_of_target_id=None,
                duplicate_of_complaint_number=None, website_status=None, error=None,
            ))
            continue
        seen_this_batch.add(key)

        # Look up (or create) the canonical Indicator purely to learn its
        # id and check it against this complaint's existing Work Items --
        # find_or_create_indicator is idempotent, and no Work Item is
        # created by this call regardless of the outcome below.
        indicator = find_or_create_indicator(session, platform, raw_value)
        if indicator.id in existing_indicator_ids:
            summary.already_existing += 1
            summary.results.append(BulkEntryResult(
                target_id=None, platform=platform, target_name=raw_value,
                classification="already_existing", duplicate_of_target_id=None,
                duplicate_of_complaint_number=None, website_status=None, error=None,
            ))
            continue

        item = ClassifiedTarget(indicator_type=platform, raw_value=raw_value, role="primary")
        remarks = record.build_remarks()

        assigned_uid: UUID | None = assigned_to_user_id
        if assignments_by_index and idx in assignments_by_index:
            raw_assigned = assignments_by_index[idx]
            assigned_uid = UUID(raw_assigned) if raw_assigned else None

        savepoint = session.begin_nested()
        try:
            result = _process_one_target(
                session,
                complaint_id,
                item,
                remarks=remarks,
                assigned_to_user_id=assigned_uid,
            )
            savepoint.commit()
        except Exception as exc:
            savepoint.rollback()
            logger.exception("bulk_entry_target_failed", extra={"line": raw_value, "indicator_type": platform})
            result = BulkEntryResult(
                target_id=None,
                platform=platform,
                target_name=raw_value,
                classification="invalid",
                duplicate_of_target_id=None,
                duplicate_of_complaint_number=None,
                website_status=None,
                error=str(exc),
            )

        summary.results.append(result)
        if result.classification == "invalid":
            summary.invalid += 1
            continue

        summary.created += 1
        if result.classification == "duplicate":
            summary.duplicates += 1
        elif result.classification == "previously_not_available":
            summary.previously_not_available += 1
        elif result.classification == "original":
            summary.existing_report_found += 1
        else:
            summary.new_investigation += 1

    return summary


class BulkPdfExtractionError(Exception):
    """Raised when a PDF can't be read at all (corrupt, encrypted with no
    password, or not actually a PDF) -- never for "no links found",
    which is reported back as an ordinary zero-record summary instead."""


def extract_text_from_pdf(content: bytes) -> str:
    """Extract all text from a PDF for the SAME create_work_items_from_bulk_text
    pipeline pasted text already goes through -- reuses pypdf, already a
    project dependency (Report Intelligence's own PDF handling), so this
    doesn't introduce a second PDF library. Each page's text is joined
    with a blank line; a page pypdf can't extract text from (a scanned
    image with no text layer) contributes nothing for that page rather
    than failing the whole document.
    """

    from pypdf import PdfReader
    from pypdf.errors import PdfReadError

    try:
        reader = PdfReader(io.BytesIO(content))
    except PdfReadError as exc:
        raise BulkPdfExtractionError(f"Could not read this file as a PDF: {exc}") from exc

    if reader.is_encrypted:
        try:
            reader.decrypt("")  # many "encrypted" PDFs only restrict editing, not reading, and open with a blank password
        except Exception as exc:  # noqa: BLE001 -- any decrypt failure is reported the same way, regardless of the underlying reason
            raise BulkPdfExtractionError("This PDF is password-protected and could not be opened.") from exc

    chunks = []
    for page in reader.pages:
        try:
            chunks.append(page.extract_text() or "")
        except Exception:  # noqa: BLE001 -- one unreadable page must never fail the whole document
            continue
    return "\n\n".join(chunks)