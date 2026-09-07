"""Read the historical Assignment Status register into ComplaintRecord groups.

The register has one row per game/target line item, not one row per
complaint. A row with a value in S.No starts a new complaint; every row
below it without an S.No is a continuation row belonging to that same
complaint, until the next S.No appears.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

from openpyxl import load_workbook

# 0-indexed column positions in the "Status - <date>" sheets.
COL_DATE = 0
COL_SNO = 1
COL_FILE_NAME = 2
COL_GAME_NAME = 3
COL_PLATFORM_WEB = 4
COL_PLATFORM_ANDROID = 5
COL_PLATFORM_IOS = 6
COL_PLATFORM_TELEGRAM = 7
COL_TOTAL_COUNT = 8
COL_STATUS_WEB = 9
COL_STATUS_ANDROID = 10
COL_STATUS_IOS = 11
COL_STATUS_TELEGRAM = 12
COL_EFFECTIVE_STATUS = 13
COL_REMARKS = 14
COL_COMMUNICATION_MODE = 15
_EXPECTED_COLUMN_COUNT = 17


@dataclass(frozen=True, slots=True)
class ComplaintRow:
    """One game/target line item under a complaint."""

    file_name: str | None
    game_name: str | None
    platform_web: str | None
    platform_android: str | None
    platform_ios: str | None
    platform_telegram: str | None
    status_web: str | None
    status_android: str | None
    status_ios: str | None
    status_telegram: str | None
    effective_status: str | None
    remarks: str | None


@dataclass(slots=True)
class ComplaintRecord:
    """One historical complaint: its number, received date, and every row
    (its own first row plus any continuation rows) belonging to it."""

    complaint_number: str
    received_date: date | None
    rows: list[ComplaintRow] = field(default_factory=list)


def read_complaints(xlsx_path: Path, sheet_name: str) -> list[ComplaintRecord]:
    """Parse one status sheet into complaint groups, in row order."""

    workbook = load_workbook(xlsx_path, read_only=True, data_only=True)
    try:
        if sheet_name not in workbook.sheetnames:
            raise ValueError(f"Sheet '{sheet_name}' not found. Available: {workbook.sheetnames}")
        sheet = workbook[sheet_name]
        rows_iter = sheet.iter_rows(values_only=True)
        next(rows_iter, None)  # header row

        complaints: list[ComplaintRecord] = []
        current: ComplaintRecord | None = None

        for raw_row in rows_iter:
            if raw_row is None or all(cell is None for cell in raw_row):
                continue
            row = list(raw_row) + [None] * (_EXPECTED_COLUMN_COUNT - len(raw_row))

            sno = row[COL_SNO]
            if sno is not None and str(sno).strip():
                current = ComplaintRecord(
                    complaint_number=_clean_complaint_number(sno),
                    received_date=_clean_date(row[COL_DATE]),
                )
                complaints.append(current)

            if current is None:
                # Rows before any S.No has ever appeared — malformed leading
                # data; skip rather than guess, never crash the whole import.
                continue

            current.rows.append(_row_to_complaint_row(row))

        return complaints
    finally:
        workbook.close()


def _clean_complaint_number(value: object) -> str:
    """Collapse embedded newlines/whitespace; preserve the original format
    otherwise ('32/2026', '102-2026', '57/2026 (Ad-hoc)', ...) —
    complaint_number is a free-text field, so nothing is reformatted,
    except turning a whole-number float ('1.0') back into '1'."""

    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return " ".join(str(value).split())


def _clean_date(value: object) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return None


def _row_to_complaint_row(row: list) -> ComplaintRow:
    def s(v: object) -> str | None:
        if v is None:
            return None
        text = str(v).strip()
        return text or None

    return ComplaintRow(
        file_name=s(row[COL_FILE_NAME]),
        game_name=s(row[COL_GAME_NAME]),
        platform_web=s(row[COL_PLATFORM_WEB]),
        platform_android=s(row[COL_PLATFORM_ANDROID]),
        platform_ios=s(row[COL_PLATFORM_IOS]),
        platform_telegram=s(row[COL_PLATFORM_TELEGRAM]),
        status_web=s(row[COL_STATUS_WEB]),
        status_android=s(row[COL_STATUS_ANDROID]),
        status_ios=s(row[COL_STATUS_IOS]),
        status_telegram=s(row[COL_STATUS_TELEGRAM]),
        effective_status=s(row[COL_EFFECTIVE_STATUS]),
        remarks=s(row[COL_REMARKS]),
    )
