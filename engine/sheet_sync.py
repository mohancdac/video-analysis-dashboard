import os
import re
import csv
import io
import time
import json
import shutil
import hashlib
import logging
from datetime import datetime
from typing import Optional, Dict, Any
from urllib.parse import urlparse
import requests

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RULES_DIR = os.path.join(BASE_DIR, "rules")
DEFAULT_CSV_PATH = os.path.join(RULES_DIR, "seed_accounts.csv")
CONFIG_PATH = os.path.join(RULES_DIR, "sheet_sync_config.json")
REQUIRED_COLUMNS = ["Url"]

# Cache for rate-limiting JIT requests
_LAST_JIT_TIME = 0.0

def load_sync_config() -> Dict[str, Any]:
    """Loads sheet sync configuration and state from disk."""
    default_cfg = {
        "sheet_url": os.environ.get("GOOGLE_SHEET_SEED_URL", ""),
        "auto_sync": True,
        "interval_hours": 4,
        "last_sync_time": None,
        "last_sync_hash": None,
        "last_sync_status": "Idle",
        "account_count": 0
    }
    if not os.path.exists(CONFIG_PATH):
        return default_cfg
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            cfg = json.load(f)
            # Merge with defaults to ensure all keys present
            default_cfg.update(cfg)
            return default_cfg
    except Exception as e:
        logging.warning(f"Failed to read sheet sync config: {e}")
        return default_cfg


def save_sync_config(cfg: Dict[str, Any]) -> bool:
    """Persists sheet sync configuration to disk."""
    try:
        os.makedirs(os.path.dirname(CONFIG_PATH), exist_ok=True)
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2)
        return True
    except Exception as e:
        logging.error(f"Failed to save sheet sync config: {e}")
        return False


def format_google_sheet_csv_url(sheet_url: str) -> str:
    """
    Converts standard Google Sheet viewing/editing URL into a direct CSV export URL.
    Examples:
      - https://docs.google.com/spreadsheets/d/{ID}/edit#gid=0 -> .../export?format=csv&gid=0
      - https://docs.google.com/spreadsheets/d/{ID}/pubhtml -> .../pub?output=csv
    """
    if not sheet_url or "docs.google.com/spreadsheets" not in sheet_url:
        return sheet_url

    if "output=csv" in sheet_url or "format=csv" in sheet_url:
        return sheet_url

    match = re.search(r"/spreadsheets/d/([a-zA-Z0-9-_]+)", sheet_url)
    if not match:
        return sheet_url

    sheet_id = match.group(1)
    gid = "0"
    gid_match = re.search(r"[#&?]gid=([0-9]+)", sheet_url)
    if gid_match:
        gid = gid_match.group(1)

    return f"https://docs.google.com/spreadsheets/d/{sheet_id}/export?format=csv&gid={gid}"


def normalize_seed_row(row: dict) -> dict:
    """Cleans up phone numbers, usernames, and login URLs."""
    cleaned = dict(row)
    url = (cleaned.get("Url") or cleaned.get("url") or "").strip()
    # Normalize registration paths to standard login paths
    if "#/register" in url:
        url = re.sub(r"#/register(\?[^#]*)?", "#/login", url)
    elif "/register" in url and "#" not in url:
        url = re.sub(r"/register(\?[^#]*)?", "/login", url)
    cleaned["Url"] = url

    # Clean mobile number
    mobile = str(cleaned.get("Mobile Number", "")).strip()
    if mobile.endswith(".0"):
        mobile = mobile[:-2]
    cleaned["Mobile Number"] = mobile
    return cleaned


def sync_seed_accounts_from_sheet(sheet_url: Optional[str] = None, target_csv_path: str = DEFAULT_CSV_PATH, force: bool = False) -> dict:
    """
    Synchronizes seed credentials from a Google Sheet directly into rules/seed_accounts.csv.
    Employs SHA-256 delta checks, schema guards, atomic file swap, and creates .bak safety copy.
    """
    cfg = load_sync_config()
    url = sheet_url or cfg.get("sheet_url") or os.environ.get("GOOGLE_SHEET_SEED_URL")
    if not url:
        return {
            "success": False,
            "message": "No Google Sheet URL provided or configured.",
            "count": 0
        }

    export_url = format_google_sheet_csv_url(url)
    logging.info(f"Syncing seed accounts from Google Sheet: {export_url}")

    try:
        resp = requests.get(export_url, timeout=12)
        if resp.status_code != 200:
            msg = f"Google Sheets returned HTTP {resp.status_code}. Ensure Link Sharing is set to 'Anyone with the link can view'."
            cfg["last_sync_status"] = f"Error: HTTP {resp.status_code}"
            save_sync_config(cfg)
            return {"success": False, "message": msg, "count": 0}

        content = resp.content.decode("utf-8-sig", errors="ignore").strip()
        if not content:
            return {"success": False, "message": "Google Sheet returned empty data.", "count": 0}

        # Calculate SHA-256 content digest for zero-waste delta sync
        current_hash = hashlib.sha256(content.encode("utf-8")).hexdigest()
        if not force and current_hash == cfg.get("last_sync_hash") and os.path.exists(target_csv_path):
            logging.info("✔ Seed accounts Google Sheet unchanged. Skipping disk rewrite.")
            cfg["last_sync_time"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            cfg["last_sync_status"] = "Active (Up to date)"
            save_sync_config(cfg)
            return {
                "success": True,
                "message": "Already up to date. No changes detected in Google Sheet.",
                "count": cfg.get("account_count", 0),
                "unchanged": True
            }

        # Validate CSV structure
        f_in = io.StringIO(content)
        reader = csv.DictReader(f_in)
        headers = reader.fieldnames or []
        headers_lower = [h.strip().lower() for h in headers]

        if "url" not in headers_lower:
            msg = f"Sheet is missing required 'Url' column. Found: {', '.join(headers)}"
            cfg["last_sync_status"] = "Error: Missing 'Url' header"
            save_sync_config(cfg)
            return {"success": False, "message": msg, "count": 0}

        rows = list(reader)
        valid_rows = []
        for r in rows:
            url_val = (r.get("Url") or r.get("url") or "").strip()
            name_val = (r.get("Name") or r.get("name") or "").strip()
            if url_val or name_val:
                valid_rows.append(normalize_seed_row(r))

        # Safeguard: Do not wipe local seed accounts if Google Sheet has too few records
        if len(valid_rows) < 5 and os.path.exists(target_csv_path):
            msg = f"Google Sheet contains only {len(valid_rows)} accounts. Aborting sync to prevent accidental wipeout."
            logging.warning(msg)
            cfg["last_sync_status"] = "Warning: Sheet has <5 accounts"
            save_sync_config(cfg)
            return {"success": False, "message": msg, "count": len(valid_rows)}

        # Atomic File Swap with .bak protection
        os.makedirs(os.path.dirname(target_csv_path), exist_ok=True)
        tmp_path = target_csv_path + ".tmp"
        bak_path = target_csv_path + ".bak"

        if os.path.exists(target_csv_path):
            shutil.copyfile(target_csv_path, bak_path)

        with open(tmp_path, "w", encoding="utf-8", newline="") as f_out:
            if valid_rows:
                writer = csv.DictWriter(f_out, fieldnames=headers)
                writer.writeheader()
                writer.writerows(valid_rows)
            else:
                f_out.write(content + "\n")

        # Atomic OS-level swap
        os.replace(tmp_path, target_csv_path)

        # Update persistent config
        cfg["sheet_url"] = url
        cfg["last_sync_hash"] = current_hash
        cfg["last_sync_time"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        cfg["last_sync_status"] = f"Success ({len(valid_rows)} accounts)"
        cfg["account_count"] = len(valid_rows)
        save_sync_config(cfg)

        logging.info(f"✔ Successfully synced {len(valid_rows)} seed accounts from Google Sheet to {target_csv_path}")
        return {
            "success": True,
            "message": f"Successfully synced {len(valid_rows)} seed accounts from Google Sheet!",
            "count": len(valid_rows),
            "last_sync": cfg["last_sync_time"]
        }

    except Exception as e:
        logging.error(f"Google Sheet Sync failed: {e}")
        cfg["last_sync_status"] = f"Error: {str(e)}"
        save_sync_config(cfg)
        return {
            "success": False,
            "message": f"Network or parsing error syncing from Google Sheet: {str(e)}",
            "count": 0
        }


def jit_sync_for_domain(target_domain: str) -> bool:
    """
    Just-in-Time (JIT) sync trigger when a crawler encounters an unknown target domain.
    Rate-limited to prevent hammering Google Sheets more than once every 60 seconds.
    """
    global _LAST_JIT_TIME
    now = time.time()
    if now - _LAST_JIT_TIME < 60:
        return False

    cfg = load_sync_config()
    if not cfg.get("auto_sync", True) or not cfg.get("sheet_url"):
        return False

    logging.info(f"[JIT Seed Sync] Target domain '{target_domain}' missing from local cache. Triggering JIT Google Sheet refresh...")
    _LAST_JIT_TIME = now
    res = sync_seed_accounts_from_sheet(sheet_url=cfg.get("sheet_url"), force=True)
    return res.get("success", False)


if __name__ == "__main__":
    import sys
    test_url = sys.argv[1] if len(sys.argv) > 1 else None
    res = sync_seed_accounts_from_sheet(test_url, force=True)
    print(res)
