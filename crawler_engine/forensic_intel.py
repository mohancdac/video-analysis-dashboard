"""
forensic_intel.py

Modular intelligence extractor for:
  1. OSINT, Legal & Social Footprint
  2. APK & Mobile App Forensics
  3. Mule Banking, UPI VPAs & Payment Gateways
  4. Granular OCR Transcript & Full-Text Search Engine
"""

import os
import re
import json
import glob
import logging
from typing import Dict, Any, List, Optional
from pathlib import Path

logger = logging.getLogger("crawler_engine.forensic_intel")

OUTPUTS_DIR = "outputs"


def _load_json_safe(file_path: str) -> Optional[Any]:
    if os.path.exists(file_path):
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception as e:
            logger.debug(f"Failed to read {file_path}: {e}")
    return None


def get_task_forensics_raw(task_id: int) -> Dict[str, Any]:
    """Reads crawler_forensics.json or fallback from database."""
    cf_path = os.path.join(OUTPUTS_DIR, str(task_id), "crawler_forensics.json")
    data = _load_json_safe(cf_path)
    if data:
        return data

    # Fallback to database AnalysisSummary.metadata_json
    try:
        from database import SessionLocal
        from models import AnalysisSummary, VideoTask
        db = SessionLocal()
        summary = db.query(AnalysisSummary).filter(AnalysisSummary.task_id == task_id).first()
        task = db.query(VideoTask).filter(VideoTask.id == task_id).first()
        meta = summary.metadata_json if summary else {}
        db.close()
        cf = meta.get("crawler_forensics", {})
        if cf:
            return cf
        return {
            "task_id": task_id,
            "url": getattr(task, "target_url", None) or "unknown",
            "domain": getattr(task, "video_name", None) or "unknown"
        }
    except Exception as e:
        logger.warning(f"Error reading DB fallback for task {task_id}: {e}")
        return {"task_id": task_id}


# ==============================================================================
# 1. OSINT & Legal/Social Footprint
# ==============================================================================
def get_task_osint(task_id: int) -> Dict[str, Any]:
    cf = get_task_forensics_raw(task_id)
    url = cf.get("url", "")
    domain = cf.get("domain", "")

    legal = cf.get("legal_intelligence") or {}
    social = cf.get("social_intelligence") or {}

    # Extract clean list of links, emails, and channels
    emails = list(set((legal.get("official_emails") or []) + (social.get("support_emails") or [])))
    telegrams = list(set((legal.get("official_telegrams") or []) + (social.get("telegrams") or [])))
    whatsapps = list(set((legal.get("official_whatsapps") or []) + (social.get("whatsapps") or [])))
    youtubes = list(set(social.get("youtubes") or []))
    facebooks = list(set(social.get("facebooks") or []))
    instagrams = list(set(social.get("instagrams") or []))
    twitters = list(set(social.get("twitters") or []))
    live_chats = social.get("live_chat_widgets") or []
    footer_links = legal.get("footer_links") or []

    total_handles = (
        len(emails) + len(telegrams) + len(whatsapps) +
        len(youtubes) + len(facebooks) + len(instagrams) + len(twitters)
    )

    return {
        "status": "ready" if (legal or social or url) else "no_data",
        "task_id": task_id,
        "url": url,
        "domain": domain,
        "legal": {
            "company_name": legal.get("company_name"),
            "registration_number": legal.get("registration_number"),
            "registered_address": legal.get("registered_address"),
            "license_number": legal.get("license_number"),
            "jurisdiction": legal.get("jurisdiction"),
            "disclaimer_text": legal.get("disclaimer_text", ""),
            "footer_links_count": len(footer_links),
            "footer_links": footer_links[:50]
        },
        "social": {
            "total_channels": total_handles,
            "emails": emails,
            "telegrams": telegrams,
            "whatsapps": whatsapps,
            "youtubes": youtubes,
            "facebooks": facebooks,
            "instagrams": instagrams,
            "twitters": twitters,
            "live_chat_widgets": live_chats
        }
    }


# ==============================================================================
# 2. APK & Mobile Forensics
# ==============================================================================
def get_task_apks(task_id: int) -> Dict[str, Any]:
    cf = get_task_forensics_raw(task_id)
    url = cf.get("url", "")
    domain = cf.get("domain", "")

    raw_apks = cf.get("apks") or []
    if isinstance(raw_apks, dict):
        raw_apks = [raw_apks]
    elif not isinstance(raw_apks, list):
        raw_apks = []

    apk_evidence = cf.get("apk_evidence") or []
    if isinstance(apk_evidence, dict):
        apk_evidence = [apk_evidence]
    elif not isinstance(apk_evidence, list):
        apk_evidence = []

    active_downloads = cf.get("active_downloads") or []
    if isinstance(active_downloads, dict):
        active_downloads = [active_downloads]
    elif not isinstance(active_downloads, list):
        active_downloads = []

    # Merge APK entries avoiding duplicate URLs / filenames
    seen_keys = set()
    unified_apks = []

    for item in raw_apks + apk_evidence:
        if not isinstance(item, dict):
            continue
        key = item.get("sha256") or item.get("url") or item.get("filename")
        if not key or key in seen_keys:
            continue
        seen_keys.add(key)

        # Normalize fields
        filename = item.get("filename") or os.path.basename(item.get("url", "")) or "app.apk"
        local_path = item.get("local_path")
        file_exists = False
        if local_path and os.path.exists(local_path):
            file_exists = True

        analysis = None
        if file_exists and local_path:
            try:
                from crawler_engine.apk_analyzer import analyze_apk_binary
                analysis = analyze_apk_binary(local_path)
            except Exception as e:
                logger.warning(f"Failed running forensic APK analysis for {local_path}: {e}")

        # Resolve the website page where the APK download is presented to users
        webpage_url = item.get("webpage_url") or item.get("page_url")
        if not webpage_url or not str(webpage_url).startswith("http"):
            src = str(item.get("source", ""))
            if src.startswith("apk_subpage:"):
                webpage_url = src[len("apk_subpage:"):].strip()

        # Check active_downloads for subpage
        if not webpage_url or not str(webpage_url).startswith("http"):
            for ad in active_downloads:
                ad_src = str(ad.get("source", ""))
                if ad_src.startswith("apk_subpage:"):
                    webpage_url = ad_src[len("apk_subpage:"):].strip()
                    break

        # Fallback to target website URL or domain homepage
        if not webpage_url or not str(webpage_url).startswith("http") or webpage_url.lower().endswith(".apk"):
            if url and str(url).startswith("http"):
                webpage_url = url
            elif domain:
                webpage_url = f"https://www.{domain}/"

        # Determine trigger guidance
        src_lower = str(item.get("source", "")).lower()
        if "modal" in src_lower or "dialog" in src_lower or "popup" in src_lower:
            trigger_type = "popup_modal"
            trigger_instruction = "Delivered via Mobile / Popup Modal. On desktop browsers, open DevTools (Ctrl+Shift+M) to Mobile/Android view or click 'LOGIN' in the top-right header to reveal the APK download button."
        elif "subpage" in src_lower or "/download" in str(webpage_url).lower() or "/app" in str(webpage_url).lower():
            trigger_type = "download_subpage"
            trigger_instruction = "Dedicated App Download Page. The download button and QR code are directly visible on this webpage."
        elif "navbar" in src_lower:
            trigger_type = "navbar"
            trigger_instruction = "Top Navigation Bar. Look for the 'Download App' or 'APK' button in the site header."
        elif "widget" in src_lower:
            trigger_type = "widget"
            trigger_instruction = "Floating Download Widget or Banner on the website."
        else:
            trigger_type = "homepage"
            trigger_instruction = "Website Landing Page."

        unified_apks.append({
            "filename": filename,
            "url": item.get("url"),
            "webpage_url": webpage_url,
            "source": item.get("source", "homepage"),
            "trigger_type": trigger_type,
            "trigger_instruction": trigger_instruction,
            "sha256": item.get("sha256") or (analysis.get("sha256") if analysis else None),
            "md5": item.get("md5") or (analysis.get("md5") if analysis else None),
            "size_mb": item.get("size_mb") or (analysis.get("file_size_mb") if analysis else (round(item.get("size_bytes", 0) / (1024 * 1024), 2) if item.get("size_bytes") else None)),
            "size_bytes": item.get("size_bytes") or (analysis.get("file_size_bytes") if analysis else None),
            "local_path": local_path,
            "file_available": file_exists,
            "download_route": f"/outputs/apks/{domain}/{filename}" if file_exists else None,
            "timestamp": item.get("timestamp"),
            "analysis": analysis
        })

    return {
        "status": "ready",
        "task_id": task_id,
        "domain": domain,
        "total_apks": len(unified_apks),
        "apks": unified_apks,
        "active_downloads": active_downloads
    }


# ==============================================================================
# 3. Mule Banking, UPI VPAs & Payment Intelligence
# ==============================================================================
def get_task_banking_intel(task_id: int) -> Dict[str, Any]:
    cf = get_task_forensics_raw(task_id)
    task_dir = os.path.join(OUTPUTS_DIR, str(task_id))

    # 1. Captured VPAs from DOM / crawler forensics
    vpas = []
    for v in cf.get("captured_vpas") or []:
        if isinstance(v, str) and "@" in v and not any(v.lower().startswith(x) for x in ["evolution@", "nr@", "platipus@"]):
            if v.strip() not in vpas:
                vpas.append(v.strip())

    # 2. Intercepted Network Endpoints with Payment data
    endpoints_file = os.path.join(task_dir, "crawler_captured_endpoints.json")
    captured_endpoints = _load_json_safe(endpoints_file) or {}
    payment_highlights = captured_endpoints.get("payment_highlights") or {}
    for v in payment_highlights.get("payee_vpas") or []:
        if v not in vpas:
            vpas.append(v)

    # 3. Intercepted Mule Accounts / Bank details
    bank_detected = cf.get("bank_details_detected", False)
    deposit_channels = cf.get("deposit_channels") or []

    # 4. Crypto Attributions
    crypto_file = os.path.join(task_dir, "crypto_betting_attribution.json")
    crypto_data = _load_json_safe(crypto_file) or []

    # 5. Betting Transaction Attributions
    tx_file = os.path.join(task_dir, "betting_transaction_attribution.json")
    tx_data = _load_json_safe(tx_file) or []

    # 6. Extract & Decode All Captured QR Code Images (pyzbar + OpenCV)
    qr_codes = []
    seen_payloads = set()
    qr_image_paths = sorted(glob.glob(os.path.join(task_dir, "qr_code_evidence*.png")))

    # Check segment timestamps for QR detections
    seg_file = os.path.join(task_dir, "segment_verdicts.json")
    seg_data = _load_json_safe(seg_file) or []
    seg_qr_timestamps = []
    for s in seg_data:
        if s.get("qr_detected"):
            st = s.get("start_time") or 0.0
            et = s.get("end_time") or (st + 10.0)
            seg_qr_timestamps.append(f"{st:.1f}s–{et:.1f}s")

    try:
        from pyzbar.pyzbar import decode as pyzbar_decode
        from PIL import Image
        has_pyzbar = True
    except Exception:
        has_pyzbar = False

    try:
        import cv2
        has_cv2 = True
    except Exception:
        has_cv2 = False

    try:
        from engine.qr_scanner import classify_qr_code
    except Exception:
        classify_qr_code = None

    for qpath in qr_image_paths:
        fname = os.path.basename(qpath)
        rel_url = f"/outputs/{task_id}/{fname}"
        decoded_payload = None

        if has_pyzbar:
            try:
                res = pyzbar_decode(Image.open(qpath))
                if res:
                    decoded_payload = res[0].data.decode("utf-8", errors="ignore").strip()
            except Exception as e:
                logger.debug(f"pyzbar decoding failed for {fname}: {e}")

        if not decoded_payload and has_cv2:
            try:
                im = cv2.imread(qpath)
                if im is not None:
                    detector = cv2.QRCodeDetector()
                    val, _, _ = detector.detectAndDecode(im)
                    if val:
                        decoded_payload = val.strip()
            except Exception as e:
                logger.debug(f"cv2 QRCodeDetector failed for {fname}: {e}")

        clf = classify_qr_code(decoded_payload) if (classify_qr_code and decoded_payload) else {}
        details = clf.get("details", {})
        category = clf.get("category", "OTHER")
        purpose = clf.get("purpose", "Payment QR Code Evidence")
        brief = clf.get("brief", "")

        upi_id = details.get("upi_id")
        merchant_name = details.get("merchant_name")
        amount = details.get("amount")
        currency = details.get("currency", "INR")

        crypto_address = None
        crypto_network = None
        if category == "CRYPTO_WALLET":
            crypto_address = details.get("address") or decoded_payload
            crypto_network = details.get("symbol") or ("TRON (TRC-20)" if decoded_payload and decoded_payload.startswith("T") else "Crypto")

        # Automatically promote decoded UPI VPA into beneficiary list
        if upi_id and upi_id != "Unspecified VPA" and upi_id != "N/A" and "@" in upi_id:
            if upi_id not in vpas:
                vpas.append(upi_id)

        # Automatically associate decoded crypto address into crypto_wallets list
        if crypto_address:
            already_in_crypto = any(
                (isinstance(cw, dict) and (cw.get("address") == crypto_address or cw.get("wallet") == crypto_address))
                for cw in crypto_data
            )
            if not already_in_crypto:
                crypto_data.append({
                    "currency": crypto_network or "USDT",
                    "network": crypto_network or "TRC-20",
                    "address": crypto_address,
                    "source": f"Payment QR Code ({fname})"
                })

        # Deduplicate identical payloads across consecutive frame crops
        key = decoded_payload if decoded_payload else fname
        if key in seen_payloads:
            for prev in qr_codes:
                if prev.get("raw_payload") == decoded_payload:
                    if fname not in prev.get("captures", []):
                        prev.setdefault("captures", []).append(fname)
            continue
        seen_payloads.add(key)

        qr_codes.append({
            "filename": fname,
            "captures": [fname],
            "image_url": rel_url,
            "raw_payload": decoded_payload,
            "is_decoded": bool(decoded_payload),
            "category": category,
            "purpose": purpose,
            "brief": brief,
            "upi_id": upi_id,
            "merchant_name": merchant_name,
            "amount": amount,
            "currency": currency,
            "crypto_address": crypto_address,
            "crypto_network": crypto_network,
            "timestamps": seg_qr_timestamps
        })

    is_qr_detected = bool(cf.get("qr_detected_post_submit") or qr_codes or len(qr_image_paths) > 0)

    return {
        "status": "ready",
        "task_id": task_id,
        "domain": cf.get("domain", ""),
        "vpas": vpas,
        "bank_details_detected": bool(bank_detected),
        "qr_detected": is_qr_detected,
        "total_qr_codes": len(qr_codes),
        "qr_codes": qr_codes,
        "deposit_channels": deposit_channels,
        "crypto_wallets": crypto_data,
        "transaction_events": tx_data,
        "recharge_slabs": payment_highlights.get("recharge_slabs") or [],
        "payment_aggregators": payment_highlights.get("aggregator_hosts") or []
    }


# ==============================================================================
# 4. Forensic OCR Transcript & Search Engine
# ==============================================================================
CATEGORIZED_KEYWORDS = {
    "Financial": ["deposit", "withdraw", "withdrawal", "wallet", "cashier", "payment", "recharge", "upi", "bank", "account", "balance", "rupee", "inr"],
    "Incentives": ["bonus", "referral", "rewards", "promo", "cashback", "vip", "reward"],
    "Authentication": ["kyc", "profile", "login", "register", "signup", "signin", "otp", "password", "mobile", "phone", "email"],
    "Gaming": ["bet", "casino", "spin", "play", "win", "jackpot", "odds", "dealer", "aviator", "slots", "cricket", "rummy", "poker", "teen patti", "roulette"],
    "Crypto": ["usdt", "btc", "eth", "crypto", "bitcoin", "ethereum", "wallet address", "tron", "trc20", "binance"]
}


def get_task_ocr_transcript(task_id: int) -> Dict[str, Any]:
    task_dir = os.path.join(OUTPUTS_DIR, str(task_id))
    ocr_file = os.path.join(task_dir, "ocr_output.txt")
    
    frames_list = []
    
    if os.path.exists(ocr_file):
        try:
            with open(ocr_file, "r", encoding="utf-8") as f:
                content = f.read()

            # Split into frames by "FRAME <num>"
            raw_blocks = re.split(r'\n(?=FRAME \d+)', content)
            for block in raw_blocks:
                block = block.strip()
                if not block:
                    continue

                m_frame = re.search(r'FRAME\s+(\d+)', block)
                m_time = re.search(r'TIME\s+([\d\.]+)\s+seconds', block)
                if not m_frame:
                    continue

                frame_idx = int(m_frame.group(1))
                time_sec = float(m_time.group(1)) if m_time else float(frame_idx)

                # Extract text after "OCR TEXT" or the time line
                text_part = ""
                if "OCR TEXT" in block:
                    text_part = block.split("OCR TEXT", 1)[1].strip()
                else:
                    lines = block.split("\n")
                    text_part = "\n".join(lines[2:]).strip() if len(lines) > 2 else ""

                # Identify category tags
                lower_text = text_part.lower()
                detected_cats = []
                for cat, kw_list in CATEGORIZED_KEYWORDS.items():
                    if any(kw in lower_text for kw in kw_list):
                        detected_cats.append(cat)

                frame_img = f"outputs/{task_id}/frames/frame{frame_idx}.jpg"
                annotated_img = f"outputs/{task_id}/frames/frame{frame_idx}_annotated.jpg"
                img_path = annotated_img if os.path.exists(annotated_img) else frame_img

                frames_list.append({
                    "frame_index": frame_idx,
                    "timestamp": round(time_sec, 2),
                    "text": text_part,
                    "char_count": len(text_part),
                    "word_count": len(text_part.split()) if text_part else 0,
                    "categories": detected_cats,
                    "frame_image": img_path if os.path.exists(img_path) else None
                })
        except Exception as e:
            logger.warning(f"Error parsing ocr_output.txt for task {task_id}: {e}")

    # Fallback from VideoSegment DB if ocr_output.txt had no text or was missing
    if not frames_list:
        try:
            from database import SessionLocal
            from models import VideoSegment
            db = SessionLocal()
            segments = db.query(VideoSegment).filter(VideoSegment.task_id == task_id).order_by(VideoSegment.segment_index.asc()).all()
            for s in segments:
                frames_list.append({
                    "frame_index": s.segment_index,
                    "timestamp": round(s.start_time, 2),
                    "text": s.ai_summary or "",
                    "char_count": len(s.ai_summary or ""),
                    "word_count": len((s.ai_summary or "").split()),
                    "categories": ["Financial"] if s.banking_context > 30 else [],
                    "frame_image": s.proof_frame_path
                })
            db.close()
        except Exception as db_err:
            logger.debug(f"DB fallback error for OCR transcript: {db_err}")

    # Calculate word frequency stats
    all_words = []
    for f in frames_list:
        for w in f["text"].lower().split():
            clean_w = re.sub(r'[^a-z0-9]', '', w)
            if len(clean_w) > 3 and clean_w not in ["this", "that", "with", "from", "your", "have", "were", "been", "only"]:
                all_words.append(clean_w)

    from collections import Counter
    word_freq = [{"word": w, "count": c} for w, c in Counter(all_words).most_common(20)]

    return {
        "status": "ready",
        "task_id": task_id,
        "total_frames": len(frames_list),
        "total_words": len(all_words),
        "top_keywords": word_freq,
        "frames": frames_list
    }
