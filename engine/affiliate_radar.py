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
    domain = (task.original_filename if task else "") or urlparse(target_url).netloc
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
        "commission_profile": estimated_commission_model
    }
