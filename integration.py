import os
import time
import logging
import requests
import base64
import json
from datetime import datetime, timezone
from typing import Optional, Tuple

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


_OG_PRATS_TARGET_MAP = {}
_OG_PRATS_COMPLAINT_ASSIGNEES_MAP = {}
_OG_PRATS_GLOBAL_TARGET_MAP = {}
_OG_PRATS_USERS_CACHE = {}
_OG_PRATS_CACHE_TIME = 0

def resolve_analyst_from_bearer_token(auth_header: Optional[str]) -> Tuple[Optional[str], Optional[str]]:
    """
    Decodes an OG-PRATS or dashboard JWT bearer token from the Authorization header
    and resolves the investigator (name, username).
    """
    if not auth_header or not auth_header.startswith("Bearer "):
        return (None, None)
    token = auth_header[7:].strip()
    try:
        parts = token.split(".")
        if len(parts) >= 2:
            payload_b64 = parts[1]
            payload_b64 += "=" * (-len(payload_b64) % 4)
            payload = json.loads(base64.b64decode(payload_b64).decode("utf-8"))
            username = payload.get("username") or payload.get("sub")
            if username:
                username_clean = str(username).strip().lower()
                # Check known system mappings
                if username_clean in ("ajay", "cdac"):
                    return ("Ajay Kumar", "ajay")
                elif username_clean in ("srivalli", "srivalli12"):
                    return ("Srivalli", "srivalli12")
                elif username_clean in ("danush", "gopisettidanush"):
                    return ("Danush", "danush")
                elif username_clean in ("akshata", "akshata12"):
                    return ("Akshata", "Akshata12")
                elif username_clean in ("pranav", "pranav12"):
                    return ("Pranav", "pranav12")
                elif username_clean in ("trisha", "trisha12", "trishaponnana"):
                    return ("Trisha", "trisha12")
                elif username_clean in ("subramanyam", "subbu"):
                    return ("Subramanyam Kamboji", "subramanyam")
                elif username_clean in ("renuka",):
                    return ("Renuka", "renuka")
                elif username_clean in ("kartikeya", "kartikeyas"):
                    return ("Kartikeya", "kartikeya")
                elif username_clean in ("shivam", "shivam91"):
                    return ("Shivam", "shivam")
                elif username_clean in ("satyam",):
                    return ("Satyam", "satyam")
                else:
                    return (str(username).capitalize(), username_clean)
    except Exception as e:
        logger.warning(f"Could not parse Bearer token for analyst resolution: {e}")
    return (None, None)


def _refresh_og_prats_cache():
    """Refreshes users, complaints, and analyst-performance mappings from OG-PRATS."""
    global _OG_PRATS_TARGET_MAP, _OG_PRATS_COMPLAINT_ASSIGNEES_MAP, _OG_PRATS_GLOBAL_TARGET_MAP, _OG_PRATS_USERS_CACHE, _OG_PRATS_CACHE_TIME
    try:
        base_url = "http://10.244.0.148:8000/api/v1"
        login_res = requests.post(
            f"{base_url}/auth/login",
            json={"username_or_email": "satyam", "password": "satyam12"},
            timeout=4
        )
        if login_res.status_code != 200:
            return

        token = login_res.json().get("data", {}).get("access_token")
        headers = {"Authorization": f"Bearer {token}"}

        # 1. Fetch Users
        users_res = requests.get(f"{base_url}/users", headers=headers, timeout=4)
        users = users_res.json().get("data", []) if users_res.status_code == 200 else []
        users_by_id = {u["id"]: u for u in users if "id" in u}
        users_by_name = {str(u.get("full_name") or u.get("name") or "").lower().strip(): u for u in users}
        users_by_username = {str(u.get("username", "")).lower().strip(): u for u in users}
        _OG_PRATS_USERS_CACHE = users_by_id

        def resolve_user_tuple(user_id=None, name=None, username=None):
            if user_id and user_id in users_by_id:
                u = users_by_id[user_id]
                u_name = u.get("full_name") or u.get("name") or u.get("username")
                u_user = u.get("username")
                if str(u_user).lower() in ("ajay", "cdac") or "ajay" in str(u_name).lower():
                    return ("Ajay Kumar", "ajay")
                return (u_name, u_user)
            if username:
                u_clean = str(username).lower().strip()
                if u_clean in ("ajay", "cdac"):
                    return ("Ajay Kumar", "ajay")
                if u_clean in users_by_username:
                    u = users_by_username[u_clean]
                    return (u.get("full_name") or u.get("name") or u.get("username"), u.get("username"))
            if name:
                n_clean = str(name).lower().strip()
                if "ajay" in n_clean:
                    return ("Ajay Kumar", "ajay")
                if n_clean in users_by_name:
                    u = users_by_name[n_clean]
                    return (u.get("full_name") or u.get("name") or u.get("username"), u.get("username"))
            return (None, None)

        target_map = {}
        complaint_assignees = {}
        global_target_map = {}

        # 2. Fetch Complaints (all active complaints)
        complaints_res = requests.get(f"{base_url}/complaints?limit=250", headers=headers, timeout=5)
        complaints = complaints_res.json().get("data", []) if complaints_res.status_code == 200 else []

        for c in complaints:
            c_num = str(c.get("complaint_number", "")).strip()
            c_short = c_num.split("-")[0].strip() if "-" in c_num else c_num
            assignees = c.get("assignees", [])

            # Map specific work items
            for wi in c.get("work_items", []):
                label = str(wi.get("label", "")).strip()
                t_id = str(wi.get("id") or wi.get("target_id") or "").strip()
                u_clean = label.replace("https://", "").replace("http://", "").replace("www.", "").rstrip("/")
                dom = u_clean.split("/")[0] if u_clean else ""
                
                u_tuple = resolve_user_tuple(wi.get("assigned_to_user_id"), wi.get("assigned_to_name"))
                if u_tuple[0]:
                    if c_num and u_clean: target_map[(c_num, u_clean)] = u_tuple
                    if c_short and u_clean: target_map[(c_short, u_clean)] = u_tuple
                    if c_num and dom: target_map[(c_num, dom)] = u_tuple
                    if c_short and dom: target_map[(c_short, dom)] = u_tuple
                    if t_id: target_map[t_id] = u_tuple
                    if u_clean: global_target_map[u_clean] = u_tuple
                    if dom: global_target_map[dom] = u_tuple

            # Map complaint-level assignees
            if assignees:
                # If Ajay is an assignee, prioritize attributing to Ajay
                ajay_assignee = next((a for a in assignees if "ajay" in str(a).lower()), None)
                chosen = ajay_assignee or assignees[0]
                c_tuple = resolve_user_tuple(name=str(chosen))
                if c_tuple[0]:
                    complaint_assignees[c_num] = c_tuple
                    complaint_assignees[c_short] = c_tuple

        # 3. Fetch Analyst Report Performance
        perf_res = requests.get(f"{base_url}/dashboard/analyst-report-performance", headers=headers, timeout=4)
        perf_items = perf_res.json().get("data", {}).get("work_items", []) if perf_res.status_code == 200 else []

        for it in perf_items:
            c = str(it.get("complaint_number", "")).strip()
            c_s = c.split("-")[0].strip() if "-" in c else c
            u = str(it.get("target_name", "")).strip().rstrip("/")
            clean_u = u.replace("https://", "").replace("http://", "").replace("www.", "")
            domain = clean_u.split("/")[0]
            a_id = it.get("analyst_id")
            u_tuple = resolve_user_tuple(user_id=a_id)
            if u_tuple[0]:
                if c and clean_u: target_map[(c, clean_u)] = u_tuple
                if c_s and clean_u: target_map[(c_s, clean_u)] = u_tuple
                if c and domain: target_map[(c, domain)] = u_tuple
                if c_s and domain: target_map[(c_s, domain)] = u_tuple
                if clean_u: global_target_map[clean_u] = u_tuple
                if domain: global_target_map[domain] = u_tuple

        _OG_PRATS_TARGET_MAP = target_map
        _OG_PRATS_COMPLAINT_ASSIGNEES_MAP = complaint_assignees
        _OG_PRATS_GLOBAL_TARGET_MAP = global_target_map
        _OG_PRATS_CACHE_TIME = time.time()
        logger.info(f"✅ Refreshed OG-PRATS analyst cache: {len(target_map)} targets, {len(complaint_assignees)} complaints mapped.")
    except Exception as e:
        logger.warning(f"Failed to refresh OG-PRATS analyst cache: {e}")


def resolve_og_prats_analyst(
    complaint_number: Optional[str] = None, 
    target_url: Optional[str] = None,
    target_id: Optional[str] = None,
    auth_header: Optional[str] = None
) -> Tuple[Optional[str], Optional[str]]:
    """
    Dynamically looks up and resolves the assigned investigator / analyst from OG-PRATS.
    Matches across:
      1. Bearer token in request header (who is logged in in OG-PRATS)
      2. Direct target_id in OG-PRATS work items
      3. (complaint_number, clean_url) or (complaint_number, domain)
      4. (short_complaint_number, clean_url) or (short_complaint_number, domain)
      5. Complaint-level assigned analyst (e.g. 317, 314, 301 -> Ajay Kumar)
      6. Global target URL match across all active complaints
    Returns (analyst_name, analyst_username) or (None, None).
    """
    global _OG_PRATS_TARGET_MAP, _OG_PRATS_COMPLAINT_ASSIGNEES_MAP, _OG_PRATS_GLOBAL_TARGET_MAP, _OG_PRATS_CACHE_TIME
    
    # 1. First priority: Bearer token from the caller
    if auth_header:
        token_analyst = resolve_analyst_from_bearer_token(auth_header)
        if token_analyst[0]:
            return token_analyst

    try:
        now = time.time()
        # Refresh cache every 60 seconds or on first access
        if not _OG_PRATS_TARGET_MAP or (now - _OG_PRATS_CACHE_TIME) > 60:
            _refresh_og_prats_cache()

        # 2. Check direct target_id
        if target_id and str(target_id) in _OG_PRATS_TARGET_MAP:
            return _OG_PRATS_TARGET_MAP[str(target_id)]

        c_key = str(complaint_number or "").strip()
        c_short = c_key.split("-")[0].strip() if "-" in c_key else c_key
        t_clean = str(target_url or "").strip().rstrip("/").replace("https://", "").replace("http://", "").replace("www.", "")
        t_domain = t_clean.split("/")[0] if t_clean else ""

        # 3. Check (complaint, target) mappings
        match = (
            (c_key and t_clean and _OG_PRATS_TARGET_MAP.get((c_key, t_clean)))
            or (c_short and t_clean and _OG_PRATS_TARGET_MAP.get((c_short, t_clean)))
            or (c_key and t_domain and _OG_PRATS_TARGET_MAP.get((c_key, t_domain)))
            or (c_short and t_domain and _OG_PRATS_TARGET_MAP.get((c_short, t_domain)))
        )
        if match:
            return match

        # 4. Check complaint-level assignees
        if c_key and c_key in _OG_PRATS_COMPLAINT_ASSIGNEES_MAP:
            return _OG_PRATS_COMPLAINT_ASSIGNEES_MAP[c_key]
        if c_short and c_short in _OG_PRATS_COMPLAINT_ASSIGNEES_MAP:
            return _OG_PRATS_COMPLAINT_ASSIGNEES_MAP[c_short]

        # 5. Check global target match
        if t_clean and t_clean in _OG_PRATS_GLOBAL_TARGET_MAP:
            return _OG_PRATS_GLOBAL_TARGET_MAP[t_clean]
        if t_domain and t_domain in _OG_PRATS_GLOBAL_TARGET_MAP:
            return _OG_PRATS_GLOBAL_TARGET_MAP[t_domain]

    except Exception as e:
        logger.warning(f"Could not resolve analyst from OG-PRATS for {complaint_number} / {target_url}: {e}")

    return (None, None)

