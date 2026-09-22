import os
import re
import csv
import io
import shutil
import logging
import requests

DEFAULT_CSV_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), "rules", "seed_accounts.csv")
REQUIRED_COLUMNS = ["Name", "Url", "Password"]


def format_google_sheet_csv_url(sheet_url: str) -> str:
    """
    Converts standard Google Sheet viewing/editing URL into a direct CSV export URL.
    Examples:
      - https://docs.google.com/spreadsheets/d/{ID}/edit#gid=0 -> .../export?format=csv&gid=0
      - https://docs.google.com/spreadsheets/d/{ID}/pubhtml -> .../pub?output=csv
    """
    if not sheet_url or "docs.google.com/spreadsheets" not in sheet_url:
        return sheet_url

    # Check for /pub?output=csv
    if "output=csv" in sheet_url or "format=csv" in sheet_url:
        return sheet_url

    # Extract spreadsheet ID
    match = re.search(r"/spreadsheets/d/([a-zA-Z0-9-_]+)", sheet_url)
    if not match:
        return sheet_url

    sheet_id = match.group(1)
    gid = "0"
    gid_match = re.search(r"[#&?]gid=([0-9]+)", sheet_url)
    if gid_match:
        gid = gid_match.group(1)

    return f"https://docs.google.com/spreadsheets/d/{sheet_id}/export?format=csv&gid={gid}"


def sync_seed_accounts_from_sheet(sheet_url: str = None, target_csv_path: str = DEFAULT_CSV_PATH) -> dict:
    """
    Synchronizes seed credentials from a Google Sheet directly into rules/seed_accounts.csv.
    Backs up the existing file before overwriting.
    """
    url = sheet_url or os.environ.get("GOOGLE_SHEET_SEED_URL")
    if not url:
        return {
            "success": False,
            "message": "No Google Sheet URL provided. Set GOOGLE_SHEET_SEED_URL or pass the URL directly.",
            "count": 0
        }

    export_url = format_google_sheet_csv_url(url)
    logging.info(f"Syncing seed accounts from Google Sheet: {export_url}")

    try:
        resp = requests.get(export_url, timeout=15)
        if resp.status_code != 200:
            return {
                "success": False,
                "message": f"Google Sheets returned HTTP {resp.status_code}. Ensure the sheet has Link Sharing set to 'Anyone with the link can view'.",
                "count": 0
            }

        content = resp.content.decode("utf-8-sig", errors="ignore")
        if not content.strip():
            return {"success": False, "message": "Google Sheet returned empty data.", "count": 0}

        # Validate CSV structure
        f_in = io.StringIO(content)
        reader = csv.DictReader(f_in)
        headers = reader.fieldnames or []

        # Case-insensitive header check
        headers_lower = [h.strip().lower() for h in headers]
        missing = [req for req in REQUIRED_COLUMNS if req.lower() not in headers_lower]
        if missing:
            return {
                "success": False,
                "message": f"Sheet is missing required columns: {', '.join(missing)}. Found: {', '.join(headers)}",
                "count": 0
            }

        # Count valid rows
        rows = list(reader)
        valid_rows = [r for r in rows if any(r.values()) and (r.get("Url") or r.get("Name"))]

        if not valid_rows:
            return {"success": False, "message": "No valid credential rows found in sheet.", "count": 0}

        # Safe backup before saving
        if os.path.exists(target_csv_path):
            backup_path = target_csv_path + ".bak"
            shutil.copyfile(target_csv_path, backup_path)

        # Write clean updated CSV
        os.makedirs(os.path.dirname(target_csv_path), exist_ok=True)
        with open(target_csv_path, "w", encoding="utf-8", newline="") as f_out:
            f_out.write(content.strip() + "\n")

        logging.info(f"✔ Successfully synced {len(valid_rows)} seed accounts from Google Sheet to {target_csv_path}")
        return {
            "success": True,
            "message": f"Successfully synced {len(valid_rows)} seed accounts from Google Sheet!",
            "count": len(valid_rows)
        }

    except Exception as e:
        logging.error(f"Google Sheet Sync failed: {e}")
        return {
            "success": False,
            "message": f"Network or parsing error syncing from Google Sheet: {str(e)}",
            "count": 0
        }


if __name__ == "__main__":
    import sys
    test_url = sys.argv[1] if len(sys.argv) > 1 else None
    res = sync_seed_accounts_from_sheet(test_url)
    print(res)
