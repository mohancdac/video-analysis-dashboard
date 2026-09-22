import os
import re
import cv2
import json
import logging
import numpy as np
import pytesseract
from pytesseract import Output
from pathlib import Path

# Setup Tesseract path for Linux / Windows
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TESS_WIN = os.path.join(BASE_DIR, "tools", "tesseract", "tesseract.exe")
if os.name == "nt" and os.path.exists(TESS_WIN):
    pytesseract.pytesseract.tesseract_cmd = TESS_WIN
else:
    pytesseract.pytesseract.tesseract_cmd = "tesseract"

# High-contrast BGR colors for OpenCV (OpenCV loads/saves in BGR)
CATEGORY_COLORS_BGR = {
    "Gaming": (0, 140, 255),           # Vivid Orange / Amber
    "Financial": (50, 205, 50),        # Emerald Green
    "Payment_Indicator": (30, 30, 240),# Bright Red
    "Rewards": (0, 215, 255),          # Gold / Yellow
    "Authentication": (235, 120, 0),   # Deep Sky Blue
    "Legal": (180, 50, 180),           # Purple
    "Social": (255, 190, 0),           # Cyan
    "QR_Code": (0, 255, 0)             # Neon Green
}

# Regex patterns for payment & transaction indicators
PAYMENT_INDICATOR_PATTERNS = {
    "UPI_ID": r"[a-zA-Z0-9.\-_]+@(upi|okicici|ybl|paytm|ibl|axl|sbi|kotak|barodampay|icici|hdfcbank|okaxis|oksbi|okhdfcbank)",
    "PAYMENT_GATEWAY": r"(razorpay|cashfree|stripe|paytm|phonepe|google pay|gpay|payu|instamojo|paypal|ccavenue|billdesk)",
    "QR_CODE": r"(qr code|scan and pay|scan & pay|upi qr|scan to pay|scan qr|scan code)",
    "BANK_TRANSFER": r"(bank transfer|imps|neft|rtgs|ecs|ach|account number|ifsc|account name|beneficiary)",
    "WALLET": r"(paytm wallet|phonepe wallet|mobikwik|freecharge|crypto wallet|usdt trc20|bep20|binance pay|coinbase)"
}


def load_categorized_keywords():
    """
    Loads all keyword dictionaries from rules/transactionSignals.json and rules/bettingSignals.json.
    """
    keywords = {
        "Financial": [],
        "Gaming": [],
        "Rewards": [],
        "Authentication": [
            "login", "sign in", "signin", "register", "sign up", "signup", 
            "kyc", "verify", "verification", "otp", "password", "account", 
            "forgot password", "join now", "register now", "phone number", 
            "phone", "mobile", "mobile number", "email", "e-mail",
            "otp verification", "mobile verification", "identity verification",
            "download apk", "app download", "android app", "mobile app", "profile"
        ],
        "Legal": [
            "terms", "privacy", "policy", "license", "terms of service", 
            "responsible gaming", "18+", "anti-money laundering", "aml", 
            "disclaimer", "curacao", "malta", "isom", "registered", "company",
            "operator", "operated by", "owned by", "registered office",
            "gambling licence", "operating licence", "remote gaming licence",
            "regulatory certificate", "court order", "government notice",
            "regulatory action", "domain blocking", "blocking direction",
            "prohibited website", "scam report", "threat report", "malware analysis",
            "security advisory", "mirror site", "alternative domain", "working link",
            "blocking order", "registration certificate", "ssl certificate"
        ],
        "Social": [
            "telegram", "whatsapp", "discord", "instagram", "facebook", 
            "twitter", "support", "contact us", "live chat", "channel",
            "customer support", "help centre", "contact number", "support email",
            "betting id", "t.me", "wa.me", "bit.ly", "tinyurl.com"
        ]
    }

    # Load transaction signals (Banking/Crypto/Payments)
    try:
        ts_path = os.path.join(BASE_DIR, "rules", "transactionSignals.json")
        if os.path.exists(ts_path):
            with open(ts_path, "r", encoding="utf-8") as f:
                ts = json.load(f)
                roles = ts.get("roles", {})
                keywords["Financial"].extend(roles.get("financial_context", []))
                keywords["Financial"].extend(roles.get("crypto_context", []))
                keywords["Financial"].extend(roles.get("payment_interface", []))
                keywords["Authentication"].extend(roles.get("account_kyc", []))
                keywords["Legal"].extend(roles.get("legal_and_compliance", []))
                keywords["Legal"].extend(roles.get("security_and_reputation", []))
                keywords["Legal"].extend(roles.get("platform_and_mirrors", []))
                keywords["Social"].extend(roles.get("social_and_support", []))
                keywords["Social"].extend(roles.get("noise_domains", []))
    except Exception as e:
        logging.warning(f"Could not load transactionSignals.json: {e}")

    # Load betting signals (Brands, Casino, Sportsbook)
    try:
        bs_path = os.path.join(BASE_DIR, "rules", "bettingSignals.json")
        if os.path.exists(bs_path):
            with open(bs_path, "r", encoding="utf-8") as f:
                bs = json.load(f)
                for brand in bs.get("brand_rules", []):
                    keywords["Gaming"].append(brand["term"])
                for phrase_list in ["betting_phrases", "casino_phrases", "sportsbook_ui_phrases", "fantasy_ui_phrases"]:
                    for item in bs.get(phrase_list, []):
                        keywords["Gaming"].append(item["phrase"])
                for item in bs.get("wallet_phrases", []):
                    keywords["Financial"].append(item["phrase"])
                for item in bs.get("promo_phrases", []):
                    keywords["Rewards"].append(item["phrase"])
    except Exception as e:
        logging.warning(f"Could not load bettingSignals.json: {e}")

    # Clean, normalize, deduplicate, and sort longest phrases first
    for k in keywords:
        unique = list(set([str(w).lower().strip() for w in keywords[k] if str(w).strip()]))
        unique.sort(key=len, reverse=True)
        keywords[k] = unique

    return keywords


CACHED_KEYWORDS = load_categorized_keywords()


def clean_ocr_token(token: str) -> str:
    """Strips leading/trailing punctuation so '‘parimatch.' becomes 'parimatch'."""
    return re.sub(r"^[^\w]+|[^\w]+$", "", str(token).lower().strip())


def annotate_image(image_path_or_bgr, keywords_dict=None):
    """
    Performs OCR and draws high-visibility bounding boxes with label tags on the image.
    Returns: (annotated_bgr_image, hits_dict)
    """
    if isinstance(image_path_or_bgr, (str, Path)):
        img_bgr = cv2.imread(str(image_path_or_bgr))
        if img_bgr is None:
            return None, {}
    else:
        img_bgr = image_path_or_bgr.copy()

    if keywords_dict is None:
        keywords_dict = CACHED_KEYWORDS

    h_orig, w_orig = img_bgr.shape[:2]

    # Preprocess 2x upscale grayscale for high OCR precision
    gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)
    scaled_gray = cv2.resize(gray, None, fx=2.0, fy=2.0, interpolation=cv2.INTER_CUBIC)
    
    # Run Tesseract
    data = pytesseract.image_to_data(
        scaled_gray,
        lang="eng",
        config="--oem 1 --psm 11",
        output_type=Output.DICT
    )

    hits = {cat: [] for cat in keywords_dict.keys()}
    hits["Payment_Indicator"] = []

    n_boxes = len(data.get("text", []))
    raw_texts = [str(w).strip() for w in data.get("text", [])]
    clean_words = [clean_ocr_token(w) for w in raw_texts]

    drawn_boxes = []  # To avoid duplicate boxes overlapping on the same text

    # 1. Match Categorized Keywords (Single & Multi-word)
    for category, kws in keywords_dict.items():
        color = CATEGORY_COLORS_BGR.get(category, (50, 205, 50))
        for kw in kws:
            parts = [clean_ocr_token(p) for p in kw.split() if clean_ocr_token(p)]
            kw_len = len(parts)
            if kw_len == 0:
                continue

            for i in range(n_boxes - kw_len + 1):
                # Compare cleaned tokens
                match = True
                for j in range(kw_len):
                    if clean_words[i + j] != parts[j]:
                        match = False
                        break

                if match:
                    # Coordinate calculation scaled down from 2x
                    lefts = [data["left"][i + j] for j in range(kw_len)]
                    tops = [data["top"][i + j] for j in range(kw_len)]
                    rights = [data["left"][i + j] + data["width"][i + j] for j in range(kw_len)]
                    bottoms = [data["top"][i + j] + data["height"][i + j] for j in range(kw_len)]

                    x = max(0, int(min(lefts) / 2.0) - 4)
                    y = max(0, int(min(tops) / 2.0) - 4)
                    w = min(w_orig - x, int((max(rights) - min(lefts)) / 2.0) + 8)
                    h = min(h_orig - y, int((max(bottoms) - min(tops)) / 2.0) + 8)

                    box_key = (x // 10, y // 10, w // 10, h // 10)
                    if box_key in drawn_boxes:
                        continue
                    drawn_boxes.append(box_key)

                    # Draw clean 2px bounding box (no clumsy text labels above)
                    cv2.rectangle(img_bgr, (x, y), (x + w, y + h), color, 2)
                    hits[category].append(kw)

    # 2. Payment Indicator Regex Patterns (UPI, Gateways, Wallets)
    color_pay = CATEGORY_COLORS_BGR["Payment_Indicator"]
    for i in range(n_boxes):
        w_raw = raw_texts[i]
        if not w_raw or len(w_raw) < 3:
            continue
        for pat_name, pattern in PAYMENT_INDICATOR_PATTERNS.items():
            if re.search(pattern, w_raw, re.IGNORECASE):
                x = max(0, int(data["left"][i] / 2.0) - 4)
                y = max(0, int(data["top"][i] / 2.0) - 4)
                w = min(w_orig - x, int(data["width"][i] / 2.0) + 8)
                h = min(h_orig - y, int(data["height"][i] / 2.0) + 8)

                box_key = (x // 10, y // 10, w // 10, h // 10)
                if box_key in drawn_boxes:
                    continue
                drawn_boxes.append(box_key)

                # Draw clean 2px bounding box (no clumsy text labels above)
                cv2.rectangle(img_bgr, (x, y), (x + w, y + h), color_pay, 2)
                hits["Payment_Indicator"].append(pat_name)
                break

    # 3. Detect and Outline QR Codes with Safe Quiet-Zone Margin
    try:
        detector = cv2.QRCodeDetector()
        val, points, _ = detector.detectAndDecode(img_bgr)
        if val and points is not None:
            pts = points.astype(int)
            qx, qy, qw, qh = cv2.boundingRect(pts)
            # Add generous 25px padding outside the QR code so the quiet zone
            # and corner finder patterns remain 100% untouched and scannable by phone cameras
            pad = 25
            qx1, qy1 = max(0, qx - pad), max(0, qy - pad)
            qx2, qy2 = min(w_orig - 1, qx + qw + pad), min(h_orig - 1, qy + qh + pad)
            color_qr = CATEGORY_COLORS_BGR["QR_Code"]
            cv2.rectangle(img_bgr, (qx1, qy1), (qx2, qy2), color_qr, 2)
            hits["QR_Code"] = [val]
    except Exception:
        pass

    return img_bgr, hits


def ensure_annotated_proof_frame(proof_path: str, force: bool = False) -> str:
    """
    Ensures an annotated version of the proof frame image exists with bounding boxes.
    Returns the path to the annotated image (or the original if annotation fails).
    """
    if not proof_path or not os.path.exists(proof_path):
        return proof_path

    parent = os.path.dirname(proof_path)
    base = os.path.basename(proof_path)
    name, ext = os.path.splitext(base)

    if "_annotated" in name:
        return proof_path

    annotated_path = os.path.join(parent, f"{name}_annotated{ext}")

    if not force and os.path.exists(annotated_path):
        return annotated_path

    try:
        annotated_img, hits = annotate_image(proof_path)
        if annotated_img is not None:
            cv2.imwrite(annotated_path, annotated_img, [cv2.IMWRITE_JPEG_QUALITY, 90])
            return annotated_path
    except Exception as e:
        logging.warning(f"Failed to annotate proof frame {proof_path}: {e}")

    return proof_path
