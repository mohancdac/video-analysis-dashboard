"""Safely update the existing Password_Verification.xlsx with Daily
Report metadata — reusing the exact same header-alias detection pattern
as excel_password_provider.py's read side, so both stay consistent
about what each column means.

HARD RULE, enforced structurally, not just by convention: this module
never writes to the password column under any circumstance. The function
that would need to touch it doesn't exist here.

Matches an existing row by PDF Path (the strongest identifier the sheet
already has, since it's unique per report) — never creates a duplicate
row for a report that's already listed, and never deletes any existing
row or column.
"""

from __future__ import annotations

import logging
from pathlib import Path

from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException

logger = logging.getLogger(__name__)

# Same normalized-header aliasing as the read side, extended with the new
# metadata columns this task asks for. "password" is deliberately absent
# from every alias list below that this module's write path consults —
# there is no code path here that can resolve to the password column.
_EXISTING_COLUMN_ALIASES: dict[str, str] = {
    "platform": "platform",
    "full pdf filename": "full_pdf_filename",
    "pdf path": "pdf_path",
}

# New columns this module will add if not already present. Written with
# a human-readable header the same style as the existing sheet.
_NEW_COLUMNS: dict[str, str] = {
    "complaint_number": "Complaint Number",
    "date_of_assignment": "Date of Assignment",
    "date_of_report_generation": "Date of Report Generation",
    "date_of_submission": "Date of Submission",
    "document_url": "Document URL",
    "status": "Processing Status",
    "report_id": "Report Intelligence ID",
}


def _normalize(value: object) -> str:
    return str(value or "").strip().lower()


def update_password_workbook_metadata(
    workbook_path: Path,
    *,
    platform: str,
    full_pdf_filename: str,
    pdf_path: str,
    complaint_number: str | None,
    date_of_assignment: str | None,
    date_of_report_generation: str | None = None,
    date_of_submission: str | None,
    document_url: str | None,
    status: str,
    report_id: str | None,
) -> bool:
    """Update (or append) one row's metadata. Returns True on success,
    False if the workbook couldn't be read/written — logged, never
    raised, so a Password Excel problem never blocks the Daily Reports
    pipeline itself (the report is still downloaded/ingested either way).
    """

    from app.modules.report_intelligence.services.report_password_protection import _password_workbook_lock

    with _password_workbook_lock:
        if not workbook_path.is_file():
            logger.warning("password_workbook_not_found_for_update", extra={"workbook_path": str(workbook_path)})
            return False

        try:
            workbook = load_workbook(workbook_path)
        except (InvalidFileException, OSError, KeyError) as exc:
            logger.error("password_workbook_unreadable_for_update", extra={"workbook_path": str(workbook_path), "error": str(exc)})
            return False

        try:
            worksheet = workbook.active
            if worksheet is None:
                logger.error("password_workbook_has_no_active_sheet", extra={"workbook_path": str(workbook_path)})
                return False

            header_row = next(worksheet.iter_rows(min_row=1, max_row=1), None)
            if header_row is None:
                logger.error("password_workbook_is_empty", extra={"workbook_path": str(workbook_path)})
                return False

            header_cells = list(header_row)
            column_index_by_field: dict[str, int] = {}
            for cell in header_cells:
                normalized = _normalize(cell.value)
                field = _EXISTING_COLUMN_ALIASES.get(normalized)
                if field is not None:
                    column_index_by_field[field] = cell.column

            # Append any of the new metadata columns that don't already exist
            # under some recognizable name — check loosely so a pre-existing
            # differently-cased column isn't duplicated.
            existing_headers_normalized = {_normalize(c.value) for c in header_cells}
            next_col = worksheet.max_column + 1
            for field, header_label in _NEW_COLUMNS.items():
                if _normalize(header_label) in existing_headers_normalized or field in column_index_by_field:
                    continue
                worksheet.cell(row=1, column=next_col, value=header_label)
                column_index_by_field[field] = next_col
                next_col += 1

            pdf_path_column = column_index_by_field.get("pdf_path")
            if pdf_path_column is None:
                logger.error("password_workbook_missing_pdf_path_column", extra={"workbook_path": str(workbook_path)})
                return False

            # Find an existing row for this exact PDF path -- never create a
            # duplicate row for a report the sheet already lists.
            target_row_number: int | None = None
            for row in worksheet.iter_rows(min_row=2):
                cell = row[pdf_path_column - 1] if pdf_path_column - 1 < len(row) else None
                if cell is not None and _normalize(cell.value) == _normalize(pdf_path):
                    target_row_number = cell.row
                    break

            if target_row_number is None:
                target_row_number = worksheet.max_row + 1

            values_by_field = {
                "platform": platform,
                "full_pdf_filename": full_pdf_filename,
                "pdf_path": pdf_path,
                "complaint_number": complaint_number,
                "date_of_assignment": date_of_assignment,
                "date_of_report_generation": date_of_report_generation,
                "date_of_submission": date_of_submission,
                "document_url": document_url,
                "status": status,
                "report_id": report_id,
            }
            for field, value in values_by_field.items():
                column = column_index_by_field.get(field)
                if column is not None and value is not None:
                    worksheet.cell(row=target_row_number, column=column, value=value)

            workbook.save(workbook_path)
            return True
        except Exception as exc:  # noqa: BLE001 - never let a metadata-sheet problem block the pipeline
            logger.error("password_workbook_update_failed", extra={"workbook_path": str(workbook_path), "error": str(exc)})
            return False
        finally:
            workbook.close()
