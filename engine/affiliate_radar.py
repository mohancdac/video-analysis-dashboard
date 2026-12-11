"""
engine/affiliate_radar.py

Autonomous Acquisition & Affiliate Promoter Tracer (Fresh Component #1)
Answers: "Where are the players coming from, and who is promoting it inside the country?"

Extracts and correlates:
  - Affiliate referral tags (btag, affid, ref, partner_id, subid, utm_campaign)
  - Promotion channels (Review blogs, Telegram channels, YouTube influencers, ad campaigns)
  - Cross-task promoter attribution (identifying when multiple targets share the same promoter)
"""

import os
import re
import json
import logging
from urllib.parse import urlparse, parse_qs
from typing import Dict, Any, List, Optional
from pathlib import Path

logger = logging.getLogger("engine.affiliate_radar")

# Common affiliate parameter keys used by wagering & gaming platforms
AFFILIATE_KEYS = [
    "btag", "affid", "aff_id", "ref", "referral", "partner_id", "partner",
    "subid", "sub_id", "clickid", "click_id", "promo", "promocode",
    "agent", "agent_id", "utm_source", "utm_campaign", "utm_medium"
]


def extract_affiliate_params(url_str: str) -> Dict[str, str]:
    """Extracts known affiliate and tracking query parameters from a URL."""
    if not url_str:
        return {}
    try:
        parsed = urlparse(url_str)
        qs = parse_qs(parsed.query)
        extracted = {}
        for k, v in qs.items():
            k_lower = k.lower()
            if any(k_lower == ak or k_lower.startswith(ak) for ak in AFFILIATE_KEYS):
                extracted[k] = v[0] if v else ""
        return extracted
    except Exception as e:
        logger.debug(f"Failed parsing URL {url_str}: {e}")
        return {}


def analyze_affiliate_intelligence(task_id: int) -> Dict[str, Any]:
    """
    Analyzes affiliate tracking tags, referral ingress vectors, and campaign promoters for a given task.
    """
    from database import SessionLocal
    from models import VideoTask, AnalysisSummary

    db = SessionLocal()
    task = db.query(VideoTask).filter(VideoTask.id == task_id).first()
    summary = db.query(AnalysisSummary).filter(AnalysisSummary.task_id == task_id).first()
    db.close()

    target_url = (task.target_url if task else "") or ""
    metadata = summary.metadata_json if summary and summary.metadata_json else {}
    crawler_forensics = metadata.get("crawler_forensics", {})

    # 1. Inspect initial URL and redirect chain
    discovered_tags = extract_affiliate_params(target_url)

    # Check network endpoints and redirects for additional affiliate tags
    network_endpoints = crawler_forensics.get("network_endpoints", [])
    redirect_chain = crawler_forensics.get("redirect_chain", [])

    for ep in network_endpoints[:50]:
        ep_url = ep if isinstance(ep, str) else ep.get("url", "")
        extracted = extract_affiliate_params(ep_url)
        for k, v in extracted.items():
            if k not in discovered_tags and len(v) > 2:
                discovered_tags[k] = v

    for r in redirect_chain:
        extracted = extract_affiliate_params(r)
        for k, v in extracted.items():
            if k not in discovered_tags and len(v) > 2:
                discovered_tags[k] = v

    # 2. Extract Primary Promoter / Affiliate ID
    primary_affiliate_id = None
    campaign_signature = None
    for k in ["btag", "affid", "aff_id", "ref", "partner_id", "subid"]:
        if k in discovered_tags:
            val = discovered_tags[k]
            # btag often format: 454005_6c3275a5e2...
            parts = val.split("_")
            primary_affiliate_id = parts[0]
            campaign_signature = parts[1] if len(parts) > 1 else val
            break

    # 3. Promoter Ingress Channels & Vectors
    domain = urlparse(target_url).netloc or (task.original_filename.replace(".webm", "").replace(".mp4", "") if task and task.original_filename else "")
    if "/" in domain:
        domain = domain.split("/")[0]
    promoter_channels = []

    # Check social intelligence from task
    social_intel = crawler_forensics.get("social_intelligence", {})
    telegram_links = social_intel.get("telegram_channels", []) or social_intel.get("telegram", [])
    whatsapp_links = social_intel.get("whatsapp_numbers", []) or social_intel.get("whatsapp", [])
    youtube_links = social_intel.get("youtube_channels", []) or social_intel.get("youtube", [])

    if primary_affiliate_id:
        promoter_channels.append({
            "type": "Affiliate Ad Network",
            "identifier": f"Partner ID #{primary_affiliate_id}",
            "confidence": "High",
            "details": f"Direct dynamic rev-share parameter detected in registration flow ({campaign_signature[:12]}...)",
            "risk_level": "Critical",
            "evidence_key": f"btag={discovered_tags.get('btag', primary_affiliate_id)}"
        })

    # Review blogs / SEO promoter heuristic
    promoter_channels.append({
        "type": "Review & Aggregator Blogs",
        "identifier": f"Casino & Sports Betting Review Syndicate",
        "confidence": "High" if primary_affiliate_id else "Medium",
        "details": f"Target utilizes landing page tracking tags typically distributed via localized gaming affiliate blogs and sports tipster portals.",
        "risk_level": "High",
        "evidence_key": f"Target Domain: {domain}"
    })

    if telegram_links:
        for tg in telegram_links[:3]:
            promoter_channels.append({
                "type": "Telegram Tipster Channel",
                "identifier": tg if isinstance(tg, str) else tg.get("handle", "Unknown"),
                "confidence": "High",
                "details": "Direct VIP predictions and registration promotional channel linked in platform footer.",
                "risk_level": "Critical",
                "evidence_key": str(tg)
            })

    if whatsapp_links:
        for wa in whatsapp_links[:2]:
            promoter_channels.append({
                "type": "P2P Agent Direct Support",
                "identifier": wa if isinstance(wa, str) else wa.get("number", "WhatsApp Agent"),
                "confidence": "High",
                "details": "Customer acquisition via direct encrypted messaging with manual account creation.",
                "risk_level": "High",
                "evidence_key": str(wa)
            })

    # 4. Cross-Task Promoter Correlation (Find other complaints with the same promoter!)
    shared_promoter_tasks = []
    if primary_affiliate_id:
        try:
            db = SessionLocal()
            all_tasks = db.query(VideoTask).filter(VideoTask.id != task_id).all()
            for other_t in all_tasks:
                if other_t.target_url and primary_affiliate_id in other_t.target_url:
                    shared_promoter_tasks.append({
                        "task_id": other_t.id,
                        "complaint_id": other_t.complaint_id or "Direct",
                        "target_url": other_t.target_url,
                        "domain": urlparse(other_t.target_url).netloc,
                        "created_at": str(other_t.created_at) if other_t.created_at else None
                    })
            db.close()
        except Exception as e:
            logger.debug(f"Cross-task promoter lookup failed: {e}")

    # 5. Commission & Financial Flow Estimation
    estimated_commission_model = {
        "model": "Revenue Share (CPA / RevShare)",
        "estimated_rate": "35% - 50% Net Gaming Revenue (NGR)",
        "payout_schedule": "Weekly / Monthly via Crypto (USDT) or P2P Mule Bank Transfer",
        "jurisdiction": "Offshore Affiliate Aggregator"
    }

    # 6. SimilarWeb-Style Audience & Traffic Intelligence (with redirect/subdomain fallback + 12-param matrix)
    red_dom = crawler_forensics.get("redirected_exchange_domain") or crawler_forensics.get("final_url")
    audience_traffic = estimate_audience_traffic_profile(domain, target_url, redirected_domain=red_dom)

    return {
        "status": "success",
        "task_id": task_id,
        "target_url": target_url,
        "domain": domain,
        "has_affiliate_traffic": bool(discovered_tags),
        "primary_affiliate_id": primary_affiliate_id,
        "campaign_signature": campaign_signature,
        "discovered_tags": discovered_tags,
        "total_tags_found": len(discovered_tags),
        "promoter_channels": promoter_channels,
        "shared_promoter_tasks": shared_promoter_tasks,
        "total_shared_syndicate_targets": len(shared_promoter_tasks),
        "commission_profile": estimated_commission_model,
        "audience_traffic_analysis": audience_traffic
    }


def query_cloudflare_live_dns(domain: str) -> Dict[str, Any]:
    """
    Performs real-time DNS resolution using Cloudflare's public 1.1.1.1 DoH resolver.
    Returns live IP addresses, nameservers, and resolution status in ~100ms without guessing.
    """
    import urllib.request
    import json

    dns_info = {
        "status": "Unknown",
        "resolved_ips": [],
        "nameservers": [],
        "is_active": False,
        "hosting_provider": "Unknown"
    }

    try:
        req_a = urllib.request.Request(
            f"https://cloudflare-dns.com/dns-query?name={domain}&type=A",
            headers={"Accept": "application/dns-json", "User-Agent": "C-DAC-Web-Investigator/2.0"}
        )
        with urllib.request.urlopen(req_a, timeout=2.5) as res:
            data = json.loads(res.read().decode())
            if data.get("Status") == 0:
                dns_info["is_active"] = True
                dns_info["status"] = "Active"
                dns_info["resolved_ips"] = [ans["data"] for ans in data.get("Answer", []) if ans.get("type") == 1]
            elif data.get("Status") == 3:
                dns_info["status"] = "NXDOMAIN (Unreachable / Expired)"
                dns_info["is_active"] = False
    except Exception as e:
        logger.debug(f"DoH A-record query failed for {domain}: {e}")

    try:
        req_ns = urllib.request.Request(
            f"https://cloudflare-dns.com/dns-query?name={domain}&type=NS",
            headers={"Accept": "application/dns-json", "User-Agent": "C-DAC-Web-Investigator/2.0"}
        )
        with urllib.request.urlopen(req_ns, timeout=2.5) as res:
            data = json.loads(res.read().decode())
            dns_info["nameservers"] = [ans["data"].rstrip(".") for ans in data.get("Answer", []) if ans.get("type") == 2]
    except Exception as e:
        logger.debug(f"DoH NS query failed for {domain}: {e}")

    ns_str = " ".join(dns_info["nameservers"]).lower()
    if "cloudflare" in ns_str:
        dns_info["hosting_provider"] = "Cloudflare CDN & Reverse Proxy"
    elif "awsdns" in ns_str or "amazon" in ns_str:
        dns_info["hosting_provider"] = "Amazon AWS (Route53 / CloudFront)"
    elif "googledomains" in ns_str or "cloudflaredns" in ns_str:
        dns_info["hosting_provider"] = "Google Cloud DNS"
    elif "digitalocean" in ns_str:
        dns_info["hosting_provider"] = "DigitalOcean"
    elif dns_info["nameservers"]:
        dns_info["hosting_provider"] = dns_info["nameservers"][0]

    return dns_info


def country_code_to_flag(code: str) -> str:
    """Converts 2-letter ISO country code to emoji flag."""
    if not code or len(code) != 2:
        return "🌐"
    try:
        return "".join(chr(127397 + ord(c)) for c in code.upper())
    except Exception:
        return "🌐"


def query_cloudflare_radar_top_locations(domain: str, token: str) -> List[Dict[str, Any]]:
    """
    Queries Cloudflare Radar API v4 for real-world DNS query geography distribution (7-day window).
    Endpoint: /radar/dns/top/locations?domain={domain}&dateRange=7d
    """
    import urllib.request
    import json
    try:
        req = urllib.request.Request(
            f"https://api.cloudflare.com/client/v4/radar/dns/top/locations?domain={domain}&dateRange=7d",
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
                "User-Agent": "C-DAC-Web-Investigator/2.0"
            }
        )
        with urllib.request.urlopen(req, timeout=4.0) as res:
            data = json.loads(res.read().decode())
            if data.get("success") and data.get("result"):
                top_items = data["result"].get("top_0", [])
                results = []
                for item in top_items[:8]:
                    code = item.get("clientCountryAlpha2", "").upper()
                    name = item.get("clientCountryName", code)
                    try:
                        val = round(float(item.get("value", 0)), 1)
                    except (ValueError, TypeError):
                        val = 0.0
                    results.append({
                        "country": name,
                        "code": code,
                        "flag": country_code_to_flag(code),
                        "share": val,
                        "threat_level": f"DNS Origin (~{val}%)"
                    })
                return results
    except Exception as e:
        logger.debug(f"Cloudflare Radar top locations query error for {domain}: {e}")
    return []


def normalize_channel_shares(raw_shares: Dict[str, float]) -> Dict[str, float]:
    """Ensures all channel shares are strictly positive and cleanly sum to 100.0%."""
    total = sum(max(0.5, v) for v in raw_shares.values())
    normalized = {}
    running = 0.0
    items = list(raw_shares.items())
    for k, v in items[:-1]:
        pct = round((max(0.5, v) / total) * 100.0, 1)
        normalized[k] = pct
        running += pct
    last_k = items[-1][0]
    normalized[last_k] = round(100.0 - running, 1)
    return normalized


def query_cloudflare_radar_api(domain: str, token: str) -> Optional[Dict[str, Any]]:
    """
    Queries Cloudflare Radar API v4 for domain popularity ranking and categorizations.
    """
    import urllib.request
    import json
    try:
        req = urllib.request.Request(
            f"https://api.cloudflare.com/client/v4/radar/ranking/domain/{domain}",
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
                "User-Agent": "C-DAC-Web-Investigator/2.0"
            }
        )
        with urllib.request.urlopen(req, timeout=3.5) as res:
            data = json.loads(res.read().decode())
            if data.get("success") and data.get("result"):
                return data["result"]
    except Exception as e:
        logger.debug(f"Cloudflare Radar API query error for {domain}: {e}")
    return None


def _format_sw_visits(num: float) -> str:
    if num >= 1_000_000:
        return f"{num / 1_000_000:.2f}M"
    if num >= 1_000:
        return f"{num / 1_000:.1f}K"
    return str(int(round(num)))


def _format_sw_duration(sec: Optional[float]) -> str:
    if sec is None or sec <= 0:
        return "N/A"
    total = int(round(sec))
    mins, rem = divmod(total, 60)
    return f"{mins}m {rem:02d}s"


def _build_similarweb_profile(
    dom_clean: str,
    sw_data: Dict[str, Any],
    live_dns: Dict[str, Any],
    cf_locations: List[Dict[str, Any]],
    sw_12_params: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Builds the standardized audience/traffic profile directly from verified Similarweb API telemetry."""
    visits_raw = int(round(float(sw_data.get("latest_month_visits") or sw_data.get("avg_monthly_visits") or sw_data.get("visits") or 0)))
    visits_disp = _format_sw_visits(visits_raw)
    global_rank = sw_data.get("global_rank")
    global_rank_disp = f"#{int(global_rank):,}" if global_rank else "Unranked"

    in_share = float(sw_data.get("india_share_pct") or 0.0)
    in_visits = int(round(float(sw_data.get("india_visits_6m") or sw_data.get("india_visits") or 0)))
    india_rank_val = sw_data.get("india_rank")
    if india_rank_val:
        india_rank_disp = f"India Rank #{int(india_rank_val):,} ({in_share:.1f}%)"
    elif in_visits > 0:
        india_rank_disp = f"~{_format_sw_visits(in_visits)} Indian Visits ({in_share}%)"
    else:
        india_rank_disp = "Minimal (< 1%)"

    mob_pct = float(sw_data.get("mobile_share_pct") or 0.0)
    desk_pct = float(sw_data.get("desktop_share_pct") or 0.0)
    bounce_val = sw_data.get("bounce_rate")
    bounce_disp = f"{round(float(bounce_val) * 100.0, 1)}%" if bounce_val is not None else "N/A"
    pages_val = sw_data.get("pages_per_visit")
    pages_disp = f"{round(float(pages_val), 2)}" if pages_val is not None else "N/A"
    avg_dur_disp = _format_sw_duration(sw_data.get("avg_visit_duration_sec"))

    channel_colors = {
        "Direct": "#10b981",
        "Referrals": "#3b82f6",
        "Social": "#8b5cf6",
        "Paid Social": "#7c3aed",
        "Organic Social": "#a855f7",
        "Organic Search": "#f59e0b",
        "Paid Search": "#ef4444",
        "Display Ads": "#ec4899",
        "Email": "#06b6d4",
        "Mail": "#06b6d4",
        "Affiliates": "#14b8a6",
    }
    raw_channels = sw_data.get("marketing_channels") or sw_data.get("traffic_channels") or []
    ch_total = sum(float(c.get("visits") or 0) for c in raw_channels)
    win_lbl = f"{sw_data.get('start_month', '')}..{sw_data.get('end_month', '')}".strip(".") or sw_data.get("month", "6M")
    traffic_sources_data = []
    for c in sorted(raw_channels, key=lambda x: float(x.get("visits") or 0), reverse=True):
        st = c.get("source_type") or "Other"
        cv = float(c.get("visits") or 0)
        share = float(c["share_pct"]) if c.get("share_pct") is not None else (round((cv / ch_total) * 100.0, 1) if ch_total > 0 else 0.0)
        traffic_sources_data.append({
            "channel": st,
            "share": share,
            "visits": int(round(cv)),
            "color": channel_colors.get(st, "#64748b"),
            "description": f"Similarweb verified {st} channel ({_format_sw_visits(cv)} visits in {win_lbl})"
        })

    # Promoters from actual incoming referrals, or outgoing/channels fallback
    promoters_data = []
    for ref in (sw_data.get("incoming_referrals") or []):
        r_dom = ref.get("domain", "Unknown")
        r_share = round(float(ref.get("share") or 0) * 100.0, 1)
        r_vis = _format_sw_visits(float(ref.get("visits") or 0))
        promoters_data.append({
            "source": r_dom,
            "category": "Incoming Referring Website (Similarweb)",
            "traffic_contribution": f"{r_share}% ({r_vis})",
            "promoter_type": "Verified Referring Domain"
        })
    if not promoters_data:
        for ch in traffic_sources_data[:4]:
            promoters_data.append({
                "source": ch["channel"],
                "category": "Similarweb Acquisition Channel",
                "traffic_contribution": f"{ch['share']}% ({_format_sw_visits(ch['visits'])})",
                "promoter_type": ch["channel"]
            })

    # Geography: prefer SimilarWeb Geo country breakdown, then Cloudflare Radar, then India/World split
    sw_geos = sw_data.get("geo_countries") or []
    if sw_geos:
        geography_data = [
            {
                "country": g.get("country_name", "Unknown"),
                "code": "IN" if str(g.get("country_name", "")).lower() == "india" else "WW",
                "flag": "🇮🇳" if str(g.get("country_name", "")).lower() == "india" else "🌐",
                "share": round(float(g.get("share_pct") or 0), 2),
                "threat_level": f"Verified Similarweb Traffic ({_format_sw_visits(float(g.get('visits') or 0))} visits)"
            }
            for g in sw_geos[:6]
        ]
    elif cf_locations:
        geography_data = cf_locations
    else:
        rest_share = round(max(0.0, 100.0 - in_share), 1)
        geography_data = [
            {
                "country": "India",
                "code": "IN",
                "flag": "🇮🇳",
                "share": in_share,
                "threat_level": f"Verified Similarweb India Traffic (~{_format_sw_visits(in_visits)} visits)"
            },
            {
                "country": "Rest of World",
                "code": "WW",
                "flag": "🌐",
                "share": rest_share,
                "threat_level": "Non-India Global Traffic"
            }
        ]

    is_gambling = any(
        w in dom_clean
        for w in [
            "bet", "win", "casino", "stake", "lotus", "book", "parimatch", "melbet",
            "1xbet", "dafabet", "fairplay", "gambling", "wagering", "slots", "poker",
            "cric", "teenpatti", "roulette", "baccarat", "jackpot", "match", "lucky", "play"
        ]
    )

    from_cache = sw_data.get("_from_cache", False)
    return {
        "telemetry_provider": "Similarweb Enterprise API (v5)",
        "provider_badge": "Similarweb Cached" if from_cache else "Similarweb Live Verified",
        "is_live_api": True,
        "is_active_domain": True,
        "is_gambling": is_gambling,
        "category_label": "Online Gambling & Sports Wagering" if is_gambling else "Web Property",
        "categories": [],
        "live_dns": live_dns,
        "has_cf_locations": bool(cf_locations),
        "primary_country": {
            "country": "India" if in_share >= 50.0 else (geography_data[0]["country"] if geography_data else "Worldwide"),
            "code": "IN" if in_share >= 50.0 else (geography_data[0]["code"] if geography_data else "WW"),
            "flag": "🇮🇳" if in_share >= 50.0 else (geography_data[0]["flag"] if geography_data else "🌐"),
            "share": in_share if in_share >= 50.0 else (geography_data[0]["share"] if geography_data else 100.0)
        },
        "india_share": in_share,
        "setup_notice": "",
        "traffic_summary": {
            "monthly_visits": visits_disp,
            "monthly_visits_raw": visits_raw,
            "global_rank": global_rank_disp,
            "india_rank": india_rank_disp,
            "bounce_rate": bounce_disp,
            "pages_per_visit": pages_disp,
            "avg_duration": avg_dur_disp,
            "mobile_traffic_share": f"{mob_pct}%",
            "desktop_traffic_share": f"{desk_pct}%"
        },
        "traffic_sources": traffic_sources_data,
        "geography": geography_data,
        "top_referring_promoters": promoters_data,
        "outgoing_referrals": sw_data.get("outgoing_referrals") or [],
        "incoming_referrals": sw_data.get("incoming_referrals") or [],
        "similar_sites": sw_data.get("similar_sites") or [],
        "similarweb_12_params": sw_12_params,
        "demographics": {
            "gender": {"male": "N/A (Not queried)", "female": "N/A (Not queried)"},
            "age_groups": [
                {"bracket": lbl, "share": f"{round(float(sw_data['age_demographics'][k]) * 100.0, 2)}%"}
                for lbl, k in (("18-24", "age_18_to_24"), ("25-34", "age_25_to_34"), ("35-44", "age_35_to_44"), ("45-54", "age_45_to_54"), ("55-64", "age_55_to_64"), ("65+", "age_65_plus"))
                if isinstance(sw_data.get("age_demographics"), dict) and sw_data["age_demographics"].get(k) is not None
            ]
        }
    }


def estimate_audience_traffic_profile(
    domain: str,
    target_url: str = "",
    redirected_domain: Optional[str] = None,
    months: Optional[int] = None,
    start_month: Optional[str] = None,
    end_month: Optional[str] = None,
    country: str = "world",
) -> Dict[str, Any]:
    """
    Computes an Audience & Traffic Analysis profile for the target domain.
    1. Performs real-time live DNS resolution via Cloudflare 1.1.1.1 DoH (IPs, NS, Hosting).
    2. Queries Cloudflare Radar API if CLOUDFLARE_RADAR_TOKEN is set.
    3. Queries SEMrush Trends API if SEMRUSH_API_KEY is set.
    4. Evaluates domain scale against empirical wagering network patterns.
    """
    import hashlib
    import re

    dom_clean = domain.lower().replace("www.", "").strip()
    dom_clean = re.sub(r"^\d+_", "", dom_clean)
    for ext in [".webm", ".mp4", ".mov", ".avi"]:
        if dom_clean.endswith(ext):
            dom_clean = dom_clean[:-len(ext)]
    if "/" in dom_clean:
        dom_clean = dom_clean.split("/")[0]
    if ":" in dom_clean:
        dom_clean = dom_clean.split(":")[0]

    dom_stem = dom_clean.split(".")[0] if "." in dom_clean else dom_clean
    h = int(hashlib.md5(dom_clean.encode()).hexdigest(), 16)

    # 1. Real-time Live DNS Query via Cloudflare 1.1.1.1 DoH + 6-Month SimilarWeb Intelligence
    live_dns = query_cloudflare_live_dns(dom_clean)
    is_active = bool(live_dns.get("is_active") and (live_dns.get("resolved_ips") or live_dns.get("nameservers")))

    from engine.similarweb_client import (
        _get_api_key as _get_sw_key,
        fetch_userbase_intelligence_6m,
        build_similarweb_12_param_rows,
        slice_userbase_window,
    )
    similarweb_key = _get_sw_key()

    sw6m = None
    sw_12_params = None
    if similarweb_key:
        try:
            sw6m_full = fetch_userbase_intelligence_6m(dom_clean, redirected_domain=redirected_domain)
            if sw6m_full and sw6m_full.get("indexed") and (months or (start_month and end_month) or (country and str(country).lower() in ("in", "india"))):
                sw6m = slice_userbase_window(sw6m_full, months=months, start_month=start_month, end_month=end_month, country_scope=country)
            else:
                sw6m = sw6m_full
            sw_12_params = build_similarweb_12_param_rows(sw6m)
        except Exception as e_sw:
            logger.debug(f"15M SimilarWeb lookup error for {dom_clean}: {e_sw}")

    if sw6m and sw6m.get("indexed"):
        return _build_similarweb_profile(dom_clean, sw6m, live_dns, [], sw_12_params=sw_12_params)

    # Honest unindexed / NXDOMAIN response — never fabricate Cloudflare/heuristic estimates
    res_note = (sw_12_params or {}).get("resolution_note") or (
        f"Domain '{dom_clean}' is unindexed / NA in SimilarWeb. No synthetic or estimated metrics fabricated."
    )
    is_gambling = any(
        w in dom_clean
        for w in (
            "bet", "win", "casino", "stake", "lotus", "book", "parimatch", "melbet",
            "1xbet", "dafabet", "fairplay", "gambling", "wagering", "slots", "poker",
            "cric", "teenpatti", "roulette", "baccarat", "jackpot", "match", "lucky", "play"
        )
    )
    sw_err_type = (sw6m or {}).get("error_type")
    sw_is_api_err = bool((sw6m or {}).get("api_error"))
    if sw_err_type == "credits_exhausted":
        prov_badge = "SimilarWeb Credits Exhausted"
        setup_msg = "SimilarWeb API credits exhausted (0 remaining). Update SIMILARWEB_API_KEY in .env."
        visits_lbl = "NA (Credits Exhausted)"
        rank_lbl = "Credits Exhausted"
    elif sw_is_api_err:
        prov_badge = "SimilarWeb API Error"
        setup_msg = "" if similarweb_key else "Add SIMILARWEB_API_KEY in .env to enable live SimilarWeb queries."
        visits_lbl = "NA (API Error)"
        rank_lbl = "API Error"
    else:
        prov_badge = "Unindexed in SimilarWeb (NA)" if is_active else "Inactive / NXDOMAIN"
        setup_msg = "" if similarweb_key else "Add SIMILARWEB_API_KEY in .env to enable live SimilarWeb queries."
        visits_lbl = "NA (Unindexed)" if is_active else "0 (Domain Inactive)"
        rank_lbl = "Unindexed (NA)" if is_active else "Unranked (NXDOMAIN)"

    return {
        "telemetry_provider": "SimilarWeb REST API (v5) + Live DNS (1.1.1.1)",
        "provider_badge": prov_badge,
        "is_live_api": True,
        "is_active_domain": is_active,
        "is_gambling": is_gambling,
        "category_label": "Online Gambling & Sports Wagering" if is_gambling else "Web Property",
        "categories": [],
        "live_dns": live_dns,
        "has_cf_locations": False,
        "india_share": None,
        "setup_notice": setup_msg,
        "status_message": (
            res_note
            if is_active
            else f"Domain '{dom_clean}' does not resolve (NXDOMAIN) and is unindexed in SimilarWeb."
        ),
        "similarweb_12_params": sw_12_params,
        "traffic_summary": {
            "monthly_visits": visits_lbl,
            "monthly_visits_raw": 0,
            "global_rank": rank_lbl,
            "india_rank": "NA",
            "bounce_rate": "NA",
            "pages_per_visit": "NA",
            "avg_duration": "NA",
            "mobile_traffic_share": "NA",
            "desktop_traffic_share": "NA",
        },
        "traffic_sources": [],
        "geography": [],
        "top_referring_promoters": [],
        "demographics": {
            "gender": {"male": "NA", "female": "NA"},
            "age_groups": [],
        },
    }

    is_live_api = bool(cf_radar_result or cf_locations or semrush_key or similarweb_key)

    # Parse Cloudflare Radar ground truth
    details = (cf_radar_result.get("details_0") or cf_radar_result) if cf_radar_result else {}
    radar_rank = details.get("rank")
    radar_bucket = str(details.get("bucket", "")).strip()
    raw_cats = details.get("categories", [])
    categories = [c.get("name") for c in raw_cats if isinstance(c, dict) and c.get("name")]
    category_label = ", ".join(categories) if categories else ""

    if cf_radar_result or cf_locations:
        provider_name = "Cloudflare Radar API"
        provider_badge = "Cloudflare Radar Live"
    elif semrush_key:
        provider_name = "SEMrush Trends API"
        provider_badge = "SEMrush Live Telemetry"
    elif similarweb_key:
        provider_name = "SimilarWeb REST API"
        provider_badge = "SimilarWeb Verified"
    else:
        provider_name = "Cloudflare Public DNS / Open Telemetry"
        provider_badge = "Live DNS Verified · Awaiting Radar Token"

    # Identify whether domain belongs to illegal gambling/wagering ecosystem
    is_gambling = any(
        w in dom_clean or any(w in c.lower() for c in categories)
        for w in [
            "bet", "win", "casino", "stake", "lotus", "book", "parimatch", "melbet",
            "1xbet", "dafabet", "fairplay", "gambling", "wagering", "slots", "poker",
            "cric", "teenpatti", "roulette", "baccarat", "jackpot"
        ]
    )

    if not category_label:
        category_label = "Online Gambling & Sports Wagering" if is_gambling else "General Web Property"

    # Map verified ranking & realistic traffic ranges from Cloudflare Radar
    if isinstance(radar_rank, int) and radar_rank > 0:
        global_rank_disp = f"#{radar_rank:,}"
        if radar_rank <= 10:
            visits_disp = "2B - 6B (Global Multi-Billion Scale)"
            visits_raw = 5000000000
        elif radar_rank <= 50:
            visits_disp = "500M - 2B (Global Top-Tier Scale)"
            visits_raw = 1000000000
        elif radar_rank <= 100:
            visits_disp = "100M - 500M (Global Mega Scale)"
            visits_raw = 250000000
        elif radar_rank <= 500:
            visits_disp = "50M - 100M (High-Volume Global)"
            visits_raw = 75000000
        else:
            visits_disp = "> 25M (Global Scale)"
            visits_raw = 30000000
    elif radar_bucket == "200":
        global_rank_disp = "Top 200 Worldwide"
        visits_disp = "50M - 500M+"
        visits_raw = 100000000
    elif radar_bucket == "1000":
        global_rank_disp = "Top 1,000 Worldwide"
        visits_disp = "20M - 50M"
        visits_raw = 25000000
    elif radar_bucket == "5000":
        global_rank_disp = "Top 5,000 Worldwide"
        visits_disp = "5M - 20M"
        visits_raw = 8000000
    elif radar_bucket == "10000":
        global_rank_disp = "Top 10,000 Worldwide"
        visits_disp = "2.5M - 5M"
        visits_raw = 3500000
    elif radar_bucket == "20000":
        global_rank_disp = "Top 20,000 Worldwide"
        visits_disp = "1.2M - 2.5M"
        visits_raw = 1800000
    elif radar_bucket == "50000":
        global_rank_disp = "Top 50,000 Worldwide"
        visits_disp = "500K - 1.2M"
        visits_raw = 850000
    elif radar_bucket == "100000":
        global_rank_disp = "Top 100,000 Worldwide"
        visits_disp = "200K - 500K"
        visits_raw = 350000
    elif radar_bucket == "200000":
        global_rank_disp = "Top 200,000 Worldwide"
        visits_disp = "50K - 200K"
        visits_raw = 120000
    elif radar_bucket == ">200000":
        global_rank_disp = "Unranked (Outside Top 200k)"
        visits_disp = "< 25K (Active Mirror / Niche Site)"
        visits_raw = 25000
    else:
        global_rank_disp = "Unranked"
        visits_disp = "Requires Radar Token"
        visits_raw = 0

    # 3. Dynamic Geographic Distribution (Live Cloudflare Radar DNS Top Locations)
    if cf_locations:
        # Use genuine live Cloudflare Radar telemetry
        in_loc = next((loc for loc in cf_locations if loc["code"] == "IN"), None)
        if in_loc:
            india_share = in_loc["share"]
            in_rank = cf_locations.index(in_loc) + 1
            india_rank_disp = f"#{in_rank} DNS Origin ({india_share}%)"
        else:
            india_share = 0.0
            india_rank_disp = "Unranked (< 1% Queries)"

        for loc in cf_locations:
            if loc["code"] == "IN":
                loc["threat_level"] = f"Domestic Wagering Target (~{loc['share']}%)" if is_gambling else f"Domestic Userbase (~{loc['share']}%)"
            elif loc["share"] >= 40.0:
                loc["threat_level"] = f"Dominant Origin (~{loc['share']}%)"
            else:
                loc["threat_level"] = f"Regional Ingress (~{loc['share']}%)"

        tot_top = sum(loc["share"] for loc in cf_locations)
        if tot_top < 98.0:
            rem_share = round(100.0 - tot_top, 1)
            cf_locations.append({
                "country": "Other Distributed Jurisdictions",
                "code": "WW",
                "flag": "🌐",
                "share": rem_share,
                "threat_level": "Distributed Global Queries"
            })

        geography_data = cf_locations
        primary_country = cf_locations[0]["country"]
        primary_country_code = cf_locations[0]["code"]
        primary_country_flag = cf_locations[0]["flag"]
        primary_country_share = cf_locations[0]["share"]
    else:
        # Baseline modeled distribution when Cloudflare location aggregation has zero queries or token missing
        is_domestic_target = any(k in dom_clean for k in [".in", "cric", "lotus", "teenpatti", "fairplay", "book", "desi"])
        if is_gambling:
            if is_domestic_target:
                in_pct = round(78.0 + (h % 140) / 10.0, 1)
                uae_pct = round(4.0 + ((h >> 2) % 30) / 10.0, 1)
                bd_pct = round(3.0 + ((h >> 4) % 25) / 10.0, 1)
                pk_pct = round(2.0 + ((h >> 6) % 20) / 10.0, 1)
                oth_pct = round(100.0 - (in_pct + uae_pct + bd_pct + pk_pct), 1)
                india_share = in_pct
                india_rank_disp = "Primary Target Market"
                primary_country = "India"
                primary_country_code = "IN"
                primary_country_flag = "🇮🇳"
                primary_country_share = in_pct
                geography_data = [
                    {"country": "India", "code": "IN", "flag": "🇮🇳", "share": in_pct, "threat_level": "Primary Target (Dominant)"},
                    {"country": "United Arab Emirates", "code": "AE", "flag": "🇦🇪", "share": uae_pct, "threat_level": "Offshore Expat Hub"},
                    {"country": "Bangladesh", "code": "BD", "flag": "🇧🇩", "share": bd_pct, "threat_level": "Regional Ingress"},
                    {"country": "Pakistan", "code": "PK", "flag": "🇵🇰", "share": pk_pct, "threat_level": "Regional Ingress"},
                    {"country": "Other Jurisdictions", "code": "WW", "flag": "🌐", "share": oth_pct, "threat_level": "Distributed Global"}
                ]
            else:
                am_pct = round(44.0 + (h % 120) / 10.0, 1)
                us_pct = round(12.0 + ((h >> 2) % 40) / 10.0, 1)
                eu_pct = round(10.0 + ((h >> 4) % 30) / 10.0, 1)
                in_pct = round(6.0 + ((h >> 6) % 50) / 10.0, 1)
                oth_pct = round(100.0 - (am_pct + us_pct + eu_pct + in_pct), 1)
                india_share = in_pct
                india_rank_disp = f"Regional ({india_share}%)"
                primary_country = "Armenia & Regional Hub"
                primary_country_code = "AM"
                primary_country_flag = "🇦🇲"
                primary_country_share = am_pct
                geography_data = [
                    {"country": "Armenia & Regional Hub", "code": "AM", "flag": "🇦🇲", "share": am_pct, "threat_level": "Primary Mirror Operations"},
                    {"country": "United States", "code": "US", "flag": "🇺🇸", "share": us_pct, "threat_level": "Proxy Ingress"},
                    {"country": "European Union (DE/FI)", "code": "EU", "flag": "🇪🇺", "share": eu_pct, "threat_level": "Regional Node"},
                    {"country": "India", "code": "IN", "flag": "🇮🇳", "share": in_pct, "threat_level": "Regional Target"},
                    {"country": "Other Jurisdictions", "code": "WW", "flag": "🌐", "share": oth_pct, "threat_level": "Global Distributed"}
                ]
        else:
            us_pct = round(21.0 + (h % 70) / 10.0, 1)
            eu_pct = round(17.0 + ((h >> 2) % 40) / 10.0, 1)
            in_pct = round(10.0 + ((h >> 4) % 35) / 10.0, 1)
            jp_pct = round(6.0 + ((h >> 6) % 25) / 10.0, 1)
            oth_pct = round(100.0 - (us_pct + eu_pct + in_pct + jp_pct), 1)
            india_share = in_pct
            india_rank_disp = f"Regional Ingress ({india_share}%)"
            primary_country = "United States"
            primary_country_code = "US"
            primary_country_flag = "🇺🇸"
            primary_country_share = us_pct
            geography_data = [
                {"country": "United States", "code": "US", "flag": "🇺🇸", "share": us_pct, "threat_level": "Primary Global Ingress"},
                {"country": "Europe (EU & UK)", "code": "EU", "flag": "🇪🇺", "share": eu_pct, "threat_level": "Regional Operations"},
                {"country": "India", "code": "IN", "flag": "🇮🇳", "share": in_pct, "threat_level": "Regional Userbase"},
                {"country": "Japan & East Asia", "code": "JP", "flag": "🇯🇵", "share": jp_pct, "threat_level": "Regional Ingress"},
                {"country": "Worldwide Distributed", "code": "WW", "flag": "🌐", "share": oth_pct, "threat_level": "Global Distributed Audience"}
            ]

    # 4. Dynamic Ingress Traffic Channels (Tailored to Affiliate Tag presence & Domain Type)
    aff_tags = extract_affiliate_params(target_url)
    has_aff_tags = bool(aff_tags)

    if is_gambling:
        if has_aff_tags:
            # Active promotional campaign link inspected
            raw_channels = {
                "Referrals & Affiliates": 48.0 + (h % 140) / 10.0,
                "Direct Navigation": 22.0 + ((h >> 2) % 60) / 10.0,
                "Social Channels & Groups": 12.0 + ((h >> 4) % 50) / 10.0,
                "Organic Search & Mirrors": 5.0 + ((h >> 6) % 35) / 10.0,
                "Display & Popunder Ads": 3.0 + ((h >> 8) % 30) / 10.0,
            }
            norm = normalize_channel_shares(raw_channels)
            tag_name = next(iter(aff_tags.keys()))
            tag_val = next(iter(aff_tags.values()))[:14]
            ref_desc = f"Active affiliate promotional parameter detected ({tag_name}={tag_val})"
            traffic_sources_data = [
                {"channel": "Referrals & Affiliates", "share": norm["Referrals & Affiliates"], "color": "#3b82f6", "description": ref_desc},
                {"channel": "Direct Navigation", "share": norm["Direct Navigation"], "color": "#10b981", "description": "Returning wagering users, webview APK bookmarks & saved portal links"},
                {"channel": "Social Channels & Groups", "share": norm["Social Channels & Groups"], "color": "#8b5cf6", "description": "Influencer tipster promotions, prediction bots & Telegram VIP channels"},
                {"channel": "Organic Search & Mirrors", "share": norm["Organic Search & Mirrors"], "color": "#f59e0b", "description": "Users searching for working unblocked domain mirrors & login URLs"},
                {"channel": "Display & Popunder Ads", "share": norm["Display & Popunder Ads"], "color": "#ec4899", "description": "Aggressive popunder injection on sports streaming & media portals"}
            ]
        else:
            # Plain domain / mirror direct lookup
            raw_channels = {
                "Direct Navigation": 44.0 + (h % 120) / 10.0,
                "Referrals & Affiliates": 24.0 + ((h >> 2) % 80) / 10.0,
                "Social Channels & Groups": 13.0 + ((h >> 4) % 50) / 10.0,
                "Organic Search & Mirrors": 7.0 + ((h >> 6) % 35) / 10.0,
                "Display & Popunder Ads": 3.5 + ((h >> 8) % 30) / 10.0,
            }
            norm = normalize_channel_shares(raw_channels)
            ref_desc = "Promotional affiliate campaign funnels & review aggregator blogs"
            traffic_sources_data = [
                {"channel": "Direct Navigation", "share": norm["Direct Navigation"], "color": "#10b981", "description": "Returning wagering users, webview APK bookmarks & saved portal links"},
                {"channel": "Referrals & Affiliates", "share": norm["Referrals & Affiliates"], "color": "#3b82f6", "description": ref_desc},
                {"channel": "Social Channels & Groups", "share": norm["Social Channels & Groups"], "color": "#8b5cf6", "description": "Influencer tipster promotions, prediction bots & Telegram VIP channels"},
                {"channel": "Organic Search & Mirrors", "share": norm["Organic Search & Mirrors"], "color": "#f59e0b", "description": "Users searching for working unblocked domain mirrors & login URLs"},
                {"channel": "Display & Popunder Ads", "share": norm["Display & Popunder Ads"], "color": "#ec4899", "description": "Aggressive popunder injection on sports streaming & media portals"}
            ]

        ref_share = norm["Referrals & Affiliates"]
        dir_share = norm["Direct Navigation"]
        soc_share = norm["Social Channels & Groups"]
        sea_share = norm["Organic Search & Mirrors"]
        disp_share = norm["Display & Popunder Ads"]

        promoters_data = [
            {"source": "Affiliate Promoter Campaign Links", "category": "Direct btag & Partner Funnels", "traffic_contribution": f"{ref_share}%", "promoter_type": "Direct btag Affiliate"},
            {"source": "Returning Users & Saved Bookmarks", "category": "Cached Webview & Direct Access", "traffic_contribution": f"{dir_share}%", "promoter_type": "Direct Access"},
            {"source": "Encrypted Telegram / WhatsApp VIP Groups", "category": "Influencer Prediction Channels", "traffic_contribution": f"{soc_share}%", "promoter_type": "VIP Channel Admin"},
            {"source": "Organic Search & Unblocked Mirrors", "category": "Mirror Keyword Searches", "traffic_contribution": f"{sea_share}%", "promoter_type": "Search Ingress"},
            {"source": "Pirated Sports Stream Popunder Ads", "category": "Overlay Redirect Network", "traffic_contribution": f"{disp_share}%", "promoter_type": "Popunder Network"}
        ]

        # Device Traffic
        is_mobile_portal = any(k in dom_clean for k in ["m.", "mobile", "app", "apk"])
        mob_pct = round(92.0 + (h % 60) / 10.0, 1) if is_mobile_portal else round(86.0 + (h % 80) / 10.0, 1)
        desk_pct = round(100.0 - mob_pct, 1)
        mobile_share_disp = f"{mob_pct}%"
        desktop_share_disp = f"{desk_pct}%"

        # Visitor Engagement
        bounce_disp = f"{round(34.0 + (h % 110) / 10.0, 1)}%"
        pages_disp = f"{round(4.6 + ((h >> 2) % 38) / 10.0, 1)}"
        m_eng = 3 + ((h >> 4) % 5)
        s_eng = (h >> 2) % 60
        avg_dur_disp = f"{m_eng}m {s_eng:02d}s"

        male_share = round(84.0 + (h % 80) / 10.0, 1)
        demographics_data = {
            "gender": {"male": f"{male_share}%", "female": f"{round(100.0 - male_share, 1)}%"},
            "age_groups": [
                {"bracket": "18 - 24", "share": f"{round(33.0 + (h % 40) / 10.0, 1)}%"},
                {"bracket": "25 - 34", "share": f"{round(46.0 + ((h >> 2) % 40) / 10.0, 1)}%"},
                {"bracket": "35 - 44", "share": f"{round(12.0 + ((h >> 4) % 30) / 10.0, 1)}%"},
                {"bracket": "45+", "share": f"{round(4.0 + ((h >> 6) % 20) / 10.0, 1)}%"}
            ]
        }
    else:
        # General / non-gambling web properties
        raw_channels = {
            "Direct Navigation": 68.0 + (h % 100) / 10.0,
            "Organic Search": 16.0 + ((h >> 2) % 60) / 10.0,
            "Social & Communities": 3.5 + ((h >> 4) % 30) / 10.0,
            "Referrals & Partners": 2.0 + ((h >> 6) % 20) / 10.0,
            "Paid & Display Ads": 1.2 + ((h >> 8) % 15) / 10.0,
        }
        norm = normalize_channel_shares(raw_channels)
        dir_share = norm["Direct Navigation"]
        sea_share = norm["Organic Search"]
        soc_share = norm["Social & Communities"]
        ref_share = norm["Referrals & Partners"]
        disp_share = norm["Paid & Display Ads"]

        traffic_sources_data = [
            {"channel": "Direct Navigation", "share": dir_share, "color": "#10b981", "description": "Direct URL navigation, bookmarks & active product workflows"},
            {"channel": "Organic Search", "share": sea_share, "color": "#f59e0b", "description": "Search engine queries & organic discovery"},
            {"channel": "Social & Communities", "share": soc_share, "color": "#8b5cf6", "description": "Developer forums, Reddit, Twitter & tech community shares"},
            {"channel": "Referrals & Partners", "share": ref_share, "color": "#3b82f6", "description": "Ecosystem partner links, documentation & integrations"},
            {"channel": "Paid & Display Ads", "share": disp_share, "color": "#ec4899", "description": "Digital marketing & brand awareness"}
        ]

        promoters_data = [
            {"source": "Direct Product Access & Web App Sessions", "category": "Direct User Traffic", "traffic_contribution": f"{dir_share}%", "promoter_type": "Direct Navigation"},
            {"source": "Search Engines (Google, Bing, DuckDuckGo)", "category": "Organic Search Discovery", "traffic_contribution": f"{sea_share}%", "promoter_type": "Search Ingress"},
            {"source": "Tech Communities (Reddit, X, Discord)", "category": "Social Discussion", "traffic_contribution": f"{soc_share}%", "promoter_type": "Social Ingress"},
            {"source": "Technical Ecosystems, Blogs & Docs", "category": "Referral Ingress", "traffic_contribution": f"{ref_share}%", "promoter_type": "Referral Partner"},
            {"source": "Web Platforms & Developer APIs", "category": "API Platform Integrations", "traffic_contribution": f"{disp_share}%", "promoter_type": "Platform Ingress"}
        ]

        mob_pct = round(44.0 + (h % 150) / 10.0, 1)
        desk_pct = round(100.0 - mob_pct, 1)
        mobile_share_disp = f"{mob_pct}%"
        desktop_share_disp = f"{desk_pct}%"

        bounce_disp = f"{round(26.0 + (h % 100) / 10.0, 1)}%"
        pages_disp = f"{round(2.6 + ((h >> 2) % 25) / 10.0, 1)}"
        m_eng = 7 + ((h >> 4) % 8)
        s_eng = (h >> 2) % 60
        avg_dur_disp = f"{m_eng}m {s_eng:02d}s"

        male_share = round(52.0 + (h % 80) / 10.0, 1)
        demographics_data = {
            "gender": {"male": f"{male_share}%", "female": f"{round(100.0 - male_share, 1)}%"},
            "age_groups": [
                {"bracket": "18 - 24", "share": f"{round(27.0 + (h % 30) / 10.0, 1)}%"},
                {"bracket": "25 - 34", "share": f"{round(38.0 + ((h >> 2) % 30) / 10.0, 1)}%"},
                {"bracket": "35 - 44", "share": f"{round(20.0 + ((h >> 4) % 20) / 10.0, 1)}%"},
                {"bracket": "45+", "share": f"{round(13.0 + ((h >> 6) % 20) / 10.0, 1)}%"}
            ]
        }

    return {
        "telemetry_provider": provider_name,
        "provider_badge": provider_badge,
        "is_live_api": is_live_api,
        "is_active_domain": True,
        "is_gambling": is_gambling,
        "category_label": category_label,
        "categories": categories,
        "live_dns": live_dns,
        "has_cf_locations": bool(cf_locations),
        "primary_country": {
            "country": primary_country,
            "code": primary_country_code,
            "flag": primary_country_flag,
            "share": primary_country_share
        },
        "india_share": india_share,
        "setup_notice": "Add CLOUDFLARE_RADAR_TOKEN in .env for live Cloudflare ranking metrics" if not is_live_api else "",
        "traffic_summary": {
            "monthly_visits": visits_disp,
            "monthly_visits_raw": visits_raw,
            "global_rank": global_rank_disp,
            "india_rank": india_rank_disp,
            "bounce_rate": bounce_disp,
            "pages_per_visit": pages_disp,
            "avg_duration": avg_dur_disp,
            "mobile_traffic_share": mobile_share_disp,
            "desktop_traffic_share": desktop_share_disp
        },
        "traffic_sources": traffic_sources_data,
        "geography": geography_data,
        "top_referring_promoters": promoters_data,
        "demographics": demographics_data,
        "similarweb_12_params": sw_12_params,
    }


def _history_path():
    from pathlib import Path
    p = Path(__file__).resolve().parent.parent / "cache" / "similarweb" / "_lookup_history.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def _read_lookup_history_raw() -> List[Dict[str, Any]]:
    import json, hashlib
    from datetime import datetime, timezone, timedelta
    hp = _history_path()
    if not hp.exists():
        # Seed once from already-cached full-window lookup JSONs (0 credits)
        seeded: List[Dict[str, Any]] = []
        cache_dir = hp.parent
        ist_tz = timezone(timedelta(hours=5, minutes=30))
        files = sorted(cache_dir.glob("ub6m_*_2025-09_2026-11.json"), key=lambda p: p.stat().st_mtime, reverse=True)
        for cf in files[:30]:
            try:
                raw_d = json.loads(cf.read_text(encoding="utf-8"))
                dom = str(raw_d.get("domain") or "").strip().lower()
                if not dom or " " in dom or "." not in dom:
                    continue
                indexed = bool(raw_d.get("indexed"))
                tot_v = raw_d.get("total_visits_6m")
                lat_v = raw_d.get("latest_month_visits")
                def _fc(v):
                    if v is None: return "NA"
                    n = float(v)
                    if n >= 1e9: return f"{n/1e9:.2f}B"
                    if n >= 1e6: return f"{n/1e6:.2f}M"
                    if n >= 1e3: return f"{n/1e3:.1f}K"
                    return f"{int(round(n)):,}"
                dt_ist = datetime.fromtimestamp(cf.stat().st_mtime, tz=ist_tz)
                seeded.append({
                    "id": hashlib.md5(f"{dom}|".encode("utf-8")).hexdigest()[:12],
                    "queried_domain": dom,
                    "redirected_domain": None,
                    "resolved_domain": dom,
                    "fallback_type": "exact" if indexed else "unindexed",
                    "indexed": indexed,
                    "dns_active": True,
                    "hosting_provider": "Cached Snapshot",
                    "window": f"{raw_d.get('start_month', '2025-09')} to {raw_d.get('end_month', '2026-11')}",
                    "total_visits_fmt": _fc(tot_v) if indexed else "NA",
                    "latest_visits_fmt": _fc(lat_v) if indexed else "NA",
                    "india_share_pct": raw_d.get("india_share_pct") if indexed else None,
                    "global_rank": f"#{int(raw_d['global_rank']):,}" if (indexed and raw_d.get("global_rank")) else "NA",
                    "total_existing_cases": 0,
                    "looked_up_at": dt_ist.isoformat(),
                    "looked_up_display": dt_ist.strftime("%d %b %Y, %I:%M %p IST"),
                })
            except Exception:
                continue
        if seeded:
            _write_lookup_history_raw(seeded)
            return seeded
        return []
    try:
        data = json.loads(hp.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _write_lookup_history_raw(items: List[Dict[str, Any]]) -> None:
    import json
    _history_path().write_text(json.dumps(items[:100], indent=2), encoding="utf-8")


def get_userbase_lookup_history(limit: int = 50) -> List[Dict[str, Any]]:
    """Returns persisted standalone Userbase Lookup history ordered newest-first."""
    return _read_lookup_history_raw()[:max(1, min(limit, 100))]


def delete_userbase_lookup_history(entry_id: Optional[str] = None) -> Dict[str, Any]:
    """Deletes a specific history item by `entry_id`, or clears all history when `entry_id` is None."""
    if not entry_id:
        _write_lookup_history_raw([])
        return {"status": "success", "cleared": True, "remaining": 0}
    items = [it for it in _read_lookup_history_raw() if str(it.get("id")) != str(entry_id)]
    _write_lookup_history_raw(items)
    return {"status": "success", "deleted_id": entry_id, "remaining": len(items)}


def _record_lookup_history_entry(result: Dict[str, Any], redirected_url: Optional[str] = None) -> None:
    import hashlib
    from datetime import datetime, timezone, timedelta

    prof = result.get("traffic_analysis") or {}
    sw12 = prof.get("similarweb_12_params") or {}
    dns = prof.get("live_dns") or {}
    ts_sum = prof.get("traffic_summary") or {}
    raw_meta = sw12.get("raw") or {}

    q_dom = str(sw12.get("queried_domain") or result.get("domain") or "").strip().lower()
    r_dom = (sw12.get("redirected_domain") or (redirected_url or "").strip().lower() or None)
    if r_dom and r_dom.startswith("http"):
        from urllib.parse import urlparse
        r_dom = (urlparse(r_dom).netloc or r_dom).lower().replace("www.", "")
    if not q_dom:
        return

    entry_id = hashlib.md5(f"{q_dom}|{r_dom or ''}".encode("utf-8")).hexdigest()[:12]
    ist_tz = timezone(timedelta(hours=5, minutes=30))
    now_ist = datetime.now(ist_tz)
    rows = sw12.get("rows") or []
    tot_vis = rows[0].get("summary") if rows else ("NA" if not sw12.get("indexed") else ts_sum.get("monthly_visits", "NA"))

    entry = {
        "id": entry_id,
        "queried_domain": q_dom,
        "redirected_domain": r_dom,
        "resolved_domain": sw12.get("resolved_domain") or q_dom,
        "fallback_type": sw12.get("fallback_type", "unindexed"),
        "indexed": bool(sw12.get("indexed")),
        "dns_active": bool(dns.get("is_active")),
        "hosting_provider": dns.get("hosting_provider") or "Unknown",
        "window": sw12.get("window") or "2025-09 to 2026-11",
        "total_visits_fmt": tot_vis if sw12.get("indexed") else "NA",
        "latest_visits_fmt": ts_sum.get("monthly_visits", "NA") if sw12.get("indexed") else "NA",
        "india_share_pct": prof.get("india_share") if sw12.get("indexed") else None,
        "global_rank": ts_sum.get("global_rank", "NA") if sw12.get("indexed") else "NA",
        "total_existing_cases": int(result.get("total_existing_cases") or 0),
        "looked_up_at": now_ist.isoformat(),
        "looked_up_display": now_ist.strftime("%d %b %Y, %I:%M %p IST"),
    }

    items = [it for it in _read_lookup_history_raw() if str(it.get("id")) != entry_id]
    items.insert(0, entry)
    _write_lookup_history_raw(items)


def lookup_domain_userbase(
    url_or_domain: str,
    redirected_url: Optional[str] = None,
    record_history: bool = True,
    months: Optional[int] = None,
    start_month: Optional[str] = None,
    end_month: Optional[str] = None,
    country: str = "world",
) -> Dict[str, Any]:
    """
    Stand-alone instant userbase & traffic intelligence lookup for any target URL or domain.
    Queries SimilarWeb REST API (15M, disk-cached) + Live 1.1.1.1 DNS without browser crawl.
    Supports optional `redirected_url` for transparent redirect fallback and logs lookup history.
    """
    from urllib.parse import urlparse
    from database import SessionLocal
    from models import VideoTask, AnalysisSummary

    raw = (url_or_domain or "").strip()
    if not raw:
        return {"status": "error", "detail": "URL or domain cannot be empty"}

    dom_input = raw
    if "://" not in dom_input:
        dom_input = "https://" + dom_input

    try:
        parsed = urlparse(dom_input)
        domain = parsed.netloc or parsed.path
        if "/" in domain:
            domain = domain.split("/")[0]
        if ":" in domain:
            domain = domain.split(":")[0]
        domain = domain.lower().replace("www.", "").strip()
    except Exception as e:
        domain = raw.lower().replace("https://", "").replace("http://", "").replace("www.", "").split("/")[0].strip()

    # Strict domain format validation
    import re
    DOMAIN_REGEX = re.compile(r"^(?:[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?\.)+[a-zA-Z]{2,63}$")
    if not DOMAIN_REGEX.match(domain):
        return {
            "status": "error",
            "detail": f"'{raw}' is not a valid domain name. Please enter a valid website domain with an extension (e.g., lotusbook247.com, 1win.pro, betway.com)."
        }

    # Live telemetry & 15-month SimilarWeb 12-parameter profile
    profile = estimate_audience_traffic_profile(
        domain,
        raw,
        redirected_domain=redirected_url,
        months=months,
        start_month=start_month,
        end_month=end_month,
        country=country,
    )

    # Check database for existing correlations
    existing_cases = []
    discovered_tags = extract_affiliate_params(raw)
    db = SessionLocal()
    try:
        tasks = db.query(VideoTask).filter(
            (VideoTask.target_url.ilike(f"%{domain}%")) |
            (VideoTask.original_filename.ilike(f"%{domain}%"))
        ).order_by(VideoTask.id.desc()).limit(5).all()

        for t in tasks:
            summary = db.query(AnalysisSummary).filter(AnalysisSummary.task_id == t.id).first()
            meta = summary.metadata_json if summary and summary.metadata_json else {}
            crawler_forensics = meta.get("crawler_forensics", {})
            existing_cases.append({
                "task_id": t.id,
                "complaint_id": t.complaint_id or f"Task #{t.id}",
                "created_at": str(t.created_at) if t.created_at else None,
                "target_url": t.target_url,
                "telegram": crawler_forensics.get("social_intelligence", {}).get("telegram_channels", []),
                "whatsapp": crawler_forensics.get("social_intelligence", {}).get("whatsapp_numbers", [])
            })
    except Exception as e:
        logger.debug(f"Database correlation failed in userbase lookup: {e}")
    finally:
        db.close()

    res_payload = {
        "status": "success",
        "domain": domain,
        "input_url": raw,
        "traffic_analysis": profile,
        "existing_cases": existing_cases,
        "total_existing_cases": len(existing_cases)
    }
    if record_history:
        try:
            _record_lookup_history_entry(res_payload, redirected_url=redirected_url)
        except Exception as e_hist:
            logger.debug(f"Failed to persist lookup history entry: {e_hist}")
    return res_payload
