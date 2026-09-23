"""PDF extraction and indexing service for the report-intelligence engine."""

import hashlib
import logging
import re
from collections.abc import Iterable
from dataclasses import dataclass, replace
from pathlib import Path

from pypdf import PasswordType, PdfReader
from pypdf.errors import DependencyError, PdfReadError
from sqlalchemy.orm import Session

from app.modules.report_intelligence.filename_metadata import parse_filename_metadata
from app.modules.report_intelligence.repositories.document_repository import (
    ReportIntelligenceDocumentRepository,
)
from app.modules.report_intelligence.repositories.ioc_repository import (
    ReportIntelligenceIocRepository,
)
from app.modules.report_intelligence.services.duplicate_detection_service import compute_text_hash
from sqlalchemy import select

from app.models.report_intelligence_document import ReportIntelligenceDocument
from app.modules.report_intelligence.services.ioc_extraction_service import extract_iocs

logger = logging.getLogger(__name__)

_COMPLAINT_PATTERN = re.compile(r"(?i)\b(?:cmp|complaint)[-_ ]?(\d+(?:[-_]\d+)*)\b")
_DATE_STYLE_COMPLAINT_PATTERN = re.compile(r"\b(\d{1,4}[-_]\d{4})\b")
_CHUNK_SIZE_BYTES = 1024 * 1024


@dataclass(frozen=True, slots=True)
class IngestionSummary:
    """Summarize a completed PDF indexing run."""

    indexed: int = 0
    encrypted_skipped: int = 0
    empty_skipped: int = 0
    failed: int = 0
    decryption_failed: int = 0
    already_indexed_skipped: int = 0
    duplicate_detected: int = 0


class PdfIngestionService:
    """Read each source PDF and persist its complete searchable text and metadata."""

    def __init__(self, session: Session) -> None:
        """Create a service that owns no transaction outside its indexing operation."""

        self._session = session
        self._repository = ReportIntelligenceDocumentRepository(session)
        self._ioc_repository = ReportIntelligenceIocRepository(session)

    def ingest_directory(self, source_directory: Path) -> IngestionSummary:
        """Recursively index every non-encrypted PDF in a configured source directory."""

        if not source_directory.is_dir():
            raise ValueError(f"Configured report directory does not exist: {source_directory}")

        summary = IngestionSummary()
        pdf_paths = sorted(
            path for path in source_directory.rglob("*") if path.suffix.lower() == ".pdf"
        )
        for pdf_path in pdf_paths:
            summary = self._ingest_pdf(pdf_path, summary)
        self._session.commit()
        return summary

    def ingest_password_protected_pdfs(
        self, assignments: Iterable[tuple[Path, str]]
    ) -> IngestionSummary:
        """Index every (pdf_path, password) pair, reusing the existing extraction pipeline.

        A wrong or non-working password is logged and counted as `decryption_failed`;
        processing continues with the remaining assignments rather than stopping.
        """

        summary = IngestionSummary()
        for pdf_path, password in assignments:
            summary = self._ingest_pdf(pdf_path, summary, password=password)
        self._session.commit()
        return summary

    def _ingest_pdf(
        self, pdf_path: Path, summary: IngestionSummary, password: str | None = None, *, force: bool = False,
    ) -> IngestionSummary:
        """Extract, hash, and index one PDF while continuing after an expected failure.

        Incremental by design: a file path already indexed is skipped entirely
        before any decryption/extraction work happens (never reprocessed). A
        newly-extracted report whose normalized text matches an
        already-canonical document (same text_hash + page_count) is recorded
        as a duplicate rather than becoming a second searchable entry —
        determined purely by content, never by filename convention, so an
        unprotected PDF with no protected counterpart is indexed normally.

        force=True bypasses the already-indexed skip — needed when a file at
        an already-known path has genuinely been replaced (report version
        refresh/correction) and must be re-extracted, not silently skipped.
        Every existing caller is unaffected, since force defaults to False.
        """

        resolved_path = pdf_path.resolve()
        if not force and self._repository.file_path_already_indexed(resolved_path):
            return _with(summary, already_indexed_skipped=summary.already_indexed_skipped + 1)

        try:
            reader = PdfReader(pdf_path)
            if reader.is_encrypted:
                if password is None:
                    logger.warning(
                        "encrypted_pdf_skipped: %s", pdf_path, extra={"file_path": str(pdf_path)}
                    )
                    return _with(summary, encrypted_skipped=summary.encrypted_skipped + 1)
                if not _decrypt_succeeded(reader, password):
                    logger.warning(
                        "pdf_decryption_failed: %s", pdf_path, extra={"file_path": str(pdf_path)}
                    )
                    return _with(summary, decryption_failed=summary.decryption_failed + 1)

            extracted_text = "\n".join(page.extract_text() or "" for page in reader.pages).strip()
            extracted_text = _strip_nul_bytes(extracted_text)
            if not extracted_text:
                logger.warning(
                    "empty_pdf_skipped: %s", pdf_path, extra={"file_path": str(pdf_path)}
                )
                return _with(summary, empty_skipped=summary.empty_skipped + 1)

            filename_metadata = parse_filename_metadata(pdf_path.stem)
            complaint_number = filename_metadata.complaint_number or (
                _complaint_number_from_filename(pdf_path.stem)
            )
            page_count = len(reader.pages)
            text_hash = compute_text_hash(extracted_text)
            canonical_document_id = self._repository.find_canonical_by_text_hash(text_hash, page_count)
            is_duplicate = canonical_document_id is not None

            self._repository.upsert_document(
                report_name=_strip_nul_bytes(filename_metadata.report_name or pdf_path.stem),
                file_name=_strip_nul_bytes(pdf_path.name),
                file_path=resolved_path,
                file_hash=_sha256_of_file(pdf_path),
                platform=_strip_nul_bytes(
                    filename_metadata.platform or _platform_from_filename(pdf_path.stem)
                ),
                complaint_number=_strip_nul_bytes(complaint_number) if complaint_number else None,
                complaint_received_date=filename_metadata.complaint_received_date,
                report_submission_date=filename_metadata.report_submission_date,
                page_count=page_count,
                pdf_metadata=_serializable_metadata(reader),
                extracted_text=extracted_text,
                text_hash=text_hash,
                is_duplicate=is_duplicate,
                duplicate_of_document_id=canonical_document_id,
            )

            if is_duplicate:
                logger.info(
                    "pdf_duplicate_detected: %s (canonical=%s)",
                    pdf_path, canonical_document_id,
                    extra={"file_path": str(pdf_path), "canonical_document_id": str(canonical_document_id)},
                )
                return _with(summary, duplicate_detected=summary.duplicate_detected + 1)

            # Only canonical documents get IOC extraction — a duplicate's IOCs
            # would be identical to its canonical counterpart's, and it isn't
            # independently searchable anyway.
            self._extract_and_store_iocs(resolved_path, extracted_text)
            logger.info("pdf_indexed: %s", pdf_path, extra={"file_path": str(pdf_path)})
            return _with(summary, indexed=summary.indexed + 1)
        except (OSError, PdfReadError, DependencyError) as exception:
            logger.warning(
                "pdf_indexing_failed: %s (%s)",
                pdf_path,
                exception,
                extra={"file_path": str(pdf_path), "error": str(exception)},
            )
            return _with(summary, failed=summary.failed + 1)

    def _extract_and_store_iocs(self, resolved_path: Path, extracted_text: str) -> None:
        """Parse the extracted text for IOCs and link them to their document record.

        The document row is looked up by its stable file path immediately after the
        upsert above, so no change was needed to the existing document repository.
        """

        document_id = self._ioc_repository.find_document_id_by_file_path(str(resolved_path))
        if document_id is None:
            logger.warning(
                "ioc_linking_skipped_document_not_found: %s",
                resolved_path,
                extra={"file_path": str(resolved_path)},
            )
            return
        iocs = extract_iocs(extracted_text)
        self._ioc_repository.replace_iocs_for_document(document_id, iocs.as_type_value_pairs())

        # Classified investigation entities, written alongside the raw
        # IOCs rather than instead of them: the IOCs keep backing
        # full-text search, these back the Analysis views. A failure here
        # must never cost the ingestion -- the report and its searchable
        # text are the primary artefacts, and entities can be rebuilt at
        # any time from the stored text.
        from app.modules.report_intelligence.repositories.entity_repository import (
            replace_entities_for_document,
        )

        try:
            platform = self._session.execute(
                select(ReportIntelligenceDocument.platform).where(
                    ReportIntelligenceDocument.id == document_id
                )
            ).scalar_one_or_none()
            replace_entities_for_document(
                self._session, document_id, extracted_text, platform=platform,
            )
        except Exception:  # noqa: BLE001
            logger.exception("entity_extraction_failed", extra={"document_id": str(document_id)})


def _with(summary: IngestionSummary, **changes: int) -> IngestionSummary:
    """Return a copy of an immutable IngestionSummary with the given counters replaced."""

    return replace(summary, **changes)


def _decrypt_succeeded(reader: PdfReader, password: str) -> bool:
    """Attempt decryption with a supplied password, never raising on a wrong one."""

    try:
        result = reader.decrypt(password)
    except (PdfReadError, NotImplementedError, ValueError):
        return False
    return result != PasswordType.NOT_DECRYPTED


def _sha256_of_file(pdf_path: Path) -> str:
    """Compute the SHA-256 checksum of a PDF's original bytes without loading it whole."""

    digest = hashlib.sha256()
    with pdf_path.open("rb") as source:
        for chunk in iter(lambda: source.read(_CHUNK_SIZE_BYTES), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _serializable_metadata(reader: PdfReader) -> dict[str, object] | None:
    """Convert PDF document-info metadata into a JSON-serializable plain dict."""

    document_info = reader.metadata
    if document_info is None:
        return None
    metadata: dict[str, object] = {}
    for key, value in document_info.items():
        normalized_key = _strip_nul_bytes(key.lstrip("/")) if isinstance(key, str) else str(key)
        is_json_native = isinstance(value, (str, int, float, bool)) or value is None
        normalized_value = value if is_json_native else str(value)
        if isinstance(normalized_value, str):
            normalized_value = _strip_nul_bytes(normalized_value)
        metadata[normalized_key] = normalized_value
    return metadata or None


def _strip_nul_bytes(value: str) -> str:
    """Remove NUL characters PostgreSQL text columns reject, e.g. from malformed PDFs."""

    return value.replace("\x00", "")


def _platform_from_filename(filename_stem: str) -> str:
    """Derive a lightweight platform label from the first meaningful filename token."""

    normalized_stem = _COMPLAINT_PATTERN.sub("", filename_stem)
    normalized_stem = _DATE_STYLE_COMPLAINT_PATTERN.sub("", normalized_stem)
    ignored_tokens = {"analysis", "complaint", "cmp", "report", "investigation"}
    for token in re.split(r"[-_\s]+", normalized_stem):
        candidate = token.strip()
        has_letter = any(character.isalpha() for character in candidate)
        if candidate and candidate.lower() not in ignored_tokens and has_letter:
            return candidate
    return "unknown"


def _complaint_number_from_filename(filename_stem: str) -> str | None:
    """Extract a complaint identifier when the filename provides one."""

    explicit_match = _COMPLAINT_PATTERN.search(filename_stem)
    if explicit_match is not None:
        return f"CMP-{explicit_match.group(1).replace('_', '-')}"
    date_style_match = _DATE_STYLE_COMPLAINT_PATTERN.search(filename_stem)
    if date_style_match is not None:
        return date_style_match.group(1).replace("_", "-")
    return None
