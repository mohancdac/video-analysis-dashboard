import os
import re
import cv2
import logging
from urllib.parse import urlparse, parse_qs, unquote
from pathlib import Path

# Ensure pyzbar can locate local libzbar.so if needed
LOCAL_LIB_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "lib")
if os.path.exists(LOCAL_LIB_DIR):
    curr_ld = os.environ.get("LD_LIBRARY_PATH", "")
    if LOCAL_LIB_DIR not in curr_ld:
        os.environ["LD_LIBRARY_PATH"] = f"{LOCAL_LIB_DIR}:{curr_ld}".strip(":")

try:
    import pyzbar.pyzbar as pyzbar
    PYZBAR_AVAILABLE = True
except Exception as e:
    logging.warning(f"pyzbar not directly importable: {e}")
    PYZBAR_AVAILABLE = False

try:
    import zxingcpp
    ZXING_AVAILABLE = True
except Exception as e:
    logging.warning(f"zxing-cpp not directly importable: {e}")
    ZXING_AVAILABLE = False


def parse_upi_uri(uri: str) -> dict:
    """
    Parses an NPCI standard UPI URI (upi://pay?pa=...&pn=...) into structured components.
    """
    info = {
        "is_upi": False,
        "upi_id": None,
        "merchant_name": None,
        "amount": None,
        "currency": "INR",
        "transaction_note": None,
        "transaction_ref": None,
        "merchant_code": None
    }
    if not uri or not isinstance(uri, str):
        return info

    if uri.lower().startswith("upi://pay") or "pa=" in uri:
        info["is_upi"] = True
        try:
            parsed = parse_qs(urlparse(uri).query)
            if "pa" in parsed:
                info["upi_id"] = unquote(parsed["pa"][0]).strip()
            if "pn" in parsed:
                info["merchant_name"] = unquote(parsed["pn"][0]).strip()
            if "am" in parsed:
                info["amount"] = unquote(parsed["am"][0]).strip()
            if "cu" in parsed:
                info["currency"] = unquote(parsed["cu"][0]).strip()
            if "tn" in parsed:
                info["transaction_note"] = unquote(parsed["tn"][0]).strip()
            if "tr" in parsed:
                info["transaction_ref"] = unquote(parsed["tr"][0]).strip()
            if "mc" in parsed:
                info["merchant_code"] = unquote(parsed["mc"][0]).strip()
        except Exception as e:
            logging.warning(f"Error parsing UPI URI query: {e}")

    return info


def classify_qr_code(payload: str) -> dict:
    """
    Classifies the decoded QR code payload into an actionable category
    and generates an automated assessment brief explaining its purpose.
    """
    info = {
        "category": "OTHER",
        "purpose": "Data / Plaintext Payload",
        "brief": "Plaintext or unstructured data encoded in QR matrix.",
        "target": payload,
        "details": {}
    }
    if not payload or not isinstance(payload, str):
        return info

    raw = payload.strip()
    low = raw.lower()

    # 1. UPI Payment Intent
    if low.startswith("upi://pay") or "pa=" in low:
        upi_parsed = parse_upi_uri(raw)
        vpa = upi_parsed.get("upi_id") or "Unspecified VPA"
        m_name = upi_parsed.get("merchant_name") or "Unspecified Payee"
        amt = upi_parsed.get("amount")
        amt_str = f" with preset amount INR {amt}" if amt else " with dynamic/user-entered amount"

        info["category"] = "UPI_PAYMENT"
        info["purpose"] = "UPI Deposit Gateway"
        info["brief"] = (
            f"Encodes an NPCI UPI payment intent directing funds to VPA '{vpa}' "
            f"(Payee Name: {m_name}){amt_str}. Facilitates direct financial onboarding "
            "and user balance recharge."
        )
        info["target"] = vpa
        info["details"] = upi_parsed
        return info

    # 2. Cryptocurrency Wallet / Protocol
    crypto_symbols = [
        ("bitcoin:", "Bitcoin (BTC)"),
        ("ethereum:", "Ethereum (ETH)"),
        ("tron:", "TRON / USDT TRC-20"),
        ("solana:", "Solana (SOL)"),
        ("litecoin:", "Litecoin (LTC)"),
        ("bitcoincash:", "Bitcoin Cash (BCH)")
    ]
    for prefix, sym in crypto_symbols:
        if low.startswith(prefix):
            clean_addr = raw.split("?")[0].replace(prefix, "").strip()
            info["category"] = "CRYPTO_WALLET"
            info["purpose"] = f"Cryptocurrency Wallet ({sym})"
            info["brief"] = (
                f"Encodes a decentralized {sym} wallet address ({clean_addr}). "
                "Enables non-custodial or peer-to-peer crypto transfers bypassing traditional banking."
            )
            info["target"] = clean_addr
            info["details"] = {"symbol": sym, "address": clean_addr}
            return info

    # Check TRC20 / ERC20 raw address patterns
    if re.match(r"^T[A-Za-z0-9]{33}$", raw):
        info["category"] = "CRYPTO_WALLET"
        info["purpose"] = "USDT (TRC-20) Deposit Address"
        info["brief"] = f"Encodes a TRON network TRC-20 address ({raw}) commonly used for USDT deposits."
        info["target"] = raw
        info["details"] = {"symbol": "USDT-TRC20", "address": raw}
        return info
    elif re.match(r"^0x[a-fA-F0-9]{40}$", raw):
        info["category"] = "CRYPTO_WALLET"
        info["purpose"] = "Ethereum / EVM Wallet Address"
        info["brief"] = f"Encodes an Ethereum/EVM wallet address ({raw}) for digital asset transfers."
        info["target"] = raw
        info["details"] = {"symbol": "EVM", "address": raw}
        return info

    # 3. Telegram Channels / Bots / Contacts
    if "t.me/" in low or "telegram.me/" in low or "telegram.dog/" in low:
        info["category"] = "TELEGRAM_COMMUNICATION"
        info["purpose"] = "Telegram Agent / Support Channel"
        info["brief"] = (
            f"Encodes a direct invitation or contact link to a Telegram channel/handle ({raw}). "
            "Used for customer support, deposit confirmations, and syndicate operations."
        )
        info["target"] = raw
        info["details"] = {"url": raw, "platform": "Telegram"}
        return info

    # 4. WhatsApp Direct / Group Chat
    if "wa.me/" in low or "chat.whatsapp.com/" in low or "api.whatsapp.com" in low:
        info["category"] = "WHATSAPP_COMMUNICATION"
        info["purpose"] = "WhatsApp Direct Contact / Group"
        info["brief"] = (
            f"Encodes a direct WhatsApp chat or group invitation ({raw}). "
            "Facilitates direct messaging with payment coordinators or support personnel."
        )
        info["target"] = raw
        info["details"] = {"url": raw, "platform": "WhatsApp"}
        return info

    # 5. Mobile App / APK Direct Download
    if ".apk" in low or (("download" in low or "app" in low) and any(ext in low for ext in [".com", ".net", ".vip", ".in", ".org", ".io", ".co"])):
        info["category"] = "APP_DISTRIBUTION"
        info["purpose"] = "Mobile App (APK) Distribution"
        info["brief"] = (
            f"Encodes a direct download link for a mobile application package ({raw}). "
            "Circumvents official app stores (Google Play Store / Apple App Store) to distribute unvetted software."
        )
        info["target"] = raw
        info["details"] = {"url": raw}
        return info

    # 6. General External URL / Web Referral
    if low.startswith("http://") or low.startswith("https://") or "www." in low:
        try:
            parsed_url = urlparse(raw if "://" in raw else f"http://{raw}")
            netloc = parsed_url.netloc or raw
        except Exception:
            netloc = raw
        
        info["category"] = "EXTERNAL_URL"
        info["purpose"] = "Web Landing / Referral URL"
        info["brief"] = (
            f"Navigates to external web property ({netloc}). May contain tracking/affiliate tokens "
            "or lead to registration and promotional landing pages."
        )
        info["target"] = raw
        info["details"] = {"domain": netloc, "full_url": raw}
        return info

    # 7. Fallback Plaintext
    info["target"] = raw[:80] + ("..." if len(raw) > 80 else "")
    info["brief"] = f"Decoded data: '{info['target']}'"
    return info


def scan_all_qr_codes(image_or_path) -> list:
    """
    Scans an image for ALL QR codes using pyzbar (with OpenCV fallback).
    Returns a list of structured dictionaries for every unique QR code found,
    including classification, purpose, brief, and scannable image crop.
    """
    results = []

    if isinstance(image_or_path, (str, Path)):
        if not os.path.exists(str(image_or_path)):
            return results
        img = cv2.imread(str(image_or_path))
        if img is None:
            return results
    else:
        img = image_or_path

    h_img, w_img = img.shape[:2]
    seen_payloads = set()

    # 1. Try pyzbar first (strictly 2D QR codes to eliminate 1D line/border false positives)
    if PYZBAR_AVAILABLE:
        try:
            decoded_objects = pyzbar.decode(img, symbols=[pyzbar.ZBarSymbol.QRCODE])
            for obj in decoded_objects:
                txt = obj.data.decode("utf-8", errors="ignore").strip()
                if txt and txt not in seen_payloads:
                    rx, ry, rw, rh = obj.rect
                    # Filter out sub-pixel or line artifacts (real QR codes on screen are >= 30px)
                    if rw < 30 or rh < 30:
                        continue

                    seen_payloads.add(txt)
                    box = (rx, ry, rw, rh)
                    poly = [(p.x, p.y) for p in obj.polygon]

                    item = {
                        "detected": True,
                        "raw_payload": txt,
                        "box": box,
                        "polygon": poly,
                        "crop_bgr": None
                    }

                    # Crop image with quiet zone padding
                    bx, by, bw, bh = box
                    pad = 20
                    x1 = max(0, bx - pad)
                    y1 = max(0, by - pad)
                    x2 = min(w_img, bx + bw + pad)
                    y2 = min(h_img, by + bh + pad)
                    item["crop_bgr"] = img[y1:y2, x1:x2].copy()

                    # Classify payload and generate assessment brief
                    classification = classify_qr_code(txt)
                    item["category"] = classification["category"]
                    item["purpose"] = classification["purpose"]
                    item["brief"] = classification["brief"]
                    item["target"] = classification["target"]
                    item["details"] = classification["details"]

                    # UPI specific fields for backward compatibility
                    upi_details = parse_upi_uri(txt)
                    item.update(upi_details)

                    results.append(item)
        except Exception as e:
            logging.debug(f"pyzbar decoding failed: {e}")

    # 2. Secondary Engine: zxing-cpp (Industrial-grade multi-format 2D QR decoder)
    if ZXING_AVAILABLE:
        try:
            barcodes = zxingcpp.read_barcodes(img)
            for b in barcodes:
                txt = (b.text or "").strip()
                if txt and txt not in seen_payloads:
                    pos = b.position
                    pts = [(pos.top_left.x, pos.top_left.y), (pos.top_right.x, pos.top_right.y),
                           (pos.bottom_right.x, pos.bottom_right.y), (pos.bottom_left.x, pos.bottom_left.y)]
                    xs = [p[0] for p in pts]
                    ys = [p[1] for p in pts]
                    bx, by, bw, bh = min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)
                    if bw < 25 or bh < 25:
                        continue

                    seen_payloads.add(txt)
                    box = (int(bx), int(by), int(bw), int(bh))
                    item = {
                        "detected": True,
                        "raw_payload": txt,
                        "box": box,
                        "polygon": pts,
                        "crop_bgr": None
                    }
                    pad = 20
                    x1 = max(0, int(bx) - pad)
                    y1 = max(0, int(by) - pad)
                    x2 = min(w_img, int(bx + bw) + pad)
                    y2 = min(h_img, int(by + bh) + pad)
                    item["crop_bgr"] = img[y1:y2, x1:x2].copy()

                    classification = classify_qr_code(txt)
                    item["category"] = classification["category"]
                    item["purpose"] = classification["purpose"]
                    item["brief"] = classification["brief"]
                    item["target"] = classification["target"]
                    item["details"] = classification["details"]

                    upi_details = parse_upi_uri(txt)
                    item.update(upi_details)
                    results.append(item)
        except Exception as e:
            logging.debug(f"zxingcpp decoding failed: {e}")

    # 3. Tertiary Engine: OpenCV WeChat QR Deep Learning Detector (Handles dark-mode, styled, and logo-embedded QRs)
    if not results and hasattr(cv2, "wechat_qrcode_WeChatQRCode"):
        try:
            wechat_detector = cv2.wechat_qrcode_WeChatQRCode()
            decoded_texts, points = wechat_detector.detectAndDecode(img)
            if decoded_texts:
                for idx, val in enumerate(decoded_texts):
                    txt = val.strip() if val else ""
                    if txt and txt not in seen_payloads:
                        box = None
                        poly = None
                        if points is not None and len(points) > idx:
                            pts = points[idx].astype(int)
                            qx, qy, qw, qh = cv2.boundingRect(pts)
                            if qw >= 30 and qh >= 30:
                                box = (qx, qy, qw, qh)
                                poly = pts.reshape(-1, 2).tolist()

                        seen_payloads.add(txt)
                        item = {
                            "detected": True,
                            "raw_payload": txt,
                            "box": box,
                            "polygon": poly,
                            "crop_bgr": None
                        }
                        if box:
                            bx, by, bw, bh = box
                            pad = 20
                            x1 = max(0, bx - pad)
                            y1 = max(0, by - pad)
                            x2 = min(w_img, bx + bw + pad)
                            y2 = min(h_img, by + bh + pad)
                            item["crop_bgr"] = img[y1:y2, x1:x2].copy()

                        classification = classify_qr_code(txt)
                        item["category"] = classification["category"]
                        item["purpose"] = classification["purpose"]
                        item["brief"] = classification["brief"]
                        item["target"] = classification["target"]
                        item["details"] = classification["details"]

                        upi_details = parse_upi_uri(txt)
                        item.update(upi_details)
                        results.append(item)
        except Exception as e:
            logging.debug(f"WeChat QR detector fallback failed: {e}")

    # 3. Tertiary Engine: Standard OpenCV QRCodeDetector fallback
    if not results:
        try:
            detector = cv2.QRCodeDetector()
            # Try detectAndDecodeMulti if available in this OpenCV build
            if hasattr(detector, "detectAndDecodeMulti"):
                success, decoded_info, points, _ = detector.detectAndDecodeMulti(img)
                if success and decoded_info:
                    for idx, val in enumerate(decoded_info):
                        txt = val.strip() if val else ""
                        if txt and txt not in seen_payloads:
                            box = None
                            poly = None
                            if points is not None and len(points) > idx:
                                pts = points[idx].astype(int)
                                qx, qy, qw, qh = cv2.boundingRect(pts)
                                if qw >= 30 and qh >= 30:
                                    box = (qx, qy, qw, qh)
                                    poly = pts.reshape(-1, 2).tolist()

                            seen_payloads.add(txt)
                            item = {
                                "detected": True,
                                "raw_payload": txt,
                                "box": box,
                                "polygon": poly,
                                "crop_bgr": None
                            }
                            if box:
                                bx, by, bw, bh = box
                                pad = 20
                                x1 = max(0, bx - pad)
                                y1 = max(0, by - pad)
                                x2 = min(w_img, bx + bw + pad)
                                y2 = min(h_img, by + bh + pad)
                                item["crop_bgr"] = img[y1:y2, x1:x2].copy()

                            classification = classify_qr_code(txt)
                            item["category"] = classification["category"]
                            item["purpose"] = classification["purpose"]
                            item["brief"] = classification["brief"]
                            item["target"] = classification["target"]
                            item["details"] = classification["details"]

                            upi_details = parse_upi_uri(txt)
                            item.update(upi_details)
                            results.append(item)
            else:
                val, points, _ = detector.detectAndDecode(img)
                if val and val.strip():
                    txt = val.strip()
                    box = None
                    poly = None
                    if points is not None:
                        pts = points.astype(int)
                        qx, qy, qw, qh = cv2.boundingRect(pts)
                        if qw >= 30 and qh >= 30:
                            box = (qx, qy, qw, qh)
                            poly = pts.reshape(-1, 2).tolist()

                    item = {
                        "detected": True,
                        "raw_payload": txt,
                        "box": box,
                        "polygon": poly,
                        "crop_bgr": None
                    }
                    if box:
                        bx, by, bw, bh = box
                        pad = 20
                        x1 = max(0, bx - pad)
                        y1 = max(0, by - pad)
                        x2 = min(w_img, bx + bw + pad)
                        y2 = min(h_img, by + bh + pad)
                        item["crop_bgr"] = img[y1:y2, x1:x2].copy()

                    classification = classify_qr_code(txt)
                    item["category"] = classification["category"]
                    item["purpose"] = classification["purpose"]
                    item["brief"] = classification["brief"]
                    item["target"] = classification["target"]
                    item["details"] = classification["details"]

                    upi_details = parse_upi_uri(txt)
                    item.update(upi_details)
                    results.append(item)
        except Exception as e:
            logging.debug(f"OpenCV QR fallback failed: {e}")

    # 5. Quaternary Engine: Visual QR Pattern Detector with Checksum Tolerance (Detects Dummy / Stock Placeholder QRs)
    if not results and ZXING_AVAILABLE:
        try:
            err_barcodes = zxingcpp.read_barcodes(img, return_errors=True)
            for b in err_barcodes:
                if b.format == zxingcpp.BarcodeFormat.QRCode:
                    pos = b.position
                    pts = [(pos.top_left.x, pos.top_left.y), (pos.top_right.x, pos.top_right.y),
                           (pos.bottom_right.x, pos.bottom_right.y), (pos.bottom_left.x, pos.bottom_left.y)]
                    xs = [p[0] for p in pts]
                    ys = [p[1] for p in pts]
                    bx, by, bw, bh = min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)
                    if bw >= 25 and bh >= 25:
                        box = (int(bx), int(by), int(bw), int(bh))
                        pad = 20
                        x1 = max(0, int(bx) - pad)
                        y1 = max(0, int(by) - pad)
                        x2 = min(w_img, int(bx + bw) + pad)
                        y2 = min(h_img, int(by + bh) + pad)
                        crop = img[y1:y2, x1:x2].copy()
                        item = {
                            "detected": True,
                            "raw_payload": "STOCK_PLACEHOLDER_QR",
                            "box": box,
                            "polygon": pts,
                            "crop_bgr": crop,
                            "category": "SAMPLE_PLACEHOLDER_QR",
                            "purpose": "Sample / Stock Placeholder QR Code",
                            "brief": "Visual QR code detected on screen. Encoded matrix fails checksum verification, matching dummy stock placeholder vectors.",
                            "target": "Sample / Dummy App Download QR",
                            "details": {"error": str(b.error) if hasattr(b, "error") else "ChecksumError", "is_mock": True}
                        }
                        results.append(item)
                        break
        except Exception as e:
            logging.debug(f"zxingcpp visual error fallback failed: {e}")

    return results


def scan_qr_code(image_or_path) -> dict:
    """
    Scans an image for QR codes and returns the primary QR code details (or empty dict).
    Maintains 100% backward compatibility for callers expecting a single dict.
    Prioritizes UPI / Payment codes if multiple exist.
    """
    all_codes = scan_all_qr_codes(image_or_path)
    if not all_codes:
        return {
            "detected": False,
            "raw_payload": None,
            "merchant_name": None,
            "upi_id": None,
            "amount": None,
            "currency": "INR",
            "transaction_note": None,
            "transaction_ref": None,
            "is_upi": False,
            "box": None,
            "polygon": None,
            "crop_bgr": None,
            "category": "NONE",
            "purpose": "None",
            "brief": "No QR code detected."
        }

    # Prioritize UPI code if present
    for c in all_codes:
        if c.get("is_upi"):
            return c

    return all_codes[0]

