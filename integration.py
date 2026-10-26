import os
import time
import logging
import requests

import json
from datetime import datetime, timezone

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Auto-load .env if present
if os.path.exists(".env"):
    try:
        with open(".env", "r", encoding="utf-8") as _env_f:
            for _line in _env_f:
                _line = _line.strip()
                if _line and not _line.startswith("#") and "=" in _line:
                    _k, _v = _line.split("=", 1)
                    os.environ.setdefault(_k.strip(), _v.strip().strip("'\""))
    except Exception:
        pass

# Default OG-PRATS Callback Endpoint
OG_PRATS_CALLBACK_URL = os.environ.get(
    "OG_PRATS_CALLBACK_URL", 
    "http://10.244.0.148:8000/api/v1/ingestion/web-investigator/callback"
)

CALLBACK_HISTORY_FILE = "outputs/callback_history.json"

def _append_callback_log(entry: dict):
    try:
        history = []
        if os.path.exists(CALLBACK_HISTORY_FILE):
            try:
                with open(CALLBACK_HISTORY_FILE, "r", encoding="utf-8") as f:
                    history = json.load(f)
            except Exception:
                history = []
        history.insert(0, entry)
        history = history[:100]  # retain last 100 entries
        with open(CALLBACK_HISTORY_FILE, "w", encoding="utf-8") as f:
            json.dump(history, f, indent=2)
    except Exception as log_err:
        logger.warning(f"Could not persist callback log: {log_err}")

def get_callback_history(limit: int = 50) -> list:
    if os.path.exists(CALLBACK_HISTORY_FILE):
        try:
            with open(CALLBACK_HISTORY_FILE, "r", encoding="utf-8") as f:
                logs = json.load(f)
                return logs[:limit]
        except Exception:
            return []
    return []

def send_web_investigator_callback(
    complaint_number: str,
    channel: str,
    status: str,
    report_file_path: str = None,
    error: str = None,
    job_id: str = None,
    target_id: str = None,
    max_retries: int = 3,
    callback_url: str = None,
    custom_filename: str = None
) -> bool:
    """
    Sends forensic evidence callback to OG-PRATS web-investigator endpoint via multipart/form-data.
    
    Fields supported:
      - complaint_number (str, required): e.g. '194' or '194-2026'
      - channel (str, required): The target URL analyzed
      - status (str, required): 'completed' | 'failed'
      - error (str, optional): Reason for failure (required if status='failed')
      - job_id (str, optional): Echoed back from original job
      - target_id (str, optional): Echoed back from original target
      - file (binary, required if status='completed'): PDF or DOCX evidence report
      - filename (str, optional): Standardized report filename (e.g. Web-OGAI_2026_397-12102026-In999uu-11Oct2026.docx)
    """
    url = callback_url or OG_PRATS_CALLBACK_URL
    status_clean = status.strip().lower()
    
    # Resolve upload filename conforming to official OGAI specification
    upload_filename = None
    if report_file_path:
        if custom_filename:
            upload_filename = custom_filename
        else:
            base_name = os.path.basename(report_file_path)
            if base_name in ["evidence_report.docx", "evidence.docx", "evidence_report.pdf"]:
                clean_target = str(channel or "").replace("https://", "").replace("http://", "").split("/")[0].replace("www.", "")
                clean_slug = clean_target.split(".")[0].capitalize() if clean_target else "Target"
                now_str = datetime.now().strftime("%d%b%Y")
                yr_str = str(datetime.now().year)
                c_part = str(complaint_number).split("-")[0].strip() if complaint_number else "Case"
                file_ext = os.path.splitext(report_file_path)[1].lower() or ".docx"
                upload_filename = f"Web-OGAI_{yr_str}_{c_part}-{clean_slug}-{now_str}{file_ext}"
            else:
                upload_filename = base_name

        # Sanitize to ensure clean filename across OS and filesystems
        upload_filename = upload_filename.replace("/", "_").replace("\\", "_")

    data = {
        "complaint_number": str(complaint_number),
        "channel": str(channel),
        "status": status_clean,
        "complaint_id": str(complaint_number),
        "url": str(channel)
    }
    
    if upload_filename:
        data["filename"] = upload_filename
    
    if job_id:
        data["job_id"] = str(job_id)
    if target_id:
        data["target_id"] = str(target_id)
    if error and status_clean == "failed":
        data["error"] = str(error)

    logger.info(f"Preparing OG-PRATS callback for Complaint #{complaint_number}, Target: {channel}, Status: {status_clean}, File: {upload_filename or 'None'}")

    last_status = "Connection Error / Timeout"
    last_preview = f"Failed after {max_retries} attempts"

    for attempt in range(1, max_retries + 1):
        try:
            if status_clean == "completed" and report_file_path and os.path.exists(report_file_path):
                file_ext = os.path.splitext(report_file_path)[1].lower()
                mime_type = "application/pdf" if file_ext == ".pdf" else "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
                
                with open(report_file_path, "rb") as report_file:
                    files = {
                        "file": (upload_filename or os.path.basename(report_file_path), report_file, mime_type)
                    }
                    resp = requests.post(url, data=data, files=files, timeout=60)
            else:
                if status_clean == "completed" and not report_file_path:
                    logger.warning(f"Status is 'completed' but no report_file_path provided or found at {report_file_path}")
                resp = requests.post(url, data=data, timeout=30)
                
            if resp.status_code in [200, 201, 202, 204]:
                logger.info(f"✅ Callback successfully sent to OG-PRATS (Status: {resp.status_code}): {resp.text[:200]}")
                _append_callback_log({
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "complaint_number": str(complaint_number),
                    "channel": str(channel),
                    "status": status_clean,
                    "job_id": job_id,
                    "target_id": target_id,
                    "report_file": upload_filename or (os.path.basename(report_file_path) if report_file_path else None),
                    "http_status": f"HTTP {resp.status_code} OK",
                    "success": True,
                    "response_preview": resp.text[:250]
                })
                return {"success": True, "http_status": resp.status_code, "response_preview": resp.text[:250]}
            else:
                last_status = f"HTTP {resp.status_code} Server Error"
                last_preview = resp.text[:250]
                logger.warning(f"⚠️ OG-PRATS callback attempt {attempt}/{max_retries} returned HTTP {resp.status_code}: {resp.text[:300]}")
                
        except requests.exceptions.RequestException as e:
            last_status = "Connection Error / Timeout"
            last_preview = str(e)[:250]
            logger.error(f"❌ OG-PRATS callback attempt {attempt}/{max_retries} connection failed: {e}")
            
        if attempt < max_retries:
            backoff_sleep = 2 ** attempt
            logger.info(f"Retrying callback in {backoff_sleep} seconds...")
            time.sleep(backoff_sleep)
            
    logger.error(f"🚨 Failed to send OG-PRATS callback for {channel} after {max_retries} attempts.")
    _append_callback_log({
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "complaint_number": str(complaint_number),
        "channel": str(channel),
        "status": status_clean,
        "job_id": job_id,
        "target_id": target_id,
        "report_file": upload_filename or (os.path.basename(report_file_path) if report_file_path else None),
        "http_status": last_status,
        "success": False,
        "response_preview": last_preview
    })
    return {"success": False, "http_status": last_status, "response_preview": last_preview}

# Backward compatibility alias
def push_evidence_to_cms(complaint_id: str, report_data: dict):
    """Legacy helper preserved for backward compatibility."""
    logger.info(f"push_evidence_to_cms called for complaint {complaint_id}.")


_OG_PRATS_ANALYSTS_CACHE = {}
_OG_PRATS_ANALYSTS_CACHE_TIME = 0

def resolve_og_prats_analyst(complaint_number: str, target_url: str) -> tuple:
    """
    Looks up the assigned analyst from OG-PRATS performance work-items.
    Returns (analyst_name, analyst_username) or (None, None).
    """
    global _OG_PRATS_ANALYSTS_CACHE, _OG_PRATS_ANALYSTS_CACHE_TIME
    try:
        now = time.time()
        # Cache mapping for 60 seconds
        if not _OG_PRATS_ANALYSTS_CACHE or (now - _OG_PRATS_ANALYSTS_CACHE_TIME) > 60:
            base_url = "http://10.244.0.148:8000/api/v1"
            login_res = requests.post(
                f"{base_url}/auth/login",
                json={"username_or_email": "satyam", "password": "satyam12"},
                timeout=3
            )
            if login_res.status_code == 200:
                token = login_res.json().get("data", {}).get("access_token")
                headers = {"Authorization": f"Bearer {token}"}
                users_res = requests.get(f"{base_url}/users", headers=headers, timeout=3)
                users_map = {u["id"]: u for u in users_res.json().get("data", [])} if users_res.status_code == 200 else {}
                
                perf_res = requests.get(f"{base_url}/dashboard/analyst-report-performance", headers=headers, timeout=3)
                work_items = perf_res.json().get("data", {}).get("work_items", []) if perf_res.status_code == 200 else []
                
                mapping = {}
                for it in work_items:
                    c = str(it.get("complaint_number", "")).strip()
                    u = str(it.get("target_name", "")).strip().rstrip("/")
                    clean_u = u.replace("https://", "").replace("http://", "").replace("www.", "")
                    analyst = users_map.get(it.get("analyst_id"), {})
                    if analyst:
                        a_name = analyst.get("full_name") or analyst.get("username")
                        a_user = analyst.get("username")
                        mapping[(c, clean_u)] = (a_name, a_user)
                        domain = clean_u.split("/")[0]
                        mapping[(c, domain)] = (a_name, a_user)
                _OG_PRATS_ANALYSTS_CACHE = mapping
                _OG_PRATS_ANALYSTS_CACHE_TIME = now

        c_key = str(complaint_number or "").strip()
        t_clean = str(target_url or "").strip().rstrip("/").replace("https://", "").replace("http://", "").replace("www.", "")
        t_domain = t_clean.split("/")[0]
        
        match = _OG_PRATS_ANALYSTS_CACHE.get((c_key, t_clean)) or _OG_PRATS_ANALYSTS_CACHE.get((c_key, t_domain))
        if match:
            return match
    except Exception as e:
        logger.warning(f"Could not resolve analyst from OG-PRATS for {complaint_number} / {target_url}: {e}")
    return (None, None)

