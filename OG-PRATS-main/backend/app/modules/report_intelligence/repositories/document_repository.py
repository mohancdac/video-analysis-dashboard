"""PostgreSQL repository for report-intelligence documents.

All search happens against PostgreSQL-stored columns and extracted text only; source
PDFs are never reopened to answer a search query.
"""

from collections.abc import Sequence
from datetime import date
from pathlib import Path
from uuid import UUID

import re

from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models.report_intelligence_document import ReportIntelligenceDocument

_SNIPPET_FALLBACK_LENGTH = 240


class ReportIntelligenceDocumentRepository:
    """Persist and query indexed PDF documents through PostgreSQL."""

    def __init__(self, session: Session) -> None:
        """Bind the repository to a caller-owned database session."""

        self._session = session

    def file_path_already_indexed(self, file_path: Path) -> bool:
        """True if this exact file path already has a document row — used so
        incremental runs never reprocess a file they've already indexed."""

        statement = text(
            "SELECT 1 FROM report_intelligence_documents WHERE file_path = :file_path LIMIT 1"
        )
        row = self._session.execute(statement, {"file_path": str(file_path)}).first()
        return row is not None

    def find_canonical_by_text_hash(self, text_hash: str, page_count: int | None) -> UUID | None:
        """Find an existing CANONICAL (non-duplicate) document with the same
        content fingerprint and page count — the signal that two files (e.g.
        a protected and unprotected copy) are the same underlying report."""

        statement = text(
            """
            SELECT id FROM report_intelligence_documents
            WHERE text_hash = :text_hash
              AND page_count IS NOT DISTINCT FROM :page_count
              AND is_duplicate = false
            ORDER BY created_at ASC
            LIMIT 1
            """
        )
        row = self._session.execute(
            statement, {"text_hash": text_hash, "page_count": page_count}
        ).first()
        return row[0] if row is not None else None

    def upsert_document(
        self,
        *,
        report_name: str,
        file_name: str,
        file_path: Path,
        file_hash: str,
        platform: str,
        complaint_number: str | None,
        complaint_received_date: date | None,
        report_submission_date: date | None,
        page_count: int | None,
        pdf_metadata: dict[str, object] | None,
        extracted_text: str,
        text_hash: str | None = None,
        is_duplicate: bool = False,
        duplicate_of_document_id: UUID | None = None,
    ) -> None:
        """Insert or refresh one source PDF by its stable absolute path."""

        statement = insert(ReportIntelligenceDocument).values(
            report_name=report_name,
            file_name=file_name,
            file_path=str(file_path),
            file_hash=file_hash,
            platform=platform,
            complaint_number=complaint_number,
            complaint_received_date=complaint_received_date,
            report_submission_date=report_submission_date,
            page_count=page_count,
            pdf_metadata=pdf_metadata,
            extracted_text=extracted_text,
            text_hash=text_hash,
            is_duplicate=is_duplicate,
            duplicate_of_document_id=duplicate_of_document_id,
        )
        statement = statement.on_conflict_do_update(
            constraint="uq_report_intelligence_documents_file_path",
            set_={
                "report_name": statement.excluded.report_name,
                "file_name": statement.excluded.file_name,
                "file_hash": statement.excluded.file_hash,
                "platform": statement.excluded.platform,
                "complaint_number": statement.excluded.complaint_number,
                "complaint_received_date": statement.excluded.complaint_received_date,
                "report_submission_date": statement.excluded.report_submission_date,
                "page_count": statement.excluded.page_count,
                "pdf_metadata": statement.excluded.pdf_metadata,
                "extracted_text": statement.excluded.extracted_text,
                "text_hash": statement.excluded.text_hash,
                "is_duplicate": statement.excluded.is_duplicate,
                "duplicate_of_document_id": statement.excluded.duplicate_of_document_id,
            },
        )
        self._session.execute(statement)

    def search(self, query: str, limit: int = 50) -> Sequence[dict[str, object]]:
        """Return ranked documents matching full text, filenames, hashes, or identifiers.

        Two PostgreSQL-only strategies are combined:

        1. Full-text search (`search_vector`) covering report name, filename, complaint
           number, platform, and the complete extracted text -- this is how Telegram
           usernames, links, websites, domains, APK package names, and any other keyword
           embedded in a PDF's body are found.
        2. An exact/partial match against the file hash, complaint number, report name,
           and filename columns -- this is how a SHA-256 checksum or a partial identifier
           that full-text tokenization would not otherwise surface is found.

        Results from both strategies are merged and de-duplicated by document ID.
        """

        normalized_query = query.strip()
        like_query = f"%{normalized_query}%"

        # A pasted Telegram link finds nothing on its own, and swapping
        # t.me for telegram.me never fixed it -- the problem is
        # TOKENIZATION, not the domain form:
        #
        #   websearch_to_tsquery('simple', 'https://t.me/examplechannel')
        #       -> 'https' & '/t.me/examplechannel'
        #   to_tsvector('simple', '... examplechannel ...')
        #       -> 'examplechannel'
        #
        # Those never match. Postgres indexes a URL as URL-shaped tokens,
        # while the report's own text contains the bare channel name. So
        # the CHANNEL IDENTIFIER is extracted and searched alongside the
        # original query -- additive, so searching by name, channel ID or
        # anything else keeps behaving exactly as before.
        alt_query = _telegram_handle(normalized_query) or normalized_query
        alt_like_query = f"%{alt_query}%"

        fts_statement = text(
            """
            WITH search_query AS (
                SELECT websearch_to_tsquery('simple', :query) AS value
            )
            SELECT
                document.id,
                document.report_name,
                document.complaint_number,
                document.platform,
                document.file_path,
                document.file_hash,
                ts_headline(
                    'simple',
                    document.extracted_text,
                    search_query.value,
                    'StartSel=<mark>, StopSel=</mark>, MaxWords=35, MinWords=15, MaxFragments=2'
                ) AS matched_snippet,
                ts_rank_cd(document.search_vector, search_query.value) AS relevance_score
            FROM report_intelligence_documents AS document
            CROSS JOIN search_query
            WHERE document.search_vector @@ search_query.value
              AND document.is_duplicate = false
            ORDER BY relevance_score DESC, document.report_name ASC
            LIMIT :limit
            """
        )
        fts_rows = (
            self._session.execute(fts_statement, {"query": normalized_query, "limit": limit})
            .mappings()
            .all()
        )

        # Unlike the FTS path above (where ts_headline already returns a
        # short, match-centered, pre-highlighted fragment), this path finds
        # rows via a plain ILIKE against file_hash/complaint_number/
        # report_name/file_name/extracted_text -- there is no ts_headline
        # equivalent for a raw ILIKE hit. The raw extracted_text is
        # fetched here and reduced to a short, match-centered,
        # <mark>-highlighted window in Python via `_center_snippet` below,
        # instead of the old `left(extracted_text, 240)`, which returned
        # the same generic opening paragraph for every result regardless
        # of where (or whether) the actual match fell inside it.
        identifier_statement = text(
            """
            SELECT
                document.id,
                document.report_name,
                document.complaint_number,
                document.platform,
                document.file_path,
                document.file_hash,
                document.extracted_text,
                0.0::float AS relevance_score
            FROM report_intelligence_documents AS document
            WHERE (document.file_hash ILIKE :like_query
               OR document.complaint_number ILIKE :like_query
               OR document.report_name ILIKE :like_query
               OR document.file_name ILIKE :like_query
               OR document.extracted_text ILIKE :like_query
               OR document.extracted_text ILIKE :alt_like_query)
              AND document.is_duplicate = false
            ORDER BY document.report_name ASC
            LIMIT :limit
            """
        )
        identifier_rows = self._session.execute(
            identifier_statement,
            {"like_query": like_query, "alt_like_query": alt_like_query, "limit": limit},
        ).mappings().all()

        merged: dict[object, dict[str, object]] = {}
        for row in fts_rows:
            row_dict = dict(row)
            merged[row_dict["id"]] = row_dict
        for row in identifier_rows:
            row_dict = dict(row)
            extracted_text = row_dict.pop("extracted_text", "") or ""
            row_dict["matched_snippet"] = _center_snippet(extracted_text, normalized_query, alt_query)
            document_id = row_dict["id"]
            existing = merged.get(document_id)
            if existing is None or _relevance_score(row_dict) > _relevance_score(existing):
                merged[document_id] = row_dict

        ranked = sorted(
            merged.values(),
            key=lambda row: (-_relevance_score(row), str(row["report_name"])),
        )
        return ranked[:limit]


def _center_snippet(
    extracted_text: str, query: str, alt_query: str, *, radius: int = 90, fallback_length: int = _SNIPPET_FALLBACK_LENGTH
) -> str:
    """Return a short window of `extracted_text` centered on wherever `query`
    (or its t.me/telegram.me swapped form) actually occurs, with the match
    itself wrapped in <mark> tags -- the same highlight markers ts_headline
    produces for the full-text-search path, so the frontend's single
    <mark>-parsing renderer handles both paths identically.

    Falls back to the first `fallback_length` characters only when neither
    form of the query is found as a literal substring at all (e.g. this row
    matched on file_hash/complaint_number/report_name/file_name instead) --
    the previous behavior for every row, now used only for this genuine edge
    case.
    """

    lowered = extracted_text.lower()
    match_index = lowered.find(query.lower())
    match_length = len(query)
    if match_index < 0 and alt_query and alt_query.lower() != query.lower():
        match_index = lowered.find(alt_query.lower())
        match_length = len(alt_query)
    if match_index < 0:
        return extracted_text[:fallback_length].strip()

    window_start = max(0, match_index - radius)
    window_end = min(len(extracted_text), match_index + match_length + radius)
    prefix = "…" if window_start > 0 else ""
    suffix = "…" if window_end < len(extracted_text) else ""
    return (
        prefix
        + extracted_text[window_start:match_index]
        + "<mark>" + extracted_text[match_index:match_index + match_length] + "</mark>"
        + extracted_text[match_index + match_length:window_end]
        + suffix
    ).strip()


def _relevance_score(row: dict[str, object]) -> float:
    """Return a row's relevance score as a plain float for safe sorting/comparison."""

    return float(row["relevance_score"])  # type: ignore[arg-type]


_TELEGRAM_URL = re.compile(
    r"^(?:https?://)?(?:www\.)?(?:t\.me|telegram\.me|telegram\.dog|telegram\.org)/"
    r"(?:s/)?(\+?[A-Za-z0-9_]{3,64})/?$",
    re.IGNORECASE,
)


def _telegram_handle(query: str) -> str | None:
    """The channel identifier inside a pasted Telegram link.

        https://t.me/examplechannel   -> examplechannel
        telegram.me/examplechannel    -> examplechannel
        t.me/+AbCdEf                   -> +AbCdEf   (invite hash, as stored)

    Returns None for anything that is not a Telegram link, so a plain
    channel name, a channel ID or any other query falls straight through
    to the existing search untouched.
    """

    match = _TELEGRAM_URL.match((query or "").strip())
    return match.group(1) if match else None
