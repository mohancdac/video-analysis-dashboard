"""Best-effort filename metadata extraction for report-intelligence PDFs.

The expected convention is a dash-delimited stem such as:

    Telegram-94-2026-29062026-HitmanTossKing-23July2026.pdf
    Telegram-94-2026-29June2026-VenusCricketTrader-23July2026-Protect.pdf

    platform                -> "Telegram"
    complaint_number         -> "94-2026"
    complaint_received_date  -> the earliest date-looking token
    report_name              -> "HitmanTossKing" / "VenusCricketTrader"
    report_submission_date  -> the latest date-looking token

The received date and submission date may each be written either as eight plain
digits ("29062026") or as day+month-name+year ("29June2026") -- both styles are
recognized at either position. Trailing tokens after the submission date (e.g.
"-Protect") are ignored. Any deviation from this convention is handled
gracefully: whichever pieces can be recognized are returned, and every
unresolved piece is simply left as ``None``. Parsing never raises so ingestion
can continue on unknown filename formats.
"""

import re
from dataclasses import dataclass
from datetime import date, datetime

_DDMMYYYY_PATTERN = re.compile(r"^\d{8}$")
_DAY_MONTHNAME_YEAR_PATTERN = re.compile(r"^(\d{1,2})([A-Za-z]+)(\d{4})$")


@dataclass(frozen=True, slots=True)
class FilenameMetadata:
    """Represent whichever filename-derived fields could be recognized."""

    platform: str | None = None
    complaint_number: str | None = None
    complaint_received_date: date | None = None
    report_name: str | None = None
    report_submission_date: date | None = None


def parse_filename_metadata(filename_stem: str) -> FilenameMetadata:
    """Parse the dash-delimited filename convention, never raising on unknown formats."""

    tokens = [token for token in filename_stem.split("-") if token != ""]
    if len(tokens) < 2:
        return FilenameMetadata()

    platform = tokens[0] or None
    received_index, submission_index = _classify_date_tokens(tokens)

    complaint_number = None
    if received_index is not None and received_index > 1:
        complaint_number = "-".join(tokens[1:received_index]) or None
    elif received_index is None and submission_index is not None and submission_index > 1:
        complaint_number = "-".join(tokens[1:submission_index]) or None

    complaint_received_date = (
        _parse_date_token(tokens[received_index]) if received_index is not None else None
    )
    report_submission_date = (
        _parse_date_token(tokens[submission_index]) if submission_index is not None else None
    )

    report_name = _extract_report_name(
        tokens=tokens,
        received_index=received_index,
        submission_index=submission_index,
    )

    return FilenameMetadata(
        platform=platform,
        complaint_number=complaint_number,
        complaint_received_date=complaint_received_date,
        report_name=report_name,
        report_submission_date=report_submission_date,
    )


def _classify_date_tokens(tokens: list[str]) -> tuple[int | None, int | None]:
    """Classify date-looking tokens into (received_index, submission_index).

    Either date style (eight digits, or day+month-name+year) is accepted at
    either position. With two or more date-looking tokens, the earliest is the
    received date and the latest is the submission date. With exactly one, its
    style decides the role: an all-digit token is treated as a received date
    (matching the historical numeric-received-date convention), and a
    month-name token is treated as a submission date.
    """

    date_positions = [
        index for index, token in enumerate(tokens) if _parse_date_token(token) is not None
    ]
    if len(date_positions) >= 2:
        return date_positions[0], date_positions[-1]
    if len(date_positions) == 1:
        index = date_positions[0]
        if _DDMMYYYY_PATTERN.match(tokens[index]):
            return index, None
        return None, index
    return None, None


def _extract_report_name(
    *, tokens: list[str], received_index: int | None, submission_index: int | None
) -> str | None:
    """Return whichever middle tokens sit between the recognized date markers."""

    start = (received_index + 1) if received_index is not None else 1
    end = submission_index if submission_index is not None else len(tokens)
    if start >= end:
        return None
    return "-".join(tokens[start:end]) or None


def _parse_date_token(token: str) -> date | None:
    """Parse a token as either an eight-digit date or a day+month-name+year date."""

    return _parse_ddmmyyyy(token) or _parse_day_monthname_year(token)


def _parse_ddmmyyyy(token: str) -> date | None:
    """Parse an eight-digit DDMMYYYY token into a date, returning None on failure."""

    if _DDMMYYYY_PATTERN.match(token) is None:
        return None
    try:
        day, month, year = int(token[0:2]), int(token[2:4]), int(token[4:8])
        return date(year, month, day)
    except ValueError:
        return None


def _parse_day_monthname_year(token: str) -> date | None:
    """Parse a DMonthYYYY token (e.g. '23July2026') into a date, returning None on failure."""

    match = _DAY_MONTHNAME_YEAR_PATTERN.match(token)
    if match is None:
        return None
    day_text, month_name, year_text = match.groups()
    try:
        parsed = datetime.strptime(f"{day_text} {month_name} {year_text}", "%d %B %Y")
        return parsed.date()
    except ValueError:
        return None
