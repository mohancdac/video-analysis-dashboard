"""
Forensic Website & Task Categorizer Engine
Categorizes targets into:
  - gambling: Online Money Gaming (OMG) / Betting / Casino / Sportsbook
  - crypto_gambling: Hybrid platforms offering betting/casino with crypto/USDT cashiers
  - crypto: Pure Web3 / Crypto services (Exchanges, Wallets, DeFi, Trading)
  - affiliate_gateway: Promotional portals, Telegram channels, APK download landing mirrors
  - other: Inconclusive, dead domain, parked, or unrelated
"""

import csv
import json
import logging
import os
import re
from pathlib import Path
from typing import Dict, Any, List, Optional, Tuple

logger = logging.getLogger("categorizer")

CACHE_FILE = Path("outputs/site_categories.json")
SEED_ACCOUNTS_FILE = Path("rules/seed_accounts.csv")

CATEGORIES = {
    "gambling": {
        "id": "gambling",
        "label": "Online Gaming / Betting",
        "icon": "🎰",
        "badge_color": "emerald",
        "description": "Real-money gaming, sports betting, live casino, slots, aviator, color prediction."
    },
    "crypto_gambling": {
        "id": "crypto_gambling",
        "label": "Crypto Gambling",
        "icon": "🪙",
        "badge_color": "amber",
        "description": "Gaming and wagering platforms accepting crypto (USDT, BTC, Web3 wallets)."
    },
    "crypto": {
        "id": "crypto",
        "label": "Pure Crypto / Web3",
        "icon": "⛓️",
        "badge_color": "blue",
        "description": "Cryptocurrency exchanges, Web3 wallets, DeFi, staking, coin trading."
    },
    "affiliate_gateway": {
        "id": "affiliate_gateway",
        "label": "Affiliate / Gateway",
        "icon": "📢",
        "badge_color": "purple",
        "description": "Telegram/WhatsApp referral channels, APK download landing mirrors, blogger portals."
    },
    "other": {
        "id": "other",
        "label": "Other / Inconclusive",
        "icon": "🌐",
        "badge_color": "slate",
        "description": "General corporate, parked, Cloudflare-blocked, or non-gaming websites."
    }
}

DOM_GAMBLING_SUBSTRINGS = [
    "bet", "casino", "cric", "win", "slot", "poker", "rummy", "exch", "777", "aviator",
    "teenpatti", "andarbahar", "roulette", "lottery", "baccarat", "sportsbook", "inplay",
    "stake", "wager", "fairplay", "parimatch", "1win", "dafabet", "kixo", "baazi", "4rabet",
    "gameexch", "tashan", "dhani", "diuwin", "bdgwin", "playtech", "rajveer", "indoplay",
    "puntit", "playveer", "crorebet", "luck", "book", "strike", "powerplay",
    "cricket", "gameapp", "playin", "jalwa", "k777", "tswin", "adda", "jackpot", "spin",
    "teen-patti", "andar-bahar", "cricway", "jaiclub", "mglion", "monzy", "diamond", "daman",
    "tiranga", "tc-lottery", "bigdaddy", "fiewin", "cooe", "91club", "jalwagame"
]

DOM_CRYPTO_SUBSTRINGS = [
    "crypto", "btc", "bitcoin", "eth", "ethereum", "usdt", "trc20", "erc20", "solana", "binance",
    "web3", "wallet", "token", "dex", "swap", "blockchain", "metamask", "phantom", "trustwallet",
    "airdrop", "coin", "uniswap", "bybit", "okx", "tron", "tether", "bitstarz", "roobet"
]

DOM_GATEWAY_SUBSTRINGS = [
    "youtube.com", "youtu.be", "t.me", "telegram", "wa.me", "whatsapp", "apk-download",
    "app-download", "linktree", "bio.link", "bit.ly", "tinyurl", "linktr.ee"
]


def clean_domain(url_or_domain: str) -> str:
    """Extracts a clean lowercase domain from URL or filename."""
    if not url_or_domain:
        return ""
    s = str(url_or_domain).strip().lower()
    # Strip filename suffixes
    if s.endswith(".webm") or s.endswith(".mp4"):
        s = s.rsplit(".", 1)[0]
        if "_" in s:
            s = s.split("_", 1)[1]
    # Remove protocol
    if "://" in s:
        s = s.split("://", 1)[1]
    # Remove path, query, hash
    s = s.split("/", 1)[0].split("?", 1)[0].split("#", 1)[0]
    # Remove port
    s = s.split(":", 1)[0]
    # Remove www.
    if s.startswith("www."):
        s = s[4:]
    return s


def categorize_url(url: str, html: Optional[str] = None) -> Dict[str, Any]:
    """Categorizes an arbitrary URL or domain based on lexical + DOM signatures."""
    clean_dom = clean_domain(url)
    reasons = []
    gambling_score = 0
    crypto_score = 0
    gateway_score = 0

    url_low = url.lower()

    # 1. Gateway & Referral checks
    for pat in DOM_GATEWAY_SUBSTRINGS:
        if pat in clean_dom or pat in url_low:
            gateway_score += 45
            reasons.append(f"Gateway / referral signature ('{pat}')")
            break

    # 2. Domain Substring analysis
    for s in DOM_GAMBLING_SUBSTRINGS:
        if s in clean_dom:
            gambling_score += 35
            reasons.append(f"Domain matches gaming signature '{s}'")
            break

    for s in DOM_CRYPTO_SUBSTRINGS:
        if s in clean_dom:
            crypto_score += 35
            reasons.append(f"Domain matches crypto signature '{s}'")
            break

    # 3. HTML / DOM inspection if provided
    if html:
        html_low = html.lower()
        if any(k in html_low for k in ["/casino", "/sports-betting", "/live-dealers", "betslip", "odds", "aviator"]):
            gambling_score += 35
            reasons.append("HTML contains casino/sports navigation or betslip elements")
        if any(k in html_low for k in ["gambling is an attractive option", "play responsibly", "begambleaware", "18+"]):
            gambling_score += 30
            reasons.append("Gambling / responsible gaming disclaimer detected")
        if any(k in html_low for k in ["connect wallet", "metamask", "window.ethereum", "web3modal"]):
            crypto_score += 35
            reasons.append("Web3 / wallet connect interfaces found in DOM")
        if re.search(r"\b(usdt|trc20|erc20)\b", html_low):
            crypto_score += 25
            reasons.append("USDT / Token standards mentioned in page text")

    return _synthesize_category(gambling_score, crypto_score, gateway_score, reasons, clean_dom)


def categorize_task(task_id: int, task_record: Optional[Any] = None) -> Dict[str, Any]:
    """Inspects all forensic artifacts in outputs/{task_id}/ and categorizes the task."""
    out_dir = Path(f"outputs/{task_id}")
    reasons = []
    gambling_score = 0
    crypto_score = 0
    gateway_score = 0

    domain = ""
    target_url = ""

    # Fetch from task_record if provided
    if task_record:
        target_url = getattr(task_record, "target_url", None) or ""
        original_fn = getattr(task_record, "original_filename", None) or ""
        domain = clean_domain(target_url or original_fn)

    # 1. crawler_forensics.json
    cf_path = out_dir / "crawler_forensics.json"
    if cf_path.exists():
        try:
            with open(cf_path, "r", encoding="utf-8") as f:
                cf = json.load(f)
                if not domain:
                    domain = clean_domain(cf.get("domain") or cf.get("url") or "")
                if not target_url:
                    target_url = cf.get("url") or ""

                legal = cf.get("legal_intelligence") or {}
                # Check footer links
                for fl in legal.get("footer_links", []):
                    h = (fl.get("href") or "").lower()
                    t = (fl.get("text") or "").lower()
                    if any(k in h or k in t for k in ["casino", "sports", "betting", "live-dealers", "bonus", "bets", "aviator"]):
                        gambling_score += 35
                        reasons.append(f"Gaming route link: {t or h}")
                        break

                # Check disclaimer
                disc = (legal.get("disclaimer_text") or "").lower()
                if any(k in disc for k in ["gambling", "casino", "betting", "play responsibly"]):
                    gambling_score += 35
                    reasons.append("Gambling disclaimer detected")

                # Check APKs
                if cf.get("apks"):
                    gambling_score += 20
                    reasons.append("Direct APK download link discovered")
        except Exception:
            pass

    # 2. Domain / URL keywords fallback
    if domain or target_url:
        dom_check = domain or clean_domain(target_url)
        url_check = target_url.lower()

        for s in DOM_GATEWAY_SUBSTRINGS:
            if s in dom_check or s in url_check:
                gateway_score += 45
                reasons.append(f"Gateway / referral signature ('{s}')")
                break

        for s in DOM_GAMBLING_SUBSTRINGS:
            if s in dom_check:
                gambling_score += 35
                reasons.append(f"Domain matches gaming signature '{s}'")
                break

        for s in DOM_CRYPTO_SUBSTRINGS:
            if s in dom_check:
                crypto_score += 35
                reasons.append(f"Domain matches crypto signature '{s}'")
                break

    # 3. crypto_betting_attribution.json
    cba_path = out_dir / "crypto_betting_attribution.json"
    if cba_path.exists() and cba_path.stat().st_size > 10:
        try:
            with open(cba_path, "r", encoding="utf-8") as f:
                cba = json.load(f)
                if isinstance(cba, list):
                    for item in cba:
                        if item.get("decision") == "BETTING" and item.get("crypto_support", 0) > 0:
                            crypto_score += 40
                            gambling_score += 20
                            reasons.append(f"Crypto betting signal ({item.get('crypto_support')}%)")
                            break
        except Exception:
            pass

    # 4. betting_segment_scores.json
    bss_path = out_dir / "betting_segment_scores.json"
    if bss_path.exists() and bss_path.stat().st_size > 10:
        try:
            with open(bss_path, "r", encoding="utf-8") as f:
                bss = json.load(f)
                if isinstance(bss, list) and len(bss) > 0:
                    avg_bet = sum(float(x.get("betting_confidence", 0)) for x in bss) / len(bss)
                    if avg_bet > 30:
                        gambling_score += 25
                        reasons.append(f"Video segment betting activity (confidence {avg_bet:.0f}%)")
        except Exception:
            pass

    # 5. ocr_output.txt
    ocr_path = out_dir / "ocr_output.txt"
    if ocr_path.exists() and ocr_path.stat().st_size > 5:
        try:
            with open(ocr_path, "r", encoding="utf-8", errors="ignore") as f:
                txt = f.read(6000).lower()
                if any(w in txt for w in ["usdt", "trc20", "erc20", "binance", "wallet address", "tron"]):
                    crypto_score += 25
                    reasons.append("Crypto terms in OCR transcript")
                if any(w in txt for w in ["deposit", "withdraw", "stake", "odds", "aviator", "teen patti", "roulette", "spin"]):
                    gambling_score += 25
                    reasons.append("Gambling terms in OCR transcript")
        except Exception:
            pass

    # 6. Similarity Database check
    try:
        from similarity_check.models import SessionLocal as SimSession, Value, SiteValue, Site
        s = SimSession()
        site_obj = s.query(Site).filter(Site.domain == domain).first() if domain else None
        if site_obj:
            val_kinds = [k[0] for k in s.query(Value.kind).join(SiteValue, SiteValue.value_id == Value.id).filter(SiteValue.site_id == site_obj.id).distinct().all()]
            if "wallet" in val_kinds:
                crypto_score += 40
                reasons.append("Crypto wallet address discovered in DOM")
            if "cashier_host" in val_kinds or "upi" in val_kinds:
                gambling_score += 30
                reasons.append("Payment cashier / banking host identified")
        s.close()
    except Exception:
        pass

    res = _synthesize_category(gambling_score, crypto_score, gateway_score, reasons, domain)
    res["task_id"] = str(task_id)
    return res


def _synthesize_category(gambling_score: int, crypto_score: int, gateway_score: int, reasons: List[str], domain: str) -> Dict[str, Any]:
    """Computes final category, confidence, and metadata."""
    category_id = "other"
    confidence = 0.50

    if gateway_score >= 40 and gambling_score < 30:
        category_id = "affiliate_gateway"
        confidence = min(0.95, 0.55 + (gateway_score / 100.0))
    elif gambling_score >= 30 and crypto_score >= 30:
        category_id = "crypto_gambling"
        confidence = min(0.98, 0.55 + ((gambling_score + crypto_score) / 200.0))
    elif gambling_score >= 30:
        category_id = "gambling"
        confidence = min(0.98, 0.55 + (gambling_score / 100.0))
    elif crypto_score >= 30:
        category_id = "crypto"
        confidence = min(0.95, 0.55 + (crypto_score / 100.0))
    elif gateway_score >= 30:
        category_id = "affiliate_gateway"
        confidence = min(0.85, 0.50 + (gateway_score / 100.0))
    else:
        category_id = "other"
        confidence = 0.70 if len(reasons) == 0 else 0.55

    meta = CATEGORIES.get(category_id, CATEGORIES["other"])
    return {
        "domain": domain,
        "category": category_id,
        "label": meta["label"],
        "icon": meta["icon"],
        "badge_color": meta["badge_color"],
        "confidence": round(confidence, 2),
        "scores": {
            "gambling": gambling_score,
            "crypto": crypto_score,
            "gateway": gateway_score
        },
        "reasons": list(dict.fromkeys(reasons))[:4]
    }


def categorize_seed_account(row: Dict[str, Any], known_task_domains: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """Categorizes a single row from seed_accounts.csv."""
    name = (row.get("Name") or "").strip()
    url = (row.get("Url") or "").strip()
    dom = clean_domain(url or name)

    # Cross-reference with existing task domain classification
    if known_task_domains and dom in known_task_domains:
        cat = known_task_domains[dom]
        meta = CATEGORIES.get(cat, CATEGORIES["other"])
        return {
            "name": name,
            "url": url,
            "domain": dom,
            "category": cat,
            "label": meta["label"],
            "icon": meta["icon"],
            "confidence": 0.95,
            "reasons": ["Inherited from forensic task intelligence in database"]
        }

    # Lexical / URL categorization
    cat_res = categorize_url(f"{name} {url}")
    cat_res["name"] = name
    cat_res["url"] = url
    return cat_res


def categorize_all_seed_accounts(known_task_domains: Optional[Dict[str, str]] = None) -> List[Dict[str, Any]]:
    """Categorizes all rows from rules/seed_accounts.csv."""
    if not SEED_ACCOUNTS_FILE.exists():
        return []

    results = []
    with open(SEED_ACCOUNTS_FILE, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            results.append(categorize_seed_account(row, known_task_domains=known_task_domains))
    return results


def categorize_all_tasks(force_refresh: bool = False) -> Dict[str, Any]:
    """Categorizes all available tasks and caches result to outputs/site_categories.json."""
    if not force_refresh and CACHE_FILE.exists():
        try:
            with open(CACHE_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass

    from database import SessionLocal
    from models import VideoTask
    db = SessionLocal()
    tasks = db.query(VideoTask).order_by(VideoTask.id.desc()).all()

    results = {}
    summary = {k: 0 for k in CATEGORIES.keys()}
    summary["total"] = len(tasks)
    domain_to_category = {}

    for task in tasks:
        tid = str(task.id)
        cat_info = categorize_task(task.id, task_record=task)
        results[tid] = cat_info
        c = cat_info["category"]
        summary[c] = summary.get(c, 0) + 1
        if cat_info.get("domain"):
            domain_to_category[cat_info["domain"]] = c

    db.close()

    # Categorize seed accounts too
    seed_accounts = categorize_all_seed_accounts(known_task_domains=domain_to_category)
    seed_summary = {k: 0 for k in CATEGORIES.keys()}
    seed_summary["total"] = len(seed_accounts)
    for sa in seed_accounts:
        c = sa.get("category", "other")
        seed_summary[c] = seed_summary.get(c, 0) + 1

    payload = {
        "summary": summary,
        "seed_summary": seed_summary,
        "tasks": results,
        "seed_accounts": seed_accounts
    }

    try:
        CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
        with open(CACHE_FILE, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2)
    except Exception as e:
        logger.error(f"Failed to write cache file: {e}")

    return payload


_MEMORY_CACHE = None
_MEMORY_CACHE_MTIME = 0

def _get_cached_categories_data() -> dict:
    global _MEMORY_CACHE, _MEMORY_CACHE_MTIME
    if not CACHE_FILE.exists():
        return {}
    try:
        current_mtime = CACHE_FILE.stat().st_mtime
        if _MEMORY_CACHE is not None and current_mtime == _MEMORY_CACHE_MTIME:
            return _MEMORY_CACHE
        with open(CACHE_FILE, "r", encoding="utf-8") as f:
            _MEMORY_CACHE = json.load(f)
            _MEMORY_CACHE_MTIME = current_mtime
            return _MEMORY_CACHE
    except Exception:
        return _MEMORY_CACHE or {}


def get_task_category(task_id: int) -> Dict[str, Any]:
    """Fast category lookup with in-memory cache fallback."""
    data = _get_cached_categories_data()
    tid = str(task_id)
    if tid in data.get("tasks", {}):
        return data["tasks"][tid]

    return categorize_task(task_id)
