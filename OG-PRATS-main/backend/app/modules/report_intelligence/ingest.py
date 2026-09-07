"""Command-line entry points for PDF report-intelligence ingestion."""

import logging

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.database.session import create_session_factory
from app.modules.report_intelligence.services.excel_password_provider import (
    iter_verified_password_assignments,
)
from app.modules.report_intelligence.services.pdf_ingestion_service import (
    IngestionSummary,
    PdfIngestionService,
)


def main() -> None:
    """Index every configured source PDF and print an aggregate result."""

    settings = get_settings()
    configure_logging(settings.log_level)
    if settings.report_intelligence_source_dir is None:
        raise RuntimeError(
            "CMS_REPORT_INTELLIGENCE_SOURCE_DIR must be configured before indexing PDFs."
        )
    with create_session_factory()() as session:
        summary = PdfIngestionService(session).ingest_directory(
            settings.report_intelligence_source_dir
        )
    logging.getLogger(__name__).info("pdf_ingestion_completed", extra={"summary": summary})
    _print_summary("Directory PDF ingestion complete", summary)


def main_password_protected() -> None:
    """Decrypt and index every verified-password PDF, then print an aggregate result."""

    settings = get_settings()
    configure_logging(settings.log_level)
    if settings.report_intelligence_password_workbook is None:
        raise RuntimeError(
            "CMS_REPORT_INTELLIGENCE_PASSWORD_WORKBOOK must be configured before indexing "
            "password-protected PDFs."
        )
    assignments = (
        (assignment.pdf_path, assignment.password)
        for assignment in iter_verified_password_assignments(
            settings.report_intelligence_password_workbook
        )
    )
    with create_session_factory()() as session:
        summary = PdfIngestionService(session).ingest_password_protected_pdfs(assignments)
    logging.getLogger(__name__).info(
        "password_protected_pdf_ingestion_completed", extra={"summary": summary}
    )
    _print_summary("Password-protected PDF ingestion complete", summary)


def _print_summary(heading: str, summary: IngestionSummary) -> None:
    """Print a plain-language result to the console, independent of logging configuration."""

    print(f"\n{heading}")
    print(f"  Indexed successfully:     {summary.indexed}")
    print(f"  Duplicate (by content):   {summary.duplicate_detected}")
    print(f"  Already indexed (skipped):{summary.already_indexed_skipped}")
    print(f"  Skipped (encrypted):      {summary.encrypted_skipped}")
    print(f"  Skipped (no text found):  {summary.empty_skipped}")
    print(f"  Failed (wrong password):  {summary.decryption_failed}")
    print(f"  Failed (other errors):    {summary.failed}")


if __name__ == "__main__":
    main()
