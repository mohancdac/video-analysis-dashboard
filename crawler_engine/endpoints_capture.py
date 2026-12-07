"""
API & Network Endpoints Capture Engine.

Extracts, normalizes, and categorizes network telemetry, payment APIs,
cashier endpoints, authentication routes, and WebSockets captured during crawls.
Pulls from:
  1. outputs/{task_id}/crawler_forensics.json (historical network_endpoints, payment_apis)
  2. collector database (CrawlRequest, CrawlHost) for live Playwright network sessions
  3. outputs/{task_id}/metadata.json
"""

import json
import logging
import os
import re
from typing import Any, Dict, List, Optional, Set
from urllib.parse import urlparse

from crawler_engine.collector.domains import reg_domain, VENDOR_DOMAINS

logger = logging.getLogger("crawler_engine.endpoints_capture")

REPO_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


STATIC_EXTENSIONS = (
    ".svg", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".bmp", ".tiff",
    ".css", ".woff", ".woff2", ".ttf", ".eot", ".otf",
    ".mp4", ".webm", ".mp3", ".wav", ".ogg",
)


def _categorize_endpoint(url: str, phase: str, action_trigger: str, host: str = "", method: str = "") -> str:
    """Classifies an API endpoint into investigative categories."""
    u_lower = (url or "").lower()
    p_lower = (phase or "").lower()
    a_lower = (action_trigger or "").lower()
    rd = reg_domain(host) if host else ""

    if rd in VENDOR_DOMAINS or any(k in u_lower for k in ("analytics", "track", "beacon", "telemetry", "metric", "sentry", "gtm", "pixel", "clarity", "hotjar")):
        return "Analytics & Trackers"

    if u_lower.startswith(("ws://", "wss://")) or method == "WS":
        return "WebSockets & Feeds"

    parsed = urlparse(url)
    p_path = (parsed.path or "").lower()

    # Never treat static assets (images, icons, styles) as Payment or APIs
    if any(p_path.endswith(ext) for ext in STATIC_EXTENSIONS):
        return "Static Assets"

    # Explicit cashier or payment navigation phase/trigger from crawler
    if any(k in p_lower or k in a_lower for k in ("payment", "cashier", "deposit", "recharge", "withdraw", "gateway")):
        return "Payment & Cashier"

    # True payment/recharge routes (must be specific API routes, not static icons)
    payment_routes = (
        "/recharge", "/deposit", "/withdraw", "/cashier", "/payapi", "/pay_type",
        "/getfirstrechargelist", "/createthirdrechargeorderv3", "/getargameandplatwallets",
        "/cancellationreasonlist", "/ar-wallet/v4", "/pay/order", "/api/payment"
    )
    if any(k in p_path for k in payment_routes):
        return "Payment & Cashier"

    if any(k in p_path for k in ("/login", "/auth", "/register", "/token", "/signup", "/user/info", "/userinfo", "/profile", "/session")):
        return "Auth & User"

    if any(k in p_path for k in ("/game", "/odds", "/sport", "/match", "/casino", "/fixtures", "/platwallet", "/slot")):
        return "Game & Odds"

    return "Platform API"


def get_task_endpoints(task_id: int) -> Dict[str, Any]:
    """Returns all captured API and payment endpoints for a given task."""
    endpoints_map: Dict[str, Dict[str, Any]] = {}
    domain: Optional[str] = None
    target_url: Optional[str] = None

    # --- 1. Load from outputs/{task_id}/crawler_forensics.json ---
    cf_path = os.path.join(REPO_DIR, "outputs", str(task_id), "crawler_forensics.json")
    if os.path.exists(cf_path):
        try:
            with open(cf_path, "r", encoding="utf-8", errors="ignore") as f:
                cf = json.load(f)
            domain = cf.get("domain")
            target_url = cf.get("url")

            # Structured network_endpoints
            for ep in cf.get("network_endpoints") or []:
                if not isinstance(ep, dict):
                    continue
                url_str = ep.get("endpoint_url") or ep.get("url") or ""
                if not url_str or not url_str.startswith("http"):
                    continue

                method = (ep.get("method") or "POST").upper()
                key = f"{method}:{url_str}"

                parsed = urlparse(url_str)
                host = parsed.hostname or ""
                path = parsed.path or "/"
                if any(path.lower().endswith(ext) for ext in STATIC_EXTENSIONS):
                    continue
                if parsed.query:
                    path = f"{path}?{parsed.query}"

                phase = ep.get("phase") or "Gateway Telemetry"
                trigger = ep.get("action_trigger") or "Background Payment API Call"
                category = _categorize_endpoint(url_str, phase, trigger, host=host, method=method)
                if category == "Static Assets":
                    continue

                slabs = ep.get("recharge_slabs") or ""
                if isinstance(slabs, list):
                    slabs = ", ".join(str(s) for s in slabs)

                endpoints_map[key] = {
                    "method": method,
                    "url": url_str,
                    "path": path,
                    "host": host,
                    "reg_domain": reg_domain(host),
                    "category": category,
                    "phase": phase,
                    "action_trigger": trigger,
                    "status": ep.get("status") or 200,
                    "recharge_slabs": slabs,
                    "aggregator_host": ep.get("aggregator_host") or host,
                    "psp": ep.get("psp") or "UPI",
                    "payee_vpa": ep.get("payee_vpa") or "",
                    "timestamp": ep.get("timestamp") or "",
                    "gateway_status": ep.get("gateway_status") or "Succeed",
                    "source": "crawler_forensics",
                    "is_payment": category == "Payment & Cashier",
                }

            # Fallback payment_apis list
            for p_api in cf.get("payment_apis") or []:
                if isinstance(p_api, str) and p_api.startswith("http"):
                    key = f"POST:{p_api}"
                    if key not in endpoints_map:
                        parsed = urlparse(p_api)
                        endpoints_map[key] = {
                            "method": "POST",
                            "url": p_api,
                            "path": parsed.path or "/",
                            "host": parsed.hostname or "",
                            "reg_domain": reg_domain(parsed.hostname or ""),
                            "category": "Payment & Cashier",
                            "phase": "Cashier Endpoint Discovery",
                            "action_trigger": "Payment API Reference",
                            "status": 200,
                            "recharge_slabs": "",
                            "aggregator_host": parsed.hostname or "",
                            "psp": "UPI",
                            "payee_vpa": "",
                            "timestamp": "",
                            "gateway_status": "Discovered",
                            "source": "payment_apis_list",
                            "is_payment": True,
                        }

        except Exception as e:
            logger.warning(f"Error reading crawler_forensics for task {task_id}: {e}")

    # --- 2. Load from collector database (CrawlRequest) if available ---
    try:
        from crawler_engine.collector.models import SessionLocal, CrawlCapture, CrawlRequest
        sim_session = SessionLocal()
        cap = sim_session.query(CrawlCapture).filter_by(task_id=task_id).order_by(CrawlCapture.id.desc()).first()
        if cap:
            domain = domain or reg_domain(urlparse(cap.first_url or "").hostname or "")
            target_url = target_url or cap.first_url

            reqs = sim_session.query(CrawlRequest).filter_by(capture_id=cap.id).all()
            for r in reqs:
                url_str = r.request_url or ""
                r_type = (r.resource_type or "").lower()

                # Strictly only true dynamic API calls (XHR, Fetch, WebSocket), NEVER images, fonts, or CSS
                if r_type not in ("xhr", "fetch", "websocket"):
                    continue

                parsed = urlparse(url_str)
                path = parsed.path or "/"
                if any(path.lower().endswith(ext) for ext in STATIC_EXTENSIONS):
                    continue

                method = (r.method or "GET").upper()
                if r_type == "websocket":
                    method = "WS"
                key = f"{method}:{url_str}"

                # If already present from crawler_forensics, keep rich forensics payload
                if key in endpoints_map:
                    if r.status and not endpoints_map[key].get("status"):
                        endpoints_map[key]["status"] = r.status
                    continue

                host = parsed.hostname or ""
                if parsed.query:
                    path = f"{path}?{parsed.query}"

                category = _categorize_endpoint(url_str, "", "", host=host, method=method)
                if category == "Static Assets":
                    continue

                endpoints_map[key] = {
                    "method": method,
                    "url": url_str,
                    "path": path,
                    "host": host,
                    "reg_domain": reg_domain(host),
                    "category": category,
                    "phase": "Live Network Session",
                    "action_trigger": f"Browser {r_type.upper()} Request",
                    "status": r.status or (101 if method == "WS" else 200),
                    "recharge_slabs": "",
                    "aggregator_host": host,
                    "psp": "",
                    "payee_vpa": "",
                    "timestamp": "",
                    "gateway_status": "Observed",
                    "source": "collector_network_trace",
                    "is_payment": category == "Payment & Cashier",
                }
        sim_session.close()
    except Exception as e:
        logger.debug(f"Collector DB query skipped for task {task_id}: {e}")

    # Build final list sorted by Payment first, then method, then path
    category_order = {
        "Payment & Cashier": 1,
        "Auth & User": 2,
        "WebSockets & Feeds": 3,
        "Game & Odds": 4,
        "Platform API": 5,
        "Analytics & Trackers": 6,
    }

    all_endpoints = sorted(
        endpoints_map.values(),
        key=lambda x: (category_order.get(x["category"], 99), -int(x.get("is_payment", False)), x["host"], x["path"])
    )

    # Attach incremental IDs
    for idx, ep in enumerate(all_endpoints, 1):
        ep["id"] = idx

    # Host statistics
    hosts_counter: Dict[str, int] = {}
    for ep in all_endpoints:
        h = ep["host"]
        if h:
            hosts_counter[h] = hosts_counter.get(h, 0) + 1

    unique_hosts = [
        {
            "host": h,
            "reg_domain": reg_domain(h),
            "count": c,
            "is_vendor": reg_domain(h) in VENDOR_DOMAINS,
            "is_origin": domain is not None and reg_domain(h) == reg_domain(domain),
        }
        for h, c in sorted(hosts_counter.items(), key=lambda item: item[1], reverse=True)
    ]

    payment_count = sum(1 for ep in all_endpoints if ep["category"] == "Payment & Cashier")
    auth_count = sum(1 for ep in all_endpoints if ep["category"] == "Auth & User")
    ws_count = sum(1 for ep in all_endpoints if ep["category"] == "WebSockets & Feeds")

    return {
        "status": "ready" if all_endpoints else "no_data",
        "task_id": task_id,
        "domain": domain,
        "target_url": target_url,
        "summary": {
            "total_endpoints": len(all_endpoints),
            "payment_count": payment_count,
            "auth_count": auth_count,
            "websocket_count": ws_count,
            "unique_hosts_count": len(unique_hosts),
        },
        "unique_hosts": unique_hosts,
        "endpoints": all_endpoints,
    }
