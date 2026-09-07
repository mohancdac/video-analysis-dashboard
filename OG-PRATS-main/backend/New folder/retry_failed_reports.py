"""Retry previously failed / wrong-password Report Intelligence PDFs.

    python retry_failed_reports.py

Reuses the EXISTING ingestion pipeline (`PdfIngestionService._ingest_pdf`)
for every actual decrypt/extract/hash/dedup/store step — this script only
decides WHICH files need retrying and classifies each per-file result. No
ingestion logic is duplicated or rewritten.

Idempotent and safe to re-run:
  - A file already present in `report_intelligence_documents` (by file_path)
    is skipped before any work happens — it is not "previously failed".
  - Content-based duplicate detection (already in the pipeline) still
    applies, so a retried PDF that duplicates an already-indexed report's
    content is recorded as prevented, never as a second document.

Classification per previously-unindexed PDF:
  Successfully Indexed    — decrypted (or was already unencrypted) and indexed
  Already Indexed         — file_path match found mid-run (race-safe)
  Duplicates Prevented    — same content as an existing report (by text hash)
  Still Wrong Password    — encrypted, a password was tried, decryption failed
  Missing Password        — encrypted, no row for this file in the workbook at all
  Corrupted / Unreadable  — the PDF itself cannot be opened/parsed
  Other Errors            — anything else (e.g. no extractable text)
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path

from pypdf import PdfReader
from pypdf.errors import DependencyError, PdfReadError
from sqlalchemy import select

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.database.session import create_session_factory
from app.models.report_intelligence_document import ReportIntelligenceDocument
from app.modules.report_intelligence.services.excel_password_provider import iter_all_password_rows
from app.modules.report_intelligence.services.pdf_ingestion_service import IngestionSummary, PdfIngestionService

logger = logging.getLogger(__name__)


@dataclass
class RetrySummary:
    previously_failed: int = 0
    retried: int = 0
    successfully_indexed: int = 0
    already_indexed: int = 0
    duplicates_prevented: int = 0
    still_wrong_password: int = 0
    missing_password: int = 0
    corrupted_unreadable: int = 0
    other_errors: int = 0
    still_wrong_password_files: list[str] = field(default_factory=list)
    missing_password_files: list[str] = field(default_factory=list)
    corrupted_files: list[str] = field(default_factory=list)
    other_error_files: list[str] = field(default_factory=list)


def main() -> None:
    settings = get_settings()
    configure_logging(settings.log_level)

    source_dir = settings.report_intelligence_source_dir
    password_workbook = settings.report_intelligence_password_workbook
    if source_dir is None:
        raise RuntimeError("CMS_REPORT_INTELLIGENCE_SOURCE_DIR must be configured.")
    if password_workbook is None:
        raise RuntimeError("CMS_REPORT_INTELLIGENCE_PASSWORD_WORKBOOK must be configured.")

    # Path -> most relevant password row (prefer 'correct' if a path
    # appears more than once, e.g. the workbook was corrected in place).
    password_by_path: dict[str, "object"] = {}
    for row in iter_all_password_rows(password_workbook):
        key = _path_key(row.pdf_path)
        existing = password_by_path.get(key)
        if existing is None or (existing.verification_status != "correct" and row.verification_status == "correct"):
            password_by_path[key] = row

    result = RetrySummary()

    with create_session_factory()() as session:
        already_indexed_paths = {
            str(path) for path in session.scalars(select(ReportIntelligenceDocument.file_path)).all()
        }
        service = PdfIngestionService(session)

        for pdf_path in sorted(Path(source_dir).rglob("*.pdf")):
            resolved = str(pdf_path.resolve())
            if resolved in already_indexed_paths:
                continue  # already succeeded — not part of this retry universe

            result.previously_failed += 1

            try:
                reader = PdfReader(pdf_path)
                is_encrypted = reader.is_encrypted
            except (OSError, PdfReadError, DependencyError) as exc:
                result.corrupted_unreadable += 1
                result.corrupted_files.append(str(pdf_path))
                logger.warning("retry_pdf_corrupted", extra={"file_path": str(pdf_path), "error": str(exc)})
                continue

            if not is_encrypted:
                # Unencrypted and still unindexed — some other prior failure
                # (e.g. no extractable text). Retry through the same
                # pipeline in case a since-fixed issue now resolves it.
                result.retried += 1
                _classify_and_record(service, pdf_path, password=None, result=result)
                continue

            row = password_by_path.get(_path_key(pdf_path))
            if row is None:
                result.missing_password += 1
                result.missing_password_files.append(str(pdf_path))
                continue
            if row.verification_status != "correct" or not row.password:
                result.still_wrong_password += 1
                result.still_wrong_password_files.append(str(pdf_path))
                continue

            result.retried += 1
            _classify_and_record(service, pdf_path, password=row.password, result=result)

        session.commit()

    _print_summary(result)


def _classify_and_record(
    service: PdfIngestionService, pdf_path: Path, *, password: str | None, result: RetrySummary
) -> None:
    """Run one file through the existing per-file ingestion method and
    translate its outcome into this retry's categories."""

    per_file = service._ingest_pdf(pdf_path, IngestionSummary(), password=password)  # noqa: SLF001 - intentional reuse
    if per_file.indexed:
        result.successfully_indexed += 1
    elif per_file.duplicate_detected:
        result.duplicates_prevented += 1
    elif per_file.already_indexed_skipped:
        result.already_indexed += 1
    elif per_file.decryption_failed:
        result.still_wrong_password += 1
        result.still_wrong_password_files.append(str(pdf_path))
    else:
        result.other_errors += 1
        result.other_error_files.append(str(pdf_path))


def _path_key(path: Path) -> str:
    return str(path).strip().lower()


def _print_summary(result: RetrySummary) -> None:
    print("\nReport Re-ingestion Summary")
    print("===========================\n")
    print(f"Previously Failed PDFs       : {result.previously_failed}")
    print(f"Retried                      : {result.retried}")
    print(f"Successfully Indexed         : {result.successfully_indexed}")
    print(f"Already Indexed              : {result.already_indexed}")
    print(f"Still Wrong Password         : {result.still_wrong_password}")
    print(f"Missing Password             : {result.missing_password}")
    print(f"Corrupted / Unreadable       : {result.corrupted_unreadable}")
    print(f"Other Errors                 : {result.other_errors}")
    print(f"Duplicates Prevented         : {result.duplicates_prevented}")

    def _list(label: str, files: list[str]) -> None:
        if not files:
            return
        print(f"\n{label} ({len(files)}):")
        for f in files:
            print(f"  - {f}")

    _list("Still Wrong Password", result.still_wrong_password_files)
    _list("Missing Password", result.missing_password_files)
    _list("Corrupted / Unreadable", result.corrupted_files)
    _list("Other Errors", result.other_error_files)


if __name__ == "__main__":
    main()
