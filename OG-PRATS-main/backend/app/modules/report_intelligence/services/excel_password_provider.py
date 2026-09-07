"""Read verified PDF passwords from a `Password_Verification.xlsx` workbook.

Only rows whose `Password Verification` column reads `Correct` are yielded. Any
row with missing/unreadable required fields, or an unreadable workbook itself, is
logged and skipped -- this provider never raises so a single bad row or a missing
column cannot halt the whole batch.
"""

import logging
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException

logger = logging.getLogger(__name__)

_VERIFIED_STATUS = "correct"

# Maps a normalized (lowercased, stripped) header cell to the field it feeds.
_COLUMN_ALIASES: dict[str, str] = {
    "platform": "platform",
    "full pdf filename": "full_pdf_filename",
    "generated password": "password",
    "password verification": "verification_status",
    "pdf path": "pdf_path",
}
_REQUIRED_FIELDS = {"password", "verification_status", "pdf_path"}


@dataclass(frozen=True, slots=True)
class PasswordAssignment:
    """Represent one workbook row confirmed to hold a correct PDF password."""

    platform: str | None
    full_pdf_filename: str | None
    password: str
    pdf_path: Path


def iter_verified_password_assignments(workbook_path: Path) -> Iterator[PasswordAssignment]:
    """Yield a `PasswordAssignment` for every row marked `Correct`, skipping the rest."""

    try:
        workbook = load_workbook(workbook_path, read_only=True, data_only=True)
    except (InvalidFileException, OSError, KeyError) as exception:
        logger.error(
            "password_workbook_unreadable",
            extra={"workbook_path": str(workbook_path), "error": str(exception)},
        )
        return

    try:
        worksheet = workbook.active
        if worksheet is None:
            logger.error(
                "password_workbook_has_no_active_sheet",
                extra={"workbook_path": str(workbook_path)},
            )
            return

        rows = worksheet.iter_rows(values_only=True)
        header_row = next(rows, None)
        if header_row is None:
            logger.error("password_workbook_is_empty", extra={"workbook_path": str(workbook_path)})
            return

        field_by_column_index = _map_header_to_fields(header_row)
        missing_fields = _REQUIRED_FIELDS - set(field_by_column_index.values())
        if missing_fields:
            logger.error(
                "password_workbook_missing_columns",
                extra={
                    "workbook_path": str(workbook_path),
                    "missing_fields": sorted(missing_fields),
                },
            )
            return

        for row_number, row in enumerate(rows, start=2):
            assignment = _row_to_assignment(row, field_by_column_index, row_number)
            if assignment is not None:
                yield assignment
    finally:
        workbook.close()


@dataclass(frozen=True, slots=True)
class PasswordRow:
    """One workbook row, regardless of verification status — used by the
    retry command to distinguish 'wrong password' from 'no entry at all'."""

    pdf_path: Path
    password: str | None
    verification_status: str


def iter_all_password_rows(workbook_path: Path) -> Iterator[PasswordRow]:
    """Yield every row with a usable pdf_path, whatever its verification
    status — unlike `iter_verified_password_assignments`, this does NOT
    filter to 'Correct' rows. Used only by the retry command to classify
    'still wrong password' vs 'missing password' vs 'now correct'."""

    try:
        workbook = load_workbook(workbook_path, read_only=True, data_only=True)
    except (InvalidFileException, OSError, KeyError) as exception:
        logger.error(
            "password_workbook_unreadable",
            extra={"workbook_path": str(workbook_path), "error": str(exception)},
        )
        return

    try:
        worksheet = workbook.active
        if worksheet is None:
            return
        rows = worksheet.iter_rows(values_only=True)
        header_row = next(rows, None)
        if header_row is None:
            return
        field_by_column_index = _map_header_to_fields(header_row)
        if "pdf_path" not in field_by_column_index.values():
            return

        for row in rows:
            values: dict[str, object] = {}
            for column_index, field_name in field_by_column_index.items():
                if column_index < len(row):
                    values[field_name] = row[column_index]
            pdf_path_text = _normalize_raw(values.get("pdf_path"))
            if not pdf_path_text:
                continue
            yield PasswordRow(
                pdf_path=Path(pdf_path_text),
                password=_normalize_raw(values.get("password")) or None,
                verification_status=_normalize(values.get("verification_status")),
            )
    finally:
        workbook.close()


def _map_header_to_fields(header_row: tuple[object, ...]) -> dict[int, str]:
    """Map each column index to its recognized field name, ignoring unknown columns."""

    field_by_column_index: dict[int, str] = {}
    for column_index, header_cell in enumerate(header_row):
        normalized_header = _normalize(header_cell)
        field_name = _COLUMN_ALIASES.get(normalized_header)
        if field_name is not None:
            field_by_column_index[column_index] = field_name
    return field_by_column_index


def _row_to_assignment(
    row: tuple[object, ...], field_by_column_index: dict[int, str], row_number: int
) -> PasswordAssignment | None:
    """Build a verified `PasswordAssignment` from one row, or None to skip it."""

    values: dict[str, object] = {}
    for column_index, field_name in field_by_column_index.items():
        if column_index < len(row):
            values[field_name] = row[column_index]

    verification_status = _normalize(values.get("verification_status"))
    if verification_status != _VERIFIED_STATUS:
        return None

    password = _normalize_raw(values.get("password"))
    pdf_path_text = _normalize_raw(values.get("pdf_path"))
    if not password or not pdf_path_text:
        logger.warning(
            "password_workbook_row_missing_required_value",
            extra={"row_number": row_number},
        )
        return None

    return PasswordAssignment(
        platform=_normalize_raw(values.get("platform")) or None,
        full_pdf_filename=_normalize_raw(values.get("full_pdf_filename")) or None,
        password=password,
        pdf_path=Path(pdf_path_text),
    )


def _normalize(value: object) -> str:
    """Lowercase and strip a cell value for case-insensitive comparisons."""

    return _normalize_raw(value).lower()


def _normalize_raw(value: object) -> str:
    """Stringify and strip a cell value, treating None as an empty string."""

    if value is None:
        return ""
    return str(value).strip()
