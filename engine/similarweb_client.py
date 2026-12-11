"""
engine/similarweb_client.py

Credit-efficient, cached Similarweb REST API (v5 / v1) client for the
C-DAC Cyber-Forensic Assessment & Video Intelligence System.

Caches responses to `cache/similarweb/{domain}_{month}.json` so repeated
dashboard lookups never re-consume Similarweb Data Credits.
"""

import os
import re
import json
import logging
import urllib.request
import urllib.error
from datetime import datetime
from pathlib import Path
from typing import Dict, Any, List, Optional

logger = logging.getLogger("engine.similarweb_client")

BASE_DIR = Path(__file__).resolve().parent.parent
CACHE_DIR = BASE_DIR / "cache" / "similarweb"
DEFAULT_MONTH = "2026-10"
DEFAULT_SIMILAR_START = "2026-08"


def _get_api_key() -> str:
    env_path = BASE_DIR / ".env"
    if env_path.exists():
        for line in env_path.read_text(encoding="utf-8").splitlines():
            if line.strip().startswith("SIMILARWEB_API_KEY="):
                val = line.split("=", 1)[1].strip()
                if val:
                    return val
    return os.getenv("SIMILARWEB_API_KEY", "").strip()


def _sw_get_with_status(
    url: str, api_key: str, use_header: bool = True, timeout: float = 15.0
) -> tuple[Optional[Dict[str, Any]], int, Optional[str]]:
    """Executes a GET request against Similarweb API. Returns (parsed_json, status_code, error_detail)."""
    headers = {"Accept": "application/json", "User-Agent": "C-DAC-CyberForensic/2.0"}
    if use_header:
        headers["api-key"] = api_key
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8")), int(getattr(resp, "status", 200) or 200), None
    except urllib.error.HTTPError as e:
        body = ""
        try:
            body = e.read().decode("utf-8")[:300]
        except Exception:
            pass
        if e.code == 404:
            logger.info(f"Similarweb 404 (no data): {url.split('?')[0]}")
        else:
            logger.warning(f"Similarweb HTTP {e.code} for {url.split('?')[0]}: {body}")
        return None, int(e.code), body or str(e)
    except Exception as e:
        logger.warning(f"Similarweb request failed for {url.split('?')[0]}: {e}")
        return None, 0, str(e)


def _sw_get(url: str, api_key: str, use_header: bool = True, timeout: float = 15.0) -> Optional[Dict[str, Any]]:
    """Executes a GET request against Similarweb API. Returns parsed JSON or None on 404/error."""
    data, _, _ = _sw_get_with_status(url, api_key, use_header=use_header, timeout=timeout)
    return data


def get_remaining_credits(api_key: Optional[str] = None) -> Optional[int]:
    """Free capabilities endpoint to check remaining Data Credits."""
    key = api_key or _get_api_key()
    if not key:
        return None
    data = _sw_get(f"https://api.similarweb.com/capabilities?api_key={key}", key, use_header=False)
    if data:
        return data.get("remaining_hits")
    return None


def fetch_domain_intelligence(
    domain: str,
    month: str = DEFAULT_MONTH,
    similar_start: str = DEFAULT_SIMILAR_START,
    force_refresh: bool = False,
    referral_limit: int = 5,
    similar_limit: int = 5,
) -> Optional[Dict[str, Any]]:
    """
    Fetches structured Similarweb intelligence for `domain` for `month` (YYYY-MM).
    Reads from `cache/similarweb/` first to preserve Data Credits.
    """
    dom_clean = domain.lower().replace("www.", "").strip()
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache_file = CACHE_DIR / f"{dom_clean}_{month}.json"

    if cache_file.exists() and not force_refresh:
        try:
            cached = json.loads(cache_file.read_text(encoding="utf-8"))
            cached["_from_cache"] = True
            return cached
        except Exception as e:
            logger.debug(f"Cache read error for {dom_clean}: {e}")

    api_key = _get_api_key()
    if not api_key:
        return None

    # 1. Core World Traffic & Engagement (4 metrics -> ~4 credits; 0 credits if 404)
    world_url = (
        f"https://api.similarweb.com/v5/website-analysis/websites/traffic-and-engagement"
        f"?domain={dom_clean}&start_date={month}&end_date={month}&granularity=monthly"
        f"&country=world&web_source=total"
        f"&metrics=visits,average_visit_duration,pages_per_visit,bounce_rate&format=json"
    )
    world_res, world_status, world_err = _sw_get_with_status(world_url, api_key)
    if world_status not in (200, 404):
        rem = get_remaining_credits(api_key)
        is_exhausted = (rem is not None and rem <= 0) or world_status in (402, 429) or (
            world_err and any(k in world_err.lower() for k in ("credit", "quota", "limit", "hit"))
        )
        return {
            "domain": dom_clean,
            "month": month,
            "indexed": False,
            "api_error": True,
            "error_type": "credits_exhausted" if is_exhausted else "api_error",
            "http_status": world_status,
            "error_detail": world_err or f"HTTP {world_status}",
            "fetched_at": datetime.utcnow().isoformat() + "Z",
            "_from_cache": False,
        }
    if not world_res or not world_res.get("data"):
        # Cache negative/unindexed result so we don't repeatedly query unindexed domains
        negative = {
            "domain": dom_clean,
            "month": month,
            "indexed": False,
            "fetched_at": datetime.utcnow().isoformat() + "Z",
            "_from_cache": False,
        }
        cache_file.write_text(json.dumps(negative, indent=2), encoding="utf-8")
        return negative

    metrics_row = world_res["data"][0]
    total_visits = float(metrics_row.get("visits") or 0)

    # 2. India Traffic (1 metric -> ~1 credit)
    in_url = (
        f"https://api.similarweb.com/v5/website-analysis/websites/traffic-and-engagement"
        f"?domain={dom_clean}&start_date={month}&end_date={month}&granularity=monthly"
        f"&country=in&web_source=total&metrics=visits&format=json"
    )
    in_res = _sw_get(in_url, api_key)
    india_visits = 0.0
    if in_res and in_res.get("data"):
        india_visits = float(in_res["data"][0].get("visits") or 0)

    # 3. Mobile Web Traffic (1 metric -> ~1 credit)
    mob_url = (
        f"https://api.similarweb.com/v5/website-analysis/websites/traffic-and-engagement"
        f"?domain={dom_clean}&start_date={month}&end_date={month}&granularity=monthly"
        f"&country=world&web_source=mobile_web&metrics=visits&format=json"
    )
    mob_res = _sw_get(mob_url, api_key)
    mobile_visits = 0.0
    if mob_res and mob_res.get("data"):
        mobile_visits = float(mob_res["data"][0].get("visits") or 0)

    # 4. Global Rank (v1 -> ~1 credit)
    rank_url = (
        f"https://api.similarweb.com/v1/website/{dom_clean}/global-rank/global-rank"
        f"?api_key={api_key}&start_date={month}&end_date={month}&main_domain_only=false"
    )
    rank_res = _sw_get(rank_url, api_key, use_header=False)
    global_rank = None
    if rank_res and rank_res.get("global_rank"):
        global_rank = rank_res["global_rank"][0].get("global_rank")

    # 5. Marketing Channels (~6 credits)
    ch_url = (
        f"https://api.similarweb.com/v5/website-analysis/websites/traffic-channels"
        f"?domain={dom_clean}&start_date={month}&end_date={month}&granularity=monthly"
        f"&country=world&web_source=total&format=json"
    )
    ch_res = _sw_get(ch_url, api_key)
    channels = ch_res.get("data", []) if ch_res else []

    # 6. Incoming Referrals (limit capped to save credits)
    ref_in_url = (
        f"https://api.similarweb.com/v5/website-analysis/websites/referrals/aggregated"
        f"?domain={dom_clean}&start_date={month}&end_date={month}&country=world"
        f"&web_source=total&referral_type=incoming&limit={referral_limit}&format=json"
    )
    ref_in_res = _sw_get(ref_in_url, api_key)
    incoming_referrals = ref_in_res.get("data", []) if ref_in_res else []

    # 7. Outgoing Referrals (limit capped to save credits)
    ref_out_url = (
        f"https://api.similarweb.com/v5/website-analysis/websites/referrals/aggregated"
        f"?domain={dom_clean}&start_date={month}&end_date={month}&country=world"
        f"&web_source=total&referral_type=outgoing&limit={referral_limit}&format=json"
    )
    ref_out_res = _sw_get(ref_out_url, api_key)
    outgoing_referrals = ref_out_res.get("data", []) if ref_out_res else []

    # 8. Similar Sites (3-month window required by v5 endpoint)
    sim_url = (
        f"https://api.similarweb.com/v5/website-analysis/websites/similar-sites/aggregated"
        f"?domain={dom_clean}&start_date={similar_start}&end_date={month}"
        f"&country=world&limit={similar_limit}&format=json"
    )
    sim_res = _sw_get(sim_url, api_key)
    similar_sites = sim_res.get("data", []) if sim_res else []

    india_share = round(min(100.0, (india_visits / total_visits) * 100.0), 1) if total_visits > 0 else 0.0
    mobile_share = round(min(100.0, (mobile_visits / total_visits) * 100.0), 1) if total_visits > 0 else 0.0
    desktop_share = round(max(0.0, 100.0 - mobile_share), 1) if total_visits > 0 else 0.0

    payload = {
        "domain": dom_clean,
        "month": month,
        "indexed": True,
        "fetched_at": datetime.utcnow().isoformat() + "Z",
        "_from_cache": False,
        "global_rank": global_rank,
        "visits": total_visits,
        "india_visits": india_visits,
        "india_share_pct": india_share,
        "mobile_visits": mobile_visits,
        "mobile_share_pct": mobile_share,
        "desktop_share_pct": desktop_share,
        "avg_visit_duration_sec": metrics_row.get("average_visit_duration"),
        "pages_per_visit": metrics_row.get("pages_per_visit"),
        "bounce_rate": metrics_row.get("bounce_rate"),
        "traffic_channels": channels,
        "incoming_referrals": incoming_referrals,
        "outgoing_referrals": outgoing_referrals,
        "similar_sites": similar_sites,
    }

    cache_file.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return payload


# ---------------------------------------------------------------------------
# 6-Month Userbase Intelligence (12-Parameter Report Section + Fallback Cascade)
# ---------------------------------------------------------------------------

_AGGREGATOR_HOSTS = {
    "t.me", "telegram.me", "telegram.org",
    "youtube.com", "youtu.be", "m.youtube.com",
    "bit.ly", "tinyurl.com", "instagram.com", "facebook.com",
    "x.com", "twitter.com", "whatsapp.com", "wa.me", "chat.whatsapp.com",
}

_MULTI_PART_TLDS = (
    ".co.in", ".org.in", ".net.in", ".gov.in", ".ac.in", ".edu.in",
    ".co.uk", ".org.uk", ".gov.uk", ".ac.uk",
    ".com.au", ".net.au", ".org.au",
    ".com.br", ".com.pk", ".co.za", ".com.bd",
)

_PAYMENT_DOMAIN_HINTS = (
    "razorpay", "paytm", "phonepe", "cashfree", "payu", "instamojo",
    "billdesk", "ccavenue", "easebuzz", "juspay", "bharatpe", "mobikwik",
    "gpay", "upi", "stripe", "paypal", "skrill", "neteller", "astropay",
    "binance", "okx", "bybit", "tron", "coindcx", "wazirx", "payment",
    "checkout", "cashier", "pg.", "pay.", "gateway",
)


_DOMAIN_RE = re.compile(r"^(?=.{3,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,24}$")


def _clean_domain(raw: Optional[str]) -> str:
    """Normalizes a URL or domain string to a bare lowercase host without www. Returns '' if not a valid DNS domain."""
    if not raw:
        return ""
    s = str(raw).strip().lower()
    if "://" in s:
        s = s.split("://", 1)[1]
    s = s.split("/", 1)[0].split("?", 1)[0].split("#", 1)[0]
    s = s.split(":", 1)[0].strip()
    if s.startswith("www."):
        s = s[4:]
    if not _DOMAIN_RE.match(s):
        return ""
    return s


def _extract_root_domain(domain: str) -> str:
    """Strips subdomains down to the registrable root domain, preserving multi-part ccSLDs."""
    clean = _clean_domain(domain)
    if not clean or "." not in clean:
        return clean
    parts = [p for p in clean.split(".") if p]
    if len(parts) <= 2:
        return clean
    for suffix in _MULTI_PART_TLDS:
        if clean.endswith(suffix) and len(parts) >= 3:
            return ".".join(parts[-3:])
    return ".".join(parts[-2:])


def _shift_month(yyyy_mm: str, delta_months: int) -> str:
    year, month = map(int, yyyy_mm.split("-"))
    idx = year * 12 + (month - 1) + delta_months
    ny, nm = divmod(idx, 12)
    return f"{ny:04d}-{nm + 1:02d}"


def _months_between(start_m: str, end_m: str) -> int:
    try:
        sy, sm = map(int, start_m.split("-")[:2])
        ey, em = map(int, end_m.split("-")[:2])
        return max(1, (ey - sy) * 12 + (em - sm) + 1)
    except Exception:
        return 15


def get_latest_6m_window(api_key: Optional[str] = None, force_refresh: bool = False) -> tuple:
    """
    Determines the full available SimilarWeb web snapshot window from the free
    `/capabilities` endpoint (`web_desktop_data.snapshot_interval`), cached for 12 hours.
    Returns (start_month, end_month) as ('YYYY-MM', 'YYYY-MM'), e.g. ('2025-09', '2026-11').
    """
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    meta_path = CACHE_DIR / "_capabilities_meta.json"
    now_ts = datetime.utcnow().timestamp()

    if meta_path.exists() and not force_refresh:
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            if now_ts - float(meta.get("cached_ts", 0)) < 12 * 3600 and meta.get("start_month") and meta.get("end_month"):
                return (meta["start_month"], meta["end_month"])
        except Exception:
            pass

    key = api_key or _get_api_key()
    start_m = "2025-09"
    end_m = "2026-11"
    if key:
        cap = _sw_get(f"https://api.similarweb.com/capabilities?api_key={key}", key, use_header=False)
        if cap:
            snap = (cap.get("web_desktop_data") or {}).get("snapshot_interval") or cap.get("snapshot_interval") or {}
            snap_start = snap.get("start_date")
            snap_end = snap.get("end_date")
            if snap_start and len(str(snap_start)) >= 7:
                start_m = str(snap_start)[:7]
            if snap_end and len(str(snap_end)) >= 7:
                end_m = str(snap_end)[:7]
            try:
                meta_path.write_text(
                    json.dumps(
                        {
                            "cached_ts": now_ts,
                            "start_month": start_m,
                            "end_month": end_m,
                            "window_months": _months_between(start_m, end_m),
                            "remaining_hits": cap.get("remaining_hits"),
                            "snapshot_interval": snap,
                        },
                        indent=2,
                    ),
                    encoding="utf-8",
                )
            except Exception:
                pass
    return (start_m, end_m)


def _fetch_single_domain_6m(
    dom_clean: str,
    start_m: str,
    end_m: str,
    api_key: str,
    force_refresh: bool = False,
    referral_limit: int = 8,
    similar_limit: int = 8,
) -> Dict[str, Any]:
    """
    Fetches & caches 6-month REST API intelligence for one exact `dom_clean`.
    Zero Data Credits burned on cached lookups or HTTP 404 unindexed domains.
    """
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache_file = CACHE_DIR / f"ub6m_{dom_clean}_{start_m}_{end_m}.json"
    if cache_file.exists() and not force_refresh:
        try:
            cached = json.loads(cache_file.read_text(encoding="utf-8"))
            cached["_from_cache"] = True
            return cached
        except Exception as e:
            logger.debug(f"6M cache read error for {dom_clean}: {e}")

    # 1. Core World Traffic & Engagement (5 metrics across 6 months)
    world_url = (
        f"https://api.similarweb.com/v5/website-analysis/websites/traffic-and-engagement"
        f"?domain={dom_clean}&start_date={start_m}&end_date={end_m}&granularity=monthly"
        f"&country=world&web_source=total"
        f"&metrics=visits,average_visit_duration,pages_per_visit,bounce_rate,unique_visitors&format=json"
    )
    world_res, world_status, world_err = _sw_get_with_status(world_url, api_key)
    if world_status not in (200, 404):
        rem = get_remaining_credits(api_key)
        is_exhausted = (rem is not None and rem <= 0) or world_status in (402, 429) or (
            world_err and any(k in world_err.lower() for k in ("credit", "quota", "limit", "hit"))
        )
        return {
            "domain": dom_clean,
            "start_month": start_m,
            "end_month": end_m,
            "indexed": False,
            "api_error": True,
            "error_type": "credits_exhausted" if is_exhausted else "api_error",
            "http_status": world_status,
            "error_detail": world_err or f"HTTP {world_status}",
            "fetched_at": datetime.utcnow().isoformat() + "Z",
            "_from_cache": False,
        }
    world_rows = (world_res or {}).get("data") or []
    if not world_rows:
        negative = {
            "domain": dom_clean,
            "start_month": start_m,
            "end_month": end_m,
            "indexed": False,
            "fetched_at": datetime.utcnow().isoformat() + "Z",
            "_from_cache": False,
        }
        cache_file.write_text(json.dumps(negative, indent=2), encoding="utf-8")
        return negative

    # 2. India Monthly Traffic + Unique Visitors
    in_url = (
        f"https://api.similarweb.com/v5/website-analysis/websites/traffic-and-engagement"
        f"?domain={dom_clean}&start_date={start_m}&end_date={end_m}&granularity=monthly"
        f"&country=in&web_source=total&metrics=visits,unique_visitors&format=json"
    )
    in_res = _sw_get(in_url, api_key)
    in_by_m = {str(r.get("date", ""))[:7]: r for r in ((in_res or {}).get("data") or [])}

    # 3. Mobile Web Monthly Traffic (world)
    mob_url = (
        f"https://api.similarweb.com/v5/website-analysis/websites/traffic-and-engagement"
        f"?domain={dom_clean}&start_date={start_m}&end_date={end_m}&granularity=monthly"
        f"&country=world&web_source=mobile_web&metrics=visits&format=json"
    )
    mob_res = _sw_get(mob_url, api_key)
    mob_by_m = {str(r.get("date", ""))[:7]: float(r.get("visits") or 0) for r in ((mob_res or {}).get("data") or [])}

    # 4. Global Rank & India Country Rank (v1)
    grank_url = (
        f"https://api.similarweb.com/v1/website/{dom_clean}/global-rank/global-rank"
        f"?api_key={api_key}&start_date={start_m}&end_date={end_m}&main_domain_only=false"
    )
    grank_res = _sw_get(grank_url, api_key, use_header=False)
    grank_by_m = {
        str(r.get("date", ""))[:7]: r.get("global_rank")
        for r in ((grank_res or {}).get("global_rank") or [])
    }

    crank_url = (
        f"https://api.similarweb.com/v1/website/{dom_clean}/country-rank/country-rank"
        f"?api_key={api_key}&start_date={start_m}&end_date={end_m}&country=in&main_domain_only=false"
    )
    crank_res = _sw_get(crank_url, api_key, use_header=False)
    crank_by_m = {
        str(r.get("date", ""))[:7]: r.get("country_rank")
        for r in ((crank_res or {}).get("country_rank") or [])
    }

    # 5. Marketing Channels (India first, fallback to World if empty)
    ch_in_url = (
        f"https://api.similarweb.com/v5/website-analysis/websites/traffic-channels"
        f"?domain={dom_clean}&start_date={start_m}&end_date={end_m}&granularity=monthly"
        f"&country=in&web_source=total&format=json"
    )
    ch_res = _sw_get(ch_in_url, api_key)
    ch_geo = "India"
    ch_rows = (ch_res or {}).get("data") or []
    if not ch_rows:
        ch_w_url = (
            f"https://api.similarweb.com/v5/website-analysis/websites/traffic-channels"
            f"?domain={dom_clean}&start_date={start_m}&end_date={end_m}&granularity=monthly"
            f"&country=world&web_source=total&format=json"
        )
        ch_res = _sw_get(ch_w_url, api_key)
        ch_geo = "Worldwide"
        ch_rows = (ch_res or {}).get("data") or []

    ch_totals: Dict[str, float] = {}
    ch_by_m: Dict[str, Dict[str, float]] = {}
    for cr in ch_rows:
        st = cr.get("source_type") or "Other"
        v = float(cr.get("visits") or 0)
        cm = str(cr.get("date", ""))[:7]
        ch_totals[st] = ch_totals.get(st, 0.0) + v
        if cm:
            m_dict = ch_by_m.setdefault(cm, {})
            m_dict[st] = round(m_dict.get(st, 0.0) + v, 2)
    ch_grand = sum(ch_totals.values())
    marketing_channels = [
        {
            "source_type": name,
            "visits": round(val, 2),
            "share_pct": round((val / ch_grand) * 100.0, 2) if ch_grand > 0 else 0.0,
        }
        for name, val in sorted(ch_totals.items(), key=lambda kv: kv[1], reverse=True)
    ]

    # 6. Geography (All Traffic via v4 Geo/traffic-by-country)
    geo_url = (
        f"https://api.similarweb.com/v4/website/{dom_clean}/Geo/traffic-by-country"
        f"?api_key={api_key}&start_date={start_m}&end_date={end_m}"
    )
    geo_res = _sw_get(geo_url, api_key, use_header=False)
    geo_records = (geo_res or {}).get("records") or []
    geo_countries = []
    for gr in geo_records[:10]:
        cname = gr.get("country_name") or str(gr.get("country") or "Unknown")
        share_pct = round(float(gr.get("share") or 0) * 100.0, 2)
        geo_countries.append(
            {
                "country_name": cname,
                "share_pct": share_pct,
                "visits": float(gr.get("visits") or 0),
                "rank": gr.get("rank"),
                "bounce_rate": gr.get("bounce_rate"),
            }
        )

    # 7. Incoming & Outgoing Referrals
    ref_in_url = (
        f"https://api.similarweb.com/v5/website-analysis/websites/referrals/aggregated"
        f"?domain={dom_clean}&start_date={start_m}&end_date={end_m}&country=world"
        f"&web_source=total&referral_type=incoming&limit={referral_limit}&format=json"
    )
    ref_in_res = _sw_get(ref_in_url, api_key)
    incoming_referrals = (ref_in_res or {}).get("data") or []

    ref_out_url = (
        f"https://api.similarweb.com/v5/website-analysis/websites/referrals/aggregated"
        f"?domain={dom_clean}&start_date={start_m}&end_date={end_m}&country=world"
        f"&web_source=total&referral_type=outgoing&limit={referral_limit}&format=json"
    )
    ref_out_res = _sw_get(ref_out_url, api_key)
    outgoing_referrals = (ref_out_res or {}).get("data") or []

    payment_gateways_detected = [
        r for r in outgoing_referrals
        if any(h in str(r.get("domain", "")).lower() for h in _PAYMENT_DOMAIN_HINTS)
    ]

    # 8. Similar Sites
    sim_start = _shift_month(end_m, -2)
    sim_url = (
        f"https://api.similarweb.com/v5/website-analysis/websites/similar-sites/aggregated"
        f"?domain={dom_clean}&start_date={sim_start}&end_date={end_m}"
        f"&country=world&limit={similar_limit}&format=json"
    )
    sim_res = _sw_get(sim_url, api_key)
    similar_sites = (sim_res or {}).get("data") or []

    # 9. Age Demographics (optional — graceful None when 404/below threshold)
    age_demographics = None
    age_url = (
        f"https://api.similarweb.com/v4/website/{dom_clean}/demographics_v2/age"
        f"?api_key={api_key}&start_date={start_m}&end_date={end_m}&country=world"
    )
    age_res = _sw_get(age_url, api_key, use_header=False)
    if age_res and any(k in age_res for k in ("age_18_to_24", "age_25_to_34", "records", "data")):
        age_demographics = age_res

    # Assemble 6-month series & aggregate summary stats
    monthly_series = []
    total_visits = 0.0
    total_india_visits = 0.0
    total_mobile_visits = 0.0
    total_uv = 0.0
    weighted_dur = 0.0
    weighted_ppv = 0.0
    weighted_br = 0.0
    uv_months = 0

    for row in sorted(world_rows, key=lambda x: str(x.get("date", ""))):
        m = str(row.get("date", ""))[:7]
        v = float(row.get("visits") or 0)
        uv = row.get("unique_visitors")
        uv_f = float(uv) if uv is not None else 0.0
        dur = float(row.get("average_visit_duration") or 0)
        ppv = float(row.get("pages_per_visit") or 0)
        br = float(row.get("bounce_rate") or 0)
        in_row = in_by_m.get(m, {})
        in_v = float(in_row.get("visits") or 0)
        mob_v = float(mob_by_m.get(m, 0.0))

        total_visits += v
        total_india_visits += in_v
        total_mobile_visits += min(v, mob_v)
        if uv is not None and uv_f > 0:
            total_uv += uv_f
            uv_months += 1
        weighted_dur += dur * v
        weighted_ppv += ppv * v
        weighted_br += br * v

        monthly_series.append(
            {
                "month": m,
                "visits": round(v, 2),
                "unique_visitors": round(uv_f, 2) if uv is not None else None,
                "india_visits": round(in_v, 2),
                "mobile_visits": round(min(v, mob_v), 2),
                "avg_visit_duration_sec": round(dur, 2),
                "pages_per_visit": round(ppv, 2),
                "bounce_rate": round(br, 4),
                "global_rank": grank_by_m.get(m),
                "india_rank": crank_by_m.get(m),
            }
        )

    active_months = [r for r in monthly_series if r["visits"] > 0]
    n_months = len(active_months) or len(monthly_series) or 1
    avg_monthly_visits = total_visits / n_months
    peak_entry = max(monthly_series, key=lambda r: r["visits"], default=None)
    latest_entry = monthly_series[-1] if monthly_series else {}

    mobile_share = round(min(100.0, (total_mobile_visits / total_visits) * 100.0), 2) if total_visits > 0 else 0.0
    desktop_share = round(max(0.0, 100.0 - mobile_share), 2) if total_visits > 0 else 0.0
    india_share = round(min(100.0, (total_india_visits / total_visits) * 100.0), 2) if total_visits > 0 else 0.0

    # Derive social sub-breakdown directly from traffic_channels REST response
    social_channels = [
        c for c in marketing_channels
        if "social" in c["source_type"].lower()
    ]

    latest_grank = latest_entry.get("global_rank")
    if latest_grank is None:
        gr_vals = [r["global_rank"] for r in reversed(monthly_series) if r.get("global_rank")]
        latest_grank = gr_vals[0] if gr_vals else None

    latest_crank = latest_entry.get("india_rank")
    if latest_crank is None:
        cr_vals = [r["india_rank"] for r in reversed(monthly_series) if r.get("india_rank")]
        latest_crank = cr_vals[0] if cr_vals else None

    payload = {
        "domain": dom_clean,
        "start_month": start_m,
        "end_month": end_m,
        "indexed": True,
        "fetched_at": datetime.utcnow().isoformat() + "Z",
        "_from_cache": False,
        "active_months_count": len(active_months),
        "total_visits_6m": round(total_visits, 2),
        "avg_monthly_visits": round(avg_monthly_visits, 2),
        "peak_month": {"month": peak_entry["month"], "visits": peak_entry["visits"]} if peak_entry else None,
        "latest_month": latest_entry.get("month"),
        "latest_month_visits": latest_entry.get("visits"),
        "total_unique_visitors_sum": round(total_uv, 2) if uv_months else None,
        "avg_monthly_unique_visitors": round(total_uv / uv_months, 2) if uv_months else None,
        "latest_unique_visitors": latest_entry.get("unique_visitors"),
        "avg_visit_duration_sec": round(weighted_dur / total_visits, 2) if total_visits > 0 else latest_entry.get("avg_visit_duration_sec"),
        "pages_per_visit": round(weighted_ppv / total_visits, 2) if total_visits > 0 else latest_entry.get("pages_per_visit"),
        "bounce_rate": round(weighted_br / total_visits, 4) if total_visits > 0 else latest_entry.get("bounce_rate"),
        "global_rank": latest_grank,
        "india_rank": latest_crank,
        "india_visits_6m": round(total_india_visits, 2),
        "india_share_pct": india_share,
        "mobile_visits_6m": round(total_mobile_visits, 2),
        "desktop_visits_6m": round(max(0.0, total_visits - total_mobile_visits), 2),
        "mobile_share_pct": mobile_share,
        "desktop_share_pct": desktop_share,
        "monthly_series": monthly_series,
        "marketing_channels_geo": ch_geo,
        "marketing_channels": marketing_channels,
        "marketing_channels_monthly": ch_by_m,
        "social_channels": social_channels,
        "geo_countries": geo_countries,
        "incoming_referrals": incoming_referrals,
        "outgoing_referrals": outgoing_referrals,
        "payment_gateways_detected": payment_gateways_detected,
        "similar_sites": similar_sites,
        "age_demographics": age_demographics,
    }

    cache_file.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return payload


def fetch_userbase_intelligence_6m(
    domain: str,
    redirected_domain: Optional[str] = None,
    force_refresh: bool = False,
) -> Dict[str, Any]:
    """
    Retrieves 6-month SimilarWeb Userbase Intelligence with automatic transparent fallback:
      1. Exact queried domain (skipping messaging/social aggregators like t.me / youtube.com)
      2. Registrable root domain (subdomain -> root fallback, e.g. game.example.com -> example.com)
      3. Redirected exchange domain (and its registrable root domain if different)
    Never fabricates metrics: always populates `fallback_type` and `resolution_note`.
    """
    api_key = _get_api_key()
    orig = _clean_domain(domain)
    redir = _clean_domain(redirected_domain)
    start_m, end_m = get_latest_6m_window(api_key=api_key, force_refresh=force_refresh)

    if not api_key or not orig:
        return {
            "indexed": False,
            "queried_domain": orig or str(domain or ""),
            "redirected_domain": redir or None,
            "resolved_domain": orig or str(domain or ""),
            "start_month": start_m,
            "end_month": end_m,
            "fallback_type": "unindexed",
            "resolution_note": (
                f"Note: SimilarWeb Userbase lookup unavailable for {orig or 'target domain'} "
                "(API key missing or invalid target host)."
            ),
            "tried_domains": [],
        }

    candidates = []
    seen = set()

    def _add_cand(d: str, ftype: str):
        if d and d not in seen and d not in _AGGREGATOR_HOSTS:
            seen.add(d)
            candidates.append((d, ftype))

    if orig in _AGGREGATOR_HOSTS:
        # Target is Telegram / YouTube / shortener; prioritize promoted redirected domain
        _add_cand(redir, "aggregator_redirect")
        if redir:
            _add_cand(_extract_root_domain(redir), "redirected_root")
    else:
        _add_cand(orig, "exact")
        _add_cand(_extract_root_domain(orig), "subdomain_root")
        if redir:
            _add_cand(redir, "redirected")
            _add_cand(_extract_root_domain(redir), "redirected_root")

    tried = []
    api_err_res: Optional[Dict[str, Any]] = None
    for cand_dom, ftype in candidates:
        res = _fetch_single_domain_6m(cand_dom, start_m, end_m, api_key, force_refresh=force_refresh)
        is_hit = bool(res and res.get("indexed"))
        is_err = bool(res and res.get("api_error"))
        if is_err and api_err_res is None:
            api_err_res = res
        cand_status = (
            "Indexed"
            if is_hit
            else (
                "Credits Exhausted"
                if (is_err and res.get("error_type") == "credits_exhausted")
                else (f"API Error (HTTP {res.get('http_status', '?')})" if is_err else "NA (Unindexed)")
            )
        )
        tried.append({"domain": cand_dom, "stage": ftype, "status": cand_status})
        if is_hit:
            win_m = _months_between(start_m, end_m)
            if ftype == "exact":
                note = (
                    f"Direct SimilarWeb index match for queried domain ({cand_dom}) across the "
                    f"full {win_m}-month snapshot window ({start_m} to {end_m})."
                )
            elif ftype == "subdomain_root":
                note = (
                    f"Note: The queried subdomain ({orig}) is unindexed / NA in SimilarWeb. "
                    f"Fallback applied automatically — intelligence below reflects its registrable root domain ({cand_dom})."
                )
            elif ftype == "aggregator_redirect":
                note = (
                    f"Note: The origin link ({orig}) is a social/messaging host. "
                    f"Intelligence below reflects the observed promoted/redirected gaming domain ({cand_dom})."
                )
            elif ftype == "redirected":
                note = (
                    f"Note: The searched domain ({orig}) is NA / unindexed in SimilarWeb. "
                    f"Fallback applied automatically — details below are for the observed redirected domain ({cand_dom})."
                )
            else:
                note = (
                    f"Note: The searched domain ({orig}) and redirected subdomain ({redir}) are NA / unindexed in SimilarWeb. "
                    f"Fallback applied automatically — details below reflect the redirected root domain ({cand_dom})."
                )

            out = dict(res)
            out.update(
                {
                    "queried_domain": orig,
                    "redirected_domain": redir or None,
                    "resolved_domain": cand_dom,
                    "fallback_type": ftype,
                    "resolution_note": note,
                    "tried_domains": tried,
                }
            )
            return out

    if api_err_res:
        err_type = api_err_res.get("error_type") or "api_error"
        http_st = api_err_res.get("http_status") or 0
        err_det = api_err_res.get("error_detail") or ""
        if err_type == "credits_exhausted":
            err_note = (
                f"SimilarWeb Credits Exhausted (0 remaining credits) — unable to query SimilarWeb REST API for "
                f"{orig} ({start_m} to {end_m}). Refill or update SIMILARWEB_API_KEY in .env to resume live lookups."
            )
        else:
            err_note = (
                f"SimilarWeb REST API Error (HTTP {http_st}) while querying {orig} ({start_m} to {end_m}): "
                f"{err_det}. No estimated or synthetic traffic figures are fabricated."
            )
        return {
            "indexed": False,
            "api_error": True,
            "error_type": err_type,
            "http_status": http_st,
            "error_detail": err_det,
            "queried_domain": orig,
            "redirected_domain": redir or None,
            "resolved_domain": orig,
            "start_month": start_m,
            "end_month": end_m,
            "fallback_type": err_type,
            "resolution_note": err_note,
            "tried_domains": tried,
            "fetched_at": datetime.utcnow().isoformat() + "Z",
        }

    # Unindexed across all candidates — honest NA notice, zero synthetic estimates
    redir_clause = f" and redirected domain ({redir})" if (redir and redir != orig) else ""
    return {
        "indexed": False,
        "queried_domain": orig,
        "redirected_domain": redir or None,
        "resolved_domain": orig,
        "start_month": start_m,
        "end_month": end_m,
        "fallback_type": "unindexed",
        "resolution_note": (
            f"Note: The queried domain ({orig}){redir_clause} is unindexed / NA in SimilarWeb "
            f"(traffic below public reporting threshold or newly registered mirror) for {start_m} to {end_m}. "
            "No estimated or synthetic traffic figures are fabricated."
        ),
        "tried_domains": tried,
        "fetched_at": datetime.utcnow().isoformat() + "Z",
    }


def _fmt_compact_val(val: Any) -> str:
    if val is None:
        return "NA"
    n = float(val)
    if n >= 1_000_000_000:
        return f"{n / 1_000_000_000:.2f}B"
    if n >= 1_000_000:
        return f"{n / 1_000_000:.2f}M"
    if n >= 1_000:
        return f"{n / 1_000:.1f}K"
    return f"{int(round(n)):,}"


def _fmt_dur_val(sec: Any) -> str:
    if sec is None or float(sec or 0) <= 0:
        return "NA"
    s = int(round(float(sec)))
    m, r = divmod(s, 60)
    h, m = divmod(m, 60)
    return f"{h:02d}:{m:02d}:{r:02d}" if h else f"{m:02d}:{r:02d}"


def build_similarweb_12_param_rows(ub: Dict[str, Any]) -> Dict[str, Any]:
    """
    Converts a `fetch_userbase_intelligence_6m` payload into the standardized
    12-parameter Userbase Matrix structure consumed by the UI Dashboard & DOCX generator.
    """
    ub = ub or {}
    indexed = bool(ub.get("indexed"))
    resolved_dom = str(ub.get("resolved_domain") or ub.get("domain") or "")
    start_m = str(ub.get("start_month") or "2025-09")
    end_m = str(ub.get("end_month") or "2026-11")
    win_lbl = f"{start_m} to {end_m}"
    win_m = int(ub.get("window_months") or _months_between(start_m, end_m))

    if not indexed:
        err_type = ub.get("error_type")
        is_api_err = bool(ub.get("api_error"))
        if err_type == "credits_exhausted":
            na_msg = (
                f"NA — SimilarWeb Credits Exhausted (0 remaining credits) for {win_lbl}. "
                "Refill or update SIMILARWEB_API_KEY in .env to fetch live metrics."
            )
        elif is_api_err:
            na_msg = (
                f"NA — SimilarWeb REST API Error (HTTP {ub.get('http_status', '?')}) for {win_lbl}. "
                "No synthetic or estimated metrics fabricated."
            )
        else:
            na_msg = (
                f"NA — Domain unindexed / below reporting threshold in SimilarWeb for {win_lbl}. "
                "No synthetic or estimated metrics fabricated."
            )
        rows = [
            {"id": 1, "key": "total_visits", "dimension": f"Total Visits ({win_lbl})", "available": False, "summary": "NA", "bullets": [na_msg]},
            {"id": 2, "key": "age_distribution", "dimension": "Age Grouping / Age Distribution", "available": False, "summary": "NA", "bullets": [na_msg]},
            {"id": 3, "key": "payment_outgoing", "dimension": "Payment Gateways / Outgoing Referrals", "available": False, "summary": "NA", "bullets": [na_msg]},
            {"id": 4, "key": "device_distribution", "dimension": "Device Distribution", "available": False, "summary": "NA", "bullets": [na_msg]},
            {"id": 5, "key": "monthly_trajectory", "dimension": f"Monthly Trajectory ({win_lbl})", "available": False, "summary": "NA", "bullets": [na_msg]},
            {"id": 6, "key": "social_breakdown", "dimension": "Social Breakdown", "available": False, "summary": "NA", "bullets": [na_msg]},
            {"id": 7, "key": "similar_sites", "dimension": "Similar Sites", "available": False, "summary": "NA", "bullets": [na_msg]},
            {"id": 8, "key": "geography", "dimension": "Geography (All Traffic)", "available": False, "summary": "NA", "bullets": [na_msg]},
            {"id": 9, "key": "marketing_channels", "dimension": "Marketing Channels (India / Worldwide)", "available": False, "summary": "NA", "bullets": [na_msg]},
            {"id": 10, "key": "display_ads", "dimension": "Display Advertising & Top Publishers", "available": False, "summary": "NA", "bullets": [na_msg]},
            {"id": 11, "key": "incoming_referrals", "dimension": "Incoming Referrals", "available": False, "summary": "NA", "bullets": [na_msg]},
            {"id": 12, "key": "engagement_uv", "dimension": "Unique Visitors & Engagement", "available": False, "summary": "NA", "bullets": [na_msg]},
        ]
        return {
            "indexed": False,
            "api_error": is_api_err,
            "error_type": err_type,
            "queried_domain": ub.get("queried_domain", ""),
            "redirected_domain": ub.get("redirected_domain"),
            "resolved_domain": resolved_dom,
            "fallback_type": ub.get("fallback_type", "unindexed"),
            "resolution_note": ub.get("resolution_note", ""),
            "tried_domains": ub.get("tried_domains") or [],
            "window": win_lbl,
            "window_months": win_m,
            "start_month": start_m,
            "end_month": end_m,
            "rows": rows,
            "raw": {},
        }

    tot_v = ub.get("total_visits_6m")
    avg_v = ub.get("avg_monthly_visits")
    act_m = int(ub.get("active_months_count") or 0)
    peak = ub.get("peak_month") or {}
    lat_m = ub.get("latest_month") or end_m
    lat_v = ub.get("latest_month_visits")
    in_v = ub.get("india_visits_6m")
    in_sh = ub.get("india_share_pct") or 0.0

    r1_bullets = [
        f"{win_m}-Month Cumulative Visits ({win_lbl}): {_fmt_compact_val(tot_v)} ({int(round(tot_v or 0)):,} visits across {act_m} active months)",
        f"Monthly Average: {_fmt_compact_val(avg_v)} visits/month | Latest ({lat_m}): {_fmt_compact_val(lat_v)}",
        f"India Footprint: {_fmt_compact_val(in_v)} visits ({in_sh:.2f}% share of global traffic)",
    ]
    if peak.get("month"):
        r1_bullets.append(f"Peak Month Observed: {peak['month']} with {_fmt_compact_val(peak.get('visits'))} visits")

    age_d = ub.get("age_demographics")
    age_items = []
    if isinstance(age_d, dict):
        for lbl, key_n in (("18-24", "age_18_to_24"), ("25-34", "age_25_to_34"), ("35-44", "age_35_to_44"), ("45-54", "age_45_to_54"), ("55-64", "age_55_to_64"), ("65+", "age_65_plus")):
            if age_d.get(key_n) is not None:
                pct = round(float(age_d[key_n]) * 100.0, 2)
                age_items.append({"bracket": lbl, "share_pct": pct})
    r2_bullets = (
        [f"{a['bracket']}: {a['share_pct']:.2f}%" for a in age_items]
        if age_items
        else [f"NA — Below SimilarWeb REST API reporting threshold / Not exposed for {resolved_dom} ({win_lbl}). Zero demographic figures fabricated."]
    )

    pg_list = ub.get("payment_gateways_detected") or []
    out_refs = ub.get("outgoing_referrals") or []
    if out_refs:
        r3_bullets = [
            "Top Outgoing Referrals: " + ", ".join(
                f"{r.get('domain')} ({float(r['share']) * 100.0:.2f}%)" if r.get("share") is not None else str(r.get("domain"))
                for r in out_refs[:8]
            )
        ]
        if pg_list:
            r3_bullets.append("Payment / Wallet Domains Detected: " + ", ".join(str(p.get("domain")) for p in pg_list))
    else:
        r3_bullets = [f"None / Below threshold — No outgoing referrals or payment redirect domains surfaced for {resolved_dom} ({win_lbl})."]

    mob_sh = float(ub.get("mobile_share_pct") or 0.0)
    dsk_sh = float(ub.get("desktop_share_pct") or 0.0)
    r4_bullets = [
        f"Mobile Web: {mob_sh:.2f}% ({_fmt_compact_val(ub.get('mobile_visits_6m'))} visits)",
        f"Desktop: {dsk_sh:.2f}% ({_fmt_compact_val(ub.get('desktop_visits_6m'))} visits)",
        f"Dominant Platform: {'Mobile-first userbase' if mob_sh >= dsk_sh else 'Desktop-weighted userbase'}",
    ]

    m_series = ub.get("monthly_series") or []
    r5_bullets = [
        f"{m['month']}: {_fmt_compact_val(m['visits'])} visits (UV: {_fmt_compact_val(m.get('unique_visitors'))}, India: {_fmt_compact_val(m.get('india_visits'))})"
        for m in m_series
    ] or [f"No monthly time-series rows returned for {resolved_dom}."]

    soc_chs = ub.get("social_channels") or []
    if soc_chs:
        r6_bullets = [f"{c['source_type']}: {c['share_pct']:.2f}% ({_fmt_compact_val(c['visits'])} visits)" for c in soc_chs]
        r6_bullets.append("Per-platform social split (YouTube / Facebook / Telegram / Instagram) is Web-UI only.")
    else:
        r6_bullets = [f"Social acquisition share near 0% / below threshold in {ub.get('marketing_channels_geo', 'India')} REST data."]

    sim_sites = ub.get("similar_sites") or []
    r7_bullets = (
        [
            "Correlated Mirror / Competitor Sites: " + ", ".join(
                f"{s.get('domain')} ({float(s.get('affinity') or s.get('similarity_score') or 0) * 100.0:.1f}% affinity)"
                for s in sim_sites[:8]
            )
        ]
        if sim_sites
        else [f"No high-affinity similar sites returned for {resolved_dom}."]
    )

    geos = ub.get("geo_countries") or []
    r8_bullets = (
        [
            f"#{i + 1} {g['country_name']}: {g['share_pct']:.2f}% ({_fmt_compact_val(g.get('visits'))} visits"
            + (f", Rank #{int(g['rank']):,})" if g.get("rank") else ")")
            for i, g in enumerate(geos[:6])
        ]
        if geos
        else [f"India Share: {in_sh:.2f}% ({_fmt_compact_val(in_v)} visits)"]
    )

    chs = ub.get("marketing_channels") or []
    ch_geo = ub.get("marketing_channels_geo") or "India"
    r9_bullets = (
        [" | ".join(f"{c['source_type']}: {c['share_pct']:.2f}% ({_fmt_compact_val(c['visits'])})" for c in chs[:10])]
        if chs
        else [f"No marketing channel breakdown returned for {resolved_dom}."]
    )

    disp_row = next((c for c in chs if "display" in str(c.get("source_type", "")).lower()), None)
    if disp_row and float(disp_row.get("visits") or 0) > 0:
        r10_bullets = [
            f"Display Advertising Channel ({ch_geo}): {disp_row['share_pct']:.2f}% ({_fmt_compact_val(disp_row['visits'])} visits).",
            "Granular Ad Publisher domains are Web-UI / Ad Intelligence only (not exposed in REST tier).",
        ]
    else:
        r10_bullets = [f"Display Advertising volume near 0% / inactive in {ch_geo} REST data ({win_lbl})."]

    in_refs = ub.get("incoming_referrals") or []
    r11_bullets = (
        [
            "Top Upstream Referrers: " + ", ".join(
                f"{r.get('domain')} ({float(r['share']) * 100.0:.2f}%)" if r.get("share") is not None else str(r.get("domain"))
                for r in in_refs[:8]
            )
        ]
        if in_refs
        else [f"No external incoming referral domains surfaced for {resolved_dom} ({win_lbl})."]
    )

    br_val = ub.get("bounce_rate")
    br_str = f"{float(br_val) * 100.0:.2f}%" if br_val is not None else "NA"
    ppv_val = ub.get("pages_per_visit")
    ppv_str = f"{float(ppv_val):.2f}" if ppv_val is not None else "NA"
    gr_str = f"#{int(ub['global_rank']):,}" if ub.get("global_rank") else "Unranked"
    cr_str = f"#{int(ub['india_rank']):,}" if ub.get("india_rank") else "Unranked"
    r12_bullets = [
        f"Monthly Average Unique Visitors: {_fmt_compact_val(ub.get('avg_monthly_unique_visitors'))} | Latest ({lat_m}): {_fmt_compact_val(ub.get('latest_unique_visitors'))}",
        f"Avg. Visit Duration: {_fmt_dur_val(ub.get('avg_visit_duration_sec'))} | Pages / Visit: {ppv_str} | Bounce Rate: {br_str}",
        f"Global Rank: {gr_str} | India Country Rank: {cr_str}",
    ]

    rows = [
        {"id": 1, "key": "total_visits", "dimension": f"Total Visits ({win_lbl})", "available": True, "summary": _fmt_compact_val(tot_v), "bullets": r1_bullets},
        {"id": 2, "key": "age_distribution", "dimension": "Age Grouping / Age Distribution", "available": bool(age_items), "summary": f"{age_items[0]['bracket']}: {age_items[0]['share_pct']:.1f}%" if age_items else "NA / Below threshold", "bullets": r2_bullets},
        {"id": 3, "key": "payment_outgoing", "dimension": "Payment Gateways / Outgoing Referrals", "available": bool(out_refs), "summary": f"{len(out_refs)} outgoing" if out_refs else "None / NA", "bullets": r3_bullets},
        {"id": 4, "key": "device_distribution", "dimension": "Device Distribution", "available": True, "summary": f"{mob_sh:.1f}% Mob / {dsk_sh:.1f}% Desk", "bullets": r4_bullets},
        {"id": 5, "key": "monthly_trajectory", "dimension": f"Monthly Trajectory ({win_m}M Window / {act_m} Active)", "available": bool(m_series), "summary": f"{act_m}/{win_m} active", "bullets": r5_bullets},
        {"id": 6, "key": "social_breakdown", "dimension": "Social Breakdown", "available": bool(soc_chs), "summary": f"{sum(c['share_pct'] for c in soc_chs):.2f}%" if soc_chs else "0% / Web-UI", "bullets": r6_bullets},
        {"id": 7, "key": "similar_sites", "dimension": "Similar Sites", "available": bool(sim_sites), "summary": f"{len(sim_sites)} mirrors" if sim_sites else "None / NA", "bullets": r7_bullets},
        {"id": 8, "key": "geography", "dimension": "Geography (All Traffic)", "available": bool(geos), "summary": f"{geos[0]['country_name']} ({geos[0]['share_pct']:.1f}%)" if geos else f"India ({in_sh:.1f}%)", "bullets": r8_bullets},
        {"id": 9, "key": "marketing_channels", "dimension": f"Marketing Channels ({ch_geo})", "available": bool(chs), "summary": f"{chs[0]['source_type']} ({chs[0]['share_pct']:.1f}%)" if chs else "NA", "bullets": r9_bullets},
        {"id": 10, "key": "display_ads", "dimension": "Display Advertising & Top Publishers", "available": bool(disp_row and float(disp_row.get("visits") or 0) > 0), "summary": f"{disp_row['share_pct']:.2f}%" if disp_row else "0% / Web-UI", "bullets": r10_bullets},
        {"id": 11, "key": "incoming_referrals", "dimension": "Incoming Referrals", "available": bool(in_refs), "summary": f"{len(in_refs)} referrers" if in_refs else "None / NA", "bullets": r11_bullets},
        {"id": 12, "key": "engagement_uv", "dimension": "Unique Visitors & Engagement", "available": True, "summary": f"UV {_fmt_compact_val(ub.get('avg_monthly_unique_visitors'))} | {br_str} BR", "bullets": r12_bullets},
    ]

    return {
        "indexed": True,
        "queried_domain": ub.get("queried_domain", resolved_dom),
        "redirected_domain": ub.get("redirected_domain"),
        "resolved_domain": resolved_dom,
        "fallback_type": ub.get("fallback_type", "exact"),
        "resolution_note": ub.get("resolution_note", ""),
        "tried_domains": ub.get("tried_domains") or [],
        "window": win_lbl,
        "window_months": win_m,
        "start_month": start_m,
        "end_month": end_m,
        "rows": rows,
        "raw": {
            "total_visits_6m": tot_v,
            "avg_monthly_visits": avg_v,
            "india_visits_6m": in_v,
            "india_share_pct": in_sh,
            "mobile_visits_6m": ub.get("mobile_visits_6m"),
            "desktop_visits_6m": ub.get("desktop_visits_6m"),
            "mobile_share_pct": mob_sh,
            "desktop_share_pct": dsk_sh,
            "avg_monthly_unique_visitors": ub.get("avg_monthly_unique_visitors"),
            "avg_visit_duration_fmt": _fmt_dur_val(ub.get("avg_visit_duration_sec")),
            "pages_per_visit": ppv_str,
            "bounce_rate_pct": br_str,
            "global_rank": gr_str,
            "india_rank": cr_str,
            "monthly_series": m_series,
            "age_items": age_items,
            "geo_countries": geos[:10],
            "marketing_channels_geo": ch_geo,
            "marketing_channels": chs[:10],
            "marketing_channels_monthly": ub.get("marketing_channels_monthly") or {},
            "payment_gateways_detected": [p.get("domain") for p in pg_list if p.get("domain")],
            "similar_sites": [
                {
                    "domain": s.get("domain"),
                    "affinity_pct": round(float(s.get("affinity") or s.get("similarity_score") or 0) * 100.0, 1),
                    "category": s.get("category") or "",
                    "rank": s.get("rank"),
                }
                for s in sim_sites[:8]
            ],
            "incoming_referrals": [
                {
                    "domain": r.get("domain"),
                    "share_pct": round(float(r.get("share") or 0) * 100.0, 2),
                    "visits": r.get("visits"),
                }
                for r in in_refs[:8]
            ],
            "outgoing_referrals": [
                {
                    "domain": r.get("domain"),
                    "share_pct": round(float(r.get("share") or 0) * 100.0, 2),
                    "visits": r.get("visits"),
                }
                for r in out_refs[:8]
            ],
        },
    }


def slice_userbase_window(
    ub: Dict[str, Any],
    months: Optional[int] = None,
    start_month: Optional[str] = None,
    end_month: Optional[str] = None,
    country_scope: str = "world",
) -> Dict[str, Any]:
    """
    Zero-credit slicer over an indexed `fetch_userbase_intelligence_6m` payload.
    Supports `Last Month (months=1)`, `Last 3M (3)`, `Last 6M (6)`, `12M`, `Full (15)`,
    custom `(start_month, end_month)` ranges, and `country_scope` ('world' | 'in').
    """
    if not ub or not ub.get("indexed"):
        return ub
    full_series = sorted(ub.get("monthly_series") or [], key=lambda x: str(x.get("month", "")))
    if not full_series:
        return ub

    filtered = list(full_series)
    if start_month and end_month:
        filtered = [r for r in full_series if start_month <= str(r.get("month", "")) <= end_month]
    elif months and months > 0:
        filtered = full_series[-int(months):]
    if not filtered:
        filtered = full_series

    scope_in = str(country_scope or "world").lower() in ("in", "india")
    s_m = str(filtered[0]["month"])
    e_m = str(filtered[-1]["month"])
    win_m = _months_between(s_m, e_m)

    total_v = 0.0
    total_in_v = 0.0
    total_mob_v = 0.0
    total_uv = 0.0
    uv_months = 0
    w_dur = 0.0
    w_ppv = 0.0
    w_br = 0.0

    for row in filtered:
        wv = float(row.get("visits") or 0)
        iv = float(row.get("india_visits") or 0)
        v_eff = iv if scope_in else wv
        mob_v = min(wv, float(row.get("mobile_visits") or 0))
        if scope_in and wv > 0:
            mob_v = mob_v * (iv / wv)
        total_v += v_eff
        total_in_v += iv
        total_mob_v += mob_v
        uv = row.get("unique_visitors")
        if uv is not None and float(uv) > 0:
            uv_eff = float(uv) * (iv / wv) if (scope_in and wv > 0) else float(uv)
            total_uv += uv_eff
            uv_months += 1
        w_dur += float(row.get("avg_visit_duration_sec") or 0) * wv
        w_ppv += float(row.get("pages_per_visit") or 0) * wv
        w_br += float(row.get("bounce_rate") or 0) * wv

    total_world_v = sum(float(r.get("visits") or 0) for r in filtered)
    active = [r for r in filtered if (float(r.get("india_visits") or 0) if scope_in else float(r.get("visits") or 0)) > 0]
    n_act = len(active) or len(filtered) or 1
    peak_r = max(filtered, key=lambda r: (float(r.get("india_visits") or 0) if scope_in else float(r.get("visits") or 0)), default={})
    latest_r = filtered[-1]
    latest_v = float(latest_r.get("india_visits") or 0) if scope_in else float(latest_r.get("visits") or 0)

    mob_sh = round(min(100.0, (total_mob_v / total_v) * 100.0), 2) if total_v > 0 else 0.0
    dsk_sh = round(max(0.0, 100.0 - mob_sh), 2) if total_v > 0 else 0.0
    in_sh = 100.0 if (scope_in and total_in_v > 0) else (round(min(100.0, (total_in_v / total_world_v) * 100.0), 2) if total_world_v > 0 else 0.0)

    # Slice per-month marketing channels if cached
    ch_monthly = ub.get("marketing_channels_monthly") or {}
    sel_months_set = {str(r["month"]) for r in filtered}
    sliced_channels = ub.get("marketing_channels") or []
    if ch_monthly and any(m in ch_monthly for m in sel_months_set):
        agg: Dict[str, float] = {}
        for m in sel_months_set:
            for st, val in (ch_monthly.get(m) or {}).items():
                agg[st] = agg.get(st, 0.0) + float(val or 0)
        tot_ch = sum(agg.values())
        if tot_ch > 0:
            sliced_channels = [
                {"source_type": name, "visits": round(val, 2), "share_pct": round((val / tot_ch) * 100.0, 2)}
                for name, val in sorted(agg.items(), key=lambda kv: kv[1], reverse=True)
            ]

    out = dict(ub)
    out.update(
        {
            "start_month": s_m,
            "end_month": e_m,
            "window_months": win_m,
            "country_scope": "India" if scope_in else "Worldwide",
            "active_months_count": len(active),
            "total_visits_6m": round(total_v, 2),
            "avg_monthly_visits": round(total_v / n_act, 2),
            "peak_month": {"month": peak_r.get("month"), "visits": (peak_r.get("india_visits") if scope_in else peak_r.get("visits"))},
            "latest_month": latest_r.get("month"),
            "latest_month_visits": round(latest_v, 2),
            "total_unique_visitors_sum": round(total_uv, 2) if uv_months else None,
            "avg_monthly_unique_visitors": round(total_uv / uv_months, 2) if uv_months else None,
            "latest_unique_visitors": latest_r.get("unique_visitors"),
            "avg_visit_duration_sec": round(w_dur / total_world_v, 2) if total_world_v > 0 else latest_r.get("avg_visit_duration_sec"),
            "pages_per_visit": round(w_ppv / total_world_v, 2) if total_world_v > 0 else latest_r.get("pages_per_visit"),
            "bounce_rate": round(w_br / total_world_v, 4) if total_world_v > 0 else latest_r.get("bounce_rate"),
            "india_visits_6m": round(total_in_v, 2),
            "india_share_pct": in_sh,
            "mobile_visits_6m": round(total_mob_v, 2),
            "desktop_visits_6m": round(max(0.0, total_v - total_mob_v), 2),
            "mobile_share_pct": mob_sh,
            "desktop_share_pct": dsk_sh,
            "monthly_series": filtered,
            "marketing_channels": sliced_channels,
            "social_channels": [c for c in sliced_channels if "social" in str(c.get("source_type", "")).lower()],
            "resolution_note": (
                f"{ub.get('resolution_note', '')} "
                f"[Filtered view: {win_m}M ({s_m} to {e_m}), Geo: {'India' if scope_in else 'Worldwide'}]"
            ).strip(),
        }
    )
    return out
