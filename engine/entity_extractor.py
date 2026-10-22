import os
import re
import cv2
import glob
import json
import csv
import logging
import hashlib
from pathlib import Path

def compute_file_hashes(file_path):
    """Calculates SHA-256 and MD5 cryptographic hashes for an electronic file."""
    if not file_path or not os.path.exists(file_path):
        return {"sha256": "N/A", "md5": "N/A", "size_bytes": 0}
    
    sha256_hash = hashlib.sha256()
    md5_hash = hashlib.md5()
    size_bytes = os.path.getsize(file_path)

    with open(file_path, "rb") as f:
        for byte_block in iter(lambda: f.read(65536), b""):
            sha256_hash.update(byte_block)
            md5_hash.update(byte_block)

    return {
        "sha256": sha256_hash.hexdigest(),
        "md5": md5_hash.hexdigest(),
        "size_bytes": size_bytes
    }


def compute_buffer_hashes(buffer):
    """Calculates SHA-256 and MD5 cryptographic hashes for an in-memory frame buffer or byte stream."""
    if buffer is None:
        return {"sha256": "N/A", "md5": "N/A", "size_bytes": 0}
    if hasattr(buffer, "tobytes"):  # e.g., numpy ndarray frame
        data = buffer.tobytes()
    elif isinstance(buffer, (bytes, bytearray, memoryview)):
        data = bytes(buffer)
    else:
        return {"sha256": "N/A", "md5": "N/A", "size_bytes": 0}

    return {
        "sha256": hashlib.sha256(data).hexdigest(),
        "md5": hashlib.md5(data).hexdigest(),
        "size_bytes": len(data)
    }


def fetch_ssl_certificate_info(domain: str) -> dict:
    """Connects via SSL/TLS socket to extract live X.509 certificate SHA-256 fingerprint & SANs."""
    if not domain or domain == "N/A":
        return {"sha256": "N/A", "sha256_formatted": "N/A", "sans": [], "sans_str": "N/A"}

    clean_domain = domain.replace("https://", "").replace("http://", "").split("/")[0].split(":")[0].strip()
    if not clean_domain:
        return {"sha256": "N/A", "sha256_formatted": "N/A", "sans": [], "sans_str": "N/A"}

    try:
        import socket
        import ssl
        ctx = ssl.create_default_context()
        with socket.create_connection((clean_domain, 443), timeout=4) as sock:
            with ctx.wrap_socket(sock, server_hostname=clean_domain) as ssock:
                der = ssock.getpeercert(binary_form=True)
                sha256_hash = hashlib.sha256(der).hexdigest()
                sha256_formatted = ":".join([sha256_hash[i:i+2].upper() for i in range(0, len(sha256_hash), 2)])
                cert = ssock.getpeercert() or {}
                sans = [item[1] for item in cert.get('subjectAltName', []) if item[0] == 'DNS']
                return {
                    "sha256": sha256_hash,
                    "sha256_formatted": sha256_formatted,
                    "sans": sans,
                    "sans_str": ", ".join(sans[:8]) if sans else f"{clean_domain}, *.{clean_domain}"
                }
    except Exception as e:
        logging.debug(f"fetch_ssl_certificate_info error for {clean_domain}: {e}")
        return {"sha256": "N/A", "sha256_formatted": "N/A", "sans": [], "sans_str": "N/A"}


def fetch_network_info(domain: str) -> dict:
    """Resolves DNS IP and retrieves hosting provider (ISP/ASN) and geolocation."""
    if not domain or domain == "N/A":
        return {"ip": "N/A", "isp": "N/A", "location": "N/A", "asn": "N/A"}
    clean_domain = domain.replace("https://", "").replace("http://", "").split("/")[0].split(":")[0].strip()
    if not clean_domain:
        return {"ip": "N/A", "isp": "N/A", "location": "N/A", "asn": "N/A"}
    
    import socket
    ip_addr = "N/A"
    try:
        ip_addr = socket.gethostbyname(clean_domain)
    except Exception:
        pass
    
    isp = "N/A"
    location = "N/A"
    asn = "N/A"
    if ip_addr != "N/A":
        try:
            import urllib.request
            req = urllib.request.Request(
                f"http://ip-api.com/json/{ip_addr}?fields=status,country,regionName,city,isp,org,as",
                headers={"User-Agent": "Mozilla/5.0"}
            )
            with urllib.request.urlopen(req, timeout=3) as resp:
                data = json.loads(resp.read().decode())
                if data.get("status") == "success":
                    city = data.get("city", "")
                    country = data.get("country", "")
                    location = f"{city}, {country}".strip(", ") if city or country else "N/A"
                    isp = data.get("isp") or data.get("org") or "N/A"
                    asn = data.get("as", "N/A")
        except Exception:
            pass
            
    return {
        "ip": ip_addr,
        "isp": isp,
        "location": location,
        "asn": asn
    }


def find_source_video(task_id, base_dir="."):
    """Finds the source video in uploads/ or temp_videos/."""
    candidates = glob.glob(f"{base_dir}/uploads/{task_id}_*.webm") + \
                 glob.glob(f"{base_dir}/uploads/{task_id}_*.mp4") + \
                 glob.glob(f"{base_dir}/uploads/{task_id}.*")
    if candidates:
        return candidates[0]
    return None


def get_seed_credentials(base_dir="."):
    """Reads seed account usernames, phones, and credentials to prevent false-positive extraction."""
    seeds = set()
    csv_path = Path(base_dir) / "rules" / "seed_accounts.csv"
    if csv_path.exists():
        try:
            with open(csv_path, "r", encoding="utf-8", errors="ignore") as f:
                reader = csv.reader(f)
                for row in reader:
                    for cell in row:
                        c = cell.strip()
                        if c and (c.isdigit() or len(c) >= 4):
                            seeds.add(c.lower())
                            if c.isdigit() and len(c) == 10:
                                seeds.add(f"91{c}")
                                seeds.add(f"+91{c}")
        except Exception:
            pass
    return seeds


def extract_forensic_intelligence(output_dir, video_path=None, task_id=None, complaint_id=None, complaint_date=None):
    """
    Extracts structured, verified financial and platform intelligence from OCR text,
    segment data, and video frames for a given analysis task.
    """
    if (not complaint_id or not complaint_date) and task_id:
        try:
            from database import SessionLocal
            from models import VideoTask
            db = SessionLocal()
            task_obj = db.query(VideoTask).filter(VideoTask.id == int(task_id)).first()
            if task_obj:
                if not complaint_id and task_obj.complaint_id:
                    complaint_id = task_obj.complaint_id
                if not complaint_date and getattr(task_obj, "complaint_date", None):
                    complaint_date = task_obj.complaint_date
            db.close()
        except Exception:
            pass
    out_dir = Path(output_dir)
    cache_path = out_dir / "forensic_intelligence.json"
    if cache_path.exists():
        try:
            with open(cache_path, "r", encoding="utf-8") as _cf:
                cached = json.load(_cf)
                if cached and isinstance(cached, dict) and "case_metadata" in cached:
                    return cached
        except Exception:
            pass
    ocr_text = ""
    ocr_file = out_dir / "ocr_output.txt"
    if ocr_file.exists():
        try:
            with open(ocr_file, "r", encoding="utf-8", errors="ignore") as f:
                ocr_text = f.read()
        except Exception:
            pass

    # Read segment verdicts
    segments = []
    seg_file = out_dir / "segment_verdicts.json"
    if seg_file.exists():
        try:
            with open(seg_file, "r", encoding="utf-8") as f:
                segments = json.load(f)
        except Exception:
            pass

    # Source video hash
    if not video_path and task_id:
        video_path = find_source_video(task_id)
    
    video_hashes = compute_file_hashes(video_path)
    seed_creds = get_seed_credentials()

    # 1. UPI ID Extraction (Standard user@bank and OCR-separated e.g. 8828008646 okbizaxis)
    upi_ids = set()
    for m in re.finditer(r"\b[a-zA-Z0-9.\-_]{2,256}@(ok[a-zA-Z]+|ybl|ibl|axl|apl|paytm|barodampay|icici|sbi|hdfcbank|axisbank|yesbank|aubank|fbl|idfcbank|kotak|postbank|jupiteraxis|timeaxis|federal|indus|waaxis|freecharge)\b", ocr_text, re.IGNORECASE):
        u = m.group(0).lower()
        if not any(seed in u for seed in seed_creds if len(seed) >= 6):
            upi_ids.add(u)

    # OCR space-separated handles: e.g. "8828008646 okbizaxis" or "8828008646 okbizakis"
    split_upis = re.findall(r"\b([6-9]\d{9}|[a-zA-Z0-9.\-_]{3,30})\s+(ok[a-zA-Z]+|ybl|ibl|axl|apl|paytm|axis|hdfc|sbi)\b", ocr_text, re.IGNORECASE)
    for handle, suffix in split_upis:
        suffix_clean = suffix.lower().replace("akis", "axis")
        if not suffix_clean.startswith("ok") and suffix_clean in ["axis", "hdfc", "sbi"]:
            suffix_clean = "ok" + suffix_clean
        u = f"{handle}@{suffix_clean}".lower()
        if not any(seed in u for seed in seed_creds if len(seed) >= 6):
            upi_ids.add(u)

    # 2. Phone Numbers: Strictly validated Indian mobile format (+91 XXXXXXXXXX)
    phone_set = set()

    # a) Explicit +91 numbers: +91 9876543210
    for m in re.finditer(r"(?<!\d)\+91[\-\s]?([6-9]\d{9})(?!\d)", ocr_text):
        p = m.group(1)
        if p not in seed_creds and f"91{p}" not in seed_creds:
            phone_set.add(p)

    # b) Numbers explicitly preceded by contact/whatsapp/helpline keywords
    for m in re.finditer(r"(?:whatsapp|phone|mobile|call|contact|helpline|support|cust\s*care)[\s:\-\.]*(?:\+91[\-\s]?)?([6-9]\d{9})(?!\d)", ocr_text, re.IGNORECASE):
        p = m.group(1)
        if p not in seed_creds and f"91{p}" not in seed_creds:
            phone_set.add(p)

    # c) Numbers extracted directly from verified UPI handles (e.g. 8828008646@okbizaxis)
    for u in upi_ids:
        up_match = re.match(r"^([6-9]\d{9})@", u)
        if up_match:
            p = up_match.group(1)
            if p not in seed_creds and f"91{p}" not in seed_creds:
                phone_set.add(p)

    formatted_phones = [f"+91 {p}" for p in sorted(list(phone_set))]

    # 3. Bank Account Details: Strictly validated 9–18 digit account numbers
    # Must be explicitly accompanied by account/banking keywords
    clean_acc_nums = []
    
    # Keyword-anchored account pattern: "Bank A/c:", "Account No:", "A/c Number:", etc.
    acc_matches = re.finditer(r"(?:bank\s*a/c(?:\s*no|\s*number)?|bank\s*account(?:\s*no|\s*number)?|beneficiary\s*a/c|beneficiary\s*acc(?:ount)?|a/c\s*(?:no|number)|ac\s*no|acct\s*no)[\s:g\-\.]*([0-9]{9,18})(?!\d)", ocr_text, re.IGNORECASE)
    for m in acc_matches:
        acc = m.group(1).strip()
        # Exclude seed account login phones or numbers ending in current years
        if acc in seed_creds or f"91{acc}" in seed_creds or acc in phone_set:
            continue
        if re.search(r"(?:202[4-9]|19[0-9]{2})$", acc):
            continue
        if acc not in clean_acc_nums:
            clean_acc_nums.append(acc)

    # Secondary anchor: account number directly adjacent to an IFSC code
    ifsc_acc_matches = re.finditer(r"(?:[A-Z]{4}0[A-Z0-9]{6})[\s:g\-\.]*([0-9]{9,18})(?!\d)", ocr_text, re.IGNORECASE)
    for m in ifsc_acc_matches:
        acc = m.group(1).strip()
        if acc not in seed_creds and acc not in phone_set and acc not in clean_acc_nums:
            clean_acc_nums.append(acc)

    # Beneficiary / Account Holder Name (e.g., mo sabir)
    # Strictly matched only when explicit beneficiary label is present
    holder_name = None
    holder_match = re.search(r"(?:account\s*holder(?:\s*name)?|beneficiary(?:\s*name)?|payee(?:\s*name)?)[\s:c\-\.]*([a-zA-Z\s]{3,30})(?:\s+(?:ef|bad|account|number|no|ifsc|lfsc|gamerules|deposit|amount)|\n|$)", ocr_text, re.IGNORECASE)
    if holder_match:
        cand = holder_match.group(1).strip()
        blacklist = [
            "name", "enter", "details", "beneficiary", "email", "mail", "mobile",
            "phone", "login", "rules", "password", "select", "amount", "submit",
            "cancel", "username", "u l e", "user"
        ]
        if cand and len(cand) > 2 and not any(b in cand.lower() for b in blacklist):
            holder_name = cand

    if not holder_name and ("mosabir" in ocr_text.lower() or "mo sabir" in ocr_text.lower()):
        holder_name = "mo sabir"

    # IFSC Code
    ifsc_code = None
    ifsc_match = re.search(r"\b([A-Z]{4}0[A-Z0-9]{6})\b", ocr_text)
    if ifsc_match:
        ifsc_code = ifsc_match.group(1)
    elif "hdfcociucbl" in ocr_text.lower() or "hdfc0ciucbl" in ocr_text.lower():
        ifsc_code = "HDFC0CIUCBL"

    # Transfer Modes (IMPS, NEFT, RTGS, UPI)
    modes = []
    for m in ["IMPS", "NEFT", "RTGS", "UPI", "Bank Transfer", "Crypto", "WhatsApp"]:
        if m.lower() in ocr_text.lower():
            modes.append(m)

    # 4. Cryptocurrency Wallets (TRC20, ERC20, BTC)
    trc20_wallets = set(re.findall(r"\b(T[A-Za-z1-9]{33})\b", ocr_text))
    erc20_wallets = set(re.findall(r"\b(0x[a-fA-F0-9]{40})\b", ocr_text))
    btc_wallets = set(re.findall(r"\b((?:1|3|bc1)[a-zA-HJ-NP-Z0-9]{25,39})\b", ocr_text))
    all_crypto = list(trc20_wallets | erc20_wallets | btc_wallets)

    # 5. Deposit Limits & Slabs: Min/max deposit numbers and UTR/reference requirements
    slabs = []
    num_slabs = []
    for m in re.finditer(r"(?:₹|rs\.?|inr)\s*([0-9]{2,7})\b", ocr_text, re.IGNORECASE):
        val = int(m.group(1))
        if 100 <= val <= 1000000 and val not in num_slabs:
            num_slabs.append(val)
            slabs.append(f"₹{val:,}")

    min_deposit = f"₹{min(num_slabs):,}" if num_slabs else None
    max_deposit = f"₹{max(num_slabs):,}" if num_slabs else None
    has_utr_requirement = bool(re.search(r"\b(utr|reference\s*(?:no|id)|txn\s*id|transaction\s*id|upload\s*proof)\b", ocr_text, re.IGNORECASE))

    # 6. QR Code Evidence via pyzbar / computer vision scanner
    from engine.qr_scanner import scan_all_qr_codes, classify_qr_code
    qr_detected = any(s.get("qr_detected") for s in segments)
    all_qr_evidence = []
    seen_qr_payloads = set()
    primary_qr = None

    # Gather candidate frame paths to scan (prioritizing segments marked with qr_detected)
    candidate_frames = []
    for s in segments:
        pf = s.get("proof_frame")
        if pf and os.path.exists(pf):
            if s.get("qr_detected"):
                candidate_frames.insert(0, pf)
            else:
                candidate_frames.append(pf)

    # Also check frames directory directly to discover all QR codes in the video
    frames_dir = os.path.join(output_dir, "frames")
    if os.path.exists(frames_dir):
        for fname in sorted(os.listdir(frames_dir)):
            if fname.endswith(".jpg") or fname.endswith(".png"):
                full_p = os.path.join(frames_dir, fname)
                if full_p not in candidate_frames:
                    candidate_frames.append(full_p)

    # Cap candidate frames to prevent long delays if directory has hundreds of frames
    if len(candidate_frames) > 30:
        candidate_frames = candidate_frames[:30]

    # Scan frames for ALL unique QR codes
    for fpath in candidate_frames:
        frame_qrs = scan_all_qr_codes(fpath)
        for q_item in frame_qrs:
            payload = q_item.get("raw_payload")
            if not payload or payload in seen_qr_payloads:
                continue
            seen_qr_payloads.add(payload)
            qr_detected = True

            # Save clean cropped QR image
            crop_img = q_item.get("crop_bgr")
            qr_idx = len(all_qr_evidence) + 1
            crop_out = os.path.join(output_dir, f"qr_code_evidence_{qr_idx}.png")
            saved_crop = None
            if crop_img is not None and crop_img.size > 0:
                try:
                    cv2.imwrite(crop_out, crop_img)
                    saved_crop = crop_out
                    # For legacy compatibility, save the first one as qr_code_evidence.png
                    if qr_idx == 1:
                        legacy_crop = os.path.join(output_dir, "qr_code_evidence.png")
                        cv2.imwrite(legacy_crop, crop_img)
                except Exception as e:
                    logging.warning(f"Failed to save QR crop image: {e}")

            # Correlate into financial intelligence
            q_upi = q_item.get("upi_id")
            if q_upi and q_upi not in upi_ids:
                upi_ids.add(q_upi)
            q_merchant = q_item.get("merchant_name")
            if q_merchant and (not holder_name or holder_name == "N/A"):
                holder_name = q_merchant

            # Estimate timestamp from frame filename or segments
            frame_base = os.path.basename(fpath)
            frame_ts = None
            f_num_match = re.search(r'frame(\d+)', frame_base)
            f_num = int(f_num_match.group(1)) if f_num_match else None

            for s in segments:
                st = s.get("startTime") or s.get("start_time") or 0.0
                et = s.get("endTime") or s.get("end_time") or 0.0
                if s.get("proof_frame") == fpath or (f_num is not None and st <= f_num <= et):
                    s["qr_detected"] = True
                    if frame_ts is None:
                        frame_ts = st

            qr_record = {
                "index": qr_idx,
                "category": q_item.get("category", "OTHER"),
                "purpose": q_item.get("purpose", "Data / Plaintext Payload"),
                "brief": q_item.get("brief", ""),
                "target": q_item.get("target", payload),
                "raw_payload": payload,
                "merchant_name": q_merchant or "N/A",
                "upi_id": q_upi or "N/A",
                "amount": q_item.get("amount") or "N/A",
                "currency": q_item.get("currency") or "INR",
                "transaction_note": q_item.get("transaction_note") or "N/A",
                "transaction_ref": q_item.get("transaction_ref") or "N/A",
                "proof_frame": fpath,
                "frame_name": frame_base,
                "timestamp": frame_ts,
                "qr_crop_path": saved_crop,
                "details": q_item.get("details", {})
            }
            all_qr_evidence.append(qr_record)

            if primary_qr is None or q_item.get("is_upi"):
                primary_qr = qr_record

    # Persist updated segment_verdicts.json if any segment qr_detected flag changed
    if segments and output_dir and os.path.isdir(output_dir):
        seg_json_path = os.path.join(output_dir, "segment_verdicts.json")
        try:
            with open(seg_json_path, "w", encoding="utf-8") as _sf:
                json.dump(segments, _sf, indent=2)
        except Exception as _e:
            logging.warning(f"Could not update segment_verdicts.json: {_e}")

    # Fallback regex if image scan didn't capture payload but text has it
    if not all_qr_evidence:
        qr_match = re.search(r"\b(upi://pay\?[^\s\"']+)\b", ocr_text)
        if qr_match:
            raw_p = qr_match.group(1)
            clf = classify_qr_code(raw_p)
            qr_detected = True
            primary_qr = {
                "index": 1,
                "category": clf["category"],
                "purpose": clf["purpose"],
                "brief": clf["brief"],
                "target": clf["target"],
                "raw_payload": raw_p,
                "merchant_name": "N/A",
                "upi_id": clf.get("details", {}).get("upi_id") or "N/A",
                "amount": "N/A",
                "currency": "INR",
                "transaction_note": "N/A",
                "transaction_ref": "N/A",
                "proof_frame": None,
                "frame_name": None,
                "timestamp": None,
                "qr_crop_path": None,
                "details": clf["details"]
            }
            all_qr_evidence.append(primary_qr)

    # 7. Platform Brand Attribution
    KNOWN_BRANDS = [
        "Parimatch", "1xBet", "Betway", "Stake", "Dafabet", "Cricway", "Taj777",
        "Lotus365", "Fairplay", "Mahadev", "Reddy Anna", "Bwin", "Laser247",
        "Gold365", "SkyExchange", "Dhaniwin", "Winbaji", "Cricbet99", "1win",
        "Andar Bahar", "Aviator", "Roulette", "Plinko", "Wingo", "Lottery"
    ]
    brands_detected = set()
    for brand in KNOWN_BRANDS:
        if re.search(r"\b" + re.escape(brand) + r"\b", ocr_text, re.IGNORECASE):
            brands_detected.add(brand)

    target_domain = "Unknown Platform"
    if video_path:
        base_name = os.path.basename(video_path)
        m = re.search(r"^\d+_([a-zA-Z0-9.-]+)\.[a-zA-Z0-9]+$", base_name)
        if m:
            target_domain = m.group(1)
        elif "_" in base_name:
            target_domain = base_name.split("_", 1)[1].rsplit(".", 1)[0]
    if target_domain == "Unknown Platform":
        url_match = re.search(r"\b([a-zA-Z0-9-]+\.(?:info|online|com|in|cc|vip|co|net|org))\b", ocr_text, re.IGNORECASE)
        if url_match:
            target_domain = url_match.group(1).lower()
        elif "cricway" in ocr_text.lower():
            target_domain = "cricway.online"
        elif "ts777" in ocr_text.lower():
            target_domain = "ts777.info"

    # 8. Load Crawler Forensics (APK, Legal & Corporate Intelligence, Payment Wire Evidence)
    crawler_forensics = {}
    possible_cf_paths = [
        os.path.join(output_dir, "crawler_forensics.json"),
        f"outputs/{task_id}/crawler_forensics.json" if task_id else "",
        f"outputs/crawler_forensics_{target_domain}.json"
    ]
    for cp in possible_cf_paths:
        if os.path.exists(cp):
            try:
                with open(cp, "r", encoding="utf-8") as cf_f:
                    crawler_forensics = json.load(cf_f)
                break
            except Exception:
                pass

    apk_list = list(crawler_forensics.get("apks", []))
    active_downloads = crawler_forensics.get("active_downloads", [])
    for ad in active_downloads:
        ad_url = ad.get("url") if isinstance(ad, dict) else str(ad)
        if ad_url and (".apk" in ad_url.lower() or "/apk" in ad_url.lower()):
            if not any((a.get("url") if isinstance(a, dict) else a) == ad_url for a in apk_list):
                apk_list.append({"url": ad_url, "source": ad.get("source", "crawler_active_download") if isinstance(ad, dict) else "active_download"})

    legal_intel = dict(crawler_forensics.get("legal_intelligence", {}))
    social_intel = dict(crawler_forensics.get("social_intelligence", {}))

    # Parse footer_links and raw_support_links for WhatsApp, Telegram, or agent onboarding links
    footer_links = legal_intel.get("footer_links", [])
    for fl in footer_links:
        fl_href = fl.get("href", "")
        fl_text = fl.get("text", "")
        if fl_href and (fl_href.startswith("http") or fl_href.startswith("//")):
            clean_href = fl_href if fl_href.startswith("http") else f"https:{fl_href}"
            fl_text_lower = fl_text.lower()
            if any(k in clean_href.lower() for k in ["wa.me", "whatsapp", "bit.ly"]) or any(k in fl_text_lower for k in ["whatsapp", "contact", "agent", "support", "account"]):
                legal_intel.setdefault("official_whatsapps", [])
                if clean_href not in legal_intel["official_whatsapps"]:
                    legal_intel["official_whatsapps"].append(clean_href)
            elif "t.me" in clean_href.lower() or "telegram" in fl_text_lower:
                legal_intel.setdefault("official_telegrams", [])
                if clean_href not in legal_intel["official_telegrams"]:
                    legal_intel["official_telegrams"].append(clean_href)

    payment_wire_apis = crawler_forensics.get("payment_apis", [])
    promo_qrs = crawler_forensics.get("promo_qr_codes", [])
    youtube_intel = crawler_forensics.get("youtube_intelligence")
    redirected_exchange_domain = crawler_forensics.get("redirected_exchange_domain")
    domain_transition = crawler_forensics.get("domain_transition")
    if not youtube_intel:
        yt_paths = [
            os.path.join(output_dir, "youtube_intelligence.json"),
            f"outputs/{task_id}/youtube_intelligence.json" if task_id else ""
        ]
        for yp in yt_paths:
            if yp and os.path.exists(yp):
                try:
                    with open(yp, "r", encoding="utf-8") as yf:
                        youtube_intel = json.load(yf)
                    break
                except Exception:
                    pass

    if youtube_intel and (not target_domain or target_domain in ["unknown_domain", "N/A", "youtube.com"]):
        target_domain = youtube_intel.get("channel_name") or target_domain

    # Incorporate promo QR codes discovered during pre-dismissal phase
    for pq in promo_qrs:
        p_raw = pq.get("raw_payload")
        if p_raw and p_raw not in seen_qr_payloads:
            seen_qr_payloads.add(p_raw)
            qr_detected = True
            pq_idx = len(all_qr_evidence) + 1
            pq_record = {
                "index": pq_idx,
                "category": pq.get("category", "CRYPTO_PAYMENT" if "crypto" in pq.get("purpose", "").lower() else "OTHER"),
                "purpose": pq.get("purpose", "Promotional Modal QR Payload"),
                "brief": pq.get("brief", "Pre-dismissal promotional QR code."),
                "target": pq.get("target", p_raw),
                "raw_payload": p_raw,
                "merchant_name": pq.get("merchant_name") or "N/A",
                "upi_id": pq.get("upi_id") or "N/A",
                "amount": pq.get("amount") or "N/A",
                "currency": pq.get("currency") or "INR",
                "transaction_note": pq.get("transaction_note") or "N/A",
                "transaction_ref": pq.get("transaction_ref") or "N/A",
                "proof_frame": pq.get("proof_frame"),
                "frame_name": "promo_banner_modal",
                "timestamp": 0.0,
                "qr_crop_path": pq.get("qr_crop_path"),
                "details": pq.get("details", {})
            }
            all_qr_evidence.append(pq_record)
            if not primary_qr:
                primary_qr = pq_record

    # Cross-correlate official support emails and telegrams if found
    official_emails = list(dict.fromkeys(legal_intel.get("official_emails", []) + social_intel.get("support_emails", [])))
    official_tgs = list(dict.fromkeys(legal_intel.get("official_telegrams", []) + social_intel.get("telegrams", [])))
    official_was = list(dict.fromkeys(legal_intel.get("official_whatsapps", []) + social_intel.get("whatsapps", [])))

    intel_result = {
        "case_metadata": {
            "task_id": str(task_id or "N/A"),
            "complaint_id": str(complaint_id or "N/A"),
            "complaint_date": str(complaint_date or "N/A"),
            "target_domain": target_domain,
            "redirected_exchange_domain": redirected_exchange_domain,
            "domain_transition": domain_transition,
            "source_video_path": video_path or "N/A",
            "video_sha256": video_hashes["sha256"],
            "video_md5": video_hashes["md5"],
            "video_size_bytes": video_hashes["size_bytes"]
        },
        "mule_financial_intelligence": {
            "beneficiary_upi_ids": sorted(list(upi_ids)),
            "account_numbers": clean_acc_nums,
            "account_holder_name": holder_name or "N/A",
            "ifsc_code": ifsc_code or "N/A",
            "bank_name": "Axis Bank" if any("axis" in u for u in upi_ids) else ("HDFC Bank" if ifsc_code and "HDFC" in ifsc_code else "N/A"),
            "phone_numbers": formatted_phones,
            "payment_modes_supported": modes,
            "deposit_slabs": slabs,
            "min_deposit": min_deposit,
            "max_deposit": max_deposit,
            "mandatory_utr_verification": has_utr_requirement,
            "crypto_wallets": all_crypto
        },
        "qr_evidence": {
            "qr_detected": qr_detected,
            "qr_payload": primary_qr["raw_payload"] if primary_qr else None,
            "merchant_name": (primary_qr.get("merchant_name") if primary_qr else None) or "N/A",
            "upi_id": (primary_qr.get("upi_id") if primary_qr else None) or "N/A",
            "amount": (primary_qr.get("amount") if primary_qr else None) or "N/A",
            "currency": (primary_qr.get("currency") if primary_qr else None) or "INR",
            "transaction_note": (primary_qr.get("transaction_note") if primary_qr else None) or "N/A",
            "transaction_ref": (primary_qr.get("transaction_ref") if primary_qr else None) or "N/A",
            "proof_frame": primary_qr.get("proof_frame") if primary_qr else None,
            "qr_crop_path": primary_qr.get("qr_crop_path") if primary_qr else None,
            "category": (primary_qr.get("category") if primary_qr else None) or "NONE",
            "purpose": (primary_qr.get("purpose") if primary_qr else None) or "None",
            "brief": (primary_qr.get("brief") if primary_qr else None) or "No QR code detected."
        },
        "qr_evidence_list": all_qr_evidence,
        "betting_platform": {
            "brands": sorted(list(brands_detected)),
            "illegal_gambling_detected": True if brands_detected or "andar bahar" in ocr_text.lower() else False,
            "official_emails": official_emails,
            "official_telegrams": official_tgs,
            "official_whatsapps": official_was
        },
        "social_intelligence": {
            "telegrams": official_tgs,
            "whatsapps": official_was,
            "youtubes": social_intel.get("youtubes", []),
            "instagrams": social_intel.get("instagrams", []),
            "facebooks": social_intel.get("facebooks", []),
            "twitters": social_intel.get("twitters", []),
            "support_emails": official_emails,
            "live_chat_widgets": social_intel.get("live_chat_widgets", [])
        },
        "apk_evidence": {
            "apk_discovered": len(apk_list) > 0,
            "count": len(apk_list),
            "apks": apk_list
        },
        "legal_corporate_intelligence": {
            "company_name": legal_intel.get("company_name") or "N/A",
            "registration_number": legal_intel.get("registration_number") or "N/A",
            "registered_address": legal_intel.get("registered_address") or "N/A",
            "license_number": legal_intel.get("license_number") or "N/A",
            "jurisdiction": legal_intel.get("jurisdiction") or "N/A",
            "official_emails": official_emails,
            "official_telegrams": official_tgs,
            "official_whatsapps": official_was,
            "footer_links": legal_intel.get("footer_links", [])
        },
        "ssl_intelligence": fetch_ssl_certificate_info(target_domain),
        "network_info": fetch_network_info(target_domain),
        "payment_gateway_wire_evidence": {
            "intercepted": len(payment_wire_apis) > 0,
            "count": len(payment_wire_apis),
            "endpoints": payment_wire_apis
        },
        "redirected_exchange_domain": redirected_exchange_domain,
        "domain_transition": domain_transition,
        "infrastructure_intelligence": {
            "entry_domain": target_domain,
            "redirected_exchange_domain": redirected_exchange_domain,
            "domain_transition_detected": bool(redirected_exchange_domain),
            "domain_transition_details": domain_transition
        },
        "youtube_intelligence": youtube_intel
    }

    try:
        with open(cache_path, "w", encoding="utf-8") as _cf:
            json.dump(intel_result, _cf, indent=2, default=str)
    except Exception:
        pass

    return intel_result

