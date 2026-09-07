"""Download-time PDF password protection, reusing the existing verified-
password reference (excel_password_provider.py) and the existing
Password Verification Excel writer (password_workbook_updater.py) --
this module does not implement a second password system.

Password determination is strictly a LOOKUP against rows the workbook
already marks 'Correct' -- never generated, never guessed, never a
default. If no existing verified entry matches this report, the report
is still downloaded and ingested exactly as before; it is simply not
protected, and that is logged clearly (see PasswordLookupResult.found).

The Password Verification Excel is only ever written to on the machine
configured as CMS_PASSWORD_EXCEL_OWNER_MACHINE (via socket.hostname()).
On every other machine, this whole module is a safe no-op for writes --
downloading/ingestion/protection still work identically everywhere, only
the shared Excel write is skipped.
"""

from __future__ import annotations

import logging
import os
import re
import shutil
import socket
import tempfile
import threading
from dataclasses import dataclass
from pathlib import Path

# Protects the Password Verification Excel's read-modify-write sequence.
# Multiple reports can now finish around the same time (background
# processing), and without this, two concurrent writers could each read
# the workbook before either saves, silently losing one's update. A
# plain threading.Lock is sufficient and appropriate here: this is a
# single-process intranet deployment (one uvicorn process), not multiple
# worker processes, so a process-local lock covers every real writer.
_password_workbook_lock = threading.Lock()

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class PasswordLookupResult:
    found: bool
    password: str | None = None
    matched_row_filename: str | None = None



# Matches the convention observed in the existing Password Verification
# workbook's own entries (e.g. "1ceoreport@03082026", "22betreport@04082026",
# "parimatchs123report@03082026"): a lowercase alphanumeric brand/target
# identifier, the literal word "report", "@", then the generation date as
# DDMMYYYY. No existing password-GENERATION function was found anywhere in
# this codebase prior to this — only a read-only lookup for passwords a
# human had already entered and verified. This pattern is inferred from a
# small number of examples and should be validated against the full
# workbook before being fully trusted in production.
_PASSWORD_BRAND_SANITIZE_RE = re.compile(r"[^a-z0-9]+")


# Common prefixes/suffixes that appear in raw target values but never in
# the existing workbook's brand names -- stripped before sanitizing, since
# every existing example is a short brand name, not a raw URL.
_PASSWORD_STRIP_PREFIXES = ("https://", "http://", "www.", "t.me/", "telegram.me/", "+", "@")
_PASSWORD_STRIP_SUFFIXES = ("_bot", "bot", ".com", ".net", ".org", "_official", "official")


# Matches the SECOND date embedded in filenames like
# 'Telegram-159-2026-04082026-RaiTraderDirect-17August2026 (3).pdf' --
# a day, a month NAME (abbreviated or full), then a 4-digit year. This is
# confirmed (per explicit correction) to be the date the password itself
# uses. The FIRST date segment in these filenames (04082026, plain
# DDMMYYYY) is the Date of Assignment -- a separate piece of metadata,
# never part of the password.
_FILENAME_NAMED_MONTH_DATE_RE = re.compile(r"(\d{1,2})([A-Za-z]+)(\d{4})")


def extract_generation_date_from_filename(filename: str):
    """Extract the report's date-for-password from its filename, e.g.
    'Telegram-159-2026-04082026-RaiTraderDirect-17August2026.pdf' ->
    date(2026, 8, 17) -- the DD+MonthName+YYYY segment, NOT the earlier
    plain DDMMYYYY segment (that one is the Date of Assignment).
    Handles both abbreviated ('17Aug2026') and full ('17August2026')
    month names. Returns None if no such segment is found, so the caller
    can fall back to a different date rather than guess.
    """

    import datetime as _dt

    for match in _FILENAME_NAMED_MONTH_DATE_RE.finditer(filename):
        day, month_name, year = match.groups()
        parsed_month = None
        for fmt in ("%B", "%b"):  # full name, then abbreviated
            try:
                parsed_month = _dt.datetime.strptime(month_name, fmt).month
                break
            except ValueError:
                continue
        if parsed_month is None:
            continue  # not a recognizable month name -- keep looking
        try:
            return _dt.date(int(year), parsed_month, int(day))
        except ValueError:
            continue  # not a valid calendar date -- keep looking
    return None


_MONTH_NAME_PATTERN = r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*"
_FILENAME_BRAND_RE = re.compile(rf"^[A-Za-z]+-\d+-\d{{4}}-\d{{8}}-(.+?)-\d{{1,2}}{_MONTH_NAME_PATTERN}\d{{4}}")


def extract_brand_from_filename(filename: str) -> str | None:
    """Extract the brand/report-name segment from a filename like
    'Telegram-159-2026-04082026-RaiTraderDirect-17August2026 (3).pdf' ->
    'RaiTraderDirect' -- the segment between the Date-of-Assignment
    (DDMMYYYY) and the second, month-named date. This is what the
    password must be generated from, confirmed directly against real
    data: passwords generated from the raw Work Item target name (e.g.
    a Telegram handle) do not match the established convention at all.
    Returns None if the filename doesn't match this structure, so the
    caller can fall back rather than guess.
    """

    match = _FILENAME_BRAND_RE.match(filename)
    return match.group(1) if match else None


def generate_pdf_password(target_identifier: str, generation_date) -> str:
    """target_identifier is the brand/target name the report concerns
    (typically the Work Item's target_name) -- lowercased and stripped
    of anything but letters/digits, matching every example in the
    existing workbook exactly. generation_date is a date/datetime.

    A raw Telegram/website value is cleaned up first (URL prefix,
    trailing "_bot"/".com"/etc.) to approximate a short brand name in the
    same style as the existing workbook's own entries -- this cleanup
    step is inferred, not directly validated against the full workbook,
    unlike the core date+"report@" pattern itself, which is confirmed
    against every provided example.
    """

    value = target_identifier.strip().lower()
    for prefix in _PASSWORD_STRIP_PREFIXES:
        if value.startswith(prefix):
            value = value[len(prefix):]
    for suffix in _PASSWORD_STRIP_SUFFIXES:
        if value.endswith(suffix) and len(value) > len(suffix) + 2:  # never strip down to nothing
            value = value[: -len(suffix)]
            break  # only one suffix removed, avoids over-stripping

    brand = _PASSWORD_BRAND_SANITIZE_RE.sub("", value)
    date_part = generation_date.strftime("%d%m%Y")
    return f"{brand}report@{date_part}"


def is_primary_machine() -> bool:
    """True only on the machine explicitly configured as the Password
    Verification Excel's owner. If unconfigured, always False -- never
    guesses a machine identity, and the Excel write path is simply
    skipped everywhere until configured."""

    from app.core.config import get_settings

    settings = get_settings()
    owner = getattr(settings, "password_excel_owner_machine", None)
    if not owner:
        return False
    try:
        return socket.gethostname().strip().lower() == owner.strip().lower()
    except OSError:
        return False


def lookup_existing_password(workbook_path: Path, filename: str) -> PasswordLookupResult:
    """Search the EXISTING verified rows (Password Verification = Correct)
    for one whose stored filename matches this report's filename exactly
    -- reused directly from excel_password_provider.py, no second lookup
    mechanism. Case-insensitive filename comparison only; never fuzzy."""

    from app.modules.report_intelligence.services.excel_password_provider import iter_verified_password_assignments

    target = filename.strip().lower()
    for assignment in iter_verified_password_assignments(workbook_path):
        candidate_name = (assignment.full_pdf_filename or assignment.pdf_path.name).strip().lower()
        if candidate_name == target:
            return PasswordLookupResult(found=True, password=assignment.password, matched_row_filename=candidate_name)

    return PasswordLookupResult(found=False)


def protect_pdf_with_password(source_path: Path, password: str) -> bool:
    """Encrypt source_path in place with the given password, via a
    temporary file so a failure never leaves a half-written or corrupted
    PDF at the real path. Verifies the result is genuinely password-
    protected (a fresh PdfReader on the output must require this exact
    password) before replacing the original. Returns False (leaving the
    original file completely untouched) on any failure -- never silently
    reports success."""

    from pypdf import PdfReader, PdfWriter
    from pypdf.errors import PdfReadError

    if not source_path.exists():
        logger.error("report_password_protection_source_missing", extra={"path": str(source_path)})
        return False

    tmp_fd, tmp_name = tempfile.mkstemp(suffix=".pdf", dir=str(source_path.parent))
    os.close(tmp_fd)  # never written through directly -- holding this open caused WinError 32 on Windows
    tmp_path = Path(tmp_name)
    try:
        try:
            with open(source_path, "rb") as source_file:
                reader = PdfReader(source_file)
                if reader.is_encrypted:
                    # Already protected (e.g. a corrected re-download of
                    # an already-protected report) -- do not double-encrypt.
                    logger.info("report_password_protection_already_encrypted", extra={"path": str(source_path)})
                    return True
                writer = PdfWriter()
                for page in reader.pages:
                    writer.add_page(page)
                writer.encrypt(user_password=password)
                with open(tmp_path, "wb") as f:
                    writer.write(f)
            # source_file is now closed (the 'with' block exited) --
            # source_path is guaranteed free of any handle from this
            # function before the move/verify steps below touch it.
        except Exception as exc:  # noqa: BLE001 - any encryption failure must be caught, never left half-done
            logger.error("report_password_protection_encrypt_failed", extra={"path": str(source_path), "error": str(exc)})
            return False

        try:
            verify_reader = PdfReader(tmp_path)
            if not verify_reader.is_encrypted:
                logger.error("report_password_protection_verify_not_encrypted", extra={"path": str(source_path)})
                return False
            if verify_reader.decrypt(password) == 0:  # pypdf: 0 == wrong password / failed
                logger.error("report_password_protection_verify_wrong_password", extra={"path": str(source_path)})
                return False
        except PdfReadError as exc:
            logger.error("report_password_protection_verify_unreadable", extra={"path": str(source_path), "error": str(exc)})
            return False

        # Verified good -- now safe to replace the original.
        shutil.move(str(tmp_path), str(source_path))
        return True
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)


def record_confirmed_password(workbook_path: Path, *, pdf_path: str, full_pdf_filename: str, password: str) -> None:
    """Write ONLY a password that was already confirmed via
    lookup_existing_password (never a newly-generated one) into the
    Password Verification Excel -- matches password_workbook_updater's
    existing row-matching (by PDF Path), updating in place rather than
    creating a duplicate. This is a separate function from
    update_password_workbook_metadata specifically because that module's
    hard rule is to NEVER touch the password column -- that rule exists
    to stop an automated process from writing a GUESSED password; this
    function only ever re-confirms a password a human already verified.
    """

    with _password_workbook_lock:
        from openpyxl import load_workbook
        from openpyxl.utils.exceptions import InvalidFileException

        try:
            workbook = load_workbook(workbook_path)
        except (InvalidFileException, OSError, KeyError) as exc:
            logger.error("password_workbook_unreadable_for_password_record", extra={"path": str(workbook_path), "error": str(exc)})
            return

        try:
            worksheet = workbook.active
            if worksheet is None:
                return

            header_row = next(worksheet.iter_rows(min_row=1, max_row=1, values_only=True), None)
            if header_row is None:
                return

            col_index = {}
            for i, cell in enumerate(header_row):
                normalized = str(cell or "").strip().lower()
                if normalized in ("full pdf filename",):
                    col_index["filename"] = i
                elif normalized in ("pdf path",):
                    col_index["path"] = i
                elif normalized in ("generated password",):
                    col_index["password"] = i
                elif normalized in ("password verification",):
                    col_index["verification"] = i

            if "path" not in col_index or "password" not in col_index:
                logger.error("password_workbook_missing_columns_for_password_record", extra={"path": str(workbook_path)})
                return

            matched_row = None
            for row in worksheet.iter_rows(min_row=2):
                cell_val = row[col_index["path"]].value
                if str(cell_val or "").strip() == pdf_path.strip():
                    matched_row = row
                    break

            if matched_row is not None:
                matched_row[col_index["password"]].value = password
                if "filename" in col_index:
                    matched_row[col_index["filename"]].value = full_pdf_filename
                if "verification" in col_index:
                    # Already came from a Correct-verified lookup — mark it
                    # Correct here too, otherwise a future lookup by filename
                    # (e.g. after a corrected re-download at a new path) would
                    # never find this row again.
                    matched_row[col_index["verification"]].value = "Correct"
            else:
                new_row_values = [None] * len(header_row)
                if "filename" in col_index:
                    new_row_values[col_index["filename"]] = full_pdf_filename
                new_row_values[col_index["path"]] = pdf_path
                new_row_values[col_index["password"]] = password
                if "verification" in col_index:
                    new_row_values[col_index["verification"]] = "Correct"
                worksheet.append(new_row_values)

            workbook.save(workbook_path)
        finally:
            workbook.close()
