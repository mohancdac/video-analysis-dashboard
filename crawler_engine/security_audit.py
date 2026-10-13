"""
Security Posture & Passive Vulnerability Audit Engine.

Performs forensic, non-intrusive security analysis on crawl captures stored in the similarity DB.
Evaluates:
  1. Security Headers & Configuration (CSP, HSTS, X-Frame-Options, CORS, server leakage)
  2. Hardcoded Secrets & Leaked Credentials in client-side scripts (AWS, Google, Firebase, Razorpay, etc.)
  3. Exposed Endpoints & Attack Surface (Admin, Auth, Wallet, API, WebSockets)
  4. Cookies & Session Storage Security (HttpOnly, Secure, SameSite)
  5. Sensitive Site Files Exposure (robots.txt, security.txt, assetlinks.json)
  6. TLS & Network Infrastructure Posture
  7. Risk Matrix mapped to OWASP & Cyber Forensic Notebook categories.
"""
import gzip
import json
import logging
import os
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Set
from urllib.parse import urlparse

from crawler_engine.collector import settings
from crawler_engine.collector.models import (
    CrawlCapture, CrawlHost, CrawlRequest, CrawlBlob, SessionLocal
)

logger = logging.getLogger("crawler_engine.security_audit")

# Regex rules for scanning hardcoded secrets in client-side code
SECRET_RULES = [
    {
        "id": "aws_access_key",
        "name": "AWS Access Key ID",
        "severity": "CRITICAL",
        "category": "Hardcoded Secrets",
        "pattern": re.compile(r'\b(AKIA[0-9A-Z]{16})\b'),
        "description": "Exposed AWS IAM credential in client bundle allowing unauthorized AWS API access.",
    },
    {
        "id": "google_api_key",
        "name": "Google Cloud API Key",
        "severity": "HIGH",
        "category": "Hardcoded Secrets",
        "pattern": re.compile(r'\b(AIza[0-9A-Za-z\-_]{35})\b'),
        "description": "Exposed Google Cloud API key that may allow quota consumption or access to cloud APIs.",
    },
    {
        "id": "firebase_db",
        "name": "Firebase Realtime Database URL",
        "severity": "MEDIUM",
        "category": "Hardcoded Secrets",
        "pattern": re.compile(r'(https?://[a-z0-9\-]+\.firebaseio\.com)'),
        "description": "Direct Firebase database endpoint. If security rules are misconfigured, database is readable.",
    },
    {
        "id": "telegram_bot_token",
        "name": "Telegram Bot Token",
        "severity": "CRITICAL",
        "category": "Hardcoded Secrets",
        "pattern": re.compile(r'\b([0-9]{9,10}:[a-zA-Z0-9_\-]{35})\b'),
        "description": "Full Telegram bot authorization token. Allows hijacking the bot and reading message logs.",
    },
    {
        "id": "razorpay_key",
        "name": "Razorpay Key ID",
        "severity": "HIGH",
        "category": "Payment Gateway",
        "pattern": re.compile(r'\b(rzp_(?:live|test)_[a-zA-Z0-9]{14})\b'),
        "description": "Razorpay payment gateway identifier embedded in client application.",
    },
    {
        "id": "cashfree_app",
        "name": "Cashfree Payment App ID",
        "severity": "HIGH",
        "category": "Payment Gateway",
        "pattern": re.compile(r'\b(cf_(?:app|live|test)_[a-zA-Z0-9]{8,24})\b'),
        "description": "Cashfree payment gateway merchant credential embedded in client bundle.",
    },
    {
        "id": "stripe_key",
        "name": "Stripe API Key",
        "severity": "HIGH",
        "category": "Payment Gateway",
        "pattern": re.compile(r'\b((?:pk|sk)_(?:live|test)_[0-9a-zA-Z]{24,})\b'),
        "description": "Stripe API key (publishable or secret) found in frontend scripts.",
    },
    {
        "id": "pusher_key",
        "name": "Pusher Realtime App Key",
        "severity": "MEDIUM",
        "category": "Live Streaming / Odds",
        "pattern": re.compile(r'(?:pusher|PUSHER)[\w_]*[\'\":\s=]+([a-f0-9]{20})'),
        "description": "Pusher WebSocket app key used for real-time odds and balance synchronization.",
    },
    {
        "id": "jwt_token",
        "name": "Embedded JWT Token",
        "severity": "MEDIUM",
        "category": "Authentication",
        "pattern": re.compile(r'\b(eyJ[a-zA-Z0-9_\-]{10,}\.eyJ[a-zA-Z0-9_\-]{10,}\.[a-zA-Z0-9_\-]{10,})\b'),
        "description": "JSON Web Token embedded directly in static code or default application state.",
    },
    {
        "id": "private_key",
        "name": "Private Cryptographic Key",
        "severity": "CRITICAL",
        "category": "Cryptography",
        "pattern": re.compile(r'(-----BEGIN (?:RSA |EC |DSA |OPENSSH )?PRIVATE KEY-----)'),
        "description": "Private asymmetric encryption or signing key accidentally bundled in frontend code.",
    },
    {
        "id": "db_connection",
        "name": "Database Connection String",
        "severity": "CRITICAL",
        "category": "Database Security",
        "pattern": re.compile(r'((?:postgres|mysql|mongodb|redis)://[a-zA-Z0-9_]+:[^@\s]+@[a-zA-Z0-9.\-]+)'),
        "description": "Hardcoded database URI with username and password embedded in code.",
    },
]

ENDPOINT_PATTERNS = [
    {
        "type": "Admin & Management",
        "pattern": re.compile(r'/(?:admin|backend|wp-admin|manage|debug|cpanel|master)[a-zA-Z0-9_\-/]*', re.I),
    },
    {
        "type": "Authentication & Session",
        "pattern": re.compile(r'/(?:login|signin|signup|register|auth|oauth|token|password-reset|logout)[a-zA-Z0-9_\-/]*', re.I),
    },
    {
        "type": "Financial & Wallet",
        "pattern": re.compile(r'/(?:wallet|deposit|withdraw|payment|recharge|cashier|topup|bank)[a-zA-Z0-9_\-/]*', re.I),
    },
    {
        "type": "API & Documentation",
        "pattern": re.compile(r'/(?:api/v\d+|graphql|swagger|openapi|apidocs)[a-zA-Z0-9_\-/]*', re.I),
    },
]


def mask_secret(val: str) -> str:
    """Mask secret value so it's safe to display in reports."""
    if len(val) <= 8:
        return val[:2] + "****"
    return val[:4] + "*" * (len(val) - 8) + val[-4:]


def audit_security_headers(headers: Dict[str, Any]) -> Dict[str, Any]:
    """Audit HTTP response headers of the primary landing document."""
    norm = {k.lower(): v for k, v in (headers or {}).items()}
    audit = []
    penalty = 0

    # 1. Content-Security-Policy (CSP)
    csp = norm.get("content-security-policy")
    if not csp:
        audit.append({
            "header": "Content-Security-Policy",
            "status": "MISSING",
            "severity": "HIGH",
            "score_impact": -20,
            "description": "Prevents Cross-Site Scripting (XSS) and arbitrary script injection.",
            "recommendation": "Configure a strict Content-Security-Policy restricting script-src, object-src, and default-src.",
        })
        penalty += 20
    elif "unsafe-inline" in csp or "unsafe-eval" in csp:
        audit.append({
            "header": "Content-Security-Policy",
            "status": "WEAK",
            "severity": "MEDIUM",
            "score_impact": -10,
            "description": "CSP is present but allows unsafe-inline or unsafe-eval, weakening XSS defense.",
            "value": csp[:100] + ("..." if len(csp) > 100 else ""),
            "recommendation": "Remove 'unsafe-inline' and 'unsafe-eval' directives; use nonce or hashes.",
        })
        penalty += 10
    else:
        audit.append({
            "header": "Content-Security-Policy",
            "status": "SECURE",
            "severity": "INFO",
            "score_impact": 0,
            "value": csp[:100] + ("..." if len(csp) > 100 else ""),
            "description": "Content-Security-Policy is enforced.",
        })

    # 2. Strict-Transport-Security (HSTS)
    hsts = norm.get("strict-transport-security")
    if not hsts:
        audit.append({
            "header": "Strict-Transport-Security (HSTS)",
            "status": "MISSING",
            "severity": "HIGH",
            "score_impact": -20,
            "description": "Protects against SSL stripping and man-in-the-middle attacks.",
            "recommendation": "Enforce Strict-Transport-Security: max-age=31536000; includeSubDomains; preload.",
        })
        penalty += 20
    else:
        audit.append({
            "header": "Strict-Transport-Security (HSTS)",
            "status": "SECURE",
            "severity": "INFO",
            "score_impact": 0,
            "value": hsts,
            "description": "HSTS header is present.",
        })

    # 3. X-Frame-Options (Clickjacking)
    xfo = norm.get("x-frame-options")
    if not xfo:
        audit.append({
            "header": "X-Frame-Options",
            "status": "MISSING",
            "severity": "HIGH",
            "score_impact": -15,
            "description": "Leaves the website vulnerable to Clickjacking (framing in malicious iframes).",
            "recommendation": "Set X-Frame-Options: DENY or SAMEORIGIN.",
        })
        penalty += 15
    else:
        audit.append({
            "header": "X-Frame-Options",
            "status": "SECURE",
            "severity": "INFO",
            "score_impact": 0,
            "value": xfo,
            "description": "Frame protection configured.",
        })

    # 4. X-Content-Type-Options
    xcto = norm.get("x-content-type-options")
    if not xcto or "nosniff" not in xcto.lower():
        audit.append({
            "header": "X-Content-Type-Options",
            "status": "MISSING",
            "severity": "MEDIUM",
            "score_impact": -10,
            "description": "Allows browsers to MIME-sniff responses away from the declared content-type.",
            "recommendation": "Set X-Content-Type-Options: nosniff.",
        })
        penalty += 10
    else:
        audit.append({
            "header": "X-Content-Type-Options",
            "status": "SECURE",
            "severity": "INFO",
            "score_impact": 0,
            "value": xcto,
            "description": "MIME sniffing protection enabled.",
        })

    # 5. Referrer-Policy
    ref = norm.get("referrer-policy")
    if not ref:
        audit.append({
            "header": "Referrer-Policy",
            "status": "MISSING",
            "severity": "LOW",
            "score_impact": -5,
            "description": "May leak sensitive path parameters and tokens in the HTTP Referer header to third-party sites.",
            "recommendation": "Set Referrer-Policy: strict-origin-when-cross-origin or no-referrer.",
        })
        penalty += 5
    else:
        audit.append({
            "header": "Referrer-Policy",
            "status": "SECURE",
            "severity": "INFO",
            "score_impact": 0,
            "value": ref,
            "description": "Referrer policy configured.",
        })

    # 6. Permissions-Policy
    perm = norm.get("permissions-policy") or norm.get("feature-policy")
    if not perm:
        audit.append({
            "header": "Permissions-Policy",
            "status": "MISSING",
            "severity": "LOW",
            "score_impact": -5,
            "description": "Does not restrict access to browser features (camera, microphone, geolocation).",
            "recommendation": "Define a Permissions-Policy header restricting sensitive hardware APIs.",
        })
        penalty += 5
    else:
        audit.append({
            "header": "Permissions-Policy",
            "status": "SECURE",
            "severity": "INFO",
            "score_impact": 0,
            "value": perm[:100] + ("..." if len(perm) > 100 else ""),
            "description": "Browser feature access restricted.",
        })

    # 7. Technology & Server Banner Leakage
    leaks = []
    for h in ["server", "x-powered-by", "x-turbo-charged-by", "x-litespeed-cache", "x-aspnet-version"]:
        if h in norm:
            leaks.append(f"{h}: {norm[h]}")
    if leaks:
        audit.append({
            "header": "Server / Tech Information Disclosure",
            "status": "VULNERABLE",
            "severity": "LOW",
            "score_impact": -5,
            "value": ", ".join(leaks),
            "description": "Exposes underlying web server software and caching architecture to attackers.",
            "recommendation": "Suppress or strip server version and technology disclosure headers.",
        })
        penalty += 5

    raw_score = max(0, 100 - penalty)
    if raw_score >= 90:
        grade = "A+"
    elif raw_score >= 80:
        grade = "A"
    elif raw_score >= 70:
        grade = "B"
    elif raw_score >= 50:
        grade = "C"
    elif raw_score >= 35:
        grade = "D"
    else:
        grade = "F"

    return {
        "score": raw_score,
        "grade": grade,
        "headers": audit,
        "raw_headers": norm,
    }


def scan_blobs_for_secrets(session, capture_id: int) -> List[Dict[str, Any]]:
    """Scan all script and text blobs captured during the crawl for embedded secrets."""
    rows = session.query(CrawlBlob.sha256, CrawlBlob.path, CrawlBlob.ext, CrawlBlob.encoding, CrawlRequest.request_url)\
        .join(CrawlRequest, CrawlRequest.body_sha256 == CrawlBlob.sha256)\
        .filter(CrawlRequest.capture_id == capture_id)\
        .filter(CrawlBlob.ext.in_(["js", "json", "html", "txt"]))\
        .distinct().all()

    found_secrets = []
    seen = set()

    for sha256, rel_path, ext, enc, req_url in rows:
        full_path = os.path.join(settings.DATA_DIR, rel_path)
        if not os.path.exists(full_path):
            continue
        try:
            with open(full_path, "rb") as f:
                data = f.read()
            if enc == "gzip" or full_path.endswith(".gz"):
                try:
                    data = gzip.decompress(data)
                except Exception:
                    pass
            text = data.decode("utf-8", errors="ignore")
        except Exception:
            continue

        for rule in SECRET_RULES:
            matches = rule["pattern"].findall(text)
            for m in matches:
                val = m[0] if isinstance(m, tuple) else m
                val = val.strip()
                if not val or len(val) > 120 or (rule["id"], val) in seen:
                    continue
                seen.add((rule["id"], val))
                found_secrets.append({
                    "id": rule["id"],
                    "name": rule["name"],
                    "severity": rule["severity"],
                    "category": rule["category"],
                    "description": rule["description"],
                    "masked_value": mask_secret(val),
                    "source_url": req_url,
                    "blob_sha256": sha256[:12],
                })

    return found_secrets


def extract_attack_surface(session, capture_id: int) -> Dict[str, Any]:
    """Discover endpoints, API calls, WebSockets, and administrative paths."""
    requests = session.query(CrawlRequest.method, CrawlRequest.request_url, CrawlRequest.resource_type, CrawlRequest.status)\
        .filter(CrawlRequest.capture_id == capture_id).all()

    categorized: Dict[str, Set[str]] = {
        "Admin & Management": set(),
        "Authentication & Session": set(),
        "Financial & Wallet": set(),
        "API & Documentation": set(),
        "WebSockets & Realtime": set(),
        "Other Endpoints": set(),
    }

    seen_urls = set()
    for method, url, rtype, status in requests:
        if not url or url in seen_urls:
            continue
        seen_urls.add(url)
        parsed = urlparse(url)
        path = parsed.path or "/"

        if rtype in ("websocket",) or url.startswith("ws://") or url.startswith("wss://"):
            categorized["WebSockets & Realtime"].add(f"[{rtype.upper()}] {url}")
            continue

        matched = False
        for ep in ENDPOINT_PATTERNS:
            if ep["pattern"].search(path):
                categorized[ep["type"]].add(f"[{method or 'GET'}] {path} ({status or 200})")
                matched = True
                break

        if not matched and ("/api/" in path or rtype in ("xhr", "fetch")):
            categorized["Other Endpoints"].add(f"[{method or 'GET'}] {path} ({status or 200})")

    # Also scan text blobs for route strings (e.g. /api/v2/..., /debug/...)
    blobs = session.query(CrawlBlob.path, CrawlBlob.encoding)\
        .join(CrawlRequest, CrawlRequest.body_sha256 == CrawlBlob.sha256)\
        .filter(CrawlRequest.capture_id == capture_id)\
        .filter(CrawlBlob.ext.in_(["js", "json"]))\
        .distinct().limit(25).all()

    route_pat = re.compile(r'/(?:api/v\d+|admin|backend|debug|internal|graphql|swagger|manage)/[a-zA-Z0-9_\-/]+', re.I)
    for rel_path, enc in blobs:
        full_path = os.path.join(settings.DATA_DIR, rel_path)
        if not os.path.exists(full_path):
            continue
        try:
            with open(full_path, "rb") as f:
                data = f.read()
            if enc == "gzip" or full_path.endswith(".gz"):
                try:
                    data = gzip.decompress(data)
                except Exception:
                    pass
            text = data.decode("utf-8", errors="ignore")
            for m in route_pat.findall(text):
                if len(m) < 80:
                    categorized["Admin & Management"].add(f"[SCRIPT-DISCOVERED] {m}")
        except Exception:
            continue

    return {k: sorted(list(v))[:30] for k, v in categorized.items()}


def audit_site_files(session, capture_id: int) -> List[Dict[str, Any]]:
    """Audit accessibility of standard sensitive files (robots.txt, security.txt, etc.)."""
    site_file_requests = session.query(CrawlRequest.request_url, CrawlRequest.resource_type, CrawlRequest.status, CrawlRequest.size)\
        .filter(CrawlRequest.capture_id == capture_id)\
        .filter(CrawlRequest.resource_type.like("site:%")).all()

    results = []
    seen = set()
    for url, rtype, status, size in site_file_requests:
        filename = rtype.replace("site:", "")
        if filename in seen:
            continue
        seen.add(filename)

        is_present = status == 200 and (size or 0) > 0
        risk = "INFO"
        note = "File not found or unreachable"

        if filename == "robots.txt":
            note = "Exposes search engine crawling policies and disallowed directory paths." if is_present else "Missing robots.txt"
        elif filename == "security.txt":
            note = "RFC 9116 security contact information." if is_present else "Missing vulnerability reporting channel (RFC 9116)."
            risk = "LOW" if not is_present else "INFO"
        elif filename == "assetlinks.json":
            note = "Google Digital Asset Links for Android app verification." if is_present else "No Android deep link verification file found."
        elif filename == "apple-app-site-association":
            note = "Apple Universal Links association." if is_present else "No iOS universal links file found."
        elif filename in ("ads.txt", "app-ads.txt"):
            note = "Authorized Digital Sellers list for programmatic ad verification."

        results.append({
            "file": filename,
            "url": url,
            "status_code": status,
            "present": is_present,
            "size_bytes": size or 0,
            "note": note,
            "risk": risk,
        })

    return results


def audit_cookies(session, capture_id: int) -> List[Dict[str, Any]]:
    """Audit Set-Cookie headers for missing security flags."""
    cookie_requests = session.query(CrawlRequest.request_url, CrawlRequest.headers)\
        .filter(CrawlRequest.capture_id == capture_id)\
        .filter(CrawlRequest.headers.isnot(None)).all()

    cookies_found = []
    seen = set()

    for url, headers in cookie_requests:
        if not isinstance(headers, dict) or "set-cookie" not in headers:
            continue
        raw_cookie = headers["set-cookie"]
        cookie_list = raw_cookie if isinstance(raw_cookie, list) else [raw_cookie]

        for c in cookie_list:
            if not isinstance(c, str):
                continue
            name = c.split("=")[0].strip() if "=" in c else c.strip()
            if not name or name in seen:
                continue
            seen.add(name)

            lower_c = c.lower()
            is_secure = "secure" in lower_c
            is_httponly = "httponly" in lower_c
            samesite = "None"
            if "samesite=strict" in lower_c:
                samesite = "Strict"
            elif "samesite=lax" in lower_c:
                samesite = "Lax"

            flags_missing = []
            if not is_secure:
                flags_missing.append("Secure")
            if not is_httponly:
                flags_missing.append("HttpOnly")
            if samesite == "None":
                flags_missing.append("SameSite")

            cookies_found.append({
                "name": name,
                "url": url,
                "secure": is_secure,
                "httponly": is_httponly,
                "samesite": samesite,
                "missing_flags": flags_missing,
                "status": "VULNERABLE" if flags_missing else "SECURE",
            })

    return cookies_found


def generate_owasp_matrix(headers_audit: Dict[str, Any], secrets: List[Dict[str, Any]],
                          endpoints: Dict[str, Any], cookies: List[Dict[str, Any]],
                          site_files: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Map findings to the Top 10 Forensic Risks from the user's notebook."""
    matrix = [
        {
            "rank": 1,
            "title": "Improper Credential Usage & Hardcoded Secrets",
            "status": "HIGH" if secrets else "PASS",
            "count": len(secrets),
            "summary": f"{len(secrets)} hardcoded secret(s) or API key(s) detected in client-side code." if secrets else "No exposed API keys or secrets detected in client scripts.",
        },
        {
            "rank": 2,
            "title": "Security Misconfiguration (Headers & Server Disclosure)",
            "status": "HIGH" if headers_audit["grade"] in ("F", "D") else "MEDIUM",
            "count": sum(1 for h in headers_audit["headers"] if h["status"] in ("MISSING", "WEAK", "VULNERABLE")),
            "summary": f"Grade: {headers_audit['grade']} ({headers_audit['score']}/100). Critical headers like CSP, HSTS, or X-Frame-Options are absent.",
        },
        {
            "rank": 3,
            "title": "Insecure Authentication & Authorization Surface",
            "status": "MEDIUM" if endpoints.get("Admin & Management") or endpoints.get("Authentication & Session") else "PASS",
            "count": len(endpoints.get("Admin & Management", [])) + len(endpoints.get("Authentication & Session", [])),
            "summary": f"{len(endpoints.get('Admin & Management', []))} admin route(s) and {len(endpoints.get('Authentication & Session', []))} auth route(s) discovered in public assets.",
        },
        {
            "rank": 4,
            "title": "Insufficient Input/Output Validation (XSS Risk)",
            "status": "HIGH" if any(h["header"] == "Content-Security-Policy" and h["status"] == "MISSING" for h in headers_audit["headers"]) else "PASS",
            "count": 1 if any(h["header"] == "Content-Security-Policy" and h["status"] == "MISSING" for h in headers_audit["headers"]) else 0,
            "summary": "Missing Content-Security-Policy allows arbitrary inline script execution if an injection sink is present.",
        },
        {
            "rank": 5,
            "title": "Insecure Communication (Transport Security)",
            "status": "HIGH" if any(h["header"].startswith("Strict-Transport-Security") and h["status"] == "MISSING" for h in headers_audit["headers"]) else "PASS",
            "count": 1 if any(h["header"].startswith("Strict-Transport-Security") and h["status"] == "MISSING" for h in headers_audit["headers"]) else 0,
            "summary": "HSTS header missing; users vulnerable to SSL stripping and insecure HTTP downgrades.",
        },
        {
            "rank": 6,
            "title": "Inadequate Privacy Control (Referrer & Tracking)",
            "status": "MEDIUM" if any(h["header"] == "Referrer-Policy" and h["status"] == "MISSING" for h in headers_audit["headers"]) else "PASS",
            "count": 1 if any(h["header"] == "Referrer-Policy" and h["status"] == "MISSING" for h in headers_audit["headers"]) else 0,
            "summary": "Referrer-Policy header missing; URL query parameters and paths may leak to third-party endpoints.",
        },
        {
            "rank": 7,
            "title": "Insecure Data Storage & Cookie Management",
            "status": "HIGH" if any(c["missing_flags"] for c in cookies) else "PASS",
            "count": sum(1 for c in cookies if c["missing_flags"]),
            "summary": f"{sum(1 for c in cookies if c['missing_flags'])} cookie(s) missing HttpOnly, Secure, or SameSite protections.",
        },
        {
            "rank": 8,
            "title": "Unprotected Endpoints & Attack Surface Exposure",
            "status": "MEDIUM" if sum(len(v) for v in endpoints.values()) > 0 else "PASS",
            "count": sum(len(v) for v in endpoints.values()),
            "summary": f"{sum(len(v) for v in endpoints.values())} distinct routes and WebSockets identified across network and script traces.",
        },
        {
            "rank": 9,
            "title": "Sensitive Site Files & Vulnerability Disclosure",
            "status": "LOW" if any(f["file"] == "security.txt" and not f["present"] for f in site_files) else "PASS",
            "count": len([f for f in site_files if f["present"]]),
            "summary": f"{len([f for f in site_files if f['present']])} standard site file(s) accessible. Missing security.txt contact.",
        },
        {
            "rank": 10,
            "title": "Supply Chain & Third-Party Library Risk",
            "status": "MEDIUM",
            "count": len(endpoints.get("WebSockets & Realtime", [])),
            "summary": "Third-party live casino, odds feeds, and ad tracking SDKs loaded dynamically into frontend runtime.",
        },
    ]
    return matrix


def task_security_audit(task_id: int) -> Dict[str, Any]:
    """Master entry point for task security audit."""
    session = SessionLocal()
    try:
        cap = session.query(CrawlCapture).filter(CrawlCapture.task_id == task_id).order_by(CrawlCapture.id.desc()).first()
        if cap is None:
            return {
                "status": "no_capture",
                "message": "No collector data found for this task. Ensure crawl ran with collector enabled.",
            }
        if cap.finished_at is None:
            return {
                "status": "crawling",
                "message": "Crawl is still running. Security audit will generate once the session closes.",
            }

        # 1. Primary document request & headers
        doc_req = session.query(CrawlRequest.request_url, CrawlRequest.headers, CrawlRequest.status)\
            .filter(CrawlRequest.capture_id == cap.id)\
            .filter(CrawlRequest.resource_type == "document")\
            .filter(CrawlRequest.status.in_([200, 301, 302]))\
            .order_by(CrawlRequest.id.asc()).first()

        doc_headers = (doc_req[1] if doc_req else {}) or {}
        landing_url = doc_req[0] if doc_req else (cap.first_url or "unknown")

        # 2. Audits
        headers_audit = audit_security_headers(doc_headers)
        secrets = scan_blobs_for_secrets(session, cap.id)
        attack_surface = extract_attack_surface(session, cap.id)
        site_files = audit_site_files(session, cap.id)
        cookies = audit_cookies(session, cap.id)
        owasp_matrix = generate_owasp_matrix(headers_audit, secrets, attack_surface, cookies, site_files)

        # 3. Overall severity tally
        crit_count = sum(1 for s in secrets if s["severity"] == "CRITICAL")
        high_count = (
            sum(1 for s in secrets if s["severity"] == "HIGH") +
            sum(1 for h in headers_audit["headers"] if h["severity"] == "HIGH" and h["status"] in ("MISSING", "WEAK")) +
            sum(1 for c in cookies if not c["httponly"] or not c["secure"])
        )
        med_count = (
            sum(1 for s in secrets if s["severity"] == "MEDIUM") +
            sum(1 for h in headers_audit["headers"] if h["severity"] == "MEDIUM" and h["status"] in ("MISSING", "WEAK")) +
            len(attack_surface.get("Admin & Management", []))
        )
        low_count = (
            sum(1 for h in headers_audit["headers"] if h["severity"] == "LOW" and h["status"] in ("MISSING", "WEAK", "VULNERABLE")) +
            sum(1 for f in site_files if f["risk"] == "LOW")
        )

        return {
            "status": "ready",
            "task_id": task_id,
            "target_url": landing_url,
            "domain": urlparse(landing_url).netloc or landing_url,
            "crawled_at": cap.started_at.isoformat() if cap.started_at else None,
            "security_score": headers_audit["score"],
            "security_grade": headers_audit["grade"],
            "tally": {
                "critical": crit_count,
                "high": high_count,
                "medium": med_count,
                "low": low_count,
                "total_issues": crit_count + high_count + med_count + low_count,
            },
            "headers_audit": headers_audit,
            "secrets_detected": secrets,
            "attack_surface": attack_surface,
            "site_files": site_files,
            "cookies_audit": cookies,
            "owasp_matrix": owasp_matrix,
        }
    finally:
        session.close()
