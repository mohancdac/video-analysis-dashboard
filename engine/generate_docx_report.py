"""
generate_docx_report.py

Generates an official C-DAC / MeitY Technical Assessment Report (.docx) matching the
official updated MeitY/OGAI template specification (e.g., Telegram-OGAI/2026/...):
  - Running Header: MeitY Logo (Left), "Confidential" (Center, Italic), C-DAC Logo (Right)
  - Running Footer: 2-column borderless table: Report ID (Left), Page number (Right)
  - Page 1: Title Cover Page (TECHNICAL ASSESSMENT REPORT / for the / Target : Platform / Report ID)
  - Page 2: Table of Contents (With standard dot leaders)
  - Section 1: Executive summary
      * Purpose of the Report narrative
      * Origin Channel highlights & Web Application highlights
      * Prepared For, Prepared By, Complaint Reference
      * Channels Details:
          - Table 1 (Origin Channel): 5 cols (S.No, Channel, Link, Status, Time Stamp)
          - Table 2 (Promoted Destination): 5 cols (S.No, Promote, Link, Status, Time Stamp)
          - Table 3 (Technical Endpoints): 2 cols (Network Endpoints, SHA256 Cert, Merchant A/C, Dates)
  - Section 2: Brief description (Origin platform narrative & Destination web app narrative)
  - Section 3: Observations (Origin observations & Web app observations, decoded QR evidence)
  - Section 4: Screenshots (Clean narrative legal caption above full-width boxed single-border card with TimeStamp)
  - Annexure - I: Emergency Blocking Inventory Table (9 cols, #A5C9EB header, statutory footnote)
  - Annexure - II: Meeting with the Authority Table (10 cols, multi-tier #A5C9EB & #4D93D9 header, statutory footnotes)
  - Annexure - III (Conditional): Intercepted Payment Gateway Endpoints & Mule Audit Dossiers
"""

import os
import sys
import json
import logging
import hashlib
from datetime import datetime
from pathlib import Path
import re

logger = logging.getLogger(__name__)

from docx import Document
from docx.shared import Inches, Pt, RGBColor, Mm
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT, WD_TAB_LEADER
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls
import docx

# Ensure project root is in sys.path
BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from engine.entity_extractor import extract_forensic_intelligence

KIND_DISPLAY_NAMES = {
    "wallet": "Crypto wallet",
    "upi": "UPI ID",
    "cashier_host": "Payment gateway host",
    "gtm": "Google Tag Manager ID",
    "ga": "Google Analytics ID",
    "gads": "Google Ads ID",
    "adsense": "AdSense ID",
    "fbpixel": "Facebook Pixel ID",
    "tiktok": "Tiktok Pixel ID",
    "clarity": "Clarity Tracking ID",
    "hotjar": "Hotjar ID",
    "tawk": "Tawk Chat ID",
    "intercom": "Intercom ID",
    "livechat": "Livechat ID",
    "sentry": "Sentry ID",
    "firebase": "Firebase Project ID",
    "onesignal": "Onesignal App ID",
    "verify": "Verify",
    "yandex": "Yandex Metrika ID",
    "linkedin": "Linkedin Partner ID",
    "segment": "Segment Write Key",
    "mixpanel": "Mixpanel Token",
    "heap": "Heap ID",
    "amplitude": "Amplitude API Key",
    "hubspot": "Hubspot Portal ID",
    "drift": "Drift ID",
    "clicky": "Clicky Site ID",
    "marketo": "Marketo Munchkin ID",
    "email": "E-mail",
    "telegram": "Telegram",
    "whatsapp": "WhatsApp",
    "domain": "Certificate names the other site",
    "cert": "Same TLS certificate",
    "pubkey": "Same TLS key",
    "ip": "Same server IP",
    "mx": "Same mail server",
    "ns": "Same DNS name-server pair",
    "mention": "Names the other site in its code or API",
    "bundle": "Identical JS/CSS files",
    "api": "Same API endpoints",
    "platform_id": "Affiliate / partner ID",
    "auth_host": "Login backend",
    "host": "Same storage folder",
    "favicon": "Same icon",
    "css_class": "Same style classes",
    "shot": "Same-looking screenshot",
    "global": "Same script variables",
    "title": "Same title",
    "cookie": "Same cookie names",
    "header": "Custom request headers",
    "tech": "Same technology stack",
}

LAYER_DISPLAY_NAMES = {
    "financial": "Payment & Financial",
    "identifier": "Tracking / affiliate IDs",
    "contact": "Contacts",
    "infrastructure": "Dedicated infrastructure",
    "mention": "One site names the other",
    "code": "Application code & APIs",
    "platform": "Platform & Backend hosts",
    "look": "Visual layout & styling",
    "content": "Site metadata & content",
    "stack": "Technology stack & cookies"
}

KIND_WEIGHTS = {
    "wallet": 10, "upi": 10, "cashier_host": 8,
    "gtm": 9, "ga": 9, "gads": 9, "adsense": 9, "fbpixel": 9, "tiktok": 9,
    "clarity": 9, "hotjar": 9, "tawk": 9, "intercom": 9, "livechat": 9,
    "sentry": 9, "firebase": 9, "onesignal": 9, "verify": 9, "yandex": 9,
    "linkedin": 9, "segment": 9, "mixpanel": 9, "heap": 9, "amplitude": 9,
    "hubspot": 9, "drift": 9, "clicky": 9, "marketo": 9,
    "email": 8, "telegram": 8, "whatsapp": 8, "mention": 8, "pubkey": 8,
    "domain": 9, "cert": 7, "ip": 7, "bundle": 7, "api": 7,
    "mx": 6, "platform_id": 6,
    "ns": 5, "auth_host": 8, "host": 5,
    "favicon": 3, "css_class": 3, "shot": 3, "global": 3,
    "title": 2, "cookie": 2, "header": 2, "tech": 2
}



def _add_hyperlink(paragraph, url, text=None, color="0563C1", underline=True, font_name="Cambria", font_size=Pt(9.5), bold=False, tooltip=None):
    """Adds an interactive, clickable hyperlink to a python-docx paragraph with hover tooltip and proper font styling."""
    if not url:
        return None
    display_text = str(text if text is not None else url)
    clean_url = url if ("://" in url or url.startswith("mailto:") or url.startswith("tel:") or url.startswith("ftp:")) else f"https://{url}"
    hover_tip = tooltip or f"Click or Ctrl+Click to open {clean_url}"

    try:
        part = paragraph.part
        r_id = part.relate_to(clean_url, docx.opc.constants.RELATIONSHIP_TYPE.HYPERLINK, is_external=True)

        hyperlink = docx.oxml.shared.OxmlElement('w:hyperlink')
        hyperlink.set(docx.oxml.shared.qn('r:id'), r_id)
        hyperlink.set(docx.oxml.shared.qn('w:tooltip'), hover_tip)
        hyperlink.set(docx.oxml.shared.qn('w:history'), '1')

        new_run = docx.oxml.shared.OxmlElement('w:r')
        rPr = docx.oxml.shared.OxmlElement('w:rPr')

        if font_name:
            rFonts = docx.oxml.shared.OxmlElement('w:rFonts')
            rFonts.set(docx.oxml.shared.qn('w:ascii'), font_name)
            rFonts.set(docx.oxml.shared.qn('w:hAnsi'), font_name)
            rPr.append(rFonts)

        if font_size:
            sz = docx.oxml.shared.OxmlElement('w:sz')
            half_pts = int(font_size.pt * 2) if hasattr(font_size, "pt") else 19
            sz.set(docx.oxml.shared.qn('w:val'), str(half_pts))
            rPr.append(sz)

        if bold:
            b_elem = docx.oxml.shared.OxmlElement('w:b')
            rPr.append(b_elem)

        if color:
            c = docx.oxml.shared.OxmlElement('w:color')
            c.set(docx.oxml.shared.qn('w:val'), color)
            rPr.append(c)

        if underline:
            u = docx.oxml.shared.OxmlElement('w:u')
            u.set(docx.oxml.shared.qn('w:val'), 'single')
            rPr.append(u)

        new_run.append(rPr)
        t = docx.oxml.shared.OxmlElement('w:t')
        t.text = display_text
        t.set(docx.oxml.shared.qn('xml:space'), 'preserve')
        new_run.append(t)

        hyperlink.append(new_run)
        paragraph._p.append(hyperlink)
        return hyperlink
    except Exception:
        r = paragraph.add_run(display_text)
        if font_name:
            r.font.name = font_name
        if font_size:
            r.font.size = font_size
        if bold:
            r.bold = bold
        if underline:
            r.underline = True
        if color:
            try:
                r.font.color.rgb = RGBColor(0x05, 0x63, 0xC1)
            except Exception:
                pass
        return r


def render_text_with_hyperlinks(paragraph, text, font_name="Cambria", font_size=Pt(9.5), bold=False, color=None):
    """Scans text for URLs and writes mixed runs so that every URL is rendered as an interactive clickable hyperlink with tooltip."""
    if not text:
        return

    url_pattern = re.compile(r'(https?://[^\s,;()<>]+|www\.[^\s,;()<>]+|[a-zA-Z0-9-]+\.(?:com|org|net|in|co\.in|games|live|site|xyz|online|vip|top|club|bet|win)[^\s,;()<>*)])')

    last_idx = 0
    for match in url_pattern.finditer(text):
        start, end = match.span()
        if start > last_idx:
            pre_text = text[last_idx:start]
            r = paragraph.add_run(pre_text)
            if font_name:
                r.font.name = font_name
            if font_size:
                r.font.size = font_size
            if bold:
                r.bold = bold
            if color:
                r.font.color.rgb = color

        matched_url = match.group(0).rstrip(".,;:)")
        clean_url = matched_url if ("://" in matched_url or matched_url.startswith("mailto:") or matched_url.startswith("tel:")) else f"https://{matched_url}"
        _add_hyperlink(paragraph, url=clean_url, text=matched_url, font_name=font_name, font_size=font_size, bold=bold)
        last_idx = end

    if last_idx < len(text):
        trailing = text[last_idx:]
        r = paragraph.add_run(trailing)
        if font_name:
            r.font.name = font_name
        if font_size:
            r.font.size = font_size
        if bold:
            r.bold = bold
        if color:
            r.font.color.rgb = color


def _clean_user_facing_text(text: str) -> str:
    """Sanitizes user-facing text to ensure heavy 'forensic' terminology is replaced with clean, natural words."""
    if not text or not isinstance(text, str):
        return text or ""
    text = re.sub(r'\bforensic narrative assessment\b', 'screenshot summary', text, flags=re.IGNORECASE)
    text = re.sub(r'\bforensic assessment\b', 'assessment', text, flags=re.IGNORECASE)
    text = re.sub(r'\bforensic summary\b', 'screenshot summary', text, flags=re.IGNORECASE)
    text = re.sub(r'\bforensic evidence\b', 'clear evidence', text, flags=re.IGNORECASE)
    text = re.sub(r'\bforensic details\b', 'evidence details', text, flags=re.IGNORECASE)
    text = re.sub(r'\bforensic observations\b', 'key observations', text, flags=re.IGNORECASE)
    text = re.sub(r'\bforensic takeaways\b', 'observations & takeaways', text, flags=re.IGNORECASE)
    text = re.sub(r'\bforensic proof frame\b', 'proof frame', text, flags=re.IGNORECASE)
    text = re.sub(r'\bforensics\b', 'investigation', text, flags=re.IGNORECASE)
    text = re.sub(r'\bforensic\b', 'evidence', text, flags=re.IGNORECASE)
    return text


def _set_cell_background(cell, fill_hex):
    """Sets the background color of a docx table cell."""
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = parse_xml(f'<w:shd {nsdecls("w")} w:fill="{fill_hex}"/>')
    tc_pr.append(shd)


def _set_cell_margins(cell, top=100, bottom=100, left=150, right=150):
    """Sets internal padding for a docx table cell in twips."""
    tc_pr = cell._tc.get_or_add_tcPr()
    tc_mar = parse_xml(
        f'<w:tcMar {nsdecls("w")}>'
        f'<w:top w:w="{top}" w:type="dxa"/>'
        f'<w:bottom w:w="{bottom}" w:type="dxa"/>'
        f'<w:left w:w="{left}" w:type="dxa"/>'
        f'<w:right w:w="{right}" w:type="dxa"/>'
        f'</w:tcMar>'
    )
    tc_pr.append(tc_mar)


def _set_table_grid_borders(table, border_color_hex="000000", sz="4"):
    """Sets solid grid borders for a docx table."""
    tblPr = table._tbl.tblPr
    tblBorders = parse_xml(
        f'<w:tblBorders {nsdecls("w")}>'
        f'<w:top w:val="single" w:sz="{sz}" w:space="0" w:color="{border_color_hex}"/>'
        f'<w:left w:val="single" w:sz="{sz}" w:space="0" w:color="{border_color_hex}"/>'
        f'<w:bottom w:val="single" w:sz="{sz}" w:space="0" w:color="{border_color_hex}"/>'
        f'<w:right w:val="single" w:sz="{sz}" w:space="0" w:color="{border_color_hex}"/>'
        f'<w:insideH w:val="single" w:sz="{sz}" w:space="0" w:color="{border_color_hex}"/>'
        f'<w:insideV w:val="single" w:sz="{sz}" w:space="0" w:color="{border_color_hex}"/>'
        f'</w:tblBorders>'
    )
    tblPr.append(tblBorders)


def _prevent_row_split(table):
    """Ensures table rows do not split awkwardly across page breaks."""
    for row in table.rows:
        trPr = row._tr.get_or_add_trPr()
        trPr.append(parse_xml(f'<w:cantSplit {nsdecls("w")}/>'))


def get_logo_path(logo_name):
    """Locates logo assets in project directories, prioritizing official high-res OGAI logos."""
    possible_paths = [
        os.path.join(BASE_DIR, "engine", "assets", "meity-logo-ogai.png") if "meity" in logo_name.lower() else os.path.join(BASE_DIR, "engine", "assets", "cdac-logo-ogai.png"),
        os.path.join(BASE_DIR, "engine", "assets", logo_name),
        os.path.join(BASE_DIR, "assets", logo_name),
        os.path.join("engine", "assets", logo_name),
        os.path.join("assets", logo_name),
        f"/tmp/word/media/{logo_name}"
    ]
    for p in possible_paths:
        if p and os.path.exists(p):
            return p
    return None


def _prepare_proof_image(img_path):
    """
    Auto-detects and crops empty letterbox/pillarbox canvas margins (e.g. mobile 
    viewports rendered inside a 1920x1080 desktop canvas). Returns (image_path, is_portrait).
    """
    if not img_path or not os.path.exists(img_path):
        return img_path, False
    try:
        from PIL import Image
        import numpy as np
        im = Image.open(img_path)
        arr = np.array(im)
        col_std = np.std(arr, axis=(0, 2))
        content_cols = np.where(col_std > 12)[0]
        if len(content_cols) and (content_cols[-1] - content_cols[0]) < arr.shape[1] * 0.70:
            x0 = max(0, content_cols[0] - 6)
            x1 = min(arr.shape[1], content_cols[-1] + 6)
            cropped = im.crop((x0, 0, x1, arr.shape[0]))
            base, ext = os.path.splitext(img_path)
            out_p = f"{base}_cropped{ext}"
            cropped.save(out_p, quality=95)
            is_portrait = (cropped.height > cropped.width * 1.05)
            return out_p, is_portrait
        is_portrait = (im.height > im.width * 1.05)
        return img_path, is_portrait
    except Exception:
        return img_path, False


def format_gov_date(dt_val, fmt="full"):
    """
    Formats dates according to official MeitY/OGAI reporting styles:
      - 'full': '08, October 2026'
      - 'short': '08 Oct 2026'
      - 'timestamp': '08 Oct 2026 15:45:21 IST'
      - 'numeric': '29062026' (DDMMYYYY)
      - 'month_yr': '08Oct2026' (DDMonYYYY)
    """
    parsed = None
    if isinstance(dt_val, datetime):
        parsed = dt_val
    elif dt_val and str(dt_val).strip() and str(dt_val).strip().upper() not in ["N/A", "NONE", "UNKNOWN"]:
        raw = str(dt_val).strip()
        for pattern in ["%Y-%m-%d", "%d-%m-%Y", "%Y/%m/%d", "%d/%m/%Y", "%d %b %Y", "%d %B %Y", "%Y%m%d", "%d%m%Y"]:
            try:
                parsed = datetime.strptime(raw, pattern)
                break
            except Exception:
                pass

    if not parsed:
        parsed = datetime.now()

    if fmt == "full":
        return f"{parsed.strftime('%d')},  {parsed.strftime('%B')} {parsed.strftime('%Y')}"
    elif fmt == "short":
        return parsed.strftime("%d %b %Y")
    elif fmt == "timestamp":
        return parsed.strftime("%d %b %Y %H:%M:%S IST")
    elif fmt == "numeric":
        return parsed.strftime("%d%m%Y")
    elif fmt == "month_yr":
        day_str = parsed.strftime("%d")
        mon_str = parsed.strftime("%b")
        yr_str = parsed.strftime("%Y")
        return f"{day_str}{mon_str}{yr_str}"
    return parsed.strftime("%d %B %Y")


def build_report_id(task_id, complaint_id, complaint_date, target_domain, completion_datetime=None, prefix=None):
    """
    Constructs standardized Report ID according to official OGAI template specification:
    Format: {Prefix}-OGAI/{Year}/{ComplaintPart}-{AssignedDate}-{TargetSlug}-{CompletionDate}
    Example: Telegram-OGAI/2026/94-29062026-JungliWin1-08Oct2026
             Web-OGAI/2026/391-09102026-Cricaza247-09Oct2026
    """
    if completion_datetime is None:
        completion_datetime = datetime.now()

    # Determine Prefix (Telegram, YouTube, or Web)
    if not prefix:
        dom_lower = str(target_domain or "").lower()
        if "t.me" in dom_lower or "telegram" in dom_lower:
            prefix = "Telegram"
        elif "youtube" in dom_lower or "youtu.be" in dom_lower:
            prefix = "YouTube"
        else:
            prefix = "Web"

    cid_str = str(complaint_id or "").strip()
    year_str = str(completion_datetime.year)

    if complaint_date and len(str(complaint_date).strip()) >= 4:
        cdate_raw = str(complaint_date).strip()
        parsed_yr = None
        for fmt in ["%Y-%m-%d", "%d-%m-%Y", "%Y/%m/%d", "%d/%m/%Y"]:
            try:
                parsed_yr = datetime.strptime(cdate_raw, fmt).year
                break
            except Exception:
                pass
        if parsed_yr:
            year_str = str(parsed_yr)
        elif len(cdate_raw) >= 4 and cdate_raw[:4].isdigit() and int(cdate_raw[:4]) > 2000:
            year_str = cdate_raw[:4]
        elif len(cdate_raw) >= 4 and cdate_raw[-4:].isdigit() and int(cdate_raw[-4:]) > 2000:
            year_str = cdate_raw[-4:]

    # Clean Complaint Part
    if not cid_str or cid_str.upper() in ["N/A", "GENERAL", "NONE", "UNKNOWN", ""]:
        complaint_part = str(task_id or "100")
    elif "-" in cid_str:
        # e.g. "94-2026" -> extract first part
        complaint_part = cid_str.split("-")[0].strip()
    elif "/" in cid_str:
        complaint_part = cid_str.split("/")[-1].strip()
    else:
        complaint_part = cid_str

    assigned_date_str = format_gov_date(complaint_date, fmt="numeric")

    # Clean domain slug
    dom = (target_domain or "target").strip()
    dom = dom.replace("https://", "").replace("http://", "").replace("www.", "").split("/")[0]
    dom_slug = dom.split(".")[0] if "." in dom else dom
    clean_domain_slug = "".join(c for c in dom_slug if c.isalnum() or c in "-_")
    if not clean_domain_slug:
        clean_domain_slug = "TargetApp"
    else:
        clean_domain_slug = clean_domain_slug[0].upper() + clean_domain_slug[1:]

    completion_date_str = format_gov_date(completion_datetime, fmt="month_yr")

    return f"{prefix}-OGAI/{year_str}/{complaint_part}-{assigned_date_str}-{clean_domain_slug}-{completion_date_str}"


def format_time_val(s):
    """Formats numeric seconds into human-readable time."""
    try:
        s = float(s)
        if s < 60:
            sec = int(round(s))
            return f"{sec} sec"
        m = int(s // 60)
        sec = int(round(s % 60))
        if sec == 60:
            m += 1
            sec = 0
        if sec == 0:
            return f"{m} min"
        return f"{m} min {sec} sec"
    except Exception:
        return f"{s}"


def generate_segment_caption(seg, target_name, proof_cache=None):
    """
    Synthesizes a clean legal narrative caption for a captured proof frame,
    prioritizing the authentic vision summary generated by the LM Studio
    local vision model (google/gemma-4-e4b), matching Section 69A court evidence standards.
    """
    proof_path = seg.get("proof_frame", "")
    if proof_cache is not None and proof_path in proof_cache:
        return proof_cache[proof_path]

    ai_sum = seg.get("ai_summary", "")
    ai_sum_str = str(ai_sum or "").strip()
    sum_lower = ai_sum_str.lower()

    extracted_narrative = None

    # 1. Check if seg already contains an authentic Gemma-4B narrative
    is_heuristic = (
        "automated heuristic detection" in sum_lower or 
        "automated detection" in sum_lower or 
        "unrendered or blank frame" in sum_lower or
        not ai_sum_str
    )

    if not is_heuristic:
        if "**Screenshot Summary**" in ai_sum_str or "**screenshot summary**" in sum_lower:
            for marker in ["**Screenshot Summary**", "**screenshot summary**", "**Screenshot summary**"]:
                if marker in ai_sum_str:
                    part = ai_sum_str.split(marker)[-1].strip()
                    clean = re.sub(r'[*_#]', '', part).strip()
                    if len(clean) > 25 and not clean.lower().startswith("general navigation"):
                        extracted_narrative = clean
                    break
        elif len(ai_sum_str) > 30 and not ai_sum_str.startswith("*"):
            clean = re.sub(r'[*_#]', '', ai_sum_str).strip()
            if len(clean) > 25:
                extracted_narrative = clean

    # 2. If no authentic Gemma-4B narrative exists yet, invoke LM Studio google/gemma-4-e4b on-demand (budgeted max 2 per report generation)
    if not extracted_narrative and proof_path and os.path.exists(proof_path):
        on_demand_count = proof_cache.get("__on_demand_count__", 0) if proof_cache is not None else 0
        if on_demand_count < 2:
            try:
                from engine.llm_summary import generate_gemma4b_screenshot_caption
                gemma_caption = generate_gemma4b_screenshot_caption(
                    image_path=proof_path,
                    ocr_text=seg.get("ocr_text", ""),
                    target_name=target_name
                )
                if proof_cache is not None:
                    proof_cache["__on_demand_count__"] = on_demand_count + 1

                if gemma_caption and len(gemma_caption.strip()) > 25:
                    extracted_narrative = gemma_caption.strip()

                    # Permanently enrich seg["ai_summary"] so segment_verdicts.json gets updated
                    bet_hits = seg.get("betting_hits", [])
                    tx_hits = seg.get("banking_hits", [])
                    bet_str = ", ".join(bet_hits).title() if bet_hits else "None detected"
                    tx_str = ", ".join(tx_hits).title() if tx_hits else "None detected"
                    seg["ai_summary"] = (
                        "**Extracted Keywords**\n\n"
                        f"* **Betting Signals:** {bet_str}\n"
                        f"* **Transaction Signals:** {tx_str}\n\n"
                        "**Screenshot Summary**\n"
                        f"{extracted_narrative}"
                    )
                    seg["gemma_caption"] = extracted_narrative
            except Exception as e:
                logger.warning(f"Error calling on-demand Gemma-4B caption for {proof_path}: {e}")

    if extracted_narrative:
        clean_narrative = " ".join([l.strip() for l in extracted_narrative.splitlines() if l.strip()])
        if proof_cache is not None and proof_path:
            proof_cache[proof_path] = clean_narrative
        return clean_narrative

    # 3. Fallback only if LM Studio is offline or proof frame is missing
    banking = seg.get("banking_context", 0.0)
    crypto = seg.get("crypto_context", 0.0)
    betting = seg.get("betting_context", 0.0)
    likely = seg.get("transaction_likely", 0.0)
    qr = seg.get("qr_detected", False)

    if qr or "qr code" in sum_lower or "upi deposit" in sum_lower:
        fallback = "The deposit cashier interface generates a dynamic UPI payment QR code and merchant gateway routing for completing player deposits."
    elif crypto >= 35 or "usdt" in sum_lower or "tron" in sum_lower or "crypto" in sum_lower:
        fallback = "The cryptocurrency deposit section provides USDT through the TRON TRC-20 network with a designated deposit wallet address and QR payment mechanism."
    elif banking >= 35 or likely >= 35 or "fiat" in sum_lower or "deposit" in sum_lower or "recharge" in sum_lower:
        fallback = "The deposit interface provides Indian Rupee as a fiat currency and displays multiple available third-party payment providers."
    elif "vip" in sum_lower or "loyalty" in sum_lower or "bonus" in sum_lower or "bronze" in sum_lower:
        fallback = "The VIP Loyalty Programme displays progressive membership levels, recharge incentives, and associated bonus benefits."
    elif betting >= 35 or "sport" in sum_lower or "cricket" in sum_lower or "football" in sum_lower or "odds" in sum_lower or "market" in sum_lower:
        fallback = "The sports section displays live and upcoming sporting events with multiple betting markets and selectable wagering odds."
    elif "casino" in sum_lower or "slot" in sum_lower or "roulette" in sum_lower or "andar bahar" in sum_lower:
        fallback = "The web application provides sections for interactive casino gaming, live dealers, and real-money wagering activities."
    elif "register" in sum_lower or "login" in sum_lower or "signup" in sum_lower or "account" in sum_lower:
        fallback = "The user registration and authentication workflow enables prospective users to create gambling accounts and enter referral codes."
    elif "telegram" in sum_lower or "channel" in sum_lower or "promo" in sum_lower:
        fallback = f"Promotional content advertises the {target_name} gambling platform through direct registration links, recharge offers, and instructions."
    else:
        fallback = f"The {target_name} interface displays active gaming content, navigation menus, and operational user features."

    if proof_cache is not None and proof_path:
        proof_cache[proof_path] = fallback
    return fallback


def generate_docx_report(output_dir, task_id=None, complaint_id=None, complaint_date=None):
    """
    Generates an official C-DAC / MeitY Technical Assessment Report (.docx)
    matching the exact structure, styles, and annexures of the official OGAI template.
    """
    if isinstance(output_dir, (int, str)):
        cand = str(output_dir).strip()
        if not cand.startswith("outputs") and os.path.isdir(os.path.join("outputs", cand)):
            output_dir = os.path.join("outputs", cand)
            if not task_id:
                task_id = cand
        elif os.path.isdir(cand):
            output_dir = cand
            if not task_id:
                base = os.path.basename(os.path.abspath(output_dir))
                if base.isdigit():
                    task_id = base
        elif cand.isdigit():
            task_id = cand
            output_dir = os.path.join("outputs", cand)

    os.makedirs(output_dir, exist_ok=True)
    out_path = os.path.join(output_dir, "evidence_report.docx")

    if not task_id:
        base_name = os.path.basename(os.path.abspath(output_dir))
        task_id = base_name if base_name.isdigit() else "100"

    # Extract forensic intelligence
    intel = extract_forensic_intelligence(output_dir, task_id=task_id, complaint_id=complaint_id, complaint_date=complaint_date)
    case_meta = intel["case_metadata"]
    mule = intel["mule_financial_intelligence"]
    qr_data = intel["qr_evidence"]
    legal_data = intel.get("legal_corporate_intelligence", {})
    social_intel = intel.get("social_intelligence", {})
    yt_intel = intel.get("youtube_intelligence")

    # Fetch Syndicate & Cross-Platform Similarity Intelligence
    similar_sites = []
    sim_rep = None
    if task_id and str(task_id).isdigit():
        try:
            from similarity_check.pipeline import task_report
            sim_rep = task_report(int(task_id))
            if sim_rep and sim_rep.get("status") == "ready":
                similar_sites = sim_rep.get("similar", [])
        except Exception as e:
            logging.debug(f"Similarity check lookup failed: {e}")

    if not complaint_id:
        complaint_id = case_meta.get("complaint_id")
    if not complaint_date:
        complaint_date = case_meta.get("complaint_date")

    # Target Domain & Platform Type
    target_domain = case_meta.get("target_domain") or "Target Platform"
    target_url = case_meta.get("target_url") or (f"https://{target_domain}" if "://" not in target_domain else target_domain)
    red_dom = intel.get("redirected_exchange_domain") or case_meta.get("redirected_exchange_domain")

    # Identify if Origin is Telegram, YouTube, or direct Web
    is_telegram_origin = "t.me" in target_domain.lower() or "telegram" in target_domain.lower() or "t.me" in target_url.lower()
    is_youtube_origin = bool(yt_intel) or "youtube" in target_domain.lower() or "youtu.be" in target_domain.lower()

    if is_telegram_origin:
        origin_type_str = "Telegram Channel"
        report_prefix = "Telegram"
    elif is_youtube_origin:
        origin_type_str = "YouTube Promotion"
        report_prefix = "YouTube"
    else:
        origin_type_str = "Web Application"
        report_prefix = "Web"

    # Load segment data
    segments = []
    seg_json_path = os.path.join(output_dir, "segment_verdicts.json")
    if os.path.exists(seg_json_path):
        try:
            with open(seg_json_path, "r", encoding="utf-8") as f:
                segments = json.load(f)
        except Exception:
            pass

    if not isinstance(segments, list):
        segments = []
    else:
        segments = [s for s in segments if isinstance(s, dict)]

    # Load OCR text for dynamic evidence checking
    ocr_text = ""
    ocr_file = os.path.join(output_dir, "ocr_output.txt")
    if os.path.exists(ocr_file):
        try:
            with open(ocr_file, "r", encoding="utf-8", errors="ignore") as f:
                ocr_text = f.read()
        except Exception:
            pass
    ocr_lower = ocr_text.lower()

    detected_sports = []
    for sp in ["cricket", "football", "tennis", "kabaddi", "esports", "basketball"]:
        if sp in ocr_lower:
            detected_sports.append(sp.capitalize())

    detected_casinos = []
    for cas in ["roulette", "blackjack", "baccarat", "aviator", "andar bahar", "teen patti", "dragon tiger", "live casino"]:
        if cas in ocr_lower:
            detected_casinos.append(cas.title())
    if "evolution" in ocr_lower and "Evolution Live Dealer" not in detected_casinos:
        detected_casinos.append("Evolution Live Dealer")

    has_sports = bool(detected_sports or "sportsbook" in ocr_lower or "bet" in ocr_lower)
    has_casino = bool(detected_casinos or "casino" in ocr_lower)

    # Load betting scores
    betting_scores = []
    bet_scores_file = os.path.join(output_dir, "betting_segment_scores.json")
    if os.path.exists(bet_scores_file):
        try:
            with open(bet_scores_file, "r") as f:
                betting_scores = json.load(f)
        except Exception:
            pass

    # Dates
    curr_dt = datetime.now()
    complaint_date_disp = format_gov_date(complaint_date, fmt="full")
    testing_date_disp = format_gov_date(curr_dt, fmt="full")
    report_gen_date_disp = format_gov_date(curr_dt, fmt="full")
    timestamp_table_disp = format_gov_date(curr_dt, fmt="timestamp")
    assessment_date_disp = format_gov_date(curr_dt, fmt="short")

    # Standardized Report ID
    raw_report_id = build_report_id(
        task_id=task_id,
        complaint_id=complaint_id,
        complaint_date=complaint_date,
        target_domain=target_domain,
        completion_datetime=curr_dt,
        prefix=report_prefix
    )

    doc = Document()

    # Apply A4 Page Setup and Margins matching official template
    for section in doc.sections:
        section.page_width = Mm(210)
        section.page_height = Mm(297)
        section.top_margin = Inches(1.0)
        section.bottom_margin = Inches(1.0)
        section.left_margin = Inches(1.0)
        section.right_margin = Inches(1.0)
        section.header_distance = Inches(0.5)
        section.footer_distance = Inches(0.64)

    # Configure Default Font
    normal_style = doc.styles['Normal']
    normal_style.font.name = 'Cambria'
    normal_style.font.size = Pt(11)
    normal_style.font.color.rgb = RGBColor(26, 26, 26)

    # -------------------------------------------------------------
    # RUNNING HEADER (Exact floating anchor layout matching reference docx)
    # -------------------------------------------------------------
    sec = doc.sections[0]
    header = sec.header

    meity_path = get_logo_path("meity-logo-ogai.png") or get_logo_path("meity-logo.png") or get_logo_path("meity logo.jpeg")
    cdac_path = get_logo_path("cdac-logo-ogai.png") or get_logo_path("cdac-logo.png") or get_logo_path("cdac logo.jpeg")

    # Register pictures in header relationship table
    p_dummy = header.paragraphs[0]
    r_m = p_dummy.add_run()
    shp_m = r_m.add_picture(meity_path)
    r_c = p_dummy.add_run()
    shp_c = r_c.add_picture(cdac_path)

    rId_meity = shp_m._inline.xpath('.//a:blip/@r:embed')[0]
    rId_cdac = shp_c._inline.xpath('.//a:blip/@r:embed')[0]

    # Clear dummy elements and replace with exact reference XML
    header._element.clear()

    header_xml = f'''<w:hdr xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"
       xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"
       xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"
       xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"
       xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture">
  <w:p>
    <w:pPr>
      <w:tabs>
        <w:tab w:val="center" w:leader="none" w:pos="4680"/>
        <w:tab w:val="right" w:leader="none" w:pos="9360"/>
      </w:tabs>
      <w:jc w:val="left"/>
    </w:pPr>
    <w:r>
      <w:drawing>
        <wp:anchor allowOverlap="1" behindDoc="0" distB="0" distT="0" distL="114300" distR="114300" hidden="0" layoutInCell="1" locked="0" relativeHeight="0" simplePos="0">
          <wp:simplePos x="0" y="0"/>
          <wp:positionH relativeFrom="column">
            <wp:posOffset>-914385</wp:posOffset>
          </wp:positionH>
          <wp:positionV relativeFrom="paragraph">
            <wp:posOffset>-342882</wp:posOffset>
          </wp:positionV>
          <wp:extent cx="1633538" cy="496265"/>
          <wp:effectExtent b="0" l="0" r="0" t="0"/>
          <wp:wrapNone/>
          <wp:docPr id="17" name="meity-logo-ogai.png"/>
          <a:graphic>
            <a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture">
              <pic:pic>
                <pic:nvPicPr>
                  <pic:cNvPr id="0" name="meity-logo-ogai.png"/>
                  <pic:cNvPicPr preferRelativeResize="0"/>
                </pic:nvPicPr>
                <pic:blipFill>
                  <a:blip r:embed="{rId_meity}"/>
                  <a:stretch><a:fillRect/></a:stretch>
                </pic:blipFill>
                <pic:spPr>
                  <a:xfrm><a:off x="0" y="0"/><a:ext cx="1633538" cy="496265"/></a:xfrm>
                  <a:prstGeom prst="rect"/><a:ln/>
                </pic:spPr>
              </pic:pic>
            </a:graphicData>
          </a:graphic>
        </wp:anchor>
      </w:drawing>
    </w:r>
    <w:r>
      <w:drawing>
        <wp:anchor allowOverlap="1" behindDoc="0" distB="0" distT="0" distL="114300" distR="114300" hidden="0" layoutInCell="1" locked="0" relativeHeight="0" simplePos="0">
          <wp:simplePos x="0" y="0"/>
          <wp:positionH relativeFrom="column">
            <wp:posOffset>5562600</wp:posOffset>
          </wp:positionH>
          <wp:positionV relativeFrom="paragraph">
            <wp:posOffset>-342882</wp:posOffset>
          </wp:positionV>
          <wp:extent cx="804863" cy="567771"/>
          <wp:effectExtent b="0" l="0" r="0" t="0"/>
          <wp:wrapNone/>
          <wp:docPr id="18" name="cdac-logo-ogai.png"/>
          <a:graphic>
            <a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture">
              <pic:pic>
                <pic:nvPicPr>
                  <pic:cNvPr id="0" name="cdac-logo-ogai.png"/>
                  <pic:cNvPicPr preferRelativeResize="0"/>
                </pic:nvPicPr>
                <pic:blipFill>
                  <a:blip r:embed="{rId_cdac}"/>
                  <a:stretch><a:fillRect/></a:stretch>
                </pic:blipFill>
                <pic:spPr>
                  <a:xfrm><a:off x="0" y="0"/><a:ext cx="804863" cy="567771"/></a:xfrm>
                  <a:prstGeom prst="rect"/><a:ln/>
                </pic:spPr>
              </pic:pic>
            </a:graphicData>
          </a:graphic>
        </wp:anchor>
      </w:drawing>
    </w:r>
  </w:p>
  <w:p>
    <w:pPr>
      <w:jc w:val="center"/>
    </w:pPr>
    <w:r>
      <w:rPr>
        <w:rFonts w:ascii="Cambria" w:cs="Cambria" w:eastAsia="Cambria" w:hAnsi="Cambria"/>
        <w:i w:val="1"/>
        <w:sz w:val="22"/>
        <w:szCs w:val="22"/>
      </w:rPr>
      <w:t xml:space="preserve">Confidential</w:t>
    </w:r>
  </w:p>
</w:hdr>'''

    new_hdr = parse_xml(header_xml)
    for child in list(new_hdr):
        header._element.append(child)

    # -------------------------------------------------------------
    # RUNNING FOOTER (Exact matching table layout from reference docx)
    # -------------------------------------------------------------
    footer = sec.footer
    footer._element.clear()

    footer_xml = f'''<w:ftr xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:tbl>
    <w:tblPr>
      <w:tblW w:w="8180.0" w:type="dxa"/>
      <w:jc w:val="left"/>
      <w:tblInd w:w="785.0" w:type="dxa"/>
      <w:tblBorders>
        <w:top w:val="none" w:sz="0" w:space="0" w:color="auto"/>
        <w:left w:val="none" w:sz="0" w:space="0" w:color="auto"/>
        <w:bottom w:val="none" w:sz="0" w:space="0" w:color="auto"/>
        <w:right w:val="none" w:sz="0" w:space="0" w:color="auto"/>
        <w:insideH w:val="none" w:sz="0" w:space="0" w:color="auto"/>
        <w:insideV w:val="none" w:sz="0" w:space="0" w:color="auto"/>
      </w:tblBorders>
      <w:tblLayout w:type="fixed"/>
    </w:tblPr>
    <w:tblGrid>
      <w:gridCol w:w="7362"/>
      <w:gridCol w:w="818"/>
    </w:tblGrid>
    <w:tr>
      <w:trPr>
        <w:cantSplit w:val="0"/>
        <w:trHeight w:val="326" w:hRule="atLeast"/>
      </w:trPr>
      <w:tc>
        <w:tcPr/>
        <w:p>
          <w:pPr>
            <w:spacing w:after="0" w:lineRule="auto"/>
          </w:pPr>
          <w:r>
            <w:rPr>
              <w:rFonts w:ascii="Cambria" w:cs="Cambria" w:eastAsia="Cambria" w:hAnsi="Cambria"/>
              <w:sz w:val="20"/>
              <w:szCs w:val="20"/>
            </w:rPr>
            <w:t xml:space="preserve">                   {raw_report_id}</w:t>
          </w:r>
        </w:p>
      </w:tc>
      <w:tc>
        <w:tcPr/>
        <w:p>
          <w:pPr>
            <w:spacing w:after="0" w:lineRule="auto"/>
            <w:jc w:val="right"/>
          </w:pPr>
          <w:r>
            <w:rPr>
              <w:rFonts w:ascii="Cambria" w:cs="Cambria" w:eastAsia="Cambria" w:hAnsi="Cambria"/>
              <w:sz w:val="20"/>
              <w:szCs w:val="20"/>
            </w:rPr>
            <w:fldChar w:fldCharType="begin"/>
            <w:instrText xml:space="preserve">PAGE</w:instrText>
            <w:fldChar w:fldCharType="separate"/>
            <w:fldChar w:fldCharType="end"/>
          </w:r>
        </w:p>
      </w:tc>
    </w:tr>
  </w:tbl>
  <w:p>
    <w:pPr>
      <w:spacing w:before="0" w:after="0" w:line="276" w:lineRule="auto"/>
      <w:jc w:val="left"/>
    </w:pPr>
  </w:p>
</w:ftr>'''

    new_ftr = parse_xml(footer_xml)
    for child in list(new_ftr):
        footer._element.append(child)

    # -------------------------------------------------------------
    # PAGE 1: TITLE COVER PAGE
    # -------------------------------------------------------------
    p_cov_space = doc.add_paragraph()
    p_cov_space.paragraph_format.space_before = Pt(110)

    p_title = doc.add_paragraph()
    p_title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_title.paragraph_format.space_after = Pt(10)
    r_t = p_title.add_run("TECHNICAL ASSESSMENT REPORT")
    r_t.bold = True
    r_t.underline = True
    r_t.font.size = Pt(17)
    r_t.font.name = "Cambria"
    r_t.font.color.rgb = RGBColor(26, 26, 26)

    p_for = doc.add_paragraph()
    p_for.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_for.paragraph_format.space_after = Pt(10)
    r_for = p_for.add_run("for the")
    r_for.bold = True
    r_for.underline = True
    r_for.font.size = Pt(17)
    r_for.font.name = "Cambria"
    r_for.font.color.rgb = RGBColor(26, 26, 26)

    # Target Subject on Cover
    target_subject_title = target_domain
    if is_telegram_origin:
        target_subject_title = f"{target_domain} : Telegram Channel"
    elif is_youtube_origin:
        ch_name = yt_intel.get("channel_name") if yt_intel else target_domain
        target_subject_title = f"{ch_name} : YouTube Video Promotion"
    else:
        target_subject_title = f"{target_domain} : Web Application"

    p_subj = doc.add_paragraph()
    p_subj.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_subj.paragraph_format.space_after = Pt(16)
    r_subj = p_subj.add_run(target_subject_title)
    r_subj.bold = True
    r_subj.underline = True
    r_subj.font.size = Pt(17)
    r_subj.font.name = "Cambria"
    r_subj.font.color.rgb = RGBColor(26, 26, 26)

    p_cov_id = doc.add_paragraph()
    p_cov_id.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_cov_id.paragraph_format.space_after = Pt(20)
    r_cid = p_cov_id.add_run(raw_report_id)
    r_cid.bold = True
    r_cid.underline = True
    r_cid.font.size = Pt(13)
    r_cid.font.name = "Cambria"
    r_cid.font.color.rgb = RGBColor(26, 26, 26)

    doc.add_page_break()

    # -------------------------------------------------------------
    # PAGE 2: TABLE OF CONTENTS
    # -------------------------------------------------------------
    p_toc_hdr = doc.add_paragraph()
    p_toc_hdr.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_toc_hdr.paragraph_format.space_before = Pt(24)
    p_toc_hdr.paragraph_format.space_after = Pt(28)
    r_thdr = p_toc_hdr.add_run("TABLE OF CONTENTS")
    r_thdr.bold = True
    r_thdr.font.size = Pt(17)
    r_thdr.font.name = "Cambria"
    r_thdr.font.color.rgb = RGBColor(26, 26, 26)

    cf_path = os.path.join(output_dir, "crawler_forensics.json")
    has_deep_gateway_telemetry = False
    if os.path.exists(cf_path):
        try:
            with open(cf_path, "r", encoding="utf-8") as f:
                c_data = json.load(f)
                if c_data.get("payment_apis") or c_data.get("gateway_audit_records") or c_data.get("network_endpoints"):
                    has_deep_gateway_telemetry = True
        except Exception:
            pass

    has_cashier_intel = bool(
        mule.get("beneficiary_upi_ids") or
        mule.get("crypto_wallets") or
        qr_data.get("qr_detected") or
        mule.get("payment_modes_supported") or
        intel.get("betting_platform", {}).get("official_whatsapps")
    )

    toc_items = [
        ("1. Executive summary", "3"),
        ("2. Brief description", "4"),
        ("3. Observations", "4"),
    ]
    curr_page = 5
    if similar_sites:
        toc_items.append(("   3.1 Syndicate Infrastructure & Similarity Analysis", str(curr_page)))
        curr_page += 1
    if has_cashier_intel:
        toc_items.append(("   3.2 Cashier Flow & Payment Account Intelligence", str(curr_page)))
        curr_page += 1
    toc_items.append(("4. Screenshots", str(curr_page)))
    curr_page += 1
    toc_items.append(("Annexure - I", str(curr_page)))
    curr_page += 1
    toc_items.append(("Annexure - II (Meeting with the Authority)", str(curr_page)))
    if has_deep_gateway_telemetry:
        curr_page += 1
        toc_items.append(("Annexure - III (Payment Gateway & Network Telemetry Dossiers)", str(curr_page)))

    for item_text, page_num in toc_items:
        p_item = doc.add_paragraph()
        p_item.paragraph_format.space_before = Pt(6)
        p_item.paragraph_format.space_after = Pt(6)
        p_item.paragraph_format.tab_stops.add_tab_stop(Inches(6.5), WD_TAB_ALIGNMENT.RIGHT, WD_TAB_LEADER.DOTS)

        r_title = p_item.add_run(item_text)
        r_title.bold = True
        r_title.font.size = Pt(11)
        r_title.font.name = "Cambria"

        p_item.add_run("\t")

        r_pg = p_item.add_run(page_num)
        r_pg.bold = True
        r_pg.font.size = Pt(11)
        r_pg.font.name = "Cambria"

    doc.add_page_break()

    # -------------------------------------------------------------
    # SECTION 1: EXECUTIVE SUMMARY
    # -------------------------------------------------------------
    h1 = doc.add_paragraph()
    h1.paragraph_format.space_before = Pt(14)
    h1.paragraph_format.space_after = Pt(6)
    r_h1 = h1.add_run("1. Executive summary")
    r_h1.bold = True
    r_h1.font.size = Pt(14)
    r_h1.font.name = "Cambria"
    r_h1.font.color.rgb = RGBColor(54, 96, 145)

    # Purpose of the Report
    p_purp_lbl = doc.add_paragraph()
    p_purp_lbl.paragraph_format.space_before = Pt(4)
    p_purp_lbl.paragraph_format.space_after = Pt(2)
    r_plbl = p_purp_lbl.add_run("Purpose of the Report:")
    r_plbl.bold = True
    r_plbl.font.name = "Cambria"
    r_plbl.font.size = Pt(11)

    p_purp_val = doc.add_paragraph()
    p_purp_val.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    p_purp_val.paragraph_format.space_before = Pt(0)
    p_purp_val.paragraph_format.space_after = Pt(3)
    p_purp_val.add_run(
        f"The purpose of this report is to provide the technical assessment of the {target_domain} ({origin_type_str}), "
        f"to determine whether it is an online money game or otherwise, and to categorise the channel/application accordingly."
    )

    # Dynamic Highlights (Origin Platform vs Destination Web App)
    p_orig_hdr = doc.add_paragraph()
    p_orig_hdr.paragraph_format.space_before = Pt(3)
    p_orig_hdr.paragraph_format.space_after = Pt(1)
    r_ohdr = p_orig_hdr.add_run(f"{origin_type_str} - {target_domain}:")
    r_ohdr.bold = True
    r_ohdr.font.name = "Cambria"
    r_ohdr.font.size = Pt(11)

    origin_bullets = [
        f"{target_domain} channel/interface promotes an online gambling platform through direct registration links containing referral parameters.",
        "The platform advertises recharge incentives, deposit bonuses, and promotional bonus benefits to attract users to the gaming service.",
        "Registration instructions and betting guidance are provided through promotional content to facilitate new user account creation."
    ]
    if red_dom:
        origin_bullets.append(
            f"The platform initially provides an access link; however, upon user interaction/authentication, it redirects to a different exchange URL ({red_dom}), through which the live gambling service is accessed."
        )
    for b in origin_bullets:
        p_b = doc.add_paragraph(style='List Bullet')
        p_b.paragraph_format.space_before = Pt(0)
        p_b.paragraph_format.space_after = Pt(1.5)
        r_b = p_b.add_run(b)
        r_b.font.name = "Cambria"
        r_b.font.size = Pt(10)

    # Web Application Highlights
    promoted_game_name = (red_dom or target_domain).split(".")[0].capitalize()
    p_app_hdr = doc.add_paragraph()
    p_app_hdr.paragraph_format.space_before = Pt(3)
    p_app_hdr.paragraph_format.space_after = Pt(1)
    r_ahdr = p_app_hdr.add_run(f"Web Application: ({promoted_game_name})")
    r_ahdr.bold = True
    r_ahdr.font.name = "Cambria"
    r_ahdr.font.size = Pt(11)

    modes = mule.get("payment_modes_supported", [])
    crypto_list = mule.get("crypto_wallets", [])
    upis = mule.get("beneficiary_upi_ids", [])
    has_utr = mule.get("mandatory_utr_verification", False)
    was = intel.get("betting_platform", {}).get("official_whatsapps", [])
    apk_data = intel.get("apk_evidence", {})

    app_bullets = []
    # 1. Offering catalog
    offerings = []
    if has_sports and detected_sports:
        offerings.append(f"sports wagering ({', '.join(detected_sports[:3])})")
    elif has_sports:
        offerings.append("sports wagering and betting exchanges")
    if has_casino and detected_casinos:
        offerings.append(f"live interactive casino games ({', '.join(detected_casinos[:3])})")
    elif has_casino:
        offerings.append("live casino and table games")
    if not offerings:
        offerings = ["online gambling and casino wagering"]
    app_bullets.append(f"{promoted_game_name} web application provides dedicated facilities for {' and '.join(offerings)} alongside player account management.")

    # 2. Sports fixtures or casino tables
    if has_sports:
        app_bullets.append("The platform displays active real-time sporting fixtures with live betting markets, back/lay options, and selectable wagering odds.")
    elif has_casino:
        app_bullets.append("The platform provides real-time live dealer streams and betting tables with active staking options.")

    # 3. Deposit functionality (Strictly evidence-grounded)
    if upis or "UPI" in modes or "IMPS" in modes:
        pay_str = f"Indian Rupee (INR) via UPI (identified VPA: {upis[0]})" if upis else "Indian Rupee (INR) via UPI / IMPS"
        if crypto_list:
            app_bullets.append(f"Deposit functionality facilitates both fiat transactions ({pay_str}) and cryptocurrency assets ({', '.join(crypto_list[:2])}).")
        else:
            app_bullets.append(f"Deposit functionality operates through fiat currency channels ({pay_str}), routing player funds to unverified intermediary beneficiary accounts.")
    elif crypto_list:
        app_bullets.append(f"Deposit functionality operates via digital assets and cryptocurrency wallets ({', '.join(crypto_list[:2])}).")
    else:
        app_bullets.append("The platform provides an integrated cashier interface with dynamic recharge channels for player balance top-ups.")

    # 4. UTR reconciliation or WhatsApp desk
    if has_utr:
        app_bullets.append("Recharge confirmation requires players to manually submit 12-digit Bank Unique Transaction Reference (UTR) numbers, evidencing peer-to-peer money mule settlement.")
    elif was:
        app_bullets.append(f"Payment routing and customer onboarding are coordinated via external unmonitored WhatsApp cashier channels ({was[0]}).")

    # 5. Mobile APK distribution or Syndicate Redirect
    if apk_data.get("apk_discovered"):
        apk_fn = apk_data["apks"][0]["url"].split("/")[-1]
        app_bullets.append(f"Direct Android application package (APK) distribution was captured on the portal ({apk_fn}), enabling bypass of official app store controls.")
    elif red_dom:
        app_bullets.append(f"Authentication workflows systematically redirect users to syndicated exchange domain '{red_dom}', establishing backend multi-domain syndication.")
    else:
        app_bullets.append("The platform maintains persistent session tracking and promotional recharge incentives to encourage ongoing gambling participation.")

    for b in app_bullets:
        p_b = doc.add_paragraph(style='List Bullet')
        p_b.paragraph_format.space_before = Pt(0)
        p_b.paragraph_format.space_after = Pt(1.5)
        r_b = p_b.add_run(b)
        r_b.font.name = "Cambria"
        r_b.font.size = Pt(10)

    # Prepared For / By / Complaint
    def add_meta_block(label, val, is_link=False):
        p_lbl = doc.add_paragraph()
        p_lbl.paragraph_format.space_before = Pt(2)
        p_lbl.paragraph_format.space_after = Pt(0)
        r_l = p_lbl.add_run(label)
        r_l.bold = True
        r_l.font.name = "Cambria"
        r_l.font.size = Pt(10.5)

        p_v = doc.add_paragraph()
        p_v.paragraph_format.space_before = Pt(0)
        p_v.paragraph_format.space_after = Pt(1.5)
        if is_link and val.startswith("http"):
            _add_hyperlink(p_v, val, val)
        else:
            r_v = p_v.add_run(val)
            r_v.font.name = "Cambria"
            r_v.font.size = Pt(10)

    add_meta_block("Prepared For:", "PMU (Legal) Team, Online Gaming Authority of India (OGAI), Cyber Law Division, MeitY")
    add_meta_block("Prepared By:", "Centre for Development of Advanced Computing (C-DAC), Hyderabad")

    complaint_disp = str(case_meta.get("complaint_id") or complaint_id or "General Complaint (OGAI Reference)")
    complaint_is_link = complaint_disp.startswith("http")
    add_meta_block("Complaint:", complaint_disp, is_link=complaint_is_link)

    # Channels Details Label
    p_ch_lbl = doc.add_paragraph()
    p_ch_lbl.paragraph_format.space_before = Pt(3)
    p_ch_lbl.paragraph_format.space_after = Pt(2)
    r_ch = p_ch_lbl.add_run("Channels Details:")
    r_ch.bold = True
    r_ch.font.name = "Cambria"
    r_ch.font.size = Pt(11)

    # -------------------------------------------------------------
    # TABLE 1: ORIGIN CHANNEL / PRIMARY APPLICATION (5 Columns)
    # -------------------------------------------------------------
    t1_widths = [Inches(0.49), Inches(2.06), Inches(1.99), Inches(1.01), Inches(1.12)]
    t1 = doc.add_table(rows=2, cols=5)
    t1.alignment = WD_TABLE_ALIGNMENT.CENTER
    _set_table_grid_borders(t1, "000000", sz="4")
    _prevent_row_split(t1)

    # Table 1 Header
    t1_hdr_names = [
        "S.No",
        "Telegram Channel" if is_telegram_origin else ("YouTube Video" if is_youtube_origin else "Origin Application"),
        "Telegram Link" if is_telegram_origin else ("YouTube Link" if is_youtube_origin else "Origin Link"),
        "Status",
        "Time Stamp"
    ]
    for idx, name in enumerate(t1_hdr_names):
        cell = t1.rows[0].cells[idx]
        cell.width = t1_widths[idx]
        p = cell.paragraphs[0]
        if idx in [0, 3, 4]:
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r = p.add_run(name)
        r.bold = True
        r.font.name = "Cambria"
        r.font.size = Pt(9.5)
        _set_cell_background(cell, "F1F5F9")
        _set_cell_margins(cell, top=25, bottom=25, left=40, right=40)

    # Table 1 Data Row
    row1 = t1.rows[1].cells
    row1[0].text = "1"
    row1[0].paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
    row1[1].text = target_domain
    row1[2].text = ""
    _add_hyperlink(row1[2].paragraphs[0], target_url, target_url, font_name="Cambria", font_size=Pt(9.0))
    row1[3].text = "Active & Available"
    row1[3].paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
    row1[4].text = timestamp_table_disp
    row1[4].paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER

    for idx, c in enumerate(row1):
        c.width = t1_widths[idx]
        if idx != 2 and len(c.paragraphs[0].runs) > 0:
            c.paragraphs[0].runs[0].font.name = "Cambria"
            c.paragraphs[0].runs[0].font.size = Pt(9.0)
        _set_cell_margins(c, top=25, bottom=25, left=40, right=40)

    p_tsep = doc.add_paragraph()
    p_tsep.paragraph_format.space_before = Pt(1)
    p_tsep.paragraph_format.space_after = Pt(2)

    # -------------------------------------------------------------
    # TABLE 2: PROMOTED DESTINATION (5 Columns)
    # -------------------------------------------------------------
    t2_widths = [Inches(0.49), Inches(1.26), Inches(2.53), Inches(1.14), Inches(1.26)]
    t2 = doc.add_table(rows=2, cols=5)
    t2.alignment = WD_TABLE_ALIGNMENT.CENTER
    _set_table_grid_borders(t2, "000000", sz="4")
    _prevent_row_split(t2)

    t2_hdr_names = ["S.No", "Promote", "Link", "Status", "Time Stamp"]
    for idx, name in enumerate(t2_hdr_names):
        cell = t2.rows[0].cells[idx]
        cell.width = t2_widths[idx]
        p = cell.paragraphs[0]
        if idx in [0, 3, 4]:
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r = p.add_run(name)
        r.bold = True
        r.font.name = "Cambria"
        r.font.size = Pt(9.5)
        _set_cell_background(cell, "F1F5F9")
        _set_cell_margins(cell, top=25, bottom=25, left=40, right=40)

    # Promoted target resolution
    promoted_target_name = red_dom or target_domain
    promoted_target_url = (f"https://{red_dom}" if red_dom else target_url)
    if is_telegram_origin and red_dom:
        promoted_target_name = red_dom
    elif not is_telegram_origin and not red_dom:
        promoted_target_name = target_domain

    row2 = t2.rows[1].cells
    row2[0].text = "2"
    row2[0].paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
    row2[1].text = promoted_target_name
    row2[2].text = ""
    _add_hyperlink(row2[2].paragraphs[0], promoted_target_url, promoted_target_url, font_name="Cambria", font_size=Pt(9.0))
    row2[3].text = "Active & Available"
    row2[3].paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
    row2[4].text = timestamp_table_disp
    row2[4].paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER

    for idx, c in enumerate(row2):
        c.width = t2_widths[idx]
        if idx != 2 and len(c.paragraphs[0].runs) > 0:
            c.paragraphs[0].runs[0].font.name = "Cambria"
            c.paragraphs[0].runs[0].font.size = Pt(9.0)
        _set_cell_margins(c, top=25, bottom=25, left=40, right=40)

    # Page break after Table 2: Exactly matches sample template (Page 3 has Section 1 & Tables 1-2, Page 4 starts with Table 3)
    doc.add_page_break()

    # -------------------------------------------------------------
    # TABLE 3: TECHNICAL ENDPOINT & CASE DETAILS (2 Columns)
    # -------------------------------------------------------------
    t3_widths = [Inches(2.33), Inches(4.34)]
    t3 = doc.add_table(rows=6, cols=2)
    t3.alignment = WD_TABLE_ALIGNMENT.CENTER
    _set_table_grid_borders(t3, "000000", sz="4")
    _prevent_row_split(t3)

    # Network info
    net_info = intel.get("network_info", {})
    ip_val = net_info.get("ip", "N/A")
    isp_val = net_info.get("isp", "N/A")
    asn_val = net_info.get("asn", "")
    loc_val = net_info.get("location", "N/A")
    net_str_parts = []
    if ip_val and ip_val != "N/A":
        net_str_parts.append(f"Server IP: {ip_val}")
    if isp_val and isp_val != "N/A":
        net_str_parts.append(f"ISP: {isp_val}" + (f" ({asn_val})" if asn_val and asn_val != "N/A" else ""))
    if loc_val and loc_val != "N/A":
        net_str_parts.append(f"Location: {loc_val}")
    if red_dom:
        net_str_parts.append(f"Redirected Exchange: {red_dom}")
    network_endpoint_disp = "\n".join(net_str_parts) if net_str_parts else (target_url or "")

    # SSL Cert
    ssl_info = intel.get("ssl_intelligence", {})
    ssl_hash_raw = ssl_info.get("sha256") or case_meta.get("ssl_sha256") or "N/A"

    # Merchant A/C details
    merchant_ac_parts = []
    if crypto_list:
        merchant_ac_parts.append("USDT:")
        for cw in crypto_list:
            merchant_ac_parts.append(f"Deposit Address :{cw}")
    upis = mule.get("beneficiary_upi_ids", [])
    if upis:
        merchant_ac_parts.append(f"UPI VPA: {', '.join(upis)}")
    if qr_data.get("upi_id") and qr_data.get("upi_id") != "N/A":
        merchant_ac_parts.append(f"QR Merchant UPI: {qr_data.get('upi_id')} ({qr_data.get('merchant_name', 'Merchant')})")
    accs = mule.get("account_numbers", [])
    if accs:
        merchant_ac_parts.append(f"Bank Accounts: {', '.join(accs)}")
    merchant_ac_disp = "\n".join(merchant_ac_parts) if merchant_ac_parts else "-NA-"

    t3_data = [
        ("Network Endpoint Details", network_endpoint_disp),
        ("SHA256 Certificate", ssl_hash_raw),
        ("Merchant A/C details", merchant_ac_disp),
        ("Date of Complaint", complaint_date_disp),
        ("Date of Testing", testing_date_disp),
        ("Date of Report Generation", report_gen_date_disp),
    ]

    for r_i, (k, v) in enumerate(t3_data):
        row = t3.rows[r_i]
        c0 = row.cells[0]
        c1 = row.cells[1]
        c0.width = t3_widths[0]
        c1.width = t3_widths[1]

        c0.text = k
        p0 = c0.paragraphs[0]
        p0.runs[0].bold = True
        p0.runs[0].font.name = "Cambria"
        p0.runs[0].font.size = Pt(10)
        _set_cell_background(c0, "F8FAFC")
        _set_cell_margins(c0, top=40, bottom=40, left=50, right=50)

        c1.text = ""
        p1 = c1.paragraphs[0]
        fn = "Courier New" if (k in ["SHA256 Certificate", "Merchant A/C details"] and v != "-NA-") else "Cambria"
        render_text_with_hyperlinks(p1, v, font_name=fn, font_size=Pt(9.5))
        _set_cell_margins(c1, top=40, bottom=40, left=50, right=50)

    doc.add_paragraph().paragraph_format.space_after = Pt(10)

    # -------------------------------------------------------------
    # SECTION 2: BRIEF DESCRIPTION (Continuous on Page 4 with Table 3)
    # -------------------------------------------------------------
    h2 = doc.add_paragraph()
    h2.paragraph_format.space_before = Pt(8)
    h2.paragraph_format.space_after = Pt(6)
    r_h2 = h2.add_run("2. Brief description")
    r_h2.bold = True
    r_h2.font.size = Pt(14)
    r_h2.font.name = "Cambria"
    r_h2.font.color.rgb = RGBColor(54, 96, 145)

    p_d1 = doc.add_paragraph()
    p_d1.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    p_d1.paragraph_format.space_after = Pt(8)
    r_d1_title = p_d1.add_run(f"{origin_type_str} : ")
    r_d1_title.bold = True
    r_d1_title.font.name = "Cambria"
    p_d1.add_run(
        f"The {target_domain} channel/service promotes an online gambling platform through direct registration links. "
        f"Promotional posts encourage users to register and claim available bonuses. The channel provides registration-related instructions "
        f"for prospective users. Recharge offers are advertised as an incentive for joining the platform. The registration link redirects users "
        f"to a web-based gambling interface."
    )

    p_d2 = doc.add_paragraph()
    p_d2.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    p_d2.paragraph_format.space_after = Pt(12)
    r_d2_title = p_d2.add_run(f"{promoted_game_name} : ")
    r_d2_title.bold = True
    r_d2_title.font.name = "Cambria"

    d2_parts = [
        "web application provides access to online gambling and interactive betting services. "
    ]
    if has_sports and detected_sports:
        d2_parts.append(f"The platform features active sports betting markets for {', '.join(detected_sports[:4])}, featuring real-time odds and event wagering. ")
    elif has_sports:
        d2_parts.append("The interface displays live and upcoming sporting events with selectable betting markets and associated odds. ")

    if has_casino and detected_casinos:
        d2_parts.append(f"Live casino games including {', '.join(detected_casinos[:3])} are hosted with interactive betting controls. ")

    if upis and crypto_list:
        d2_parts.append(f"Deposit workflows support Indian Rupee (INR) via UPI VPA ({upis[0]}) as well as cryptocurrency deposits. ")
    elif upis:
        d2_parts.append(f"The deposit section provides peer-to-peer fiat payment mechanisms routing funds to mule account handles (such as UPI ID: {upis[0]}). ")
    elif crypto_list:
        d2_parts.append(f"Cryptocurrency deposit functionality is supported via dedicated wallet addresses ({crypto_list[0]}). ")
    else:
        d2_parts.append("The deposit section provides an integrated cashier for balance top-up transactions. ")

    if has_utr:
        d2_parts.append("Recharge verification enforces mandatory submission of the 12-digit banking UTR reference code to confirm fund transfers. ")

    if apk_data.get("apk_discovered"):
        d2_parts.append("The application also offers direct Android APK downloads to facilitate mobile access outside official app stores.")
    elif was:
        d2_parts.append("Customer onboarding and cashier communications are facilitated via dedicated direct WhatsApp messaging channels.")
    else:
        d2_parts.append("A VIP loyalty programme and promotional recharge incentives are provided with progressive membership levels.")

    p_d2.add_run("".join(d2_parts))

    # -------------------------------------------------------------
    # SECTION 3: OBSERVATIONS
    # -------------------------------------------------------------
    h3 = doc.add_paragraph()
    h3.paragraph_format.space_before = Pt(14)
    h3.paragraph_format.space_after = Pt(8)
    r_h3 = h3.add_run("3. Observations")
    r_h3.bold = True
    r_h3.font.size = Pt(14)
    r_h3.font.name = "Cambria"
    r_h3.font.color.rgb = RGBColor(54, 96, 145)

    p_o1_lbl = doc.add_paragraph()
    p_o1_lbl.paragraph_format.space_before = Pt(4)
    p_o1_lbl.paragraph_format.space_after = Pt(3)
    r_o1_l = p_o1_lbl.add_run(f"{origin_type_str}:")
    r_o1_l.bold = True
    r_o1_l.font.name = "Cambria"
    r_o1_l.font.size = Pt(11)

    obs_origin_points = [
        f"The {origin_type_str.lower()} contains promotional content directing users to register on the advertised platform.",
        "A registration URL is prominently provided for accessing the gambling service.",
        "The channel promotes recharge amounts along with corresponding bonus benefits.",
        "Registration guidance is presented to facilitate account creation.",
        "Promotional content advertises signup benefits and minimum withdrawal conditions.",
        f"The promoted service is identified as {promoted_game_name} within the web interface."
    ]
    for pt in obs_origin_points:
        p_pt = doc.add_paragraph(style='List Bullet')
        p_pt.paragraph_format.space_before = Pt(1)
        p_pt.paragraph_format.space_after = Pt(2)
        r = p_pt.add_run(pt)
        r.font.name = "Cambria"
        r.font.size = Pt(10.5)

    p_o2_lbl = doc.add_paragraph()
    p_o2_lbl.paragraph_format.space_before = Pt(8)
    p_o2_lbl.paragraph_format.space_after = Pt(3)
    r_o2_l = p_o2_lbl.add_run("Web application:")
    r_o2_l.bold = True
    r_o2_l.font.name = "Cambria"
    r_o2_l.font.size = Pt(11)

    obs_web_points = [
        "The web application contains a structured navigation layout providing direct access to betting and gaming catalogs.",
    ]
    if has_sports:
        obs_web_points.append("Sports betting fixtures are categorized by discipline with active event timings, team identifiers, and back/lay wagering odds.")
        obs_web_points.append("Individual sporting events offer multiple betting markets allowing users to stake funds on varied match propositions.")
    if has_casino:
        obs_web_points.append("Live casino streams and virtual table games are integrated with real-time digital staking controls.")

    if upis:
        obs_web_points.append(f"The cashier interface presents fiat deposit options routing funds to beneficiary UPI address '{upis[0]}'.")
    if has_utr:
        obs_web_points.append("The recharge procedure mandates submission of a 12-digit Bank Unique Transaction Reference (UTR) slip for manual transaction reconciliation.")
    if crypto_list:
        obs_web_points.append(f"Cryptocurrency deposit functionality provides dedicated wallet addresses ({', '.join(crypto_list[:2])}) for digital asset transfers.")

    if was:
        obs_web_points.append(f"Direct customer support and cashier assistance are linked to external WhatsApp contact channels ({was[0]}).")

    if red_dom:
        obs_web_points.append(
            f"Cross-domain infrastructure transition: Post-authentication user traffic was routed to live exchange domain '{red_dom}', evidencing backend syndication."
        )
    if apk_data.get("apk_discovered"):
        obs_web_points.append(
            f"Direct Android application package (APK) distribution link was captured ({apk_data['apks'][0]['url']}), facilitating side-loading on user devices."
        )

    for pt in obs_web_points:
        p_pt = doc.add_paragraph(style='List Bullet')
        p_pt.paragraph_format.space_before = Pt(1)
        p_pt.paragraph_format.space_after = Pt(2)
        r = p_pt.add_run(pt)
        r.font.name = "Cambria"
        r.font.size = Pt(10.5)

    # -------------------------------------------------------------
    # -------------------------------------------------------------
    # SECTION 3.1: RELATED WEBSITES (SIMILARITY & SYNDICATE ANALYSIS)
    # -------------------------------------------------------------
    if similar_sites:
        p_sim_sep = doc.add_paragraph()
        p_sim_sep.paragraph_format.space_before = Pt(10)
        p_sim_sep.paragraph_format.space_after = Pt(4)

        h3_1 = doc.add_paragraph()
        h3_1.paragraph_format.space_before = Pt(6)
        h3_1.paragraph_format.space_after = Pt(6)
        r_h3_1 = h3_1.add_run("3.1 Related Websites (Similarity Analysis)")
        r_h3_1.bold = True
        r_h3_1.font.size = Pt(12)
        r_h3_1.font.name = "Cambria"
        r_h3_1.font.color.rgb = RGBColor(54, 96, 145)

        # Categorize similarity tiers
        sites_db_count = (sim_rep.get("sites_in_db", len(similar_sites) + 1) if sim_rep else len(similar_sites) + 1) - 1
        same_op_sites = [s for s in similar_sites if s.get("tier") in ["mirror", "likely_same_operator"]]
        possible_op_sites = [s for s in similar_sites if s.get("tier") == "possible_link"]
        same_software_sites = [s for s in similar_sites if s.get("tier") in ["same_template", "weak"]]

        # Detect central platform / service provider
        platform_provider = None
        for s in similar_sites:
            for ev in s.get("evidence", []):
                if ev.get("kind") in ["auth_host", "host"] and ev.get("detail"):
                    d_txt = str(ev.get("detail"))
                    if "robuzz" in d_txt or ".lol" in d_txt or "cdn." in d_txt:
                        platform_provider = "robuzz.lol"
                        break
            if platform_provider:
                break
        if not platform_provider:
            for s in similar_sites:
                for ev in s.get("evidence", []):
                    if ev.get("kind") == "auth_host" and ev.get("detail"):
                        platform_provider = str(ev.get("detail"))
                        break
                if platform_provider:
                    break

        # Lead narrative
        p_sim_desc = doc.add_paragraph()
        p_sim_desc.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        p_sim_desc.paragraph_format.space_after = Pt(4)
        r_sim_lead = p_sim_desc.add_run(
            f"{target_domain} ({target_url}) was compared with {sites_db_count} other websites in the similarity database. "
            f"{len(same_op_sites)} website(s) are likely run by the same operator, {len(possible_op_sites)} show a possible operator link, "
            f"and {len(same_software_sites)} run the same software platform without evidence of a common operator. "
            f"The findings rest on identifiers that are shared on the technical backend of the websites and are listed per website below."
        )
        r_sim_lead.font.name = "Cambria"
        r_sim_lead.font.size = Pt(10)

        # -------------------------------------------------------------
        # HOW THE SIMILARITY IS DECIDED (METHODOLOGY & DUAL SCORING)
        # -------------------------------------------------------------
        p_mth_hdr = doc.add_paragraph()
        p_mth_hdr.paragraph_format.space_before = Pt(6)
        p_mth_hdr.paragraph_format.space_after = Pt(2)
        r_mh = p_mth_hdr.add_run("How the similarity is decided")
        r_mh.bold = True
        r_mh.font.name = "Cambria"
        r_mh.font.size = Pt(10.5)

        p_mth_body = doc.add_paragraph()
        p_mth_body.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        p_mth_body.paragraph_format.space_before = Pt(0)
        p_mth_body.paragraph_format.space_after = Pt(6)
        r_mb = p_mth_body.add_run(
            "Two scores per pair of websites. Operator score - same owner: tracking and affiliate IDs, payment handles, contacts, dedicated infrastructure, one site naming the other. Template score - same software: identical code files, API structure, page structure, platform servers.\n"
            "Weights 1-10 by how hard the evidence is to share by coincidence (UPI/wallet 10, tracking ID 9, contact 8 ... cookie name 2; full table in Annexure A). A value found on many websites loses weight (rarity), because it may belong to an agency or a common vendor.\n"
            "Combination. Each shared item contributes p = weight/10 x rarity. Score = 1 - (1 - p1)(1 - p2)... - independent items add up but never exceed 100%.\n"
            "Layers. Operator evidence is grouped into independent layers - payment, tracking / affiliate IDs, contacts, dedicated infrastructure, one site naming the other. A layer's strength is its strongest item. Many items from one layer (e.g. several tracking IDs) can come from a single shared account, so the relationship needs strength across layers, not only a high total score.\n"
            "Relationship. Likely same operator: one operator evidence layer at or above 85%, or two layers at or above 60%. Possible link: operator score at or above 50%. Same software: template score at or above 50% with no operator evidence. Same software alone does not show common ownership."
        )
        r_mb.font.name = "Cambria"
        r_mb.font.size = Pt(9.0)

        # -------------------------------------------------------------
        # TABLE 3.1-A: WEBSITES LIKELY RUN BY THE SAME OPERATOR
        # -------------------------------------------------------------
        op_sites_combined = same_op_sites + possible_op_sites
        if op_sites_combined:
            p_t31a_lbl = doc.add_paragraph()
            p_t31a_lbl.paragraph_format.space_before = Pt(6)
            p_t31a_lbl.paragraph_format.space_after = Pt(2)
            r_t31a = p_t31a_lbl.add_run("Table 3.1-A - Websites likely run by the same operator (or possible operator link)")
            r_t31a.bold = True
            r_t31a.font.name = "Cambria"
            r_t31a.font.size = Pt(10)

            t_31a_widths = [Inches(0.40), Inches(1.85), Inches(1.70), Inches(0.75), Inches(0.75), Inches(1.55)]
            t_31a = doc.add_table(rows=len(op_sites_combined) + 1, cols=6)
            t_31a.alignment = WD_TABLE_ALIGNMENT.CENTER
            _prevent_row_split(t_31a)
            _set_table_grid_borders(t_31a, "000000", sz="4")

            h_31a = ["No.", "Website (full URL)", "Relationship and reason", "Operator score", "Template score", "Key operator evidence"]
            for h_i, h_txt in enumerate(h_31a):
                c = t_31a.rows[0].cells[h_i]
                c.width = t_31a_widths[h_i]
                p = c.paragraphs[0]
                if h_i in [0, 3, 4]:
                    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                rn = p.add_run(h_txt)
                rn.bold = True
                rn.font.name = "Cambria"
                rn.font.size = Pt(8.5)
                _set_cell_background(c, "F1F5F9")
                _set_cell_margins(c, top=25, bottom=25, left=30, right=30)

            for r_i, s_obj in enumerate(op_sites_combined, start=1):
                row = t_31a.rows[r_i]
                s_dom = s_obj.get("domain", "")
                s_url = f"https://{s_dom}" if not s_dom.startswith("http") else s_dom
                s_tier = s_obj.get("tier", "weak")
                s_op = s_obj.get("operator_score", 0.0)
                s_tpl = s_obj.get("template_score", 0.0)
                s_ev = s_obj.get("evidence", [])

                # Determine detailed relationship rationale string
                op_ev_items = [e for e in s_ev if e.get("group") == "operator"]
                layers = {}
                for e in op_ev_items:
                    lk = e.get("layer", "other")
                    layers[lk] = max(layers.get(lk, 0.0), e.get("p", 0.0))

                rule_1a = any(p >= 0.85 for p in layers.values())
                str_layer_name = ""
                str_layer_val = 0.0
                for lk, lv in layers.items():
                    if lv > str_layer_val:
                        str_layer_val = lv
                        str_layer_name = LAYER_DISPLAY_NAMES.get(lk, lk)

                layers_60 = [LAYER_DISPLAY_NAMES.get(lk, lk) for lk, lv in layers.items() if lv >= 0.60]
                rule_1b = len(layers_60) >= 2

                if rule_1a:
                    rel_reason = f"Likely same operator:\n{str_layer_name} layer alone is strong ({str_layer_val*100:.0f}%)"
                elif rule_1b:
                    rel_reason = f"Likely same operator:\n2 independent layers at 60%+ ({', '.join(layers_60)})"
                elif s_op >= 0.50:
                    rel_reason = f"Possible operator link:\noperator score {s_op*100:.1f}%, single layer corroboration pending"
                else:
                    rel_reason = "Related infrastructure"

                # Key operator evidence snippet
                ev_snippets = []
                for e in op_ev_items[:3]:
                    kn = KIND_DISPLAY_NAMES.get(e.get("kind"), e.get("kind"))
                    dt = e.get("detail", "")
                    dt_str = ", ".join(str(x) for x in dt) if isinstance(dt, list) else str(dt)
                    if len(dt_str) > 35:
                        dt_str = dt_str[:32] + "…"
                    ev_snippets.append(f"{kn}: {dt_str}")
                key_ev_str = "\n".join(ev_snippets) if ev_snippets else "Shared network infrastructure"

                row.cells[0].paragraphs[0].text = str(r_i)
                row.cells[0].paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER

                p_dom = row.cells[1].paragraphs[0]
                r_d = p_dom.add_run(s_url)
                r_d.bold = True
                r_d.font.name = "Cambria"
                r_d.font.size = Pt(8.5)

                row.cells[2].paragraphs[0].text = rel_reason
                row.cells[3].paragraphs[0].text = f"{s_op*100:.1f}%"
                row.cells[3].paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
                row.cells[4].paragraphs[0].text = f"{s_tpl*100:.1f}%"
                row.cells[4].paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
                row.cells[5].paragraphs[0].text = key_ev_str

                for c_idx, cell in enumerate(row.cells):
                    cell.width = t_31a_widths[c_idx]
                    if len(cell.paragraphs[0].runs) > 0 and c_idx != 1:
                        cell.paragraphs[0].runs[0].font.name = "Cambria"
                        cell.paragraphs[0].runs[0].font.size = Pt(8.0)
                    _set_cell_background(cell, "FFFFFF")
                    _set_cell_margins(cell, top=20, bottom=20, left=25, right=25)

        # -------------------------------------------------------------
        # TABLE 3.1-B: WEBSITES RUNNING THE SAME SOFTWARE PLATFORM
        # -------------------------------------------------------------
        if same_software_sites:
            p_t31b_lbl = doc.add_paragraph()
            p_t31b_lbl.paragraph_format.space_before = Pt(6)
            p_t31b_lbl.paragraph_format.space_after = Pt(2)
            r_t31b = p_t31b_lbl.add_run("Table 3.1-B - Websites running the same software (no common operator shown)")
            r_t31b.bold = True
            r_t31b.font.name = "Cambria"
            r_t31b.font.size = Pt(10)

            t_31b_widths = [Inches(0.40), Inches(2.20), Inches(1.10), Inches(3.30)]
            t_31b = doc.add_table(rows=len(same_software_sites) + 1, cols=4)
            t_31b.alignment = WD_TABLE_ALIGNMENT.CENTER
            _prevent_row_split(t_31b)
            _set_table_grid_borders(t_31b, "000000", sz="4")

            h_31b = ["No.", "Website (full URL)", "Template score", "Key software evidence"]
            for h_i, h_txt in enumerate(h_31b):
                c = t_31b.rows[0].cells[h_i]
                c.width = t_31b_widths[h_i]
                p = c.paragraphs[0]
                if h_i in [0, 2]:
                    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                rn = p.add_run(h_txt)
                rn.bold = True
                rn.font.name = "Cambria"
                rn.font.size = Pt(8.5)
                _set_cell_background(c, "F1F5F9")
                _set_cell_margins(c, top=25, bottom=25, left=30, right=30)

            for r_i, s_obj in enumerate(same_software_sites, start=len(op_sites_combined) + 1):
                row = t_31b.rows[r_i - len(op_sites_combined)]
                s_dom = s_obj.get("domain", "")
                s_url = f"https://{s_dom}" if not s_dom.startswith("http") else s_dom
                s_tpl = s_obj.get("template_score", 0.0)
                s_ev = s_obj.get("evidence", [])

                tpl_snippets = []
                for e in s_ev[:3]:
                    kn = KIND_DISPLAY_NAMES.get(e.get("kind"), e.get("kind"))
                    dt = e.get("detail", "")
                    dt_str = ", ".join(str(x) for x in dt) if isinstance(dt, list) else str(dt)
                    if len(dt_str) > 55:
                        dt_str = dt_str[:52] + "…"
                    tpl_snippets.append(f"{kn}: {dt_str}")
                key_tpl_str = "\n".join(tpl_snippets) if tpl_snippets else "Shared frontend styles and page structure"

                row.cells[0].paragraphs[0].text = str(r_i)
                row.cells[0].paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER

                p_dom = row.cells[1].paragraphs[0]
                r_d = p_dom.add_run(s_url)
                r_d.bold = True
                r_d.font.name = "Cambria"
                r_d.font.size = Pt(8.5)

                row.cells[2].paragraphs[0].text = f"{s_tpl*100:.1f}%"
                row.cells[2].paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
                row.cells[3].paragraphs[0].text = key_tpl_str

                for c_idx, cell in enumerate(row.cells):
                    cell.width = t_31b_widths[c_idx]
                    if len(cell.paragraphs[0].runs) > 0 and c_idx != 1:
                        cell.paragraphs[0].runs[0].font.name = "Cambria"
                        cell.paragraphs[0].runs[0].font.size = Pt(8.0)
                    _set_cell_background(cell, "FFFFFF")
                    _set_cell_margins(cell, top=20, bottom=20, left=25, right=25)

            p_t31b_note = doc.add_paragraph()
            p_t31b_note.paragraph_format.space_before = Pt(2)
            p_t31b_note.paragraph_format.space_after = Pt(4)
            r_nb = p_t31b_note.add_run("Note: a shared software platform is common among white-label gaming sites and does not by itself establish a common operator.")
            r_nb.italic = True
            r_nb.font.name = "Cambria"
            r_nb.font.size = Pt(8.0)

        # -------------------------------------------------------------
        # SCORE BREAKDOWN PER WEBSITE (DETAILED MATHEMATICAL BREAKDOWNS)
        # -------------------------------------------------------------
        breakdown_sites = op_sites_combined[:5]
        if breakdown_sites:
            p_sb_hdr = doc.add_paragraph()
            p_sb_hdr.paragraph_format.space_before = Pt(8)
            p_sb_hdr.paragraph_format.space_after = Pt(2)
            r_sbh = p_sb_hdr.add_run("Score breakdown per website")
            r_sbh.bold = True
            r_sbh.font.name = "Cambria"
            r_sbh.font.size = Pt(11)

            p_sb_intro = doc.add_paragraph()
            p_sb_intro.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
            p_sb_intro.paragraph_format.space_before = Pt(0)
            p_sb_intro.paragraph_format.space_after = Pt(6)
            r_sbi = p_sb_intro.add_run(
                "For each website: every operator-level item shared with the assessed site (weight and contribution after rarity; the score can be checked by hand), then the same items grouped into layers, then the relationship rules checked in order."
            )
            r_sbi.font.name = "Cambria"
            r_sbi.font.size = Pt(9.0)

            for b_idx, s_obj in enumerate(breakdown_sites, start=1):
                s_dom = s_obj.get("domain", "")
                s_tier = s_obj.get("tier", "weak")
                s_op = s_obj.get("operator_score", 0.0)
                s_tpl = s_obj.get("template_score", 0.0)
                s_ev = s_obj.get("evidence", [])

                tier_disp = "Likely same operator" if s_tier in ["mirror", "likely_same_operator"] else ("Possible operator link" if s_tier == "possible_link" else "Same software only")

                # Subheading: 1. domain - Relation
                p_sh = doc.add_paragraph()
                p_sh.paragraph_format.space_before = Pt(6)
                p_sh.paragraph_format.space_after = Pt(2)
                r_sh = p_sh.add_run(f"{b_idx}. {s_dom} - {tier_disp}")
                r_sh.bold = True
                r_sh.font.name = "Cambria"
                r_sh.font.size = Pt(10)
                r_sh.font.color.rgb = RGBColor(30, 70, 120)

                op_evidence = [e for e in s_ev if e.get("group") == "operator"]
                table_ev = op_evidence if op_evidence else s_ev[:5]

                if table_ev:
                    t_ev = doc.add_table(rows=len(table_ev) + 1, cols=4)
                    t_ev.alignment = WD_TABLE_ALIGNMENT.CENTER
                    _prevent_row_split(t_ev)
                    _set_table_grid_borders(t_ev, "000000", sz="4")
                    t_ev_widths = [Inches(2.0), Inches(3.2), Inches(0.8), Inches(1.0)]

                    headers = ["Parameter", "Shared value", "Weight", "Contribution p"]
                    for h_i, h_t in enumerate(headers):
                        cell = t_ev.rows[0].cells[h_i]
                        cell.width = t_ev_widths[h_i]
                        p = cell.paragraphs[0]
                        if h_i in [2, 3]:
                            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                        rn = p.add_run(h_t)
                        rn.bold = True
                        rn.font.name = "Cambria"
                        rn.font.size = Pt(8.5)
                        _set_cell_background(cell, "F1F5F9")
                        _set_cell_margins(cell, top=20, bottom=20, left=25, right=25)

                    for r_i, ev in enumerate(table_ev, start=1):
                        row = t_ev.rows[r_i]
                        k = ev.get("kind", "")
                        p_name = KIND_DISPLAY_NAMES.get(k, k.replace("_", " ").title())
                        d = ev.get("detail", "")
                        d_str = ", ".join(str(x) for x in d) if isinstance(d, list) else str(d)
                        if len(d_str) > 75:
                            d_str = d_str[:72] + "…"
                        w = KIND_WEIGHTS.get(k, 5)
                        p_val = ev.get("p", 0.0)

                        row.cells[0].paragraphs[0].text = p_name
                        row.cells[1].paragraphs[0].text = d_str
                        row.cells[2].paragraphs[0].text = str(w)
                        row.cells[2].paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
                        row.cells[3].paragraphs[0].text = f"{p_val:.3f}"
                        row.cells[3].paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER

                        for c_i, c in enumerate(row.cells):
                            c.width = t_ev_widths[c_i]
                            if len(c.paragraphs[0].runs) > 0:
                                c.paragraphs[0].runs[0].font.name = "Cambria"
                                c.paragraphs[0].runs[0].font.size = Pt(8.0)
                            _set_cell_background(c, "FFFFFF")
                            _set_cell_margins(c, top=15, bottom=15, left=25, right=25)

                # Operator score formula
                if op_evidence:
                    formula_parts = " x ".join([f"(1 - {e['p']:.3f})" for e in op_evidence])
                    prod_val = 1.0
                    for e in op_evidence:
                        prod_val *= (1.0 - e.get("p", 0.0))
                    op_score_calc = 1.0 - prod_val

                    p_calc = doc.add_paragraph()
                    p_calc.paragraph_format.space_before = Pt(3)
                    p_calc.paragraph_format.space_after = Pt(2)
                    r_lbl = p_calc.add_run("Operator score: ")
                    r_lbl.bold = True
                    r_lbl.font.name = "Cambria"
                    r_lbl.font.size = Pt(8.5)

                    calc_str = f"1 - [{formula_parts}] = 1 - {prod_val:.3f} = {op_score_calc*100:.1f}%\n"
                    r_val = p_calc.add_run(calc_str)
                    r_val.font.name = "Cambria"
                    r_val.font.size = Pt(8.5)

                    # Template summary
                    tpl_evidence = [e for e in s_ev if e.get("group") == "template"]
                    tpl_summary_items = []
                    for te in tpl_evidence[:5]:
                        t_name = KIND_DISPLAY_NAMES.get(te.get("kind"), te.get("kind"))
                        tpl_summary_items.append(f"{t_name} ({te.get('p', 0.0):.2f})")
                    if len(tpl_evidence) > 5:
                        tpl_summary_items.append(f"{len(tpl_evidence)-5} more")

                    r_tpl_lbl = p_calc.add_run("Template evidence (summary): ")
                    r_tpl_lbl.bold = True
                    r_tpl_lbl.font.name = "Cambria"
                    r_tpl_lbl.font.size = Pt(8.5)

                    tpl_str = f"{'; '.join(tpl_summary_items)} = {s_tpl*100:.1f}%"
                    r_tpl_val = p_calc.add_run(tpl_str)
                    r_tpl_val.font.name = "Cambria"
                    r_tpl_val.font.size = Pt(8.5)

                # How the relationship was decided
                p_dec_hdr = doc.add_paragraph()
                p_dec_hdr.paragraph_format.space_before = Pt(4)
                p_dec_hdr.paragraph_format.space_after = Pt(2)
                r_dh = p_dec_hdr.add_run("How the relationship was decided")
                r_dh.bold = True
                r_dh.italic = True
                r_dh.font.name = "Cambria"
                r_dh.font.size = Pt(9.0)

                layers = {}
                layer_items = {}
                for e in op_evidence:
                    lk = e.get("layer", "other")
                    layers[lk] = max(layers.get(lk, 0.0), e.get("p", 0.0))
                    kn = KIND_DISPLAY_NAMES.get(e.get("kind"), e.get("kind"))
                    layer_items.setdefault(lk, []).append(kn)

                if layers:
                    t_lyr = doc.add_table(rows=len(layers) + 1, cols=3)
                    t_lyr.alignment = WD_TABLE_ALIGNMENT.CENTER
                    _prevent_row_split(t_lyr)
                    _set_table_grid_borders(t_lyr, "000000", sz="4")
                    t_lyr_widths = [Inches(2.2), Inches(3.5), Inches(1.3)]

                    t_lyr.rows[0].cells[0].paragraphs[0].text = "Operator layer"
                    t_lyr.rows[0].cells[1].paragraphs[0].text = "Items in this layer"
                    t_lyr.rows[0].cells[2].paragraphs[0].text = "Layer strength"
                    t_lyr.rows[0].cells[2].paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER

                    for c_i, c in enumerate(t_lyr.rows[0].cells):
                        c.width = t_lyr_widths[c_i]
                        if len(c.paragraphs[0].runs) > 0:
                            c.paragraphs[0].runs[0].bold = True
                            c.paragraphs[0].runs[0].font.name = "Cambria"
                            c.paragraphs[0].runs[0].font.size = Pt(8.5)
                        _set_cell_background(c, "F1F5F9")
                        _set_cell_margins(c, top=15, bottom=15, left=25, right=25)

                    for l_idx, (lk, lv) in enumerate(layers.items(), start=1):
                        row = t_lyr.rows[l_idx]
                        l_name = LAYER_DISPLAY_NAMES.get(lk, lk.replace("_", " ").title())
                        items_str = ", ".join(layer_items.get(lk, []))

                        row.cells[0].paragraphs[0].text = l_name
                        row.cells[1].paragraphs[0].text = items_str
                        row.cells[2].paragraphs[0].text = f"{lv*100:.1f}%"
                        row.cells[2].paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER

                        for c_i, c in enumerate(row.cells):
                            c.width = t_lyr_widths[c_i]
                            if len(c.paragraphs[0].runs) > 0:
                                c.paragraphs[0].runs[0].font.name = "Cambria"
                                c.paragraphs[0].runs[0].font.size = Pt(8.0)
                            _set_cell_background(c, "FFFFFF")
                            _set_cell_margins(c, top=12, bottom=12, left=25, right=25)

                # Decision rules table
                rule_1a_met = any(p >= 0.85 for p in layers.values())
                strongest_layer_name = ""
                strongest_layer_val = 0.0
                for lk, lv in layers.items():
                    if lv > strongest_layer_val:
                        strongest_layer_val = lv
                        strongest_layer_name = LAYER_DISPLAY_NAMES.get(lk, lk)

                layers_60 = [LAYER_DISPLAY_NAMES.get(lk, lk) for lk, lv in layers.items() if lv >= 0.60]
                rule_1b_met = len(layers_60) >= 2
                rule_2_met = s_op >= 0.50
                rule_3_met = s_tpl >= 0.50

                rules_data = [
                    (
                        "1. Likely same operator (a): one layer at or above 85%",
                        f"strongest layer: {strongest_layer_name} {strongest_layer_val*100:.1f}%" if strongest_layer_name else "no operator layer",
                        "Yes" if rule_1a_met else "No"
                    ),
                    (
                        "1. Likely same operator (b): 2 layers at or above 60%",
                        f"{len(layers_60)} layer(s): {', '.join(layers_60)}" if layers_60 else "0 layer(s) at 60%+",
                        "Yes" if rule_1b_met else "No"
                    ),
                    (
                        "2. Possible operator link: operator score at or above 50%",
                        f"operator score {s_op*100:.1f}%",
                        "Yes" if rule_2_met else "No"
                    ),
                    (
                        "3. Same software: template score at or above 50%",
                        f"template score {s_tpl*100:.1f}%",
                        "Yes" if rule_3_met else "No"
                    ),
                ]

                t_rul = doc.add_table(rows=len(rules_data) + 1, cols=3)
                t_rul.alignment = WD_TABLE_ALIGNMENT.CENTER
                _prevent_row_split(t_rul)
                _set_table_grid_borders(t_rul, "000000", sz="4")
                t_rul_widths = [Inches(2.8), Inches(3.2), Inches(1.0)]

                t_rul.rows[0].cells[0].paragraphs[0].text = "Rule (checked in order; first Yes decides)"
                t_rul.rows[0].cells[1].paragraphs[0].text = "This website"
                t_rul.rows[0].cells[2].paragraphs[0].text = "Met?"
                t_rul.rows[0].cells[2].paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER

                for c_i, c in enumerate(t_rul.rows[0].cells):
                    c.width = t_rul_widths[c_i]
                    if len(c.paragraphs[0].runs) > 0:
                        c.paragraphs[0].runs[0].bold = True
                        c.paragraphs[0].runs[0].font.name = "Cambria"
                        c.paragraphs[0].runs[0].font.size = Pt(8.5)
                    _set_cell_background(c, "F1F5F9")
                    _set_cell_margins(c, top=15, bottom=15, left=25, right=25)

                for r_idx, (r_name, r_sub, r_met) in enumerate(rules_data, start=1):
                    row = t_rul.rows[r_idx]
                    row.cells[0].paragraphs[0].text = r_name
                    row.cells[1].paragraphs[0].text = r_sub
                    row.cells[2].paragraphs[0].text = r_met
                    row.cells[2].paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
                    if r_met == "Yes":
                        row.cells[2].paragraphs[0].runs[0].bold = True

                    for c_i, c in enumerate(row.cells):
                        c.width = t_rul_widths[c_i]
                        if len(c.paragraphs[0].runs) > 0:
                            c.paragraphs[0].runs[0].font.name = "Cambria"
                            c.paragraphs[0].runs[0].font.size = Pt(8.0)
                        _set_cell_background(c, "FFFFFF")
                        _set_cell_margins(c, top=12, bottom=12, left=25, right=25)

                # Result callout
                if rule_1a_met:
                    res_txt = f"Likely same operator - {strongest_layer_name} layer alone is strong ({strongest_layer_val*100:.0f}%)."
                elif rule_1b_met:
                    res_txt = f"Likely same operator - {len(layers_60)} independent layers at 60%+ ({', '.join(layers_60)})."
                elif rule_2_met:
                    res_txt = f"Possible operator link - operator score {s_op*100:.1f}%, but no single layer reaches 85% and only {len(layers_60)} layer(s) reach 60%."
                elif rule_3_met:
                    res_txt = f"Same software only - template score {s_tpl*100:.1f}% with no common operator evidence."
                else:
                    res_txt = "Related infrastructure - weak or shared network signatures."

                p_res = doc.add_paragraph()
                p_res.paragraph_format.space_before = Pt(3)
                p_res.paragraph_format.space_after = Pt(6)
                r_rb = p_res.add_run("Result: ")
                r_rb.bold = True
                r_rb.font.name = "Cambria"
                r_rb.font.size = Pt(8.5)
                r_rt = p_res.add_run(res_txt)
                r_rt.font.name = "Cambria"
                r_rt.font.size = Pt(8.5)

        # -------------------------------------------------------------
        # SUSPECTED PLATFORM / SERVICE PROVIDER
        # -------------------------------------------------------------
        if platform_provider:
            p_prov_hdr = doc.add_paragraph()
            p_prov_hdr.paragraph_format.space_before = Pt(6)
            p_prov_hdr.paragraph_format.space_after = Pt(2)
            r_prh = p_prov_hdr.add_run("Suspected platform / service provider")
            r_prh.bold = True
            r_prh.font.name = "Cambria"
            r_prh.font.size = Pt(10)

            t_prov = doc.add_table(rows=2, cols=3)
            t_prov.alignment = WD_TABLE_ALIGNMENT.CENTER
            _prevent_row_split(t_prov)
            _set_table_grid_borders(t_prov, "000000", sz="4")
            t_prov_widths = [Inches(1.8), Inches(2.4), Inches(2.8)]

            t_prov.rows[0].cells[0].paragraphs[0].text = "Backend host"
            t_prov.rows[0].cells[1].paragraphs[0].text = "Used as"
            t_prov.rows[0].cells[2].paragraphs[0].text = "Also used by"

            for c_i, c in enumerate(t_prov.rows[0].cells):
                c.width = t_prov_widths[c_i]
                if len(c.paragraphs[0].runs) > 0:
                    c.paragraphs[0].runs[0].bold = True
                    c.paragraphs[0].runs[0].font.name = "Cambria"
                    c.paragraphs[0].runs[0].font.size = Pt(8.5)
                _set_cell_background(c, "F1F5F9")
                _set_cell_margins(c, top=20, bottom=20, left=25, right=25)

            also_used_list = [s.get("domain", "") for s in similar_sites[:5] if s.get("domain") != target_domain]
            t_prov.rows[1].cells[0].paragraphs[0].text = platform_provider
            t_prov.rows[1].cells[1].paragraphs[0].text = "live-data server, login backend, CDN folder"
            t_prov.rows[1].cells[2].paragraphs[0].text = ", ".join(also_used_list) if also_used_list else "Syndicate cluster nodes"

            for c_i, c in enumerate(t_prov.rows[1].cells):
                c.width = t_prov_widths[c_i]
                if len(c.paragraphs[0].runs) > 0:
                    c.paragraphs[0].runs[0].font.name = "Cambria"
                    c.paragraphs[0].runs[0].font.size = Pt(8.0)
                _set_cell_background(c, "FFFFFF")
                _set_cell_margins(c, top=15, bottom=15, left=25, right=25)

            p_prov_note = doc.add_paragraph()
            p_prov_note.paragraph_format.space_before = Pt(2)
            p_prov_note.paragraph_format.space_after = Pt(6)
            r_pnt = p_prov_note.add_run(
                "The legal entity behind the backend host was not identified by the similarity analysis. Shared live-data feeds are likely third-party data vendors and are not treated as the service provider."
            )
            r_pnt.italic = True
            r_pnt.font.name = "Cambria"
            r_pnt.font.size = Pt(8.0)

        # -------------------------------------------------------------
        # CLUE & INFRASTRUCTURE SHARING MATRIX ("What each website shares")
        # -------------------------------------------------------------
        p_m_lbl = doc.add_paragraph()
        p_m_lbl.paragraph_format.space_before = Pt(8)
        p_m_lbl.paragraph_format.space_after = Pt(2)
        r_ml = p_m_lbl.add_run(f"What Each Website Shares with {target_domain} (Feature & Identifier Matrix)")
        r_ml.bold = True
        r_ml.font.name = "Cambria"
        r_ml.font.size = Pt(10)

        matrix_clues = [
            ("Ownership", "Website code names the other site", lambda evs: any(e.get("kind") == "mention" for e in evs)),
            ("Ownership", "Same Google tracking account (GTM/GA)", lambda evs: any(e.get("kind") in ["gtm", "ga", "fbpixel"] for e in evs)),
            ("Ownership", "Same domain-management (DNS) account", lambda evs: any(e.get("kind") == "ns" for e in evs)),
            ("Ownership", "Same file-storage / CDN folder", lambda evs: any(e.get("kind") in ["host", "cashier_host"] for e in evs)),
            ("Ownership", "Same affiliate / partner code", lambda evs: any(e.get("kind") == "platform_id" for e in evs)),
            ("Ownership", "Same contact or payment account", lambda evs: any(e.get("kind") in ["telegram", "whatsapp", "email", "upi", "wallet"] for e in evs)),
            ("Software", "Same website code bundle", lambda evs: any(e.get("kind") == "bundle" for e in evs)),
            ("Software", "Same backend system / API", lambda evs: any(e.get("kind") in ["api", "global"] for e in evs)),
            ("Software", "Same login server / Auth host", lambda evs: any(e.get("kind") == "auth_host" for e in evs)),
            ("Software", "Same page design & layout", lambda evs: any(e.get("kind") in ["favicon", "css_class", "shot", "title"] for e in evs)),
        ]

        display_sites = similar_sites[:5]  # Limit to 5 columns for clean horizontal table fit
        num_site_cols = len(display_sites)
        matrix_cols = 2 + num_site_cols

        t_mat_widths = [Inches(1.0), Inches(2.2)] + [Inches(0.8)] * num_site_cols
        t_mat = doc.add_table(rows=len(matrix_clues) + 1, cols=matrix_cols)
        t_mat.alignment = WD_TABLE_ALIGNMENT.CENTER
        _prevent_row_split(t_mat)
        _set_table_grid_borders(t_mat, "000000", sz="4")

        # Header
        t_mat.rows[0].cells[0].paragraphs[0].text = "Type"
        t_mat.rows[0].cells[1].paragraphs[0].text = "Shared Clue"
        for i_col, s_obj in enumerate(display_sites):
            short_d = s_obj.get("domain", "").split(".")[0].capitalize()
            t_mat.rows[0].cells[2 + i_col].paragraphs[0].text = f"{i_col+1}. {short_d}"
            t_mat.rows[0].cells[2 + i_col].paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER

        for c_idx in range(matrix_cols):
            cell = t_mat.rows[0].cells[c_idx]
            cell.width = t_mat_widths[c_idx]
            p = cell.paragraphs[0]
            if len(p.runs) > 0:
                p.runs[0].bold = True
                p.runs[0].font.name = "Cambria"
                p.runs[0].font.size = Pt(8.5)
            _set_cell_background(cell, "F1F5F9")
            _set_cell_margins(cell, top=25, bottom=25, left=30, right=30)

        # Rows
        for r_i, (c_type, c_label, matcher) in enumerate(matrix_clues, start=1):
            row = t_mat.rows[r_i]
            row.cells[0].paragraphs[0].text = c_type
            row.cells[0].paragraphs[0].runs[0].bold = (c_type == "Ownership")
            row.cells[1].paragraphs[0].text = c_label

            for s_i, s_obj in enumerate(display_sites):
                evs = s_obj.get("evidence", [])
                has_clue = matcher(evs)
                c_cell = row.cells[2 + s_i]
                c_p = c_cell.paragraphs[0]
                c_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                r_mark = c_p.add_run("●" if has_clue else "—")
                r_mark.bold = has_clue
                if has_clue:
                    r_mark.font.color.rgb = RGBColor(30, 100, 180) if c_type == "Ownership" else RGBColor(100, 110, 120)

            for c_idx in range(matrix_cols):
                cell = row.cells[c_idx]
                cell.width = t_mat_widths[c_idx]
                if len(cell.paragraphs[0].runs) > 0 and c_idx not in range(2, matrix_cols):
                    cell.paragraphs[0].runs[0].font.name = "Cambria"
                    cell.paragraphs[0].runs[0].font.size = Pt(8.0)
                _set_cell_background(cell, "FFFFFF")
                _set_cell_margins(cell, top=20, bottom=20, left=30, right=30)

        # Explanatory legal footer note
        p_note = doc.add_paragraph()
        p_note.paragraph_format.space_before = Pt(3)
        p_note.paragraph_format.space_after = Pt(8)
        r_n = p_note.add_run(
            "Note: Ownership clues demonstrate shared administrative control and common syndicate operation. Software clues indicate platform sharing or white-label engine tenancy; software clues alone do not establish common beneficial ownership."
        )
        r_n.italic = True
        r_n.font.name = "Cambria"
        r_n.font.size = Pt(8.5)

        p_post_sim = doc.add_paragraph()
        p_post_sim.paragraph_format.space_after = Pt(8)

    # -------------------------------------------------------------
    # SECTION 3.2: CASHIER FLOW & MULE FINANCIAL INTELLIGENCE
    # -------------------------------------------------------------
    if has_cashier_intel:
        p_mule_sep = doc.add_paragraph()
        p_mule_sep.paragraph_format.space_before = Pt(10)
        p_mule_sep.paragraph_format.space_after = Pt(4)

        h3_2 = doc.add_paragraph()
        h3_2.paragraph_format.space_before = Pt(6)
        h3_2.paragraph_format.space_after = Pt(6)
        r_h3_2 = h3_2.add_run("3.2 Cashier Flow & Payment Account Intelligence")
        r_h3_2.bold = True
        r_h3_2.font.size = Pt(12)
        r_h3_2.font.name = "Cambria"
        r_h3_2.font.color.rgb = RGBColor(54, 96, 145)

        p_mule_desc = doc.add_paragraph()
        p_mule_desc.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        p_mule_desc.paragraph_format.space_after = Pt(8)
        r_mule_lead = p_mule_desc.add_run(
            f"Forensic network inspection and cashier session telemetry identified structured peer-to-peer (P2P) banking intermediaries "
            f"deployed by the operators of {target_domain}. Clandestine betting operations systematically circumvent regulated payment "
            f"gateways and Merchant Category Codes (MCC 7995) by utilizing rotating mule accounts and unverified UPI virtual payment addresses. "
            f"Players are instructed to deposit funds to third-party individual accounts and upload the 12-digit Unique Transaction Reference (UTR) "
            f"number for manual transaction reconciliation, evidencing unauthorized money laundering and financial evasion."
        )
        r_mule_lead.font.name = "Cambria"
        r_mule_lead.font.size = Pt(10)

        # 2-Column Table of Forensic Financial Parameters
        mule_params = []
        if upis:
            mule_params.append(("Primary Payment Mechanism", "Unified Payments Interface (UPI) / Peer-to-Peer IMPS"))
            mule_params.append(("Identified Beneficiary VPA(s)", ", ".join(upis)))
        elif crypto_list:
            mule_params.append(("Primary Payment Mechanism", "Cryptocurrency Asset Transfer"))
            mule_params.append(("Destination Crypto Wallet(s)", ", ".join(crypto_list)))
        else:
            mule_params.append(("Primary Payment Mechanism", ", ".join(modes) if modes else "Integrated Web Cashier"))

        if mule.get("account_holder_name") and mule["account_holder_name"] != "N/A":
            mule_params.append(("Account Holder / Payee Name", mule["account_holder_name"]))

        vpa_handles = [u.split("@")[-1].lower() for u in upis if "@" in u]
        bank_derived = "N/A"
        if "oky" in vpa_handles:
            bank_derived = "Yes Bank / Axis Bank (Google Pay PSP handle '@oky')"
        elif "okaxis" in vpa_handles or "axis" in vpa_handles:
            bank_derived = "Axis Bank"
        elif "ybl" in vpa_handles or "ibl" in vpa_handles:
            bank_derived = "Yes Bank (PhonePe PSP)"
        elif "paytm" in vpa_handles:
            bank_derived = "Paytm Payments Bank"
        elif mule.get("bank_name") and mule["bank_name"] != "N/A":
            bank_derived = mule["bank_name"]

        if bank_derived != "N/A":
            mule_params.append(("Associated Banking Partner / PSP", bank_derived))

        slabs = mule.get("deposit_slabs", [])
        min_dep = mule.get("min_deposit")
        if slabs:
            min_dep_disp = str(min_dep) if min_dep and str(min_dep).strip() not in ("N/A", "None", "") else "N/A"
            mule_params.append(("Captured Deposit Limits / Slabs", f"Minimum Entry: {min_dep_disp} | Detected Slabs: {', '.join(slabs)}"))
        elif min_dep and str(min_dep).strip() not in ("N/A", "None", ""):
            mule_params.append(("Minimum Deposit Amount", str(min_dep)))

        if has_utr:
            mule_params.append(("Transaction Reconciliation Protocol", "Mandatory submission of 12-digit Bank UTR / Payment Screenshot"))

        if was and was[0]:
            mule_params.append(("Direct WhatsApp Support / Cashier Desk", str(was[0])))

        if apk_data.get("apk_discovered") and apk_data.get("apks") and apk_data["apks"][0].get("url"):
            mule_params.append(("Mobile Client Distribution (APK)", str(apk_data["apks"][0]["url"])))

        t_mule = doc.add_table(rows=len(mule_params) + 1, cols=2)
        t_mule.alignment = WD_TABLE_ALIGNMENT.CENTER
        _prevent_row_split(t_mule)
        _set_table_grid_borders(t_mule, "000000", sz="4")

        mule_headers = ["Forensic Financial Parameter", "Captured Evidence & Operational Intelligence"]
        t_m_widths = [Inches(2.5), Inches(4.2)]
        for m_i, m_h in enumerate(mule_headers):
            cell = t_mule.rows[0].cells[m_i]
            cell.width = t_m_widths[m_i]
            p = cell.paragraphs[0]
            r = p.add_run(m_h)
            r.bold = True
            r.font.name = "Cambria"
            r.font.size = Pt(9.5)
            _set_cell_background(cell, "F1F5F9")
            _set_cell_margins(cell, top=35, bottom=35, left=45, right=45)

        for r_i, (param_k, param_v) in enumerate(mule_params, start=1):
            row = t_mule.rows[r_i]
            row.cells[0].width = t_m_widths[0]
            row.cells[1].width = t_m_widths[1]

            p0 = row.cells[0].paragraphs[0]
            r0 = p0.add_run(param_k)
            r0.bold = True
            r0.font.name = "Cambria"
            r0.font.size = Pt(9)

            p1 = row.cells[1].paragraphs[0]
            val_str = str(param_v) if param_v is not None else "N/A"
            if val_str.startswith("http"):
                _add_hyperlink(p1, val_str, val_str, font_name="Cambria", font_size=Pt(9))
            else:
                r1 = p1.add_run(val_str)
                r1.font.name = "Cambria"
                r1.font.size = Pt(9)

            _set_cell_background(row.cells[0], "FFFFFF")
            _set_cell_background(row.cells[1], "FFFFFF")
            _set_cell_margins(row.cells[0], top=35, bottom=35, left=45, right=45)
            _set_cell_margins(row.cells[1], top=35, bottom=35, left=45, right=45)

        p_post_mule = doc.add_paragraph()
        p_post_mule.paragraph_format.space_after = Pt(6)

        # Decoded QR code card in Section 3.2
        qr_list = intel.get("qr_evidence_list", [])
        if not qr_list and qr_data.get("qr_detected"):
            legacy_crop = os.path.join(output_dir, "qr_code_evidence.png")
            if not qr_data.get("qr_crop_path") and os.path.exists(legacy_crop):
                qr_data["qr_crop_path"] = legacy_crop
            if qr_data.get("qr_crop_path") or qr_data.get("qr_payload"):
                qr_list = [qr_data]

        if qr_list:
            p_qr_hdr = doc.add_paragraph()
            p_qr_hdr.paragraph_format.space_before = Pt(6)
            p_qr_hdr.paragraph_format.space_after = Pt(4)
            r_qh = p_qr_hdr.add_run("Decoded Cashier Payment QR Evidence:")
            r_qh.bold = True
            r_qh.font.name = "Cambria"
            r_qh.font.size = Pt(11)

            for q_idx, q_item in enumerate(qr_list, start=1):
                q_crop = q_item.get("qr_crop_path")
                if q_crop:
                    if not os.path.isabs(q_crop) and not os.path.exists(q_crop):
                        cand_crop = os.path.join(output_dir, os.path.basename(q_crop))
                        if os.path.exists(cand_crop):
                            q_crop = cand_crop
                if not q_crop or not os.path.exists(q_crop):
                    for cand_name in [f"qr_code_evidence_{q_idx}.png", "qr_code_evidence.png"]:
                        cand_path = os.path.join(output_dir, cand_name)
                        if os.path.exists(cand_path):
                            q_crop = cand_path
                            break

                q_cat = q_item.get("category", "UPI Gateway")
                q_payload = q_item.get("raw_payload", "N/A")

                qr_tbl = doc.add_table(rows=1, cols=2)
                qr_tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
                _prevent_row_split(qr_tbl)
                _set_table_grid_borders(qr_tbl, "000000", sz="4")

                row_c = qr_tbl.rows[0].cells
                row_c[0].width = Inches(1.8)
                row_c[1].width = Inches(4.8)

                p_qimg = row_c[0].paragraphs[0]
                p_qimg.alignment = WD_ALIGN_PARAGRAPH.CENTER
                if q_crop and os.path.exists(q_crop):
                    try:
                        p_qimg.add_run().add_picture(q_crop, width=Inches(1.4))
                    except Exception:
                        p_qimg.add_run("[QR Image Captured]")
                else:
                    p_qimg.add_run("[QR Image Captured]")

                p_qinfo = row_c[1].paragraphs[0]
                r_qt = p_qinfo.add_run(f"QR Code #{q_idx}: Scannable Dynamic Payment QR\n")
                r_qt.bold = True
                r_qt.font.name = "Cambria"
                r_qt.font.size = Pt(10)

                r_qd = p_qinfo.add_run(f"Classification: {q_cat}\nDecoded Payload: {q_payload}")
                r_qd.font.name = "Courier New"
                r_qd.font.size = Pt(8.5)

                extra_info = []
                if q_item.get("merchant_name") and q_item["merchant_name"] != "N/A":
                    extra_info.append(f"Beneficiary / Merchant: {q_item['merchant_name']}")
                if q_item.get("upi_id") and q_item["upi_id"] != "N/A":
                    extra_info.append(f"Beneficiary UPI ID: {q_item['upi_id']}")
                if q_item.get("amount") and q_item["amount"] != "N/A":
                    extra_info.append(f"Preset Deposit Amount: Rs. {q_item['amount']}")
                if extra_info:
                    r_extra = p_qinfo.add_run("\n" + "\n".join(extra_info))
                    r_extra.font.name = "Cambria"
                    r_extra.font.size = Pt(8.5)
                    r_extra.bold = True

                _set_cell_margins(row_c[0], top=40, bottom=40, left=40, right=40)
                _set_cell_margins(row_c[1], top=40, bottom=40, left=40, right=40)
                doc.add_paragraph().paragraph_format.space_after = Pt(4)

    # -------------------------------------------------------------
    # SECTION 4: SCREENSHOTS
    # -------------------------------------------------------------
    doc.add_page_break()
    h4 = doc.add_paragraph()
    h4.paragraph_format.space_before = Pt(14)
    h4.paragraph_format.space_after = Pt(8)
    r_h4 = h4.add_run("4. Screenshots")
    r_h4.bold = True
    r_h4.font.size = Pt(14)
    r_h4.font.name = "Cambria"
    r_h4.font.color.rgb = RGBColor(54, 96, 145)

    if segments:
        proof_caption_cache = {}
        had_enrichment = False
        for seg in segments:
            proof_path = seg.get("proof_frame")
            if proof_path:
                try:
                    from engine.frame_annotator import ensure_annotated_proof_frame
                    proof_path = ensure_annotated_proof_frame(proof_path)
                    seg["proof_frame"] = proof_path
                except Exception:
                    pass

            prev_ai_sum = seg.get("ai_summary", "")
            caption_sentence = generate_segment_caption(seg, promoted_game_name, proof_cache=proof_caption_cache)
            if seg.get("ai_summary") != prev_ai_sum:
                had_enrichment = True

            # Narrative Caption directly above the screenshot table
            p_cap = doc.add_paragraph()
            p_cap.paragraph_format.space_before = Pt(8)
            p_cap.paragraph_format.space_after = Pt(4)
            p_cap.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
            p_cap.paragraph_format.keep_with_next = True
            r_cap = p_cap.add_run(caption_sentence)
            r_cap.font.name = "Cambria"
            r_cap.font.size = Pt(11)

            # Screenshot Boxed Table (1 col, 2 rows: Row 0 Image, Row 1 TimeStamp)
            stbl = doc.add_table(rows=2, cols=1)
            stbl.alignment = WD_TABLE_ALIGNMENT.CENTER
            _set_table_grid_borders(stbl, "000000", sz="8")
            _prevent_row_split(stbl)

            # Row 0: Image
            c_img = stbl.rows[0].cells[0]
            c_img.width = Inches(6.3)
            p_img = c_img.paragraphs[0]
            p_img.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p_img.paragraph_format.space_after = Pt(0)

            if proof_path and os.path.exists(proof_path):
                try:
                    display_path, is_portrait = _prepare_proof_image(proof_path)
                    if is_portrait:
                        p_img.add_run().add_picture(display_path, height=Inches(4.5))
                    else:
                        p_img.add_run().add_picture(display_path, width=Inches(6.15))
                except Exception as e:
                    p_img.add_run(f"[Proof Frame Image: {os.path.basename(proof_path)}]")
            else:
                p_img.add_run("[Proof Frame Image Captured]")

            _set_cell_margins(c_img, top=60, bottom=40, left=50, right=50)

            # Row 1: Right-Aligned TimeStamp
            c_ts = stbl.rows[1].cells[0]
            c_ts.width = Inches(6.3)
            p_ts = c_ts.paragraphs[0]
            p_ts.alignment = WD_ALIGN_PARAGRAPH.RIGHT
            p_ts.paragraph_format.space_after = Pt(0)

            r_ts_lbl = p_ts.add_run("TimeStamp: ")
            r_ts_lbl.bold = True
            r_ts_lbl.font.name = "Cambria"
            r_ts_lbl.font.size = Pt(9.5)

            # Use official timestamp formatting
            seg_start = seg.get("start_time")
            if seg_start is not None and str(seg_start).replace(".", "").isdigit():
                # Relative video timestamp
                ts_str = f"{timestamp_table_disp} (Frame: {format_time_val(seg_start)})"
            else:
                ts_str = timestamp_table_disp

            r_ts_val = p_ts.add_run(ts_str)
            r_ts_val.font.name = "Cambria"
            r_ts_val.font.size = Pt(9.5)

            _set_cell_margins(c_ts, top=40, bottom=40, left=50, right=50)

            doc.add_paragraph().paragraph_format.space_after = Pt(14)

        if had_enrichment and os.path.exists(output_dir):
            try:
                with open(seg_json_path, "w", encoding="utf-8") as f:
                    json.dump(segments, f, indent=2)
                logger.info(f"Persisted enriched Gemma-4B screenshot summaries to {seg_json_path}")
            except Exception as e:
                logger.warning(f"Failed to persist updated segments to {seg_json_path}: {e}")
    else:
        p_no = doc.add_paragraph("[No segment records found]")
        p_no.paragraph_format.space_after = Pt(14)

    # -------------------------------------------------------------
    # ANNEXURE - I: EMERGENCY BLOCKING INVENTORY TABLE (9 Columns)
    # -------------------------------------------------------------
    doc.add_page_break()
    p_an1_hdr = doc.add_paragraph()
    p_an1_hdr.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_an1_hdr.paragraph_format.space_before = Pt(14)
    p_an1_hdr.paragraph_format.space_after = Pt(8)
    r_an1 = p_an1_hdr.add_run("Annexure - I")
    r_an1.bold = True
    r_an1.font.name = "Cambria"
    r_an1.font.size = Pt(14)

    # Build comprehensive inventory of all discovered platforms
    annexure1_rows = []
    # 1. Main Web Application
    fin_summary_str = ""
    if crypto_list:
        fin_summary_str = f"USDT: {crypto_list[0][:12]}..."
    elif upis:
        fin_summary_str = f"UPI: {upis[0]}"
    else:
        fin_summary_str = "-NA-"

    annexure1_rows.append({
        "sno": "1",
        "game_name": promoted_game_name,
        "game_link": target_url,
        "game_status": "Active  & Available",
        "platform_type": f"{promoted_game_name}\n(Website)",
        "platform_link": target_url,
        "platform_status": "Active  & Available",
        "financial_details": fin_summary_str,
        "assessed_date": assessment_date_disp
    })

    # 2. Redirected Exchange
    if red_dom:
        annexure1_rows.append({
            "sno": "1",
            "game_name": promoted_game_name,
            "game_link": target_url,
            "game_status": "Active  & Available",
            "platform_type": f"{promoted_game_name}\n(Exchange Backend)",
            "platform_link": f"https://{red_dom}",
            "platform_status": "Active  & Available",
            "financial_details": fin_summary_str,
            "assessed_date": assessment_date_disp
        })

    # Discovered Social & Communication Platforms from Crawler Forensics
    discovered_socials = []
    for wa in legal_data.get("official_whatsapps", []) or social_intel.get("whatsapps", []):
        discovered_socials.append(("Whatsapp", wa if wa.startswith("http") else f"https://wa.me/{wa.replace('+', '')}"))
    for tg in legal_data.get("official_telegrams", []) or social_intel.get("telegrams", []):
        discovered_socials.append(("Telegram Channel", tg))
    for insta in social_intel.get("instagrams", []):
        discovered_socials.append(("Instagram", insta))
    for fb in social_intel.get("facebooks", []):
        discovered_socials.append(("Face book", fb))
    for tw in social_intel.get("twitters", []):
        discovered_socials.append(("X.com", tw))
    for yt in social_intel.get("youtubes", []):
        discovered_socials.append(("YouTube", yt))
    for apk in intel.get("apk_evidence", {}).get("apks", []):
        apk_url = apk.get("url") if isinstance(apk, dict) else str(apk)
        if apk_url:
            discovered_socials.append(("Android APK", apk_url))
    for sim in similar_sites:
        if sim.get("tier") in ["likely_same_operator", "same_template"] and sim.get("operator_score", 0) >= 0.8:
            s_dom = sim.get("domain")
            if s_dom and s_dom != target_domain:
                discovered_socials.append((f"Syndicate Mirror ({sim.get('tier', '').replace('_', ' ').title()})", f"https://{s_dom}"))

    # Deduplicate platforms while preserving order
    seen_platforms = {target_url.lower().rstrip("/")}
    if red_dom:
        seen_platforms.add(f"https://{red_dom}".lower().rstrip("/"))
    unique_discovered_socials = []
    for plat_type, plat_url in discovered_socials:
        norm_u = plat_url.lower().rstrip("/")
        if norm_u not in seen_platforms:
            seen_platforms.add(norm_u)
            unique_discovered_socials.append((plat_type, plat_url))

    # Add each social channel as a dedicated row in Annexure I
    p_counter = 2
    for plat_type, plat_url in unique_discovered_socials:
        annexure1_rows.append({
            "sno": "1",
            "game_name": promoted_game_name,
            "game_link": target_url,
            "game_status": "Active  & Available",
            "platform_type": f"{p_counter}. {promoted_game_name}\n({plat_type})",
            "platform_link": plat_url,
            "platform_status": "Active  & Available",
            "financial_details": "-NA-",
            "assessed_date": "Not Assessed" if plat_type in ["Instagram", "Face book", "X.com", "YouTube"] else assessment_date_disp
        })
        p_counter += 1

    t4_widths = [Inches(0.43), Inches(0.58), Inches(0.79), Inches(0.73), Inches(0.99), Inches(0.81), Inches(0.76), Inches(0.77), Inches(0.81)]
    t4 = doc.add_table(rows=len(annexure1_rows) + 1, cols=9)
    t4.alignment = WD_TABLE_ALIGNMENT.CENTER
    _prevent_row_split(t4)
    _set_table_grid_borders(t4, "000000", sz="4")

    t4_hdr_names = [
        "S.No.",
        "Game name",
        "Link(s) to the game",
        "Status \tof the game (whether active)",
        "Platform(s) (Telegram/\n Website/\n Application/\n other social media \tintermediary) *",
        "Link(s) to the platform(s)",
        "Status \tof the platform(s)",
        "Financial details, if identified",
        "Date \ton which the game was assessed"
    ]

    for idx, name in enumerate(t4_hdr_names):
        cell = t4.rows[0].cells[idx]
        cell.width = t4_widths[idx]
        p = cell.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r = p.add_run(name)
        r.bold = True
        r.font.name = "Times New Roman"
        r.font.size = Pt(8.5)
        _set_cell_background(cell, "A5C9EB")
        _set_cell_margins(cell, top=60, bottom=60, left=40, right=40)

    for r_idx, item in enumerate(annexure1_rows, start=1):
        row = t4.rows[r_idx]
        values = [
            item["sno"],
            item["game_name"],
            item["game_link"],
            item["game_status"],
            item["platform_type"],
            item["platform_link"],
            item["platform_status"],
            item["financial_details"],
            item["assessed_date"]
        ]
        for c_idx, val in enumerate(values):
            cell = row.cells[c_idx]
            cell.width = t4_widths[c_idx]
            p = cell.paragraphs[0]
            if c_idx in [0, 3, 6, 7, 8]:
                p.alignment = WD_ALIGN_PARAGRAPH.CENTER

            if c_idx in [2, 5] and (str(val).startswith("http") or "." in str(val)):
                _add_hyperlink(p, val, val, font_name="Times New Roman", font_size=Pt(8.0))
            else:
                r = p.add_run(val)
                r.font.name = "Times New Roman"
                r.font.size = Pt(8.0)
                if c_idx in [0, 1]:
                    r.bold = True

            _set_cell_background(cell, "FFFFFF")
            _set_cell_margins(cell, top=40, bottom=40, left=40, right=40)

    # Statutory Footnote for Annexure I
    p_fn1 = doc.add_paragraph()
    p_fn1.paragraph_format.space_before = Pt(6)
    p_fn1.paragraph_format.space_after = Pt(14)
    r_fn1 = p_fn1.add_run(
        "*All the platforms, including but not limited to, the social media websites where the online game has presence "
        "must be documented. This is required to enforce effective emergency blocking of all related links and documentation."
    )
    r_fn1.bold = True
    r_fn1.font.name = "Times New Roman"
    r_fn1.font.size = Pt(9.0)

    # -------------------------------------------------------------
    # ANNEXURE - II: MEETING WITH THE AUTHORITY (10 Columns, Multi-tier Header)
    # -------------------------------------------------------------
    doc.add_page_break()
    p_an2_hdr = doc.add_paragraph()
    p_an2_hdr.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_an2_hdr.paragraph_format.space_before = Pt(14)
    p_an2_hdr.paragraph_format.space_after = Pt(8)
    r_an2 = p_an2_hdr.add_run("Annexure - II (Meeting with the Authority)")
    r_an2.bold = True
    r_an2.font.name = "Cambria"
    r_an2.font.size = Pt(14)

    t5_widths = [Inches(0.38), Inches(0.74), Inches(0.46), Inches(0.71), Inches(0.86), Inches(0.57), Inches(0.75), Inches(0.53), Inches(0.60), Inches(0.66)]
    t5 = doc.add_table(rows=3, cols=10)
    t5.alignment = WD_TABLE_ALIGNMENT.CENTER
    _prevent_row_split(t5)
    _set_table_grid_borders(t5, "000000", sz="4")

    # Header Row 0
    r0_names = [
        "S.No.",
        "Reference No.",
        "Game Name",
        "Platform(s) (Telegram/\nWebsite/\nApplication/\nOther SMI*)",
        "PMU** and Secretariat’s Opinion",
        "PMU** and Secretariat’s Opinion",
        "PMU** and Secretariat’s Opinion",
        "Game \tURL(s)",
        "Platform URL(s)",
        "Merchant a/c details"
    ]
    for idx, name in enumerate(r0_names):
        cell = t5.rows[0].cells[idx]
        cell.width = t5_widths[idx]
        p = cell.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r = p.add_run(name)
        r.bold = True
        r.font.name = "Times New Roman"
        r.font.size = Pt(8.0)
        _set_cell_background(cell, "A5C9EB")
        _set_cell_margins(cell, top=50, bottom=50, left=30, right=30)

    # Header Row 1 (Sub-headers: Only cols 4, 5, 6 have text; others merged vertically)
    opinion_subheaders = {
        4: ("Technical Wing’s Opinion", "4D93D9"),
        5: ("Financial Wing’s Opinion", "4C94D8"),
        6: ("Secretariat's Opinion", "4D93D9")
    }
    for idx in range(10):
        cell = t5.rows[1].cells[idx]
        cell.width = t5_widths[idx]
        p = cell.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        if idx in opinion_subheaders:
            op_name, op_color = opinion_subheaders[idx]
            r = p.add_run(op_name)
            r.bold = True
            r.font.name = "Times New Roman"
            r.font.size = Pt(8.0)
            r.font.color.rgb = RGBColor(255, 255, 255)
            _set_cell_background(cell, op_color)
        else:
            _set_cell_background(cell, "A5C9EB")
        _set_cell_margins(cell, top=50, bottom=50, left=30, right=30)

    # Merge Row 0 cells 4, 5, 6 horizontally for "PMU** and Secretariat’s Opinion"
    t5.rows[0].cells[4].merge(t5.rows[0].cells[6])
    t5.rows[0].cells[4].text = "PMU** and Secretariat’s Opinion"
    t5.rows[0].cells[4].paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
    t5.rows[0].cells[4].paragraphs[0].runs[0].bold = True
    t5.rows[0].cells[4].paragraphs[0].runs[0].font.name = "Times New Roman"
    t5.rows[0].cells[4].paragraphs[0].runs[0].font.size = Pt(8.5)
    _set_cell_background(t5.rows[0].cells[4], "A5C9EB")

    # Merge vertical columns in rows 0 & 1 for cols 0, 1, 2, 3, 7, 8, 9
    for col_i in [0, 1, 2, 3, 7, 8, 9]:
        try:
            t5.rows[0].cells[col_i].merge(t5.rows[1].cells[col_i])
        except Exception:
            pass

    # Row 2: Pre-populated investigation case row
    p_types = ["Website"]
    if is_telegram_origin:
        p_types.insert(0, "Telegram")
    if red_dom:
        p_types.append("Exchange")
    for s_name, _ in unique_discovered_socials:
        clean_s = s_name.split("(")[0].strip() if "Syndicate" in s_name else s_name
        if clean_s not in p_types and len(p_types) < 4:
            p_types.append(clean_s)
    platforms_list_str = ", ".join(p_types)

    row_data_vals = [
        "1",
        raw_report_id,
        promoted_game_name,
        platforms_list_str,
        "",  # Technical Wing (Blank for Authority committee)
        "",  # Financial Wing (Blank for Authority committee)
        "",  # Secretariat (Blank for Authority committee)
        target_url,
        target_url if not red_dom else f"https://{red_dom}",
        merchant_ac_disp.replace("\n", " | ")
    ]

    for c_i, val in enumerate(row_data_vals):
        cell = t5.rows[2].cells[c_i]
        cell.width = t5_widths[c_i]
        p = cell.paragraphs[0]
        if c_i in [0, 4, 5, 6]:
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        if c_i in [7, 8] and (str(val).startswith("http") or "." in str(val)):
            _add_hyperlink(p, val, val, font_name="Times New Roman", font_size=Pt(7.5))
        else:
            r = p.add_run(val)
            r.font.name = "Times New Roman"
            r.font.size = Pt(7.5)
        _set_cell_background(cell, "FFFFFF")
        _set_cell_margins(cell, top=40, bottom=40, left=30, right=30)

    # Statutory Footnotes for Annexure II
    p_fn2_1 = doc.add_paragraph()
    p_fn2_1.paragraph_format.space_before = Pt(6)
    p_fn2_1.paragraph_format.space_after = Pt(1)
    r_fn2_1 = p_fn2_1.add_run("*SMI: Social Media Intermediary")
    r_fn2_1.bold = True
    r_fn2_1.font.name = "Times New Roman"
    r_fn2_1.font.size = Pt(9.0)

    p_fn2_2 = doc.add_paragraph()
    p_fn2_2.paragraph_format.space_before = Pt(0)
    p_fn2_2.paragraph_format.space_after = Pt(14)
    r_fn2_2 = p_fn2_2.add_run("**PMU: Project Management Unit")
    r_fn2_2.bold = True
    r_fn2_2.font.name = "Times New Roman"
    r_fn2_2.font.size = Pt(9.0)

    # -------------------------------------------------------------
    # ANNEXURE - III (CONDITIONAL): PAYMENT GATEWAY DOSSIERS
    # -------------------------------------------------------------
    if has_deep_gateway_telemetry:
        doc.add_page_break()
        p_an3_hdr = doc.add_paragraph()
        p_an3_hdr.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p_an3_hdr.paragraph_format.space_before = Pt(14)
        p_an3_hdr.paragraph_format.space_after = Pt(8)
        r_an3 = p_an3_hdr.add_run("Annexure - III (Payment Gateway & Network Telemetry Dossiers)")
        r_an3.bold = True
        r_an3.font.name = "Cambria"
        r_an3.font.size = Pt(14)

        p_an3_desc = doc.add_paragraph()
        p_an3_desc.paragraph_format.space_after = Pt(6)
        p_an3_desc.add_run(
            "During automated cashier exploration and deposit sequence execution, dynamic network telemetry intercepted "
            "the underlying payment aggregator transactions across the platform's financial pipeline."
        )

        try:
            with open(cf_path, "r", encoding="utf-8") as f:
                cf_data = json.load(f)
                net_eps = cf_data.get("network_endpoints") or cf_data.get("payment_apis") or []
                if net_eps:
                    tbl_an3 = doc.add_table(rows=1, cols=4)
                    tbl_an3.alignment = WD_TABLE_ALIGNMENT.CENTER
                    _set_table_grid_borders(tbl_an3, "000000", sz="4")

                    an3_headers = ["#", "Phase & Trigger", "Intercepted Endpoint / URL", "Captured Parameters"]
                    an3_widths = [Inches(0.4), Inches(1.8), Inches(2.3), Inches(2.3)]
                    for idx, h_name in enumerate(an3_headers):
                        c = tbl_an3.rows[0].cells[idx]
                        c.width = an3_widths[idx]
                        c.text = h_name
                        p = c.paragraphs[0]
                        p.runs[0].bold = True
                        p.runs[0].font.name = "Cambria"
                        p.runs[0].font.size = Pt(9)
                        _set_cell_background(c, "A5C9EB")
                        _set_cell_margins(c, top=40, bottom=40, left=40, right=40)

                    for ep_i, ep in enumerate(net_eps[:20], 1):
                        row_c = tbl_an3.add_row().cells
                        row_c[0].width = an3_widths[0]
                        row_c[1].width = an3_widths[1]
                        row_c[2].width = an3_widths[2]
                        row_c[3].width = an3_widths[3]

                        row_c[0].text = str(ep_i)
                        row_c[0].paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER

                        row_c[1].text = f"[{ep.get('phase', 'Cashier Traversal')}]\n{ep.get('action_trigger', ep.get('action', 'API Call'))}"
                        row_c[2].text = ep.get("endpoint_url", ep.get("url", ""))

                        p_params = []
                        if ep.get("merchant_order_id"):
                            p_params.append(f"Order: {ep['merchant_order_id']}")
                        if ep.get("payee_vpa"):
                            p_params.append(f"VPA: {ep['payee_vpa']}")
                        if ep.get("beneficiary_name"):
                            p_params.append(f"Beneficiary: {ep['beneficiary_name']}")
                        if ep.get("raw_upi_intent"):
                            p_params.append(f"UPI Intent: {ep['raw_upi_intent'][:30]}...")
                        row_c[3].text = "\n".join(p_params) if p_params else "Gateway Telemetry Recorded"

                        for c in row_c:
                            if len(c.paragraphs[0].runs) > 0:
                                c.paragraphs[0].runs[0].font.name = "Times New Roman"
                                c.paragraphs[0].runs[0].font.size = Pt(8.0)
                            _set_cell_margins(c, top=40, bottom=40, left=40, right=40)
                    _prevent_row_split(tbl_an3)
        except Exception:
            pass

    # Save Document
    doc.save(out_path)

    # Convert to PDF automatically via LibreOffice
    try:
        import subprocess
        subprocess.run(
            ["libreoffice", "--headless", "--convert-to", "pdf", "evidence_report.docx"],
            cwd=output_dir,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False
        )
    except Exception:
        pass

    return out_path


def ensure_court_pdf_and_pages(output_dir: str, task_id: str = "N/A", complaint_id: str = "N/A", complaint_date=None, force_rebuild: bool = False) -> dict:
    """
    Ensures that:
      1. outputs/{task_id}/evidence_report.docx exists (generated via generate_docx_report)
      2. outputs/{task_id}/court_evidence_report.pdf exists (converted via LibreOffice headless)
      3. outputs/{task_id}/docx_pages/ contains high-res page-01.png, page-02.png, ... (via pdftoppm)
      4. outputs/{task_id}/docx_manifest.json is created and cached
    Returns the manifest dictionary containing total pages, page URLs, and section page offsets.
    """
    import subprocess
    import tempfile
    import shutil

    out_dir = Path(output_dir)
    docx_file = out_dir / "evidence_report.docx"
    pdf_file = out_dir / "court_evidence_report.pdf"
    manifest_file = out_dir / "docx_manifest.json"
    pages_dir = out_dir / "docx_pages"

    if not docx_file.exists() or force_rebuild:
        generate_docx_report(str(out_dir), task_id=str(task_id), complaint_id=complaint_id, complaint_date=complaint_date)

    # 1. Generate or update PDF from DOCX
    need_pdf = force_rebuild or not pdf_file.exists()
    if not need_pdf and docx_file.exists():
        need_pdf = pdf_file.stat().st_mtime < docx_file.stat().st_mtime or pdf_file.stat().st_size < 1000

    if need_pdf:
        with tempfile.TemporaryDirectory() as tmp_dir:
            profile_flag = f"-env:UserInstallation=file://{tmp_dir}/lo_profile"
            cmd = ["soffice", "--headless", profile_flag, "--convert-to", "pdf:writer_pdf_Export", "--outdir", tmp_dir, str(docx_file.resolve())]
            subprocess.run(cmd, capture_output=True, text=True, timeout=60)
            tmp_pdf = Path(tmp_dir) / (docx_file.stem + ".pdf")
            if tmp_pdf.exists() and tmp_pdf.stat().st_size > 1000:
                shutil.copy2(str(tmp_pdf), str(pdf_file))
            else:
                cmd2 = ["libreoffice", "--headless", profile_flag, "--convert-to", "pdf", "--outdir", str(out_dir), str(docx_file.resolve())]
                subprocess.run(cmd2, capture_output=True, text=True, timeout=60)
                gen_pdf = out_dir / (docx_file.stem + ".pdf")
                if gen_pdf.exists() and gen_pdf != pdf_file:
                    shutil.copy2(str(gen_pdf), str(pdf_file))

    # 2. Check if pages & manifest exist and are fresh
    if not force_rebuild and manifest_file.exists() and pages_dir.exists():
        existing_pages = sorted(pages_dir.glob("page-*.png"))
        if existing_pages and manifest_file.stat().st_mtime >= pdf_file.stat().st_mtime:
            try:
                with open(manifest_file, "r", encoding="utf-8") as mf:
                    return json.load(mf)
            except Exception:
                pass

    # 3. Generate PNG pages using pdftoppm
    pages_dir.mkdir(parents=True, exist_ok=True)
    if force_rebuild:
        for old_img in pages_dir.glob("page-*.png"):
            try:
                old_img.unlink()
            except Exception:
                pass

    cmd_ppm = ["pdftoppm", "-png", "-r", "150", str(pdf_file.resolve()), str(pages_dir / "page")]
    subprocess.run(cmd_ppm, capture_output=True, text=True, timeout=60, check=True)

    page_files = sorted(pages_dir.glob("page-*.png"))
    total_pages = len(page_files)

    # 4. Extract section bookmarks
    sections = [
        {"name": "Cover Page", "page": 1},
        {"name": "Table of Contents", "page": 2}
    ]
    seen = set(["Cover Page", "Table of Contents"])
    for p in range(3, total_pages + 1):
        try:
            res = subprocess.run(["pdftotext", "-f", str(p), "-l", str(p), str(pdf_file.resolve()), "-"], capture_output=True, text=True, timeout=10)
            txt = res.stdout or ""
            if "1. Executive Summary" not in seen and re.search(r'1\.\s*Executive\s+summary', txt, re.IGNORECASE):
                sections.append({"name": "1. Executive Summary", "page": p})
                seen.add("1. Executive Summary")
            if "2. Brief Description" not in seen and (re.search(r'2\.\s*Brief\s+description', txt, re.IGNORECASE) or re.search(r'Network Endpoint Details', txt, re.IGNORECASE)):
                sections.append({"name": "2. Brief Description", "page": p})
                seen.add("2. Brief Description")
            if "3. Observations" not in seen and (re.search(r'3\.\s*Observations', txt, re.IGNORECASE) or re.search(r'deposit interface provides', txt, re.IGNORECASE)):
                sections.append({"name": "3. Observations", "page": p})
                seen.add("3. Observations")
            if "3.1 Syndicate Analysis" not in seen and (re.search(r'3\.1\s*Syndicate', txt, re.IGNORECASE) or re.search(r'Similarity Analysis', txt, re.IGNORECASE)):
                sections.append({"name": "3.1 Syndicate & Similarity", "page": p})
                seen.add("3.1 Syndicate Analysis")
            if "3.2 Cashier Intelligence" not in seen and (re.search(r'3\.2\s*Cashier', txt, re.IGNORECASE) or re.search(r'Payment Account|Mule Financial Intelligence', txt, re.IGNORECASE)):
                sections.append({"name": "3.2 Cashier & Payment Intel", "page": p})
                seen.add("3.2 Cashier Intelligence")
            if "4. Screenshots & QR" not in seen and re.search(r'4\.\s*Screenshots', txt, re.IGNORECASE):
                sections.append({"name": "4. Screenshots & QR", "page": p})
                seen.add("4. Screenshots & QR")
            if "Annexure - I" not in seen and re.search(r'Annexure\s*-\s*I\b', txt, re.IGNORECASE):
                sections.append({"name": "Annexure I (Emergency Blocking)", "page": p})
                seen.add("Annexure - I")
            if "Annexure - II" not in seen and re.search(r'Annexure\s*-\s*II\b', txt, re.IGNORECASE):
                sections.append({"name": "Annexure II (Review Meeting)", "page": p})
                seen.add("Annexure - II")
        except Exception:
            pass

    manifest = {
        "task_id": str(task_id),
        "total_pages": total_pages,
        "pdf_filename": "court_evidence_report.pdf",
        "docx_filename": "evidence_report.docx",
        "pages": [
            {
                "page_number": idx + 1,
                "filename": f.name,
                "url": f"/api/tasks/{task_id}/report/docx-page/{idx + 1}",
                "title": f"Page {idx + 1}"
            }
            for idx, f in enumerate(page_files)
        ],
        "sections": sections
    }

    try:
        with open(manifest_file, "w", encoding="utf-8") as mf:
            json.dump(manifest, mf, indent=2)
    except Exception:
        pass

    return manifest


def generate_docx_html_preview(output_dir: str, task_id: str = "N/A", complaint_id: str = "N/A", complaint_date=None, force_rebuild: bool = False) -> str:
    """
    Renders the exact court-ready evidence_report as a high-fidelity, paginated A4 preview document.
    Every page is an authentic A4 physical sheet rendered from the official Word document with
    exact MeitY and C-DAC headers, centered Confidentiality tags, dot-leader table of contents,
    and running court footers.
    """
    out_dir = Path(output_dir)
    preview_file = out_dir / "evidence_report_docx_preview.html"

    manifest = ensure_court_pdf_and_pages(
        output_dir=str(out_dir),
        task_id=str(task_id),
        complaint_id=complaint_id,
        complaint_date=complaint_date,
        force_rebuild=force_rebuild
    )

    pages = manifest.get("pages", [])
    total_pages = manifest.get("total_pages", len(pages))
    sections = manifest.get("sections", [])

    section_nav_html = "".join([
        f'<button onclick="jumpToPage({s["page"]})" class="nav-btn">{s["name"]}</button>'
        for s in sections
    ])

    pages_html = "".join([
        f'''
        <div class="page-container" id="page-{p['page_number']}" data-page="{p['page_number']}">
            <div class="page-header-info">
                <span>OFFICIAL ASSESSMENT DOSSIER</span>
                <span>PAGE {p['page_number']} OF {total_pages}</span>
            </div>
            <div class="page-paper shadow-2xl">
                <img src="/api/tasks/{task_id}/report/docx-page/{p['page_number']}" alt="Assessment Report Page {p['page_number']}" loading="lazy" />
            </div>
            <div class="page-footer-badge">Page {p['page_number']} of {total_pages}</div>
        </div>
        '''
        for p in pages
    ])

    html_content = f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Technical Assessment Report - Task #{task_id}</title>
    <link rel="preconnect" href="https://fonts.googleapis.com">
    <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap" rel="stylesheet">
    <style>
        * {{ box-sizing: border-box; }}
        html, body {{
            margin: 0;
            padding: 0;
            background: #090d16;
            color: #f1f5f9;
            font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
            -webkit-font-smoothing: antialiased;
        }}
        .document-stage {{
            display: flex;
            flex-direction: column;
            align-items: center;
            padding: 24px 16px 80px 16px;
            gap: 28px;
        }}
        .page-container {{
            width: 100%;
            max-width: 860px;
            display: flex;
            flex-direction: column;
            align-items: center;
            position: relative;
        }}
        .page-header-info {{
            width: 100%;
            display: flex;
            justify-content: space-between;
            font-size: 11px;
            font-weight: 600;
            letter-spacing: 0.8px;
            color: #64748b;
            padding: 0 4px 6px 4px;
        }}
        .page-paper {{
            width: 100%;
            background: #ffffff;
            border-radius: 4px;
            box-shadow: 0 20px 45px -10px rgba(0, 0, 0, 0.7), 0 0 0 1px rgba(255, 255, 255, 0.08);
            overflow: hidden;
            transition: transform 0.2s ease;
        }}
        .page-paper img {{
            width: 100%;
            height: auto;
            display: block;
            border: none;
        }}
        .page-footer-badge {{
            margin-top: 8px;
            font-size: 11px;
            font-family: monospace;
            color: #64748b;
        }}
        @media print {{
            body {{
                background: #ffffff !important;
                padding: 0 !important;
            }}
            .document-stage {{
                padding: 0 !important;
                gap: 0 !important;
            }}
            .page-container {{
                max-width: 100% !important;
                page-break-after: always !important;
                break-after: page !important;
            }}
            .page-header-info, .page-footer-badge {{
                display: none !important;
            }}
            .page-paper {{
                box-shadow: none !important;
                border-radius: 0 !important;
            }}
        }}
    </style>
    <script>
        function jumpToPage(num) {{
            const el = document.getElementById('page-' + num);
            if (el) {{
                el.scrollIntoView({{ behavior: 'smooth', block: 'start' }});
            }}
        }}
    </script>
</head>
<body>
    <div class="document-stage">
        {pages_html}
    </div>
</body>
</html>
"""

    with open(preview_file, "w", encoding="utf-8") as out_f:
        out_f.write(html_content)

    return html_content


if __name__ == "__main__":
    td = sys.argv[1] if len(sys.argv) > 1 else "outputs/391"
    res = generate_docx_report(td, task_id="391", complaint_id="94", complaint_date="2026-06-29")
    print(f"Generated DOCX: {res}")
