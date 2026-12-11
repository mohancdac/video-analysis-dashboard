"""
generate_docx_report.py

Generates an official C-DAC / MeitY Technical Assessment Report (.docx) matching the
unified OG-PRATS Web Assessment Template (PG99-03Dec2026 & CashRummy-17Nov2026 standard):
  - Running Header: MeitY Logo (Left), "Confidential" (Center, Italic), C-DAC Logo (Right)
  - Running Footer: 2-column borderless table: Report ID (Left), Page number (Right)
  - Page 1: Title Cover Page (TECHNICAL ASSESSMENT REPORT / for the / Target / Report ID)
  - Page 2: Interactive Table of Contents (Clickable internal bookmarks + dot leaders)
  - Section 1: Executive summary
      * Purpose of the Report narrative & Complaint reference / embedded box
      * Summary of Findings (with clickable internal links to Screenshot N / EVD-*)
      * Major Observations (grouped by Origin / Web Application / Mobile Application)
      * Prepared For, Prepared By (dynamic analyst/investigator names)
      * Web Application details (6-col unified table with Evidence Id EVD-URL-*)
      * Web Application Details (Network Endpoint EVD-NEP-*, SHA256 Cert EVD-SHAC-*,
        optional Merchant A/C EVD-MD-*, Complaint / Testing / Report Generation dates)
      * Conditional 11x2 APK Analysis metadata table(s) (EVD-APK#-*)
  - Conditional Section 2: Technical Similarities with previous analyzed applications
      * Technical Similarity Score & UI Similarity Score comparison table
  - Section 3 (or 2): Brief description of the Channel
  - Section 4 (or 3): Observations based on web application
      * Functional/cashier observations, Payment & QR dossier table, and boxed 3x1
        User Navigation Flow Diagram card (EVD-FLOW-*)
  - Section 5 (or 4): Screenshots
      * Blue Heading 3 "Screenshot N(EVD-SS#-###)" + boxed 3x1 card (Caption in R0,
        Annotated Image in R1, Time Stamp in R2), with 3x2 grid pairing for portrait APK captures
  - Conditional Section 6 (or 5): Network Analysis
      * 2-col API ENDPOINT | RESPONSE table + API response screenshot cards
  - Annexure - I: Evidence Index Annexure (7-col #A5C9EB index with internal jump links) + 9x2 Legend
  - Annexure - II: Emergency Blocking Inventory Table (9 cols, #A5C9EB header, statutory footnote)
  - Conditional Annexure - III: Technical Similarity Parameter Matrix (4 cols per matched domain)
"""

import os
import sys
import time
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
from engine.workflow_diagram_generator import generate_workflow_diagram

# Control inclusion of the User Navigation Flow Diagram card in Section 4.
# Enabled by default per unified PG99/CashRummy OG-PRATS standard (override via env var).
INCLUDE_WORKFLOW_DIAGRAM_IN_DOCX = os.environ.get("INCLUDE_WORKFLOW_DIAGRAM_IN_DOCX", "true").lower() in ("true", "1", "yes")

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



def _add_bookmark(paragraph, bm_name: str, bm_id: int):
    """Inserts an OOXML bookmarkStart/bookmarkEnd anchor at the start of a paragraph."""
    if not bm_name:
        return
    clean_name = re.sub(r'[^A-Za-z0-9_]', '_', str(bm_name))[:40]
    bm_start = docx.oxml.shared.OxmlElement('w:bookmarkStart')
    bm_start.set(docx.oxml.shared.qn('w:id'), str(bm_id))
    bm_start.set(docx.oxml.shared.qn('w:name'), clean_name)
    bm_end = docx.oxml.shared.OxmlElement('w:bookmarkEnd')
    bm_end.set(docx.oxml.shared.qn('w:id'), str(bm_id))
    # Insert after pPr if present, otherwise at position 0
    p_pr = paragraph._p.find(docx.oxml.shared.qn('w:pPr'))
    insert_idx = 1 if p_pr is not None else 0
    paragraph._p.insert(insert_idx, bm_start)
    paragraph._p.insert(insert_idx + 1, bm_end)


class EvidenceRegistry:
    """
    Centralizes sequential EVD-* identifiers, bookmark anchors, and cross-reference
    tokens so Section 1 citations, Screenshot cards, and Evidence Index Annexure stay in sync.
    """

    def __init__(self):
        self._seq = 0
        self._bm_counter = 100
        self.records = []
        self.token_map = {}  # lowercased token -> {"anchor": str, "tooltip": str}

    def next_bm_id(self) -> int:
        self._bm_counter += 1
        return self._bm_counter

    def register(
        self,
        prefix: str,
        description: str,
        feature_or_url: str,
        timestamp: str,
        report_ref: str,
        remarks: str = "",
        bookmark: str = "",
        aliases=None,
        tooltip: str = None,
        item_index: int = None,
    ) -> dict:
        self._seq += 1
        idx_part = str(item_index) if item_index is not None else ""
        evd_id = f"EVD-{prefix}{idx_part}-{self._seq:03d}"
        bm_name = re.sub(r'[^A-Za-z0-9_]', '_', bookmark or f"bm_{prefix.lower()}_{self._seq:03d}")[:40]
        tip = tooltip or f"Jump to {evd_id}: {description[:80]}"

        entry = {
            "sno": str(self._seq),
            "evd_id": evd_id,
            "description": description,
            "feature_or_url": feature_or_url,
            "timestamp": timestamp,
            "report_ref": report_ref,
            "remarks": remarks,
            "bookmark": bm_name,
            "bm_id": self.next_bm_id(),
            "tooltip": tip,
        }
        self.records.append(entry)

        all_aliases = [evd_id]
        if aliases:
            all_aliases.extend(aliases)
        for alias in all_aliases:
            if alias:
                self.token_map[alias.lower()] = {"anchor": bm_name, "tooltip": tip}
        return entry

    def lookup(self, token: str):
        if not token:
            return None
        return self.token_map.get(token.strip().lower())


def _add_hyperlink(
    paragraph,
    url=None,
    text=None,
    color="1155CC",
    underline=True,
    font_name="Cambria",
    font_size=Pt(9.5),
    bold=False,
    tooltip=None,
    anchor=None,
):
    """Adds an interactive external URL or internal bookmark anchor hyperlink with hover tooltip."""
    if not url and not anchor:
        return None
    display_text = str(text if text is not None else (url or anchor))

    try:
        hyperlink = docx.oxml.shared.OxmlElement('w:hyperlink')
        if anchor:
            clean_anchor = re.sub(r'[^A-Za-z0-9_]', '_', str(anchor))[:40]
            hyperlink.set(docx.oxml.shared.qn('w:anchor'), clean_anchor)
            hover_tip = tooltip or f"Jump to {display_text}"
        else:
            clean_url = url if ("://" in url or url.startswith("mailto:") or url.startswith("tel:") or url.startswith("ftp:")) else f"https://{url}"
            r_id = paragraph.part.relate_to(clean_url, docx.opc.constants.RELATIONSHIP_TYPE.HYPERLINK, is_external=True)
            hyperlink.set(docx.oxml.shared.qn('r:id'), r_id)
            hover_tip = tooltip or f"Click or Ctrl+Click to open {clean_url}"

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
            rPr.append(docx.oxml.shared.OxmlElement('w:b'))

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
                r.font.color.rgb = RGBColor(0x11, 0x55, 0xCC)
            except Exception:
                pass
        return r


def render_text_with_hyperlinks(paragraph, text, font_name="Cambria", font_size=Pt(9.5), bold=False, color=None, evidence_registry=None):
    """
    Scans text for URLs as well as registered internal evidence tokens (e.g. Screenshot N, EVD-..., #Tag)
    and renders mixed runs with interactive external URLs and internal bookmark jump links.
    """
    if not text:
        return

    token_pattern = re.compile(
        r'(https?://[^\s,;()<>]+|www\.[^\s,;()<>]+'
        r'|\bScreenshot\s+\d+\b|\bEVD-[A-Z0-9]+-\d+\b|#[A-Za-z][A-Za-z0-9_-]*|(?<=\()Technical(?=\))'
        r'|[a-zA-Z0-9-]+\.(?:com|org|net|in|co\.in|games|live|site|xyz|online|vip|top|club|bet|win|pro|cc|life)[^\s,;()<>*)]*)'
    )

    def _emit_plain(chunk):
        if not chunk:
            return
        r = paragraph.add_run(chunk)
        if font_name:
            r.font.name = font_name
        if font_size:
            r.font.size = font_size
        if bold:
            r.bold = bold
        if color:
            r.font.color.rgb = color

    last_idx = 0
    for match in token_pattern.finditer(text):
        start, end = match.span()
        if start > last_idx:
            _emit_plain(text[last_idx:start])

        raw_tok = match.group(0)
        trimmed_tok = raw_tok.rstrip(".,;:)")
        trailing_punct = raw_tok[len(trimmed_tok):]

        ev_match = evidence_registry.lookup(trimmed_tok) if evidence_registry else None
        if ev_match:
            _add_hyperlink(
                paragraph,
                text=trimmed_tok,
                anchor=ev_match["anchor"],
                tooltip=ev_match["tooltip"],
                font_name=font_name,
                font_size=font_size,
                bold=bold,
            )
        elif trimmed_tok.startswith("#") or trimmed_tok.startswith("EVD-") or trimmed_tok.lower().startswith("screenshot "):
            # Unregistered citation stays plain text instead of breaking into fake https:// link
            _emit_plain(trimmed_tok)
        else:
            clean_url = trimmed_tok if ("://" in trimmed_tok or trimmed_tok.startswith("mailto:") or trimmed_tok.startswith("tel:")) else f"https://{trimmed_tok}"
            _add_hyperlink(paragraph, url=clean_url, text=trimmed_tok, font_name=font_name, font_size=font_size, bold=bold)

        if trailing_punct:
            _emit_plain(trailing_punct)
        last_idx = end

    if last_idx < len(text):
        _emit_plain(text[last_idx:])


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

    # 2. On-demand LLM vision captioning is only invoked if explicitly requested via environment variable;
    # otherwise we use fast, deterministic forensic fallbacks to guarantee instant (<2s) report generation.
    enable_on_demand_llm = os.environ.get("ENABLE_ON_DEMAND_LLM_IN_DOCX", "false").lower() in ("true", "1")
    if enable_on_demand_llm and not extracted_narrative and proof_path and os.path.exists(proof_path):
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

    if "unrendered or blank frame" in sum_lower:
        fallback = f"Unrendered or blank browser frame captured during navigation to {target_name} (page failed to load or connection reset)."
    elif qr or "qr code" in sum_lower or "upi deposit" in sum_lower:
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


def _resolve_investigators_and_complaint(output_dir: str, task_id, case_meta: dict):
    """Resolves investigator/reviewer names from DB/metadata/env and any complaint screenshot in output_dir."""
    investigators = []
    inv_name = case_meta.get("investigator_name") or case_meta.get("analyst_name")
    if not inv_name and task_id and str(task_id).isdigit():
        try:
            from database import SessionLocal
            from models import VideoTask
            db = SessionLocal()
            try:
                t_row = db.query(VideoTask).filter(VideoTask.id == int(task_id)).first()
                if t_row and getattr(t_row, "investigator_name", None):
                    inv_name = str(t_row.investigator_name).strip()
            finally:
                db.close()
        except Exception:
            pass

    if inv_name:
        investigators.append(inv_name)
    env_analyst = os.environ.get("REPORT_ANALYST_NAME", "").strip()
    if env_analyst and env_analyst not in investigators:
        investigators.append(env_analyst)
    env_reviewer = os.environ.get("REPORT_REVIEWER_NAME", "").strip()
    if env_reviewer and env_reviewer not in investigators:
        investigators.append(env_reviewer)
    if not investigators:
        investigators = ["C-DAC Technical Assessment Team"]

    complaint_img = None
    for cand in [
        "complaint_screenshot.png", "complaint_screenshot.jpg", "complaint_screenshot.jpeg",
        "complaint.png", "complaint.jpg", "complaint.jpeg",
    ]:
        p = os.path.join(output_dir, cand)
        if os.path.exists(p) and os.path.getsize(p) > 0:
            complaint_img = p
            break
    return investigators, complaint_img


def _add_section_heading(doc, text: str, bookmark_name: str = None, bm_id: int = 1, size=Pt(14), color=RGBColor(54, 96, 145), space_before=Pt(14), space_after=Pt(6), center=False):
    """Adds a formatted section heading paragraph with an optional OOXML bookmark anchor."""
    p = doc.add_paragraph()
    p.paragraph_format.space_before = space_before
    p.paragraph_format.space_after = space_after
    p.paragraph_format.keep_with_next = True
    if center:
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    if bookmark_name:
        _add_bookmark(p, bookmark_name, bm_id)
    r = p.add_run(text)
    r.bold = True
    r.font.name = "Cambria"
    r.font.size = size
    if color is not None:
        r.font.color.rgb = color
    return p


def _enrich_apk_records(apk_data: dict, fallback_url: str) -> list:
    """Returns enriched APK metadata dictionaries from crawler output and on-disk binary analysis."""
    if not isinstance(apk_data, dict) or not apk_data.get("apk_discovered"):
        return []
    raw_apks = apk_data.get("apks") or []
    enriched = []
    for item in raw_apks:
        if not isinstance(item, dict):
            continue
        rec = dict(item)
        local_path = rec.get("local_path")
        if local_path and os.path.exists(local_path) and (
            not rec.get("package_name") or rec.get("allow_backup") is None or rec.get("debuggable") is None
        ):
            try:
                from crawler_engine.apk_analyzer import analyze_apk_binary
                parsed = analyze_apk_binary(local_path)
                for k in (
                    "app_name", "package_name", "version_name", "version_code",
                    "main_activity", "md5", "sha256", "min_sdk", "target_sdk",
                    "min_sdk_label", "target_sdk_label", "allow_backup", "debuggable",
                ):
                    if rec.get(k) is None and parsed.get(k) is not None:
                        rec[k] = parsed[k]
            except Exception as exc:
                logging.debug(f"On-demand APK analysis fallback skipped for {local_path}: {exc}")
        if not rec.get("url"):
            rec["url"] = fallback_url
        enriched.append(rec)
    return enriched


def _render_apk_analysis_tables(doc, apk_entries: list, fallback_ts: str, ev_reg: EvidenceRegistry):
    """Renders 11x2 APK Analysis metadata table(s) per PG99/CashRummy Section 1 specification."""
    for idx, item in enumerate(apk_entries, start=1):
        rec = item["apk"]
        ev_entry = item["ev_entry"]
        app_title = rec.get("app_name") or Path(str(rec.get("filename") or f"APK_{idx}")).stem

        p_hdr = _add_section_heading(
            doc,
            f"APK Analysis: {app_title} {ev_entry['evd_id']}",
            bookmark_name=ev_entry["bookmark"],
            bm_id=ev_entry["bm_id"],
            size=Pt(11),
            color=RGBColor(0, 0, 0),
            space_before=Pt(8),
            space_after=Pt(4),
        )
        p_hdr.paragraph_format.keep_with_next = True

        min_sdk = rec.get("min_sdk_label") or (f"API {rec['min_sdk']}" if rec.get("min_sdk") else "N/A")
        tgt_sdk = rec.get("target_sdk_label") or (f"API {rec['target_sdk']}" if rec.get("target_sdk") else "N/A")
        sdk_str = f"{min_sdk} / {tgt_sdk}" if (min_sdk != "N/A" or tgt_sdk != "N/A") else "N/A"
        allow_bkp = "N/A" if rec.get("allow_backup") is None else str(bool(rec["allow_backup"])).lower()
        dbg_flag = "N/A" if rec.get("debuggable") is None else str(bool(rec["debuggable"])).lower()
        src_url = str(rec.get("url") or "N/A")

        rows_data = [
            ("Distributed Application Name", f"{app_title} — Source of APK - {src_url}"),
            ("Time stamp", format_gov_date(rec.get("timestamp"), fmt="timestamp") if rec.get("timestamp") else fallback_ts),
            ("Package Name", str(rec.get("package_name") or "N/A")),
            ("Version", str(rec.get("version_name") or "N/A")),
            ("Version Code", str(rec.get("version_code") or "N/A")),
            ("Main Activity", str(rec.get("main_activity") or "N/A")),
            ("MD5", str(rec.get("md5") or "N/A")),
            ("SHA256", str(rec.get("sha256") or "N/A")),
            ("Min SDK/ Target SDK", sdk_str),
            ("Allow Backup", allow_bkp),
            ("Debuggable", dbg_flag),
        ]

        tbl = doc.add_table(rows=len(rows_data), cols=2)
        tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
        _set_table_grid_borders(tbl, "000000", sz="4")
        _prevent_row_split(tbl)
        widths = [Inches(2.25), Inches(4.42)]

        for r_i, (k, v) in enumerate(rows_data):
            c0, c1 = tbl.rows[r_i].cells[0], tbl.rows[r_i].cells[1]
            c0.width, c1.width = widths[0], widths[1]
            r0 = c0.paragraphs[0].add_run(k)
            r0.bold = True
            r0.font.name = "Cambria"
            r0.font.size = Pt(9.5)
            _set_cell_background(c0, "F8FAFC")
            _set_cell_margins(c0, top=30, bottom=30, left=45, right=45)

            fn = "Courier New" if k in ("MD5", "SHA256", "Package Name", "Main Activity") and v != "N/A" else "Cambria"
            render_text_with_hyperlinks(c1.paragraphs[0], v, font_name=fn, font_size=Pt(9.0), evidence_registry=ev_reg)
            _set_cell_margins(c1, top=30, bottom=30, left=45, right=45)

        doc.add_paragraph().paragraph_format.space_after = Pt(4)


def _format_similarity_verdict(s_obj: dict) -> str:
    """Formats a human-readable Relationship Tier string for Similarity tables."""
    s_tier = s_obj.get("tier", "weak")
    s_op = s_obj.get("operator_score", 0.0)
    layers = {}
    for e in s_obj.get("evidence", []):
        if e.get("group") == "operator":
            lk = e.get("layer", "other")
            layers[lk] = max(layers.get(lk, 0.0), e.get("p", 0.0))
    top_layer = max(layers.items(), key=lambda x: x[1])[0] if layers else ""
    top_layer_disp = LAYER_DISPLAY_NAMES.get(top_layer, top_layer)

    if s_tier == "mirror":
        return "Mirror Website\n(Identical Platform)"
    if s_tier == "likely_same_operator":
        return f"Likely Same Operator\n({top_layer_disp})" if top_layer_disp else "Likely Same Operator"
    if s_tier == "possible_link" or s_op >= 0.50:
        return f"Possible Link\n({top_layer_disp})" if top_layer_disp else "Possible Link"
    if s_tier == "same_template":
        return "Same Template"
    return "Related Infrastructure"


def _render_technical_similarities_section(doc, sec_num: int, target_domain: str, target_url: str, similar_sites: list, sim_rep: dict, bm_entry: dict = None):
    """Renders top-level Section 2: Technical Similarities (unified PG99 + CashRummy schema)."""
    _add_section_heading(
        doc,
        f"{sec_num}. Technical Similarities with previous analyzed applications",
        bookmark_name=bm_entry["bookmark"] if bm_entry else None,
        bm_id=bm_entry["bm_id"] if bm_entry else 201,
    )

    sites_db_count = (sim_rep.get("sites_in_db", len(similar_sites) + 1) if sim_rep else len(similar_sites) + 1) - 1
    p_sub = doc.add_paragraph()
    p_sub.paragraph_format.space_before = Pt(2)
    p_sub.paragraph_format.space_after = Pt(4)
    r_sub = p_sub.add_run(f"{sec_num}.1 Web Application Similarities ({target_domain})")
    r_sub.bold = True
    r_sub.font.name = "Cambria"
    r_sub.font.size = Pt(11.5)
    r_sub.font.color.rgb = RGBColor(54, 96, 145)

    p_intro = doc.add_paragraph()
    p_intro.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    p_intro.paragraph_format.space_after = Pt(6)
    r_i = p_intro.add_run(
        f"Cross-comparison of {target_domain} ({target_url}) against {sites_db_count} analyzed websites identified "
        f"{len(similar_sites)} correlated domain(s) sharing operator infrastructure, backend hosts, tracking identifiers, "
        f"or frontend templates. Similarity is scored independently across Technical/Operator Ownership signals and UI/Software Template signals:"
    )
    r_i.font.name = "Cambria"
    r_i.font.size = Pt(10)

    cols_hdr = [
        "No.",
        "Related Website",
        "Relationship Tier",
        "Technical Similarity Score",
        "UI Similarity Score",
        "Key Shared Identifiers",
    ]
    widths = [Inches(0.38), Inches(1.55), Inches(1.22), Inches(0.88), Inches(0.85), Inches(1.79)]
    display_rows = similar_sites[:15]
    tbl = doc.add_table(rows=len(display_rows) + 1, cols=6)
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    _set_table_grid_borders(tbl, "000000", sz="4")
    _prevent_row_split(tbl)

    for c_i, h_txt in enumerate(cols_hdr):
        cell = tbl.rows[0].cells[c_i]
        cell.width = widths[c_i]
        p = cell.paragraphs[0]
        if c_i in (0, 3, 4):
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        rn = p.add_run(h_txt)
        rn.bold = True
        rn.font.name = "Cambria"
        rn.font.size = Pt(8.5)
        _set_cell_background(cell, "F1F5F9")
        _set_cell_margins(cell, top=30, bottom=30, left=35, right=35)

    for r_i, s_obj in enumerate(display_rows, start=1):
        row = tbl.rows[r_i]
        s_dom = s_obj.get("domain", "")
        s_url = f"https://{s_dom}" if s_dom and not s_dom.startswith("http") else s_dom
        s_op = float(s_obj.get("operator_score", 0.0) or 0.0)
        s_tpl = float(s_obj.get("template_score", 0.0) or 0.0)
        ev_items = s_obj.get("evidence", []) or []

        snippets = []
        for e in sorted(ev_items, key=lambda x: KIND_WEIGHTS.get(x.get("kind"), 0), reverse=True)[:3]:
            kn = KIND_DISPLAY_NAMES.get(e.get("kind"), e.get("kind", "Signal"))
            dt = e.get("detail", "")
            dt_str = ", ".join(str(x) for x in dt) if isinstance(dt, list) else str(dt)
            if len(dt_str) > 38:
                dt_str = dt_str[:35] + "..."
            snippets.append(f"{kn}: {dt_str}")
        key_id_str = "\n".join(snippets) if snippets else "Shared network/template parameters"

        row.cells[0].paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
        r_no = row.cells[0].paragraphs[0].add_run(str(r_i))
        r_no.font.name, r_no.font.size = "Cambria", Pt(8.5)

        if s_url:
            _add_hyperlink(row.cells[1].paragraphs[0], url=s_url, text=s_dom or s_url, font_name="Cambria", font_size=Pt(8.5), bold=True)
        r_tier = row.cells[2].paragraphs[0].add_run(_format_similarity_verdict(s_obj))
        r_tier.font.name, r_tier.font.size = "Cambria", Pt(8.0)

        row.cells[3].paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
        r_op = row.cells[3].paragraphs[0].add_run(f"{s_op * 100:.1f}%")
        r_op.bold = s_op >= 0.7
        r_op.font.name, r_op.font.size = "Cambria", Pt(8.5)

        row.cells[4].paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
        r_tpl = row.cells[4].paragraphs[0].add_run(f"{s_tpl * 100:.1f}%")
        r_tpl.font.name, r_tpl.font.size = "Cambria", Pt(8.5)

        r_key = row.cells[5].paragraphs[0].add_run(key_id_str)
        r_key.font.name, r_key.font.size = "Cambria", Pt(8.0)

        for c_i, cell in enumerate(row.cells):
            cell.width = widths[c_i]
            _set_cell_background(cell, "FFFFFF")
            _set_cell_margins(cell, top=25, bottom=25, left=35, right=35)

    p_note = doc.add_paragraph()
    p_note.paragraph_format.space_before = Pt(4)
    p_note.paragraph_format.space_after = Pt(8)
    r_n = p_note.add_run(
        "Note: Detailed line-by-line parameter matches, weights, and evidence layers are compiled in Annexure - III."
    )
    r_n.italic = True
    r_n.font.name = "Cambria"
    r_n.font.size = Pt(9.0)


def _populate_boxed_media_cell(cell, img_path: str, width_in: float = 6.1, portrait_height_in: float = 4.4):
    """Places a cropped/fitted proof image into a table cell with safe fallback text."""
    p_img = cell.paragraphs[0]
    p_img.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_img.paragraph_format.space_before = Pt(2)
    p_img.paragraph_format.space_after = Pt(2)
    if img_path and os.path.exists(img_path):
        try:
            display_path, is_portrait = _prepare_proof_image(img_path)
            if is_portrait:
                p_img.add_run().add_picture(display_path, height=Inches(portrait_height_in))
            else:
                p_img.add_run().add_picture(display_path, width=Inches(width_in))
            return
        except Exception:
            p_img.add_run(f"[Proof Image: {os.path.basename(img_path)}]")
            return
    p_img.add_run("[Proof Image Captured]")


def _render_screenshot_card_3x1(doc, ss_num: int, ev_entry: dict, caption_sentence: str, proof_path: str, ts_str: str):
    """Renders CashRummy/PG99 Heading 3 'Screenshot N(EVD-SS#-###)' + 3x1 boxed card (R0 caption, R1 image, R2 Time Stamp)."""
    heading_txt = f"Screenshot {ss_num}({ev_entry['evd_id']})"
    p_h = doc.add_paragraph()
    p_h.paragraph_format.space_before = Pt(8)
    p_h.paragraph_format.space_after = Pt(3)
    p_h.paragraph_format.keep_with_next = True
    _add_bookmark(p_h, ev_entry["bookmark"], ev_entry["bm_id"])
    r_h = p_h.add_run(heading_txt)
    r_h.bold = True
    r_h.font.name = "Cambria"
    r_h.font.size = Pt(11.5)
    r_h.font.color.rgb = RGBColor(54, 96, 145)

    stbl = doc.add_table(rows=3, cols=1)
    stbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    _set_table_grid_borders(stbl, "000000", sz="6")
    _prevent_row_split(stbl)

    c_cap = stbl.rows[0].cells[0]
    c_cap.width = Inches(6.35)
    p_cap = c_cap.paragraphs[0]
    p_cap.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    p_cap.paragraph_format.space_before = Pt(0)
    p_cap.paragraph_format.space_after = Pt(0)
    r_cap = p_cap.add_run(caption_sentence)
    r_cap.font.name = "Cambria"
    r_cap.font.size = Pt(10.0)
    _set_cell_margins(c_cap, top=45, bottom=45, left=60, right=60)

    c_img = stbl.rows[1].cells[0]
    c_img.width = Inches(6.35)
    _populate_boxed_media_cell(c_img, proof_path, width_in=6.1, portrait_height_in=4.3)
    _set_cell_margins(c_img, top=50, bottom=50, left=50, right=50)

    for c_r in (c_cap, c_img):
        for p_k in c_r.paragraphs:
            p_k.paragraph_format.keep_with_next = True

    c_ts = stbl.rows[2].cells[0]
    c_ts.width = Inches(6.35)
    p_ts = c_ts.paragraphs[0]
    p_ts.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    p_ts.paragraph_format.space_after = Pt(0)
    r_lbl = p_ts.add_run("Time Stamp: ")
    r_lbl.bold = True
    r_lbl.font.name = "Cambria"
    r_lbl.font.size = Pt(9.5)
    r_val = p_ts.add_run(ts_str)
    r_val.font.name = "Cambria"
    r_val.font.size = Pt(9.5)
    _set_cell_margins(c_ts, top=35, bottom=35, left=60, right=60)

    doc.add_paragraph().paragraph_format.space_after = Pt(10)


def _render_screenshot_card_3x2_pair(doc, left: dict, right: dict):
    """Renders side-by-side bookmarked Screenshot headings + 3x2 boxed card for consecutive portrait captures."""
    p_hdr = doc.add_paragraph()
    p_hdr.paragraph_format.space_before = Pt(8)
    p_hdr.paragraph_format.space_after = Pt(3)
    p_hdr.paragraph_format.keep_with_next = True
    p_hdr.paragraph_format.tab_stops.add_tab_stop(Inches(3.4), WD_TAB_ALIGNMENT.LEFT)

    _add_bookmark(p_hdr, left["ev_entry"]["bookmark"], left["ev_entry"]["bm_id"])
    r_l = p_hdr.add_run(f"Screenshot {left['ss_num']}({left['ev_entry']['evd_id']})")
    r_l.bold = True
    r_l.font.name = "Cambria"
    r_l.font.size = Pt(11.0)
    r_l.font.color.rgb = RGBColor(54, 96, 145)

    p_hdr.add_run("\t")
    _add_bookmark(p_hdr, right["ev_entry"]["bookmark"], right["ev_entry"]["bm_id"])
    r_r = p_hdr.add_run(f"Screenshot {right['ss_num']}({right['ev_entry']['evd_id']})")
    r_r.bold = True
    r_r.font.name = "Cambria"
    r_r.font.size = Pt(11.0)
    r_r.font.color.rgb = RGBColor(54, 96, 145)

    stbl = doc.add_table(rows=3, cols=2)
    stbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    _set_table_grid_borders(stbl, "000000", sz="6")
    _prevent_row_split(stbl)
    col_w = Inches(3.2)

    for col_idx, item in enumerate((left, right)):
        c_cap = stbl.rows[0].cells[col_idx]
        c_cap.width = col_w
        p_cap = c_cap.paragraphs[0]
        p_cap.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        rc = p_cap.add_run(item["caption"])
        rc.font.name = "Cambria"
        rc.font.size = Pt(9.5)
        _set_cell_margins(c_cap, top=40, bottom=40, left=50, right=50)

        c_img = stbl.rows[1].cells[col_idx]
        c_img.width = col_w
        _populate_boxed_media_cell(c_img, item["proof_path"], width_in=2.95, portrait_height_in=4.0)
        _set_cell_margins(c_img, top=45, bottom=45, left=40, right=40)

        c_ts = stbl.rows[2].cells[col_idx]
        for c_r in (c_cap, c_img):
            for p_k in c_r.paragraphs:
                p_k.paragraph_format.keep_with_next = True
        c_ts.width = col_w
        p_ts = c_ts.paragraphs[0]
        p_ts.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        rl = p_ts.add_run("Time Stamp: ")
        rl.bold = True
        rl.font.name = "Cambria"
        rl.font.size = Pt(9.0)
        rv = p_ts.add_run(item["ts_str"])
        rv.font.name = "Cambria"
        rv.font.size = Pt(9.0)
        _set_cell_margins(c_ts, top=30, bottom=30, left=50, right=50)

    doc.add_paragraph().paragraph_format.space_after = Pt(10)


def _render_network_analysis_section(doc, sec_num: int, net_eps: list, api_cards: list, bm_entry: dict):
    """Renders Section 6 (or 5): Network Analysis with API ENDPOINT | RESPONSE table + API screenshots."""
    _add_section_heading(
        doc,
        f"{sec_num}. Network Analysis",
        bookmark_name=bm_entry["bookmark"],
        bm_id=bm_entry["bm_id"],
    )

    p_desc = doc.add_paragraph()
    p_desc.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    p_desc.paragraph_format.space_after = Pt(6)
    r_d = p_desc.add_run(
        "During automated navigation and cashier probing, network traffic interception recorded the following "
        "backend API endpoints and server responses linking client actions to payment gateways and core betting services:"
    )
    r_d.font.name = "Cambria"
    r_d.font.size = Pt(10.0)

    if net_eps:
        display_eps = net_eps[:20]
        tbl = doc.add_table(rows=len(display_eps) + 1, cols=2)
        tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
        _set_table_grid_borders(tbl, "000000", sz="4")
        _prevent_row_split(tbl)
        widths = [Inches(2.8), Inches(3.87)]

        for c_i, h_txt in enumerate(("API ENDPOINT", "RESPONSE")):
            c = tbl.rows[0].cells[c_i]
            c.width = widths[c_i]
            p = c.paragraphs[0]
            r = p.add_run(h_txt)
            r.bold = True
            r.font.name = "Cambria"
            r.font.size = Pt(9.5)
            r.font.color.rgb = RGBColor(255, 255, 255)
            _set_cell_background(c, "64748B")
            _set_cell_margins(c, top=40, bottom=40, left=50, right=50)

        for r_i, ep in enumerate(display_eps, start=1):
            c0, c1 = tbl.rows[r_i].cells[0], tbl.rows[r_i].cells[1]
            c0.width, c1.width = widths[0], widths[1]

            ep_url = str(ep.get("endpoint_url") or ep.get("url") or "N/A")
            method = str(ep.get("method") or "").upper()
            phase = str(ep.get("phase") or ep.get("action_trigger") or "")
            left_lines = [f"[{method}] {ep_url}" if method else ep_url]
            if phase:
                left_lines.append(f"Context: {phase}")
            render_text_with_hyperlinks(c0.paragraphs[0], "\n".join(left_lines), font_name="Courier New", font_size=Pt(8.0))

            resp_payload = ep.get("data") or ep.get("response") or ep.get("body")
            if resp_payload is not None:
                resp_str = json.dumps(resp_payload, indent=2) if isinstance(resp_payload, (dict, list)) else str(resp_payload)
            else:
                parts = []
                for fld, lbl in (
                    ("merchant_order_id", "Order"),
                    ("payee_vpa", "VPA"),
                    ("beneficiary_name", "Beneficiary"),
                    ("raw_upi_intent", "UPI Intent"),
                ):
                    if ep.get(fld):
                        parts.append(f"{lbl}: {ep[fld]}")
                resp_str = "\n".join(parts) if parts else "HTTP response telemetry captured"

            if len(resp_str) > 550:
                resp_str = resp_str[:547] + "..."
            r_resp = c1.paragraphs[0].add_run(resp_str)
            r_resp.font.name = "Courier New"
            r_resp.font.size = Pt(8.0)

            _set_cell_margins(c0, top=35, bottom=35, left=45, right=45)
            _set_cell_margins(c1, top=35, bottom=35, left=45, right=45)

        doc.add_paragraph().paragraph_format.space_after = Pt(8)

    for card in api_cards:
        _render_screenshot_card_3x1(
            doc,
            card["ss_num"],
            card["ev_entry"],
            card["caption"],
            card["proof_path"],
            card["ts_str"],
        )


def _ub_fmt_compact(val) -> str:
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


def _ub_fmt_dur(sec) -> str:
    if sec is None or float(sec or 0) <= 0:
        return "NA"
    s = int(round(float(sec)))
    m, r = divmod(s, 60)
    h, m = divmod(m, 60)
    return f"{h:02d}:{m:02d}:{r:02d}" if h else f"{m:02d}:{r:02d}"


def _ub_add_chart_to_cell(cell, img_path: str = None, caption: str = "", width_in: float = 4.45):
    if not img_path or not os.path.exists(img_path):
        return
    p_img = cell.add_paragraph()
    p_img.paragraph_format.space_before = Pt(4)
    p_img.paragraph_format.space_after = Pt(2)
    p_img.alignment = WD_ALIGN_PARAGRAPH.LEFT
    try:
        r_im = p_img.add_run()
        r_im.add_picture(img_path, width=Inches(width_in))
        if caption:
            p_cap = cell.add_paragraph()
            p_cap.paragraph_format.space_before = Pt(0)
            p_cap.paragraph_format.space_after = Pt(2)
            rc = p_cap.add_run(caption)
            rc.italic = True
            rc.font.name = "Cambria"
            rc.font.size = Pt(7.5)
            rc.font.color.rgb = RGBColor(100, 116, 139)
    except Exception as e:
        logger.debug(f"Failed embedding chart {img_path}: {e}")


def _render_userbase_details_section(
    doc,
    sec_num: int,
    target_domain: str,
    ub_data: dict,
    ub_charts: dict,
    ev_entry: dict,
    bm_entry: dict,
    ts_disp: str,
):
    """
    Renders Section: Userbase Details (SimilarWeb 6-Month Traffic & Audience Intelligence)
    matching the 12-row `Dimension | Observed SimilarWeb Data` forensic schema + visual chart cards.
    Strictly preserves truth: unindexed or fallback-resolved domains carry explicit notices.
    """
    doc.add_page_break()
    _add_section_heading(
        doc,
        f"{sec_num}. Userbase Details",
        bookmark_name=bm_entry["bookmark"],
        bm_id=bm_entry["bm_id"],
    )

    ub = ub_data or {}
    indexed = bool(ub.get("indexed"))
    resolved_dom = str(ub.get("resolved_domain") or target_domain or "Target Domain")
    queried_dom = str(ub.get("queried_domain") or target_domain or "Target Domain")
    start_m = str(ub.get("start_month") or "2025-09")
    end_m = str(ub.get("end_month") or "2026-11")
    win_lbl = f"{start_m} to {end_m}"
    try:
        sy, sm = map(int, start_m.split("-")[:2])
        ey, em = map(int, end_m.split("-")[:2])
        win_m = max(1, (ey - sy) * 12 + (em - sm) + 1)
    except Exception:
        win_m = 15
    ftype = str(ub.get("fallback_type") or ("exact" if indexed else "unindexed"))
    res_note = str(ub.get("resolution_note") or "").strip()
    tried_list = ub.get("tried_domains") or []

    p_intro = doc.add_paragraph()
    p_intro.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    p_intro.paragraph_format.space_after = Pt(6)
    r_i = p_intro.add_run(
        f"Web traffic scale, geographic concentration, acquisition channels, referral dependencies, and engagement "
        f"telemetry were queried via the SimilarWeb REST API for {queried_dom} across the full {win_m}-month snapshot window "
        f"({win_lbl}). Retrieved Evidence ID: {ev_entry.get('evd_id', 'EVD-UB-001')} | Snapshot Captured: {ts_disp}."
    )
    r_i.font.name = "Cambria"
    r_i.font.size = Pt(10.0)

    # Prominent Resolution / Fallback / Unindexed Notice Box (1x1 styled callout)
    is_warn_box = (not indexed) or (ftype != "exact")
    box_bg = "FFFBEB" if is_warn_box else "EFF6FF"
    box_border = "D97706" if is_warn_box else "2563EB"
    box_title_rgb = RGBColor(146, 64, 14) if is_warn_box else RGBColor(30, 64, 175)
    box_title_txt = (
        "DOMAIN RESOLUTION & INDEXING NOTICE: "
        if is_warn_box
        else "SIMILARWEB SNAPSHOT SCOPE: "
    )

    ntbl = doc.add_table(rows=1, cols=1)
    ntbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    _set_table_grid_borders(ntbl, box_border, sz="6")
    _prevent_row_split(ntbl)
    nc = ntbl.rows[0].cells[0]
    nc.width = Inches(6.67)
    _set_cell_background(nc, box_bg)
    _set_cell_margins(nc, top=65, bottom=65, left=90, right=90)
    np0 = nc.paragraphs[0]
    np0.paragraph_format.space_after = Pt(2)
    rn_hdr = np0.add_run(box_title_txt)
    rn_hdr.bold = True
    rn_hdr.font.name = "Cambria"
    rn_hdr.font.size = Pt(9.5)
    rn_hdr.font.color.rgb = box_title_rgb
    rn_body = np0.add_run(res_note or f"Evaluated {queried_dom} across {win_lbl}.")
    rn_body.font.name = "Cambria"
    rn_body.font.size = Pt(9.5)
    rn_body.font.color.rgb = RGBColor(30, 41, 59)

    if tried_list:
        np_c = nc.add_paragraph()
        np_c.paragraph_format.space_before = Pt(2)
        np_c.paragraph_format.space_after = Pt(0)
        rc_lbl = np_c.add_run("Lookup Cascade Evaluated: ")
        rc_lbl.bold = True
        rc_lbl.font.name = "Cambria"
        rc_lbl.font.size = Pt(8.5)
        rc_lbl.font.color.rgb = RGBColor(71, 85, 105)
        cascade_str = "  |  ".join(f"{t.get('domain')} -> {t.get('status')}" for t in tried_list)
        rc_val = np_c.add_run(cascade_str)
        rc_val.font.name = "Cambria"
        rc_val.font.size = Pt(8.5)
        rc_val.font.color.rgb = RGBColor(71, 85, 105)

    p_sub = doc.add_paragraph()
    p_sub.paragraph_format.space_before = Pt(8)
    p_sub.paragraph_format.space_after = Pt(4)
    p_sub.paragraph_format.keep_with_next = True
    r_s = p_sub.add_run(f"{sec_num}.1 SimilarWeb 12-Parameter Userbase Matrix — {resolved_dom}")
    r_s.bold = True
    r_s.font.name = "Cambria"
    r_s.font.size = Pt(11.0)
    r_s.font.color.rgb = RGBColor(17, 85, 204)

    # Build the 12 rows matching parimatchs123.com template
    if not indexed:
        na_msg = (
            f"NA — Domain unindexed / below reporting threshold in SimilarWeb for {win_lbl}. "
            "No synthetic or estimated metrics fabricated."
        )
        rows_spec = [
            (f"Total Visits ({win_lbl})", [na_msg], None, ""),
            ("Age Grouping / Age Distribution", [na_msg], None, ""),
            ("Payment Gateways / Outgoing Referrals", [na_msg], None, ""),
            ("Device Distribution", [na_msg], None, ""),
            (f"Monthly Trajectory ({win_lbl})", [na_msg], None, ""),
            ("Social Breakdown", [na_msg], None, ""),
            ("Similar Sites", [na_msg], None, ""),
            ("Geography (All Traffic)", [na_msg], None, ""),
            ("Marketing Channels (India / Worldwide)", [na_msg], None, ""),
            ("Display Advertising & Top Publishers", [na_msg], None, ""),
            ("Incoming Referrals", [na_msg], None, ""),
            ("Unique Visitors & Engagement", [na_msg], None, ""),
        ]
    else:
        tot_v = ub.get("total_visits_6m")
        avg_v = ub.get("avg_monthly_visits")
        act_m = int(ub.get("active_months_count") or 0)
        peak = ub.get("peak_month") or {}
        lat_m = ub.get("latest_month") or end_m
        lat_v = ub.get("latest_month_visits")
        in_v = ub.get("india_visits_6m")
        in_sh = ub.get("india_share_pct")

        r1_lines = [
            f"{win_m}-Month Cumulative Visits ({win_lbl}): {_ub_fmt_compact(tot_v)} ({int(round(tot_v or 0)):,} visits across {act_m} active months)",
            f"Monthly Average: {_ub_fmt_compact(avg_v)} visits/month | Latest ({lat_m}): {_ub_fmt_compact(lat_v)}",
            f"India Footprint: {_ub_fmt_compact(in_v)} visits ({in_sh or 0:.2f}% share of global traffic)",
        ]
        if peak.get("month"):
            r1_lines.append(f"Peak Month Observed: {peak['month']} with {_ub_fmt_compact(peak.get('visits'))} visits")

        # R2: Age Distribution
        age_d = ub.get("age_demographics")
        if isinstance(age_d, dict):
            age_pairs = [
                ("18-24", age_d.get("age_18_to_24")),
                ("25-34", age_d.get("age_25_to_34")),
                ("35-44", age_d.get("age_35_to_44")),
                ("45-54", age_d.get("age_45_to_54")),
                ("55-64", age_d.get("age_55_to_64")),
                ("65+", age_d.get("age_65_plus")),
            ]
            r2_lines = [f"{lbl}: {float(val) * 100.0:.2f}%" for lbl, val in age_pairs if val is not None]
            if not r2_lines:
                r2_lines = [f"NA — Age demographic breakdown not returned for {resolved_dom} ({win_lbl})."]
        else:
            r2_lines = [
                f"NA — Below SimilarWeb reporting threshold / Not exposed via REST API for {resolved_dom} ({win_lbl}).",
                "Zero demographic figures estimated or fabricated.",
            ]

        # R3: Payment Gateways / Outgoing Referrals
        pg_list = ub.get("payment_gateways_detected") or []
        out_refs = ub.get("outgoing_referrals") or []
        if out_refs:
            top_out = ", ".join(
                f"{r.get('domain')} ({float(r['share']) * 100.0:.2f}%)" if r.get("share") is not None else str(r.get("domain"))
                for r in out_refs[:8]
            )
            r3_lines = [f"Top Outgoing Referrals ({len(out_refs)} captured): {top_out}"]
            if pg_list:
                r3_lines.append("Payment / Wallet Domains Detected: " + ", ".join(str(p.get("domain")) for p in pg_list))
            else:
                r3_lines.append("Payment Gateway Note: No explicit standalone payment-processor domain surfaced in top outgoing referrals; deposits are likely embedded/proxied via dynamic merchant endpoints (see Section 1 / Network Analysis).")
        else:
            r3_lines = [f"None / Below threshold — No external outgoing referral or payment redirect domains recorded by SimilarWeb for {resolved_dom} ({win_lbl})."]

        # R4: Device Distribution
        mob_sh = ub.get("mobile_share_pct") or 0.0
        dsk_sh = ub.get("desktop_share_pct") or 0.0
        r4_lines = [
            f"Mobile Web: {mob_sh:.2f}% ({_ub_fmt_compact(ub.get('mobile_visits_6m'))} visits)",
            f"Desktop: {dsk_sh:.2f}% ({_ub_fmt_compact(ub.get('desktop_visits_6m'))} visits)",
            f"Dominant Platform: {'Mobile-first userbase' if mob_sh >= dsk_sh else 'Desktop-weighted userbase'}",
        ]

        # R5: Monthly Trajectory
        m_series = ub.get("monthly_series") or []
        if m_series:
            r5_lines = [
                f"{m['month']}: {_ub_fmt_compact(m['visits'])} visits (UV: {_ub_fmt_compact(m.get('unique_visitors'))}, India: {_ub_fmt_compact(m.get('india_visits'))})"
                for m in m_series
            ]
        else:
            r5_lines = [f"No monthly time-series rows returned for {resolved_dom} ({win_lbl})."]

        # R6: Social Breakdown
        soc_chs = ub.get("social_channels") or []
        if soc_chs:
            r6_lines = [
                f"{c['source_type']}: {c['share_pct']:.2f}% of acquisition ({_ub_fmt_compact(c['visits'])} visits)"
                for c in soc_chs
            ]
            r6_lines.append("Platform-level social network split (YouTube / Facebook / Telegram / Instagram) is Web-UI only and not exposed separately via SimilarWeb REST API.")
        else:
            r6_lines = [
                f"Social acquisition share recorded near 0% or below threshold in {ub.get('marketing_channels_geo', 'India')} REST channel telemetry ({win_lbl}).",
                "Individual social platform shares are Web-UI only and unavailable via REST API.",
            ]

        # R7: Similar Sites
        sim_sites = ub.get("similar_sites") or []
        if sim_sites:
            r7_lines = [
                "Correlated Mirror / Competitor Sites: " + ", ".join(
                    f"{s.get('domain')} ({float(s.get('affinity') or s.get('similarity_score') or 0) * 100.0:.1f}% affinity)"
                    for s in sim_sites[:8]
                )
            ]
        else:
            r7_lines = [f"No high-affinity similar sites returned by SimilarWeb for {resolved_dom}."]

        # R8: Geography
        geos = ub.get("geo_countries") or []
        if geos:
            r8_lines = [
                f"#{i + 1} {g['country_name']}: {g['share_pct']:.2f}% ({_ub_fmt_compact(g.get('visits'))} visits"
                + (f", Country Rank #{int(g['rank']):,})" if g.get("rank") else ")")
                for i, g in enumerate(geos[:6])
            ]
        else:
            r8_lines = [f"India Share (from India vs World v5 ratio): {in_sh or 0:.2f}% ({_ub_fmt_compact(in_v)} visits)"]

        # R9: Marketing Channels
        chs = ub.get("marketing_channels") or []
        ch_geo = ub.get("marketing_channels_geo") or "India"
        if chs:
            r9_lines = [
                " | ".join(f"{c['source_type']}: {c['share_pct']:.2f}% ({_ub_fmt_compact(c['visits'])})" for c in chs[:10])
            ]
        else:
            r9_lines = [f"No channel breakdown returned via SimilarWeb REST API for {resolved_dom}."]

        # R10: Display Advertising & Top Publishers
        disp_row = next((c for c in chs if "display" in str(c.get("source_type", "")).lower()), None)
        if disp_row and float(disp_row.get("visits") or 0) > 0:
            r10_lines = [
                f"Display Advertising Channel ({ch_geo}): {disp_row['share_pct']:.2f}% share ({_ub_fmt_compact(disp_row['visits'])} visits).",
                "Granular Ad Publisher domains are Web-UI / Ad Intelligence only and not exposed in this REST API tier.",
            ]
        else:
            r10_lines = [
                f"Display Advertising volume near 0% / not active in {ch_geo} REST channel mix ({win_lbl}).",
                "Individual publisher domains are not exposed via REST API.",
            ]

        # R11: Incoming Referrals
        in_refs = ub.get("incoming_referrals") or []
        if in_refs:
            r11_lines = [
                "Top Upstream Referrers: " + ", ".join(
                    f"{r.get('domain')} ({float(r['share']) * 100.0:.2f}%)" if r.get("share") is not None else str(r.get("domain"))
                    for r in in_refs[:8]
                )
            ]
        else:
            r11_lines = [f"No external incoming referral domains surfaced in SimilarWeb index for {resolved_dom} ({win_lbl})."]

        # R12: Unique Visitors & Engagement
        br_val = ub.get("bounce_rate")
        br_str = f"{float(br_val) * 100.0:.2f}%" if br_val is not None else "NA"
        ppv_val = ub.get("pages_per_visit")
        ppv_str = f"{float(ppv_val):.2f}" if ppv_val is not None else "NA"
        gr_str = f"#{int(ub['global_rank']):,}" if ub.get("global_rank") else "Unranked"
        cr_str = f"#{int(ub['india_rank']):,}" if ub.get("india_rank") else "Unranked"
        r12_lines = [
            f"Monthly Average Unique Visitors: {_ub_fmt_compact(ub.get('avg_monthly_unique_visitors'))} | Latest ({lat_m}): {_ub_fmt_compact(ub.get('latest_unique_visitors'))}",
            f"Avg. Visit Duration: {_ub_fmt_dur(ub.get('avg_visit_duration_sec'))} | Pages / Visit: {ppv_str} | Bounce Rate: {br_str}",
            f"Global Rank (Latest): {gr_str} | India Country Rank (Latest): {cr_str}",
        ]

        rows_spec = [
            (f"Total Visits ({win_lbl})", r1_lines, ub_charts.get("total_visits"), f"Figure UB-1: Total Visits & India Scale Snapshot ({resolved_dom})"),
            ("Age Grouping / Age Distribution", r2_lines, ub_charts.get("age_distribution"), f"Figure UB-2: Age Distribution ({resolved_dom})"),
            ("Payment Gateways / Outgoing Referrals", r3_lines, ub_charts.get("outgoing_referrals"), f"Figure UB-3: Outgoing Referrals ({resolved_dom})"),
            ("Device Distribution", r4_lines, ub_charts.get("device_distribution"), f"Figure UB-4: Device Distribution ({resolved_dom})"),
            (f"Monthly Trajectory ({win_m}M Window / {act_m} Active)", r5_lines, ub_charts.get("monthly_trajectory"), f"Figure UB-5: {win_m}-Month Visits Trajectory ({resolved_dom})"),
            ("Social Breakdown", r6_lines, None, ""),
            ("Similar Sites", r7_lines, ub_charts.get("similar_sites"), f"Figure UB-6: Similar Sites & Mirror Overlap ({resolved_dom})"),
            ("Geography (All Traffic)", r8_lines, ub_charts.get("geography"), f"Figure UB-7: Geography Traffic Share ({resolved_dom})"),
            (f"Marketing Channels ({ch_geo})", r9_lines, ub_charts.get("marketing_channels"), f"Figure UB-8: Marketing Channels Overview ({resolved_dom})"),
            ("Display Advertising & Top Publishers", r10_lines, None, ""),
            ("Incoming Referrals", r11_lines, ub_charts.get("incoming_referrals"), f"Figure UB-9: Incoming Referral Sources ({resolved_dom})"),
            ("Unique Visitors & Engagement", r12_lines, ub_charts.get("engagement_uv"), f"Figure UB-10: Unique Visitors & Engagement KPIs ({resolved_dom})"),
        ]

    tbl = doc.add_table(rows=len(rows_spec) + 1, cols=2)
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    tbl.autofit = False
    _set_table_grid_borders(tbl, "000000", sz="4")
    _prevent_row_split(tbl)
    col_widths_in = [1.75, 4.90]
    col_widths = [Inches(w) for w in col_widths_in]

    # Enforce strict fixed column widths so LibreOffice PDF honors 1.75" | 4.90" without clipping wide charts
    tbl_pr = tbl._tbl.tblPr
    for old_tag in ("w:tblW", "w:tblLayout"):
        for el in tbl_pr.findall(docx.oxml.shared.qn(old_tag)):
            tbl_pr.remove(el)
    tbl_w = docx.oxml.shared.OxmlElement("w:tblW")
    tbl_w.set(docx.oxml.shared.qn("w:w"), str(int(sum(col_widths_in) * 1440)))
    tbl_w.set(docx.oxml.shared.qn("w:type"), "dxa")
    tbl_pr.append(tbl_w)
    tbl_layout = docx.oxml.shared.OxmlElement("w:tblLayout")
    tbl_layout.set(docx.oxml.shared.qn("w:type"), "fixed")
    tbl_pr.append(tbl_layout)
    for grid_col, w_in in zip(tbl._tbl.tblGrid.findall(docx.oxml.shared.qn("w:gridCol")), col_widths_in):
        grid_col.set(docx.oxml.shared.qn("w:w"), str(int(w_in * 1440)))
    for col, w_em in zip(tbl.columns, col_widths):
        col.width = w_em

    def _force_cell_dxa(cell, w_in: float):
        tc_pr = cell._tc.get_or_add_tcPr()
        for el in tc_pr.findall(docx.oxml.shared.qn("w:tcW")):
            tc_pr.remove(el)
        tc_w = docx.oxml.shared.OxmlElement("w:tcW")
        tc_w.set(docx.oxml.shared.qn("w:w"), str(int(w_in * 1440)))
        tc_w.set(docx.oxml.shared.qn("w:type"), "dxa")
        tc_pr.append(tc_w)

    for c_i, h_txt in enumerate(("Dimension", f"Observed SimilarWeb Intelligence ({win_lbl})")):
        hc = tbl.rows[0].cells[c_i]
        hc.width = col_widths[c_i]
        _force_cell_dxa(hc, col_widths_in[c_i])
        _set_cell_background(hc, "A5C9EB")
        _set_cell_margins(hc, top=45, bottom=45, left=55, right=55)
        hr = hc.paragraphs[0].add_run(h_txt)
        hr.bold = True
        hr.font.name = "Cambria"
        hr.font.size = Pt(9.5)

    for r_i, (dim_lbl, lines, chart_p, chart_cap) in enumerate(rows_spec, start=1):
        c0, c1 = tbl.rows[r_i].cells[0], tbl.rows[r_i].cells[1]
        c0.width, c1.width = col_widths[0], col_widths[1]
        _force_cell_dxa(c0, col_widths_in[0])
        _force_cell_dxa(c1, col_widths_in[1])
        row_bg = "F8FAFC" if (r_i % 2 == 0) else "FFFFFF"
        _set_cell_background(c0, "F1F5F9")
        _set_cell_background(c1, row_bg)
        _set_cell_margins(c0, top=40, bottom=40, left=50, right=50)
        _set_cell_margins(c1, top=40, bottom=40, left=55, right=55)

        r_dim = c0.paragraphs[0].add_run(dim_lbl)
        r_dim.bold = True
        r_dim.font.name = "Cambria"
        r_dim.font.size = Pt(9.0)
        r_dim.font.color.rgb = RGBColor(15, 23, 42)

        for l_idx, line in enumerate(lines):
            p_l = c1.paragraphs[0] if l_idx == 0 else c1.add_paragraph()
            p_l.paragraph_format.space_before = Pt(0 if l_idx == 0 else 1.5)
            p_l.paragraph_format.space_after = Pt(1.5)
            prefix = "• " if len(lines) > 1 else ""
            rl = p_l.add_run(f"{prefix}{line}")
            rl.font.name = "Cambria"
            rl.font.size = Pt(8.8)
            rl.font.color.rgb = RGBColor(30, 41, 59)

        if chart_p:
            _ub_add_chart_to_cell(c1, chart_p, caption=chart_cap, width_in=4.45)


def _render_evidence_index_annexure(doc, sec_num: int, ev_reg: EvidenceRegistry, bm_entry: dict):
    """Renders Annexure I / Evidence Index Annexure (7-col #A5C9EB table) + 9x2 Legend table."""
    doc.add_page_break()
    _add_section_heading(
        doc,
        "Annexure - I",
        bookmark_name=bm_entry["bookmark"],
        bm_id=bm_entry["bm_id"],
        size=Pt(14),
        color=RGBColor(26, 26, 26),
        space_before=Pt(8),
        space_after=Pt(4),
        center=True,
    )
    _add_section_heading(
        doc,
        f"{sec_num}. Evidence Index Annexure",
        size=Pt(13),
        color=RGBColor(54, 96, 145),
        space_before=Pt(4),
        space_after=Pt(6),
    )

    cols = [
        "S.No",
        "Evidence / Annexure ID",
        "Description of Evidence",
        "Game / URL / Feature",
        "Date & Time Captured",
        "Finding Supported / Report Ref.",
        "Remarks / Limitations",
    ]
    widths = [Inches(0.38), Inches(1.05), Inches(1.30), Inches(1.35), Inches(0.95), Inches(0.95), Inches(0.75)]
    tbl = doc.add_table(rows=len(ev_reg.records) + 1, cols=7)
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    _set_table_grid_borders(tbl, "000000", sz="4")
    _prevent_row_split(tbl)

    for idx, name in enumerate(cols):
        c = tbl.rows[0].cells[idx]
        c.width = widths[idx]
        p = c.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r = p.add_run(name)
        r.bold = True
        r.font.name = "Times New Roman"
        r.font.size = Pt(8.5)
        _set_cell_background(c, "A5C9EB")
        _set_cell_margins(c, top=50, bottom=50, left=35, right=35)

    for r_i, item in enumerate(ev_reg.records, start=1):
        row = tbl.rows[r_i]
        vals = [
            item["sno"],
            item["evd_id"],
            item["description"],
            item["feature_or_url"],
            item["timestamp"],
            item["report_ref"],
            item["remarks"] or "-",
        ]
        for c_i, val in enumerate(vals):
            cell = row.cells[c_i]
            cell.width = widths[c_i]
            p = cell.paragraphs[0]
            if c_i in (0, 1, 4, 5):
                p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            if c_i == 5:
                _add_hyperlink(
                    p,
                    text=val,
                    anchor=item["bookmark"],
                    tooltip=item["tooltip"],
                    font_name="Times New Roman",
                    font_size=Pt(8.0),
                    bold=True,
                )
            elif c_i == 3 and (str(val).startswith("http") or "." in str(val)):
                render_text_with_hyperlinks(p, str(val), font_name="Times New Roman", font_size=Pt(7.5), evidence_registry=ev_reg)
            else:
                r = p.add_run(str(val))
                r.font.name = "Times New Roman"
                r.font.size = Pt(8.0)
                if c_i == 1:
                    r.bold = True
            _set_cell_background(cell, "FFFFFF")
            _set_cell_margins(cell, top=35, bottom=35, left=35, right=35)

    # Legend Table (9x2 matching CashRummy & PG99)
    p_leg = doc.add_paragraph()
    p_leg.paragraph_format.space_before = Pt(10)
    p_leg.paragraph_format.space_after = Pt(4)
    p_leg.paragraph_format.keep_with_next = True
    r_leg = p_leg.add_run("Legend")
    r_leg.bold = True
    r_leg.font.name = "Cambria"
    r_leg.font.size = Pt(11)

    legend_rows = [
        ("EVD", "Evidence"),
        ("URL", "Uniform Resource Locator"),
        ("SS", "Screenshot"),
        ("TLG", "Telegram Channel"),
        ("NEP", "Network Endpoint Details"),
        ("MD", "Merchant Details"),
        ("SHAC", "SHA-256 Certificate Fingerprint"),
        ("WN", "WhatsApp Number"),
        ("APK", "Android Package Kit"),
        ("UB", "Userbase Details (SimilarWeb)"),
    ]
    ltbl = doc.add_table(rows=len(legend_rows), cols=2)
    ltbl.alignment = WD_TABLE_ALIGNMENT.LEFT
    _set_table_grid_borders(ltbl, "000000", sz="4")
    _prevent_row_split(ltbl)
    for idx, (abbr, full) in enumerate(legend_rows):
        c0, c1 = ltbl.rows[idx].cells[0], ltbl.rows[idx].cells[1]
        c0.width, c1.width = Inches(1.1), Inches(3.2)
        r0 = c0.paragraphs[0].add_run(abbr)
        r0.bold = True
        r0.font.name, r0.font.size = "Cambria", Pt(9.0)
        r1 = c1.paragraphs[0].add_run(full)
        r1.font.name, r1.font.size = "Cambria", Pt(9.0)
        _set_cell_margins(c0, top=18, bottom=18, left=45, right=45)
        _set_cell_margins(c1, top=18, bottom=18, left=45, right=45)
        if idx < len(legend_rows) - 1:
            c0.paragraphs[0].paragraph_format.keep_with_next = True


def _render_similarity_matrix_annexure(doc, target_domain: str, similar_sites: list, bm_entry: dict = None):
    """Renders Annexure - III per-website Technical & UI Similarity Parameter Matrix (PG99-03Dec2026)."""
    if not similar_sites:
        return
    doc.add_page_break()
    _add_section_heading(
        doc,
        "Annexure - III",
        bookmark_name=bm_entry["bookmark"] if bm_entry else None,
        bm_id=bm_entry["bm_id"] if bm_entry else 299,
        size=Pt(14),
        color=RGBColor(26, 26, 26),
        space_before=Pt(8),
        space_after=Pt(4),
        center=True,
    )
    _add_section_heading(
        doc,
        "Technical & UI Similarity Parameter Breakdown",
        size=Pt(12),
        color=RGBColor(54, 96, 145),
        space_before=Pt(2),
        space_after=Pt(6),
    )

    p_intro = doc.add_paragraph()
    p_intro.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    p_intro.paragraph_format.space_after = Pt(8)
    r_i = p_intro.add_run(
        f"The target web application {target_domain} was evaluated against correlated websites listed below "
        f"across shared infrastructure, payment identifiers, code bundles, and visual parameters:"
    )
    r_i.font.name, r_i.font.size = "Cambria", Pt(10.0)

    for s_obj in similar_sites[:10]:
        s_dom = s_obj.get("domain", "Unknown Domain")
        ev_items = s_obj.get("evidence", []) or []
        if not ev_items:
            continue

        p_dom = doc.add_paragraph()
        p_dom.paragraph_format.space_before = Pt(6)
        p_dom.paragraph_format.space_after = Pt(3)
        p_dom.paragraph_format.keep_with_next = True
        r_d = p_dom.add_run(f"{s_dom} (Relationship Tier: {_format_similarity_verdict(s_obj).replace(chr(10), ' ')})")
        r_d.bold = True
        r_d.font.name = "Cambria"
        r_d.font.size = Pt(10.5)
        r_d.font.color.rgb = RGBColor(54, 96, 145)

        sorted_ev = sorted(ev_items, key=lambda x: KIND_WEIGHTS.get(x.get("kind"), 0), reverse=True)
        tbl = doc.add_table(rows=len(sorted_ev) + 1, cols=4)
        tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
        _set_table_grid_borders(tbl, "000000", sz="4")
        _prevent_row_split(tbl)
        widths = [Inches(1.65), Inches(2.55), Inches(0.70), Inches(1.75)]

        for c_i, h_txt in enumerate(("Parameter Type", "Shared Value / Intercepted Evidence", "Weight", "Layer")):
            c = tbl.rows[0].cells[c_i]
            c.width = widths[c_i]
            p = c.paragraphs[0]
            if c_i == 2:
                p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            r = p.add_run(h_txt)
            r.bold = True
            r.font.name = "Cambria"
            r.font.size = Pt(8.5)
            _set_cell_background(c, "A5C9EB")
            _set_cell_margins(c, top=35, bottom=35, left=40, right=40)
            p.paragraph_format.keep_with_next = True

        for r_i, ev in enumerate(sorted_ev, start=1):
            row = tbl.rows[r_i]
            kind = ev.get("kind", "")
            p_type = KIND_DISPLAY_NAMES.get(kind, str(kind))
            layer_disp = LAYER_DISPLAY_NAMES.get(ev.get("layer", ""), str(ev.get("layer", "")))
            w_val = KIND_WEIGHTS.get(kind, 1)
            dt = ev.get("detail", "")
            dt_str = ", ".join(str(x) for x in dt) if isinstance(dt, list) else str(dt)
            if len(dt_str) > 120:
                dt_str = dt_str[:117] + "..."

            vals = [p_type, dt_str, f"{w_val}/10", layer_disp]
            for c_i, v in enumerate(vals):
                cell = row.cells[c_i]
                cell.width = widths[c_i]
                p = cell.paragraphs[0]
                if c_i == 2:
                    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                r = p.add_run(v)
                r.font.name = "Cambria"
                r.font.size = Pt(8.5)
                _set_cell_margins(cell, top=25, bottom=25, left=40, right=40)

        doc.add_paragraph().paragraph_format.space_after = Pt(6)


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
    cf_data = {}
    if os.path.exists(cf_path):
        try:
            with open(cf_path, "r", encoding="utf-8") as f:
                cf_data = json.load(f) or {}
        except Exception:
            cf_data = {}

    net_eps = (
        cf_data.get("gateway_audit_records")
        or cf_data.get("network_endpoints")
        or cf_data.get("payment_apis")
        or []
    )
    if not net_eps:
        api_cap_path = os.path.join(output_dir, "api_capture_results.json")
        if os.path.exists(api_cap_path):
            try:
                with open(api_cap_path, "r", encoding="utf-8") as f:
                    ac = json.load(f)
                net_eps = ac if isinstance(ac, list) else (ac.get("endpoints") or ac.get("requests") or [])
            except Exception:
                net_eps = []

    has_cashier_intel = bool(
        mule.get("beneficiary_upi_ids") or
        mule.get("crypto_wallets") or
        qr_data.get("qr_detected") or
        mule.get("payment_modes_supported") or
        intel.get("betting_platform", {}).get("official_whatsapps")
    )

    recorded_journey = cf_data.get("recorded_journey") or []
    landing_url_recorded = str((recorded_journey[0].get("details") or {}).get("url") or "") if recorded_journey else ""
    has_any_ocr_content = any(bool((s.get("ocr_text") or "").strip()) for s in segments)
    is_target_unreachable = (
        "chrome-error://" in landing_url_recorded
        and not has_any_ocr_content
        and not has_cashier_intel
        and not (intel.get("apk_evidence") or {}).get("apk_discovered")
        and not net_eps
    )
    target_status_str = "Not Available / Blocked" if is_target_unreachable else "Active & Available"

    modes = mule.get("payment_modes_supported", [])
    crypto_list = mule.get("crypto_wallets", [])
    upis = mule.get("beneficiary_upi_ids", [])
    has_utr = mule.get("mandatory_utr_verification", False)
    was = intel.get("betting_platform", {}).get("official_whatsapps", [])
    apk_data = intel.get("apk_evidence", {})
    promoted_target_name = red_dom or target_domain
    promoted_target_url = (f"https://{red_dom}" if red_dom else target_url)
    if is_telegram_origin and red_dom:
        promoted_target_name = red_dom
    elif not is_telegram_origin and not red_dom:
        promoted_target_name = target_domain
    promoted_game_name = promoted_target_name.split(".")[0].capitalize()

    investigators, complaint_img_path = _resolve_investigators_and_complaint(output_dir, task_id, case_meta)
    enriched_apks = _enrich_apk_records(apk_data, target_url)

    # -------------------------------------------------------------
    # PRE-REGISTER EVIDENCE IDS & BOOKMARKS (EVD-* + TOC + Screenshots)
    # -------------------------------------------------------------
    ev_reg = EvidenceRegistry()

    # Pre-process screenshots so Summary of Findings & Evidence Index know exact EVD-SS# IDs
    proof_caption_cache = {}
    had_enrichment = False
    prepared_ui_cards = []
    prepared_api_cards = []
    ss_counter = 0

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
        cap_txt = generate_segment_caption(seg, promoted_game_name, proof_cache=proof_caption_cache)
        if seg.get("ai_summary") != prev_ai_sum:
            had_enrichment = True

        seg_start = seg.get("start_time")
        if seg_start is not None and str(seg_start).replace(".", "").isdigit():
            ts_str = f"{timestamp_table_disp} (Frame: {format_time_val(seg_start)})"
        else:
            ts_str = timestamp_table_disp

        low_cap = f"{cap_txt} {seg.get('ai_summary', '')}".lower()
        is_api_shot = ("api response" in low_cap or "network endpoint" in low_cap or "gateway json" in low_cap)
        card = {
            "seg": seg,
            "caption": cap_txt,
            "proof_path": proof_path,
            "ts_str": ts_str,
            "is_portrait": False,
            "is_api": is_api_shot,
        }
        if proof_path and os.path.exists(proof_path):
            try:
                _, is_p = _prepare_proof_image(proof_path)
                card["is_portrait"] = is_p
            except Exception:
                pass
        if is_api_shot:
            prepared_api_cards.append(card)
        else:
            prepared_ui_cards.append(card)

    # Pre-fetch 6-month SimilarWeb Userbase Intelligence (transparent subdomain -> redirect fallback)
    ub_data = intel.get("userbase_details")
    if not isinstance(ub_data, dict):
        try:
            from engine.similarweb_client import fetch_userbase_intelligence_6m
            ub_data = fetch_userbase_intelligence_6m(target_domain, redirected_domain=red_dom)
        except Exception as e_ub:
            logger.warning(f"SimilarWeb 6M lookup unavailable for {target_domain}: {e_ub}")
            ub_data = {
                "indexed": False,
                "queried_domain": target_domain,
                "redirected_domain": red_dom,
                "resolved_domain": target_domain,
                "start_month": "2025-09",
                "end_month": "2026-11",
                "fallback_type": "unindexed",
                "resolution_note": f"SimilarWeb REST API lookup unavailable ({e_ub}).",
                "tried_domains": [],
            }
    ub_charts = {}
    if ub_data and ub_data.get("indexed") and output_dir:
        try:
            from engine.userbase_charts import generate_userbase_parameter_charts
            ub_charts = generate_userbase_parameter_charts(ub_data, Path(output_dir) / "userbase_charts")
        except Exception as e_ch:
            logger.warning(f"Userbase chart generation skipped: {e_ch}")

    # Dynamic section numbers following PG99-03Dec2026 & CashRummy-17Nov2026 consensus + Option B Userbase Details
    has_sim = bool(similar_sites)
    has_net = bool(net_eps or prepared_api_cards)
    sec_exec = 1
    sec_sim = 2 if has_sim else None
    sec_brief = 3 if has_sim else 2
    sec_obs = sec_brief + 1
    sec_userbase = sec_obs + 1
    sec_shots = sec_userbase + 1
    sec_net = (sec_shots + 1) if has_net else None
    sec_idx = (sec_net + 1) if has_net else (sec_shots + 1)

    bm_exec = {"bookmark": "sec_exec", "bm_id": ev_reg.next_bm_id()}
    bm_sim = {"bookmark": "sec_sim", "bm_id": ev_reg.next_bm_id()}
    bm_brief = {"bookmark": "sec_brief", "bm_id": ev_reg.next_bm_id()}
    bm_obs = {"bookmark": "sec_obs", "bm_id": ev_reg.next_bm_id()}
    bm_userbase = {"bookmark": "sec_userbase", "bm_id": ev_reg.next_bm_id()}
    bm_shots = {"bookmark": "sec_shots", "bm_id": ev_reg.next_bm_id()}
    bm_net = {"bookmark": "sec_net", "bm_id": ev_reg.next_bm_id()}
    bm_ann1 = {"bookmark": "annex_idx", "bm_id": ev_reg.next_bm_id()}
    bm_ann2 = {"bookmark": "annex_block", "bm_id": ev_reg.next_bm_id()}
    bm_ann3 = {"bookmark": "annex_sim", "bm_id": ev_reg.next_bm_id()}
    if has_sim:
        ev_reg.token_map["technical"] = {"anchor": bm_sim["bookmark"], "tooltip": "Jump to Section 2: Technical Similarities"}

    # Register Web Application URL rows (EVD-URL1-001, ...)
    web_app_rows = []
    if is_telegram_origin or is_youtube_origin:
        u1 = ev_reg.register(
            prefix="URL", item_index=1,
            description=f"{origin_type_str} Origin Link ({target_domain})",
            feature_or_url=target_url,
            timestamp=timestamp_table_disp,
            report_ref="#URL",
            bookmark="bm_url_table",
            aliases=["#URL", "#Web"],
            tooltip="Jump to Web Application details table",
        )
        web_app_rows.append({"ev": u1, "name": target_domain, "link": target_url, "status": "Active & Available", "ts": timestamp_table_disp})
        if red_dom or promoted_target_url != target_url:
            u2 = ev_reg.register(
                prefix="URL", item_index=2,
                description=f"Promoted Gaming Web Application ({promoted_target_name})",
                feature_or_url=promoted_target_url,
                timestamp=timestamp_table_disp,
                report_ref="#URL",
                bookmark="bm_url_table",
            )
            web_app_rows.append({"ev": u2, "name": promoted_game_name, "link": promoted_target_url, "status": "Active & Available", "ts": timestamp_table_disp})
    else:
        u1 = ev_reg.register(
            prefix="URL", item_index=1,
            description=f"{promoted_game_name} Web Application Link",
            feature_or_url=target_url,
            timestamp=timestamp_table_disp,
            report_ref="#URL",
            bookmark="bm_url_table",
            aliases=["#URL", "#Web"],
            tooltip="Jump to Web Application details table",
        )
        web_app_rows.append({"ev": u1, "name": promoted_game_name, "link": target_url, "status": target_status_str, "ts": timestamp_table_disp})
        if red_dom and promoted_target_url != target_url:
            u2 = ev_reg.register(
                prefix="URL", item_index=2,
                description=f"Redirected Exchange Backend ({red_dom})",
                feature_or_url=promoted_target_url,
                timestamp=timestamp_table_disp,
                report_ref="#URL",
                bookmark="bm_url_table",
            )
            web_app_rows.append({"ev": u2, "name": promoted_game_name, "link": promoted_target_url, "status": "Active & Available", "ts": timestamp_table_disp})

    # Also include active WhatsApp / Telegram channel links inside EVD-URL / EVD-TLG / EVD-WN
    for idx_s, sim in enumerate(similar_sites[:3], start=len(web_app_rows) + 1):
        if sim.get("tier") in ("mirror", "likely_same_operator"):
            s_dom = sim.get("domain", "")
            s_link = f"https://{s_dom}" if s_dom and not s_dom.startswith("http") else s_dom
            if s_link and all(r["link"].rstrip("/") != s_link.rstrip("/") for r in web_app_rows):
                u_s = ev_reg.register(
                    prefix="URL", item_index=idx_s,
                    description=f"Correlated Mirror / Same-Operator Link ({s_dom})",
                    feature_or_url=s_link,
                    timestamp=timestamp_table_disp,
                    report_ref="#URL",
                    bookmark="bm_url_table",
                )
                web_app_rows.append({"ev": u_s, "name": s_dom.split(".")[0].capitalize(), "link": s_link, "status": "Active & Available", "ts": timestamp_table_disp})

    # Register NEP / SHAC / MD / APK / FLOW / Screenshots in EvidenceRegistry
    net_info = intel.get("network_info", {})
    ip_val = net_info.get("ip", "N/A")
    ssl_info = intel.get("ssl_intelligence", {})
    ssl_hash_raw = ssl_info.get("sha256") or case_meta.get("ssl_sha256") or "N/A"

    ev_nep = ev_reg.register(
        prefix="NEP",
        description=f"Network Endpoint & Server IP Details ({target_domain})",
        feature_or_url=f"IP: {ip_val}" if ip_val != "N/A" else target_domain,
        timestamp=timestamp_table_disp,
        report_ref="#NEP",
        bookmark="bm_nep_row",
        aliases=["#NEP"],
        tooltip="Jump to Network Endpoint Details (EVD-NEP)",
    )
    ev_shac = ev_reg.register(
        prefix="SHAC",
        description=f"TLS/SSL SHA-256 Certificate Fingerprint ({target_domain})",
        feature_or_url=ssl_hash_raw[:24] + "..." if len(str(ssl_hash_raw)) > 24 else str(ssl_hash_raw),
        timestamp=timestamp_table_disp,
        report_ref="#SHAC",
        bookmark="bm_shac_row",
        aliases=["#SHAC"],
        tooltip="Jump to SHA256 Certificate Fingerprint (EVD-SHAC)",
    )
    ev_md = None
    if upis or crypto_list or mule.get("account_numbers") or (qr_data.get("upi_id") and qr_data.get("upi_id") != "N/A"):
        md_feat = upis[0] if upis else (crypto_list[0] if crypto_list else (qr_data.get("upi_id") or "Merchant Account"))
        ev_md = ev_reg.register(
            prefix="MD",
            description="Merchant / Beneficiary Financial Account Details",
            feature_or_url=str(md_feat),
            timestamp=timestamp_table_disp,
            report_ref="#MD",
            bookmark="bm_md_row",
            aliases=["#MD"],
            tooltip="Jump to Merchant Account Details (EVD-MD)",
        )

    apk_ev_entries = []
    for a_i, apk_rec in enumerate(enriched_apks, start=1):
        a_name = apk_rec.get("app_name") or Path(str(apk_rec.get("filename") or f"App_{a_i}")).stem
        ev_a = ev_reg.register(
            prefix="APK", item_index=a_i,
            description=f"Android APK Metadata & Hashes ({a_name})",
            feature_or_url=str(apk_rec.get("package_name") or apk_rec.get("url") or a_name),
            timestamp=timestamp_table_disp,
            report_ref="#APK",
            bookmark=f"bm_apk_{a_i}",
            aliases=["#APK"],
            tooltip=f"Jump to APK Analysis: {a_name}",
        )
        apk_ev_entries.append({"apk": apk_rec, "ev_entry": ev_a})

    ev_flow = None
    if INCLUDE_WORKFLOW_DIAGRAM_IN_DOCX:
        ev_flow = ev_reg.register(
            prefix="FLOW",
            description=f"User Navigation Flow Diagram ({promoted_game_name})",
            feature_or_url=target_domain,
            timestamp=timestamp_table_disp,
            report_ref="#FlowDiagram",
            bookmark="bm_flow_card",
            aliases=["#FlowDiagram", "#Flow"],
            tooltip="Jump to User Navigation Flow Diagram",
        )

    ub_resolved_disp = str((ub_data or {}).get("resolved_domain") or target_domain)
    if (ub_data or {}).get("indexed"):
        ub_remarks = (
            f"Indexed ({ub_data.get('fallback_type', 'exact')}): "
            f"{_ub_fmt_compact(ub_data.get('total_visits_6m'))} total visits"
        )
    else:
        ub_remarks = "Unindexed / NA in SimilarWeb"
    ev_ub = ev_reg.register(
        prefix="UB",
        description=f"SimilarWeb Userbase & Traffic Intelligence ({ub_resolved_disp})",
        feature_or_url=ub_resolved_disp,
        timestamp=timestamp_table_disp,
        report_ref="#Userbase",
        remarks=ub_remarks,
        bookmark=bm_userbase["bookmark"],
        aliases=["#Userbase", "Userbase Details"],
        tooltip="Jump to Userbase Details (SimilarWeb)",
    )

    # Register every UI & API screenshot sequentially
    for c_list in (prepared_ui_cards, prepared_api_cards):
        for card in c_list:
            ss_counter += 1
            card["ss_num"] = ss_counter
            short_cap = card["caption"][:65] + ("..." if len(card["caption"]) > 65 else "")
            low_c = card["caption"].lower()
            ref_tag = "#Network" if card["is_api"] else (
                "#Deposit" if ("deposit" in low_c or "qr" in low_c or "upi" in low_c) else (
                    "#Withdraw" if "withdraw" in low_c else (
                        "#Login" if ("login" in low_c or "register" in low_c) else "#Home"
                    )
                )
            )
            ev_ss = ev_reg.register(
                prefix="SS", item_index=ss_counter,
                description=short_cap,
                feature_or_url=f"{promoted_game_name} ({ref_tag.lstrip('#')})",
                timestamp=card["ts_str"],
                report_ref=f"#Screenshot{ss_counter}",
                bookmark=f"bm_ss_{ss_counter}",
                aliases=[f"Screenshot {ss_counter}", f"#Screenshot{ss_counter}"],
                tooltip=f"Jump to Screenshot {ss_counter}: {short_cap}",
            )
            card["ev_entry"] = ev_ss

    all_cards = prepared_ui_cards + prepared_api_cards
    first_ss = f"Screenshot {all_cards[0]['ss_num']}" if all_cards else None

    def _find_ss(keywords):
        for card in prepared_ui_cards:
            txt = f"{card['caption']} {card['seg'].get('ai_summary', '')}".lower()
            if any(k in txt for k in keywords):
                return f"Screenshot {card['ss_num']}"
        return first_ss

    ss_casino = _find_ss(["casino", "roulette", "aviator", "slot", "dealer", "game"])
    ss_sports = _find_ss(["sport", "cricket", "football", "odds", "match"])
    ss_deposit = _find_ss(["deposit", "recharge", "upi", "payment", "cashier"])
    ss_qr = _find_ss(["qr", "scan", "upi"])
    ss_crypto = _find_ss(["usdt", "tron", "crypto", "wallet"])
    ss_login = _find_ss(["register", "login", "signup"])

    toc_items = [
        (f"{sec_exec}. Executive summary", "3", bm_exec["bookmark"], "Jump to 1. Executive summary"),
    ]
    curr_page = 4
    if has_sim:
        toc_items.append((f"{sec_sim}. Technical Similarities with previous analyzed applications", str(curr_page), bm_sim["bookmark"], "Jump to Technical Similarities"))
        curr_page += 1
    toc_items.append((f"{sec_brief}. Brief description of the Channel", str(curr_page), bm_brief["bookmark"], "Jump to Brief description"))
    curr_page += 1
    toc_items.append((f"{sec_obs}. Observations based on web application", str(curr_page), bm_obs["bookmark"], "Jump to Observations & Flow Diagram"))
    curr_page += 2
    toc_items.append((f"{sec_userbase}. Userbase Details", str(curr_page), bm_userbase["bookmark"], "Jump to Userbase Details (SimilarWeb)"))
    curr_page += 3 if (ub_data and ub_data.get("indexed")) else 1
    toc_items.append((f"{sec_shots}. Screenshots", str(curr_page), bm_shots["bookmark"], "Jump to Screenshots"))
    curr_page += max(1, (len(prepared_ui_cards) + 1) // 2)
    if has_net:
        toc_items.append((f"{sec_net}. Network Analysis", str(curr_page), bm_net["bookmark"], "Jump to Network Analysis"))
        curr_page += 2
    toc_items.append((f"{sec_idx}. Evidence Index Annexure", str(curr_page), bm_ann1["bookmark"], "Jump to Evidence Index Annexure"))
    curr_page += 2
    toc_items.append(("Annexure - II (Emergency Blocking Inventory)", str(curr_page), bm_ann2["bookmark"], "Jump to Annexure - II"))
    if has_sim:
        curr_page += 1
        toc_items.append(("Annexure - III (Technical & UI Similarity Parameter Breakdown)", str(curr_page), bm_ann3["bookmark"], "Jump to Annexure - III"))

    for item_text, page_num, anchor_bm, tip in toc_items:
        p_item = doc.add_paragraph()
        p_item.paragraph_format.space_before = Pt(6)
        p_item.paragraph_format.space_after = Pt(6)
        p_item.paragraph_format.tab_stops.add_tab_stop(Inches(6.5), WD_TAB_ALIGNMENT.RIGHT, WD_TAB_LEADER.DOTS)

        _add_hyperlink(
            p_item,
            text=item_text,
            anchor=anchor_bm,
            tooltip=tip,
            color="1A1A1A",
            underline=False,
            font_name="Cambria",
            font_size=Pt(11),
            bold=True,
        )
        p_item.add_run("\t")
        r_pg = p_item.add_run(page_num)
        r_pg.bold = True
        r_pg.font.size = Pt(11)
        r_pg.font.name = "Cambria"

    doc.add_page_break()

    # -------------------------------------------------------------
    # SECTION 1: EXECUTIVE SUMMARY
    # -------------------------------------------------------------
    _add_section_heading(doc, f"{sec_exec}. Executive summary", bookmark_name=bm_exec["bookmark"], bm_id=bm_exec["bm_id"])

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
    p_purp_val.paragraph_format.space_after = Pt(4)
    render_text_with_hyperlinks(
        p_purp_val,
        f"The purpose of this report is to provide a technical assessment of the {promoted_game_name} ({target_url}) "
        f"{origin_type_str.lower()} to evaluate its wagering activities, deposit mechanisms, APK distribution, and associated "
        f"infrastructure, and to determine whether it operates as an online money game.",
        font_name="Cambria",
        font_size=Pt(10.5),
        evidence_registry=ev_reg,
    )

    # Complaint Reference / Optional Complaint Box
    complaint_disp = str(case_meta.get("complaint_id") or complaint_id or "General Complaint (OGAI Reference)")
    p_cmp_lbl = doc.add_paragraph()
    p_cmp_lbl.paragraph_format.space_before = Pt(4)
    p_cmp_lbl.paragraph_format.space_after = Pt(2)
    r_clbl = p_cmp_lbl.add_run("Complaint:")
    r_clbl.bold = True
    r_clbl.font.name = "Cambria"
    r_clbl.font.size = Pt(11)

    if complaint_img_path:
        ctbl = doc.add_table(rows=1, cols=1)
        ctbl.alignment = WD_TABLE_ALIGNMENT.CENTER
        _set_table_grid_borders(ctbl, "000000", sz="6")
        c_cell = ctbl.rows[0].cells[0]
        c_cell.width = Inches(6.35)
        _populate_boxed_media_cell(c_cell, complaint_img_path, width_in=6.1, portrait_height_in=3.8)
        _set_cell_margins(c_cell, top=40, bottom=40, left=45, right=45)
    p_cmp_val = doc.add_paragraph()
    p_cmp_val.paragraph_format.space_after = Pt(4)
    render_text_with_hyperlinks(
        p_cmp_val,
        f"Complaint / Reference ID: {complaint_disp}" + (f" (Dated: {complaint_date_disp})" if complaint_date_disp and complaint_date_disp != "N/A" else ""),
        font_name="Cambria",
        font_size=Pt(10.0),
        evidence_registry=ev_reg,
    )

    # Summary of Findings (Inline clickable Screenshot N / EVD-* citations)
    p_sof = doc.add_paragraph()
    p_sof.paragraph_format.space_before = Pt(6)
    p_sof.paragraph_format.space_after = Pt(3)
    r_sof = p_sof.add_run("Summary of Findings")
    r_sof.bold = True
    r_sof.font.name = "Cambria"
    r_sof.font.size = Pt(11)

    summary_bullets = []
    offerings = []
    if has_sports and detected_sports:
        offerings.append(f"sports wagering ({', '.join(detected_sports[:3])})")
    elif has_sports:
        offerings.append("sports wagering and betting markets")
    if has_casino and detected_casinos:
        offerings.append(f"interactive casino / live dealer games ({', '.join(detected_casinos[:3])})")
    elif has_casino:
        offerings.append("live casino and table games")
    if not offerings:
        offerings = ["real-money gaming and casino wagering"]
    if is_target_unreachable:
        summary_bullets.append(
            f"Automated browser traversal to {target_domain} ({target_url}) failed with a connection reset / access block (`chrome-error://chromewebdata/`), leaving live UI content unrendered from this network."
            + (f" ({first_ss})" if first_ss else "")
        )
        summary_bullets.append(
            f"Passive DNS resolution recorded endpoint IP telemetry ({ip_val}), while interactive authentication, cashier exploration, and APK harvesting could not execute because the origin connection was blocked."
            if ip_val and ip_val != "N/A"
            else "Interactive authentication, cashier exploration, and APK harvesting could not execute because the origin connection was reset or blocked."
        )
    else:
        summary_bullets.append(
            f"The {promoted_game_name} web application provides multiple real-money gambling options, including "
            f"{' and '.join(offerings)}, alongside user registration and account management."
            + (f" ({ss_casino or ss_sports or first_ss})" if (ss_casino or ss_sports or first_ss) else "")
        )
        if ss_login:
            summary_bullets.append(
                f"Users are prompted to register or authenticate prior to wagering, with promotional bonus and referral triggers present in the onboarding flow. ({ss_login})"
            )
    if upis or "UPI" in modes or "IMPS" in modes:
        pay_str = f"UPI / bank transfer (identified VPA: {upis[0]})" if upis else "UPI / IMPS payment channels"
        summary_bullets.append(
            f"The Deposit interface routes fiat Indian Rupee (INR) transfers via {pay_str}"
            + (", accepting cryptocurrency deposits as well." if crypto_list else ".")
            + (f" ({ss_deposit or ss_qr})" if (ss_deposit or ss_qr) else "")
        )
    elif crypto_list:
        summary_bullets.append(
            f"Deposit functionality supports digital asset transfers to cryptocurrency wallet address(es) ({', '.join(crypto_list[:2])})."
            + (f" ({ss_crypto or ss_deposit})" if (ss_crypto or ss_deposit) else "")
        )
    if has_utr:
        summary_bullets.append(
            "Deposit confirmation enforces manual submission of a 12-digit Unique Transaction Reference (UTR) code for peer-to-peer payment reconciliation."
            + (f" ({ss_deposit})" if ss_deposit else "")
        )
    elif was:
        summary_bullets.append(
            f"Cashier assistance and deposit onboarding redirect users to external unmonitored WhatsApp channels ({was[0]})."
            + (f" ({ss_deposit or first_ss})" if (ss_deposit or first_ss) else "")
        )
    if red_dom:
        summary_bullets.append(
            f"Navigation from {target_domain} redirects users to associated gambling exchange domain {red_dom} to access live wagering functionality."
        )
    if apk_ev_entries:
        apk_refs = "".join(f"({item['ev_entry']['evd_id']})" for item in apk_ev_entries)
        summary_bullets.append(
            f"Direct Android application package (APK) distribution was identified on the platform, allowing mobile sideloading outside official app stores. {apk_refs}"
        )
    if similar_sites:
        summary_bullets.append(
            f"Technical similarity analysis identified {len(similar_sites)} correlated website(s) sharing infrastructure, tracking identifiers, or software templates with {target_domain}. (Technical)"
        )

    for b in summary_bullets:
        p_b = doc.add_paragraph(style='List Bullet')
        p_b.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        p_b.paragraph_format.space_before = Pt(0)
        p_b.paragraph_format.space_after = Pt(2)
        render_text_with_hyperlinks(p_b, b, font_name="Cambria", font_size=Pt(10.0), evidence_registry=ev_reg)

    # Major Observations (Grouped under Web Application: / Mobile Application:)
    p_mobs = doc.add_paragraph()
    p_mobs.paragraph_format.space_before = Pt(6)
    p_mobs.paragraph_format.space_after = Pt(3)
    r_mobs = p_mobs.add_run("Major Observations")
    r_mobs.bold = True
    r_mobs.font.name = "Cambria"
    r_mobs.font.size = Pt(11)

    if is_telegram_origin or is_youtube_origin:
        p_og_sub = doc.add_paragraph()
        p_og_sub.paragraph_format.space_before = Pt(3)
        p_og_sub.paragraph_format.space_after = Pt(1.5)
        r_ogs = p_og_sub.add_run(f"{origin_type_str}: {target_domain}")
        r_ogs.bold = True
        r_ogs.underline = True
        r_ogs.font.name = "Cambria"
        r_ogs.font.size = Pt(10.5)
        for b in [
            f"The {origin_type_str.lower()} advertises promotional bonuses and registration links directing users to {promoted_target_url}.",
            "Promotional messaging provides signup incentives and onboarding steps for wagering participation.",
        ]:
            pb = doc.add_paragraph(style='List Bullet')
            pb.paragraph_format.space_after = Pt(1.5)
            render_text_with_hyperlinks(pb, b, font_name="Cambria", font_size=Pt(10.0), evidence_registry=ev_reg)

    p_wa_sub = doc.add_paragraph()
    p_wa_sub.paragraph_format.space_before = Pt(3)
    p_wa_sub.paragraph_format.space_after = Pt(1.5)
    r_was = p_wa_sub.add_run(f"Web Application: {promoted_game_name}")
    r_was.bold = True
    r_was.underline = True
    r_was.font.name = "Cambria"
    r_was.font.size = Pt(10.5)

    if is_target_unreachable:
        wa_obs_bullets = [
            f"The {promoted_game_name} domain ({target_url}) resolved via DNS ({ip_val if ip_val != 'N/A' else 'external CDN'}), but TLS/HTTPS requests encountered connection reset / network blocking during automated inspection.",
            "No live registration form, game lobby, cashier endpoint, or downloadable APK was exposed because the browser could not complete a connection to the target origin.",
        ]
    else:
        wa_obs_bullets = [
            f"The {promoted_game_name} web application provides betting categories across {' and '.join(offerings)}.",
            "Access to live wagering tables and betting settlement requires account registration and fund deposits.",
        ]
    if upis or qr_data.get("qr_detected") or crypto_list:
        wa_obs_bullets.append("The cashier section exposes third-party payment instruments (UPI QR codes / VPA handles / crypto wallets) for player balance recharge.")
    elif was:
        wa_obs_bullets.append(f"Deposit coordination relies on external messaging links ({was[0]}).")
    for b in wa_obs_bullets:
        pb = doc.add_paragraph(style='List Bullet')
        pb.paragraph_format.space_after = Pt(1.5)
        render_text_with_hyperlinks(pb, b, font_name="Cambria", font_size=Pt(10.0), evidence_registry=ev_reg)

    if apk_ev_entries:
        p_ma_sub = doc.add_paragraph()
        p_ma_sub.paragraph_format.space_before = Pt(3)
        p_ma_sub.paragraph_format.space_after = Pt(1.5)
        r_mas = p_ma_sub.add_run(f"Mobile Application: {promoted_game_name}")
        r_mas.bold = True
        r_mas.underline = True
        r_mas.font.name = "Cambria"
        r_mas.font.size = Pt(10.5)
        for item in apk_ev_entries:
            a_pkg = item["apk"].get("package_name") or item["apk"].get("filename")
            pb = doc.add_paragraph(style='List Bullet')
            pb.paragraph_format.space_after = Pt(1.5)
            render_text_with_hyperlinks(
                pb,
                f"Direct Android APK binary ({a_pkg}) is served from the platform for mobile installation outside official app stores ({item['ev_entry']['evd_id']}).",
                font_name="Cambria",
                font_size=Pt(10.0),
                evidence_registry=ev_reg,
            )

    # Prepared For / Prepared By (Dynamic analyst names)
    p_pf_lbl = doc.add_paragraph()
    p_pf_lbl.paragraph_format.space_before = Pt(4)
    p_pf_lbl.paragraph_format.space_after = Pt(1)
    r_pf = p_pf_lbl.add_run("Prepared For:")
    r_pf.bold = True
    r_pf.font.name, r_pf.font.size = "Cambria", Pt(10.5)

    p_pf_val = doc.add_paragraph()
    p_pf_val.paragraph_format.left_indent = Inches(0.25)
    p_pf_val.paragraph_format.space_after = Pt(3)
    r_pfv = p_pf_val.add_run("PMU (Legal) Team, Online Gaming Authority of India (OGAI), Cyber Law Division, MeitY")
    r_pfv.font.name, r_pfv.font.size = "Cambria", Pt(10.0)

    p_pb_lbl = doc.add_paragraph()
    p_pb_lbl.paragraph_format.space_before = Pt(2)
    p_pb_lbl.paragraph_format.space_after = Pt(1)
    r_pb = p_pb_lbl.add_run("Prepared By:")
    r_pb.bold = True
    r_pb.font.name, r_pb.font.size = "Cambria", Pt(10.5)

    for idx_inv, inv in enumerate(investigators, start=1):
        p_inv = doc.add_paragraph()
        p_inv.paragraph_format.left_indent = Inches(0.25)
        p_inv.paragraph_format.space_after = Pt(1.5)
        r_inv = p_inv.add_run(f"{idx_inv}. {inv}" if len(investigators) > 1 else inv)
        r_inv.font.name, r_inv.font.size = "Cambria", Pt(10.0)

    # -------------------------------------------------------------
    # WEB APPLICATION DETAILS (6-Column Unified Table with Evidence Id)
    # -------------------------------------------------------------
    p_ch_lbl = doc.add_paragraph()
    p_ch_lbl.paragraph_format.space_before = Pt(6)
    p_ch_lbl.paragraph_format.space_after = Pt(3)
    p_ch_lbl.paragraph_format.keep_with_next = True
    _add_bookmark(p_ch_lbl, "bm_url_table", ev_reg.next_bm_id())
    r_ch = p_ch_lbl.add_run("Web Application details:")
    r_ch.bold = True
    r_ch.font.name = "Cambria"
    r_ch.font.size = Pt(11)

    t1_widths = [Inches(0.45), Inches(1.10), Inches(1.15), Inches(1.88), Inches(0.95), Inches(1.14)]
    t1 = doc.add_table(rows=len(web_app_rows) + 1, cols=6)
    t1.alignment = WD_TABLE_ALIGNMENT.CENTER
    _set_table_grid_borders(t1, "000000", sz="4")
    _prevent_row_split(t1)

    t1_hdr_names = ["S.No.", "Evidence Id", "Web App Name", "Link", "Status", "Time Stamp"]
    for idx, name in enumerate(t1_hdr_names):
        cell = t1.rows[0].cells[idx]
        cell.width = t1_widths[idx]
        p = cell.paragraphs[0]
        if idx in (0, 1, 4, 5):
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r = p.add_run(name)
        r.bold = True
        r.font.name = "Cambria"
        r.font.size = Pt(9.0)
        _set_cell_background(cell, "F1F5F9")
        _set_cell_margins(cell, top=30, bottom=30, left=35, right=35)

    for r_i, item in enumerate(web_app_rows, start=1):
        row = t1.rows[r_i].cells
        vals = [str(r_i), item["ev"]["evd_id"], item["name"], item["link"], item["status"], item["ts"]]
        for c_i, val in enumerate(vals):
            cell = row[c_i]
            cell.width = t1_widths[c_i]
            p = cell.paragraphs[0]
            if c_i in (0, 1, 4, 5):
                p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            if c_i == 3:
                _add_hyperlink(p, url=val, text=val, font_name="Cambria", font_size=Pt(8.5))
            else:
                r = p.add_run(val)
                r.font.name = "Cambria"
                r.font.size = Pt(8.5)
                if c_i == 1:
                    r.bold = True
            _set_cell_margins(cell, top=25, bottom=25, left=35, right=35)

    p_det2_lbl = doc.add_paragraph()
    p_det2_lbl.paragraph_format.space_before = Pt(8)
    p_det2_lbl.paragraph_format.space_after = Pt(3)
    p_det2_lbl.paragraph_format.keep_with_next = True
    r_d2l = p_det2_lbl.add_run("Web Application Details:")
    r_d2l.bold = True
    r_d2l.font.name = "Cambria"
    r_d2l.font.size = Pt(11)

    # -------------------------------------------------------------
    # TECHNICAL ENDPOINT, CERTIFICATE & DATES TABLE (2 Columns with EVD-*)
    # -------------------------------------------------------------
    isp_val = net_info.get("isp", "N/A")
    asn_val = net_info.get("asn", "")
    loc_val = net_info.get("location", "N/A")
    net_str_parts = [f"{target_domain}:"]
    if ip_val and ip_val != "N/A":
        net_str_parts.append(f"IP Address: {ip_val}")
    if isp_val and isp_val != "N/A":
        net_str_parts.append(f"ISP: {isp_val}" + (f" ({asn_val})" if asn_val and asn_val != "N/A" else ""))
    if loc_val and loc_val != "N/A":
        net_str_parts.append(f"Location: {loc_val}")
    if red_dom:
        net_str_parts.append(f"Redirected Exchange: {red_dom}")
    network_endpoint_disp = " / ".join(net_str_parts) if len(net_str_parts) > 1 else (target_url or "")

    merchant_ac_parts = []
    if crypto_list:
        merchant_ac_parts.append("USDT: " + ", ".join(crypto_list))
    if upis:
        merchant_ac_parts.append(f"UPI VPA: {', '.join(upis)}")
    if qr_data.get("upi_id") and qr_data.get("upi_id") != "N/A":
        merchant_ac_parts.append(f"QR Merchant UPI: {qr_data.get('upi_id')} ({qr_data.get('merchant_name', 'Merchant')})")
    accs = mule.get("account_numbers", [])
    if accs:
        merchant_ac_parts.append(f"Bank Accounts: {', '.join(accs)}")
    merchant_ac_disp = "\n".join(merchant_ac_parts)

    t3_data = [
        (f"Network Endpoint Details {ev_nep['evd_id']}", network_endpoint_disp, ev_nep),
        (f"SHA256 Fingerprint (Certificate) {ev_shac['evd_id']}", f"{target_domain} - {ssl_hash_raw}", ev_shac),
    ]
    if ev_md and merchant_ac_disp:
        t3_data.append((f"Merchant A/C details {ev_md['evd_id']}", merchant_ac_disp, ev_md))
    t3_data.extend([
        ("Date of Complaint", complaint_date_disp, None),
        ("Date of Testing", testing_date_disp, None),
        ("Date of Report Generation", report_gen_date_disp, None),
    ])

    t3_widths = [Inches(2.33), Inches(4.34)]
    t3 = doc.add_table(rows=len(t3_data), cols=2)
    t3.alignment = WD_TABLE_ALIGNMENT.CENTER
    _set_table_grid_borders(t3, "000000", sz="4")
    _prevent_row_split(t3)

    for r_i, (k, v, ev_row) in enumerate(t3_data):
        row = t3.rows[r_i]
        c0, c1 = row.cells[0], row.cells[1]
        c0.width, c1.width = t3_widths[0], t3_widths[1]

        p0 = c0.paragraphs[0]
        if ev_row:
            _add_bookmark(p0, ev_row["bookmark"], ev_row["bm_id"])
        r0 = p0.add_run(k)
        r0.bold = True
        r0.font.name = "Cambria"
        r0.font.size = Pt(9.5)
        _set_cell_background(c0, "F8FAFC")
        _set_cell_margins(c0, top=35, bottom=35, left=45, right=45)

        p1 = c1.paragraphs[0]
        fn = "Courier New" if ("SHA256" in k or "Merchant" in k) else "Cambria"
        render_text_with_hyperlinks(p1, v, font_name=fn, font_size=Pt(9.0), evidence_registry=ev_reg)
        _set_cell_margins(c1, top=35, bottom=35, left=45, right=45)

    doc.add_paragraph().paragraph_format.space_after = Pt(6)

    # Conditional Dedicated 11x2 APK Analysis Metadata Table(s)
    if apk_ev_entries:
        _render_apk_analysis_tables(doc, apk_ev_entries, timestamp_table_disp, ev_reg)

    # -------------------------------------------------------------
    # SECTION 2 (CONDITIONAL): TECHNICAL SIMILARITIES
    # -------------------------------------------------------------
    if has_sim:
        _render_technical_similarities_section(doc, sec_sim, target_domain, target_url, similar_sites, sim_rep, bm_entry=bm_sim)

    # -------------------------------------------------------------
    # SECTION 3 (OR 2): BRIEF DESCRIPTION OF THE CHANNEL
    # -------------------------------------------------------------
    _add_section_heading(doc, f"{sec_brief}. Brief description of the Channel", bookmark_name=bm_brief["bookmark"], bm_id=bm_brief["bm_id"])

    if is_telegram_origin or is_youtube_origin:
        p_sub_orig = doc.add_paragraph()
        p_sub_orig.paragraph_format.space_before = Pt(3)
        p_sub_orig.paragraph_format.space_after = Pt(2)
        r_so = p_sub_orig.add_run(f"{origin_type_str}: {target_domain}")
        r_so.bold = True
        r_so.underline = True
        r_so.font.name, r_so.font.size = "Cambria", Pt(10.5)
        p_o_txt = doc.add_paragraph(style='List Bullet')
        p_o_txt.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        render_text_with_hyperlinks(
            p_o_txt,
            f"The {target_domain} channel promotes an online betting platform through direct registration links, promotional recharge bonuses, and onboarding instructions pointing users to {promoted_target_url}.",
            font_name="Cambria",
            font_size=Pt(10.0),
            evidence_registry=ev_reg,
        )

    p_sub_web = doc.add_paragraph()
    p_sub_web.paragraph_format.space_before = Pt(3)
    p_sub_web.paragraph_format.space_after = Pt(2)
    r_sw = p_sub_web.add_run(f"Web Application: {promoted_game_name}")
    r_sw.bold = True
    r_sw.underline = True
    r_sw.font.name, r_sw.font.size = "Cambria", Pt(10.5)

    if is_target_unreachable:
        brief_web_bullets = [
            f"The {promoted_game_name} web application ({promoted_target_url}) was queried during this technical assessment, but live HTTP/HTTPS rendering was blocked/reset from the crawler environment (`chrome-error://chromewebdata/`).",
            "Re-testing over an unrestricted egress IP or VPN tunnel is required if full DOM, login, and cashier walkthrough capture is needed.",
        ]
    else:
        brief_web_bullets = [
            f"The {promoted_game_name} web application ({promoted_target_url}) requires user registration or authentication to access wagering services and member balance controls.",
            f"The platform hosts real-money betting offerings covering {' and '.join(offerings)}.",
        ]
        if upis or crypto_list or "UPI" in modes:
            brief_web_bullets.append(
                f"Dedicated Deposit and Withdrawal interfaces handle fiat/digital fund transfers"
                + (f" via UPI VPA ({upis[0]})" if upis else "")
                + (f" and cryptocurrency wallets ({crypto_list[0]})" if crypto_list else "")
                + (" requiring 12-digit UTR submission." if has_utr else ".")
            )
        if was:
            brief_web_bullets.append(f"Customer support and cashier coordination links route users to WhatsApp ({was[0]}).")

    for b in brief_web_bullets:
        pb = doc.add_paragraph(style='List Bullet')
        pb.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        pb.paragraph_format.space_after = Pt(2)
        render_text_with_hyperlinks(pb, b, font_name="Cambria", font_size=Pt(10.0), evidence_registry=ev_reg)

    if apk_ev_entries:
        p_sub_mob = doc.add_paragraph()
        p_sub_mob.paragraph_format.space_before = Pt(3)
        p_sub_mob.paragraph_format.space_after = Pt(2)
        r_sm = p_sub_mob.add_run(f"Mobile Application: {promoted_game_name}")
        r_sm.bold = True
        r_sm.underline = True
        r_sm.font.name, r_sm.font.size = "Cambria", Pt(10.5)
        for item in apk_ev_entries:
            pb = doc.add_paragraph(style='List Bullet')
            pb.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
            pb.paragraph_format.space_after = Pt(2)
            render_text_with_hyperlinks(
                pb,
                f"The platform distributes an Android APK ({item['apk'].get('package_name') or item['apk'].get('filename')}) via direct sideload download ({item['ev_entry']['evd_id']}), exposing identical casino/wagering and cashier flows on mobile.",
                font_name="Cambria",
                font_size=Pt(10.0),
                evidence_registry=ev_reg,
            )

    # -------------------------------------------------------------
    # SECTION 4 (OR 3): OBSERVATIONS BASED ON WEB APPLICATION
    # -------------------------------------------------------------
    _add_section_heading(doc, f"{sec_obs}. Observations based on web application", bookmark_name=bm_obs["bookmark"], bm_id=bm_obs["bm_id"])

    if is_telegram_origin or is_youtube_origin:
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
            f"The promoted service is identified as {promoted_game_name} within the web interface ({promoted_target_url}).",
        ]
        for pt in obs_origin_points:
            p_pt = doc.add_paragraph(style='List Bullet')
            p_pt.paragraph_format.space_before = Pt(1)
            p_pt.paragraph_format.space_after = Pt(2)
            render_text_with_hyperlinks(p_pt, pt, font_name="Cambria", font_size=Pt(10.0), evidence_registry=ev_reg)

    p_o2_lbl = doc.add_paragraph()
    p_o2_lbl.paragraph_format.space_before = Pt(6)
    p_o2_lbl.paragraph_format.space_after = Pt(3)
    r_o2_l = p_o2_lbl.add_run(f"Web Application ({promoted_game_name}):")
    r_o2_l.bold = True
    r_o2_l.font.name = "Cambria"
    r_o2_l.font.size = Pt(11)

    if is_target_unreachable:
        obs_web_points = [
            f"Automated navigation to {target_url} resulted in `net::ERR_CONNECTION_RESET` (`chrome-error://chromewebdata/`), and unencrypted HTTP requests returned an HTTP 403 block page.",
            "Because the origin did not serve page HTML or JavaScript bundles on this network, automated authentication, deposit cashier probing, and APK harvesting recorded zero interactive artifacts.",
        ]
    else:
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
        p_pt.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        p_pt.paragraph_format.space_before = Pt(1)
        p_pt.paragraph_format.space_after = Pt(2)
        render_text_with_hyperlinks(p_pt, pt, font_name="Cambria", font_size=Pt(10.0), evidence_registry=ev_reg)

    # -------------------------------------------------------------
    # CASHIER & PAYMENT ACCOUNT DETAILS (SUB-SECTION WITHIN OBSERVATIONS)
    # -------------------------------------------------------------
    if has_cashier_intel:
        h3_2 = doc.add_paragraph()
        h3_2.paragraph_format.space_before = Pt(8)
        h3_2.paragraph_format.space_after = Pt(4)
        r_h3_2 = h3_2.add_run(f"{sec_obs}.1 Cashier & Payment Account Details")
        r_h3_2.bold = True
        r_h3_2.font.size = Pt(11.5)
        r_h3_2.font.name = "Cambria"
        r_h3_2.font.color.rgb = RGBColor(54, 96, 145)

        p_mule_desc = doc.add_paragraph()
        p_mule_desc.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        p_mule_desc.paragraph_format.space_after = Pt(8)
        r_mule_lead = p_mule_desc.add_run(
            f"Technical inspection and payment session monitoring identified payment channels and accounts used on {target_domain}. "
            f"The platform accepts user deposits through payment accounts, UPI IDs, and direct bank transfers. "
            f"Users are guided to send money directly to third-party accounts and share their payment reference (UTR) "
            f"number for deposit verification."
        )
        r_mule_lead.font.name = "Cambria"
        r_mule_lead.font.size = Pt(10)

        # 2-Column Table of Forensic Financial Parameters
        mule_params = []
        if upis:
            mule_params.append(("Primary Payment Method", "Unified Payments Interface (UPI) / Direct Transfer"))
            mule_params.append(("Identified UPI ID(s)", ", ".join(upis)))
        elif crypto_list:
            mule_params.append(("Primary Payment Method", "Cryptocurrency Asset Transfer"))
            mule_params.append(("Destination Crypto Wallet(s)", ", ".join(crypto_list)))
        else:
            mule_params.append(("Primary Payment Method", ", ".join(modes) if modes else "Online Payment Interface"))

        if mule.get("account_holder_name") and mule["account_holder_name"] != "N/A":
            mule_params.append(("Account Holder / Payee Name", mule["account_holder_name"]))

        vpa_handles = [u.split("@")[-1].lower() for u in upis if "@" in u]
        bank_derived = "N/A"
        if "oky" in vpa_handles:
            bank_derived = "Yes Bank / Axis Bank (Google Pay handle '@oky')"
        elif "okaxis" in vpa_handles or "axis" in vpa_handles:
            bank_derived = "Axis Bank"
        elif "ybl" in vpa_handles or "ibl" in vpa_handles:
            bank_derived = "Yes Bank (PhonePe)"
        elif "paytm" in vpa_handles:
            bank_derived = "Paytm Payments Bank"
        elif mule.get("bank_name") and mule["bank_name"] != "N/A":
            bank_derived = mule["bank_name"]

        if bank_derived != "N/A":
            mule_params.append(("Bank / Payment Partner", bank_derived))

        slabs = mule.get("deposit_slabs", [])
        min_dep = mule.get("min_deposit")
        if slabs:
            min_dep_disp = str(min_dep) if min_dep and str(min_dep).strip() not in ("N/A", "None", "") else "N/A"
            mule_params.append(("Deposit Limits / Amounts", f"Minimum Entry: {min_dep_disp} | Detected Amounts: {', '.join(slabs)}"))
        elif min_dep and str(min_dep).strip() not in ("N/A", "None", ""):
            mule_params.append(("Minimum Deposit Amount", str(min_dep)))

        if has_utr:
            mule_params.append(("Deposit Verification", "Submission of 12-digit UTR reference or payment receipt"))

        if was and was[0]:
            mule_params.append(("Direct WhatsApp Support", str(was[0])))

        if apk_data.get("apk_discovered") and apk_data.get("apks") and apk_data["apks"][0].get("url"):
            mule_params.append(("Mobile App Download (APK)", str(apk_data["apks"][0]["url"])))

        t_mule = doc.add_table(rows=len(mule_params) + 1, cols=2)
        t_mule.alignment = WD_TABLE_ALIGNMENT.CENTER
        _prevent_row_split(t_mule)
        _set_table_grid_borders(t_mule, "000000", sz="4")

        mule_headers = ["Payment Parameter", "Detected Details"]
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
            r_qh = p_qr_hdr.add_run("Payment QR Code Details:")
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
    # USER NAVIGATION FLOW DIAGRAM CARD (3x1 Boxed Card in Section 4)
    # -------------------------------------------------------------
    if INCLUDE_WORKFLOW_DIAGRAM_IN_DOCX:
        h_wf = doc.add_paragraph()
        h_wf.paragraph_format.space_before = Pt(10)
        h_wf.paragraph_format.space_after = Pt(4)
        h_wf.paragraph_format.keep_with_next = True
        if ev_flow:
            _add_bookmark(h_wf, ev_flow["bookmark"], ev_flow["bm_id"])
        r_hwf = h_wf.add_run(f"{sec_obs}.2 Technical Architecture & User Navigation Flow")
        r_hwf.bold = True
        r_hwf.font.size = Pt(11.5)
        r_hwf.font.name = "Cambria"
        r_hwf.font.color.rgb = RGBColor(54, 96, 145)

        spec_path = os.path.join(output_dir, "workflow_spec.json")
        custom_spec = None
        if os.path.exists(spec_path):
            try:
                with open(spec_path, "r", encoding="utf-8") as f:
                    custom_spec = json.load(f)
            except Exception:
                pass

        task_id_int = None
        try:
            task_id_int = int(task_id or case_meta.get("task_id") or 0)
        except Exception:
            pass

        wf_img_path = os.path.join(output_dir, "workflow_diagram.png")
        try:
            if custom_spec and custom_spec.get("root_nodes") and custom_spec.get("pillars"):
                if not os.path.exists(wf_img_path) or os.path.getsize(wf_img_path) == 0:
                    generate_workflow_diagram(
                        domain=custom_spec.get("domain") or red_dom or target_domain,
                        url=custom_spec.get("url") or target_url,
                        app_type=origin_type_str,
                        archetype_label=custom_spec.get("archetype_label"),
                        root_nodes=custom_spec.get("root_nodes"),
                        pillars=custom_spec.get("pillars"),
                        output_path=wf_img_path,
                    )
            elif not os.path.exists(wf_img_path) or os.path.getsize(wf_img_path) == 0:
                if task_id_int:
                    try:
                        from crawler_engine.forensic_intel import extract_site_workflow_archetype
                        from engine.workflow_diagram_generator import generate_drawio_xml
                        arch_prof = extract_site_workflow_archetype(task_id_int)
                        generate_workflow_diagram(
                            domain=arch_prof["domain"],
                            url=arch_prof["url"],
                            app_type=origin_type_str,
                            archetype_label=arch_prof["archetype_label"],
                            root_nodes=arch_prof["root_nodes"],
                            pillars=arch_prof["pillars"],
                            output_path=wf_img_path,
                        )
                        generate_drawio_xml(
                            domain=arch_prof["domain"],
                            archetype_label=arch_prof["archetype_label"],
                            root_nodes=arch_prof["root_nodes"],
                            pillars=arch_prof["pillars"],
                            output_path=os.path.join(output_dir, "workflow_diagram.drawio"),
                        )
                    except Exception as ex_arch:
                        logging.warning(f"Archetype diagram generation fallback: {ex_arch}")
                        slabs_disp = ", ".join(mule.get("deposit_slabs", [])) if mule.get("deposit_slabs") else ""
                        if not slabs_disp and mule.get("min_deposit"):
                            slabs_disp = f"Min: Rs. {mule['min_deposit']}"
                        merchant_str = mule.get("account_holder_name") or (upis[0] if upis else None)
                        generate_workflow_diagram(
                            domain=red_dom or target_domain,
                            url=target_url,
                            app_type=origin_type_str,
                            detected_games=detected_casinos if detected_casinos else None,
                            sports_categories=detected_sports if detected_sports else None,
                            payment_methods=modes if modes else None,
                            merchant_details=merchant_str,
                            deposit_limits=slabs_disp if slabs_disp else None,
                            output_path=wf_img_path,
                        )
                else:
                    slabs_disp = ", ".join(mule.get("deposit_slabs", [])) if mule.get("deposit_slabs") else ""
                    if not slabs_disp and mule.get("min_deposit"):
                        slabs_disp = f"Min: Rs. {mule['min_deposit']}"
                    merchant_str = mule.get("account_holder_name") or (upis[0] if upis else None)
                    generate_workflow_diagram(
                        domain=red_dom or target_domain,
                        url=target_url,
                        app_type=origin_type_str,
                        detected_games=detected_casinos if detected_casinos else None,
                        sports_categories=detected_sports if detected_sports else None,
                        payment_methods=modes if modes else None,
                        merchant_details=merchant_str,
                        deposit_limits=slabs_disp if slabs_disp else None,
                        output_path=wf_img_path,
                    )
        except Exception as e_wf:
            logging.warning(f"Workflow diagram generation warning: {e_wf}")

        if os.path.exists(wf_img_path):
            ftbl = doc.add_table(rows=3, cols=1)
            ftbl.alignment = WD_TABLE_ALIGNMENT.CENTER
            _set_table_grid_borders(ftbl, "000000", sz="6")
            _prevent_row_split(ftbl)

            c_r0 = ftbl.rows[0].cells[0]
            c_r0.width = Inches(6.35)
            r0_run = c_r0.paragraphs[0].add_run(
                f"User Navigation Flow Diagram of {promoted_game_name} ({target_domain})"
                + (f" [{ev_flow['evd_id']}]" if ev_flow else "")
            )
            r0_run.bold = True
            r0_run.font.name, r0_run.font.size = "Cambria", Pt(10.0)
            _set_cell_background(c_r0, "F8FAFC")
            _set_cell_margins(c_r0, top=40, bottom=40, left=60, right=60)

            c_r1 = ftbl.rows[1].cells[0]
            c_r1.width = Inches(6.35)
            _populate_boxed_media_cell(c_r1, wf_img_path, width_in=6.1, portrait_height_in=4.5)
            _set_cell_margins(c_r1, top=45, bottom=45, left=45, right=45)
            for p_k in c_r0.paragraphs + c_r1.paragraphs:
                p_k.paragraph_format.keep_with_next = True

            c_r2 = ftbl.rows[2].cells[0]
            c_r2.width = Inches(6.35)
            p_fts = c_r2.paragraphs[0]
            p_fts.alignment = WD_ALIGN_PARAGRAPH.RIGHT
            rl = p_fts.add_run("Time Stamp: ")
            rl.bold = True
            rl.font.name, rl.font.size = "Cambria", Pt(9.5)
            rv = p_fts.add_run(timestamp_table_disp)
            rv.font.name, rv.font.size = "Cambria", Pt(9.5)
            _set_cell_margins(c_r2, top=30, bottom=30, left=60, right=60)

            doc.add_paragraph().paragraph_format.space_after = Pt(10)


    # -------------------------------------------------------------
    # SECTION 5 (OR 4): USERBASE DETAILS (SIMILARWEB 12-PARAM MATRIX)
    # -------------------------------------------------------------
    _render_userbase_details_section(
        doc,
        sec_userbase,
        target_domain=target_domain,
        ub_data=ub_data,
        ub_charts=ub_charts,
        ev_entry=ev_ub,
        bm_entry=bm_userbase,
        ts_disp=timestamp_table_disp,
    )

    # -------------------------------------------------------------
    # SECTION 6 (OR 5): SCREENSHOTS (3x1 Boxed Cards + 3x2 Portrait Pairs)
    # -------------------------------------------------------------
    doc.add_page_break()
    _add_section_heading(doc, f"{sec_shots}. Screenshots", bookmark_name=bm_shots["bookmark"], bm_id=bm_shots["bm_id"])

    if prepared_ui_cards:
        idx_card = 0
        while idx_card < len(prepared_ui_cards):
            cur = prepared_ui_cards[idx_card]
            nxt = prepared_ui_cards[idx_card + 1] if (idx_card + 1) < len(prepared_ui_cards) else None
            if cur["is_portrait"] and nxt and nxt["is_portrait"]:
                _render_screenshot_card_3x2_pair(doc, cur, nxt)
                idx_card += 2
            else:
                _render_screenshot_card_3x1(
                    doc,
                    cur["ss_num"],
                    cur["ev_entry"],
                    cur["caption"],
                    cur["proof_path"],
                    cur["ts_str"],
                )
                idx_card += 1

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
    # SECTION 6 (CONDITIONAL): NETWORK ANALYSIS (API ENDPOINT | RESPONSE)
    # -------------------------------------------------------------
    if has_net:
        doc.add_page_break()
        _render_network_analysis_section(doc, sec_net, net_eps, prepared_api_cards, bm_entry=bm_net)

    # -------------------------------------------------------------
    # ANNEXURE - I: EVIDENCE INDEX ANNEXURE (7 Columns + Legend)
    # -------------------------------------------------------------
    _render_evidence_index_annexure(doc, sec_idx, ev_reg, bm_entry=bm_ann1)

    # -------------------------------------------------------------
    # ANNEXURE - II: EMERGENCY BLOCKING INVENTORY TABLE (9 Columns)
    # -------------------------------------------------------------
    doc.add_page_break()
    _add_section_heading(
        doc,
        "Annexure - II",
        bookmark_name=bm_ann2["bookmark"],
        bm_id=bm_ann2["bm_id"],
        size=Pt(14),
        color=RGBColor(26, 26, 26),
        space_before=Pt(14),
        space_after=Pt(8),
        center=True,
    )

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
        "game_status": target_status_str,
        "platform_type": f"{promoted_game_name}\n(Website)",
        "platform_link": target_url,
        "platform_status": target_status_str,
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
                discovered_socials.append((f"Related Website ({sim.get('tier', '').replace('_', ' ').title()})", f"https://{s_dom}"))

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
    # ANNEXURE - III (CONDITIONAL): SIMILARITY PARAMETER MATRIX
    # -------------------------------------------------------------
    if has_sim:
        _render_similarity_matrix_annexure(doc, target_domain, similar_sites, bm_entry=bm_ann3)

    # Save Document
    doc.save(out_path)

    # Convert to PDF automatically via LibreOffice using resolved output directory
    try:
        import subprocess
        import tempfile
        abs_out_dir = str(Path(output_dir).resolve())
        with tempfile.TemporaryDirectory() as lo_tmp:
            profile_flag = f"-env:UserInstallation=file://{lo_tmp}/lo_profile"
            subprocess.run(
                ["libreoffice", "--headless", profile_flag, "--convert-to", "pdf", "--outdir", abs_out_dir, str(Path(out_path).resolve())],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=45,
                check=False,
            )
    except Exception:
        pass

    return out_path


def _decode_pdf_contents(body: bytes) -> str:
    """Decodes a PDF /Contents hex UTF-16BE string or parenthesized literal."""
    m_hex = re.search(rb'/Contents\s*<([0-9A-Fa-f]+)>', body)
    if m_hex:
        try:
            raw_b = bytes.fromhex(m_hex.group(1).decode('ascii'))
            if raw_b.startswith(b'\xfe\xff'):
                return raw_b[2:].decode('utf-16-be', errors='ignore').strip()
            return raw_b.decode('utf-8', errors='ignore').strip()
        except Exception:
            pass
    m_lit = re.search(rb'/Contents\s*\(([^)]*)\)', body)
    if m_lit:
        return m_lit.group(1).decode('latin1', errors='ignore').strip()
    return ""


def _extract_pdf_page_links(pdf_path: Path, sections: list) -> dict:
    """
    Extracts pixel-exact /Link annotation bounding boxes, internal /Dest target pages,
    and external /URI links from the LibreOffice-rendered PDF for interactive UI overlays.
    Returns {page_num_1_based: [link_dict, ...]}.
    """
    if not pdf_path.exists():
        return {}
    try:
        raw = pdf_path.read_bytes()
    except Exception:
        return {}

    objs = {}
    for m in re.finditer(rb'(\d+)\s+0\s+obj\b(.*?)\bendobj\b', raw, re.S):
        objs[int(m.group(1))] = m.group(2)

    # Locate root /Pages catalog or root /Pages node
    pages_root = None
    cat_m = re.search(rb'/Type\s*/Catalog\b.*?/Pages\s+(\d+)\s+0\s+R', raw, re.S)
    if cat_m:
        pages_root = int(cat_m.group(1))
    else:
        for oid, body in objs.items():
            if re.search(rb'/Type\s*/Pages\b', body) and not re.search(rb'/Parent\b', body):
                pages_root = oid
                break

    ordered_pages = []

    def _collect_pages(node_id: int, inherited_mb=None):
        body = objs.get(node_id, b"")
        mb_m = re.search(rb'/MediaBox\s*\[\s*([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\s*\]', body)
        mb = [float(mb_m.group(i)) for i in range(1, 5)] if mb_m else inherited_mb
        if re.search(rb'/Type\s*/Pages\b', body):
            kids_m = re.search(rb'/Kids\s*\[([^\]]+)\]', body)
            if kids_m:
                for kid in re.findall(rb'(\d+)\s+0\s+R', kids_m.group(1)):
                    _collect_pages(int(kid), mb)
        elif re.search(rb'/Type\s*/Page\b(?!s)', body):
            ordered_pages.append((node_id, body, mb or [0.0, 0.0, 595.3, 841.9]))

    if pages_root is not None:
        _collect_pages(pages_root)
    else:
        for oid, body in sorted(objs.items()):
            if re.search(rb'/Type\s*/Page\b(?!s)', body):
                mb_m = re.search(rb'/MediaBox\s*\[\s*([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\s*\]', body)
                mb = [float(mb_m.group(i)) for i in range(1, 5)] if mb_m else [0.0, 0.0, 595.3, 841.9]
                ordered_pages.append((oid, body, mb))

    oid_to_page = {oid: idx + 1 for idx, (oid, _, _) in enumerate(ordered_pages)}
    sec_starts = sorted((int(s.get("page", 1)), str(s.get("name", ""))) for s in (sections or []))

    def _section_for_page(p_num: int) -> str:
        cur = f"Page {p_num}"
        for sp, sname in sec_starts:
            if sp == p_num:
                return sname
            if sp < p_num:
                cur = sname
            else:
                break
        return cur

    page_links = {}
    for p_idx, (_, p_body, mb) in enumerate(ordered_pages):
        p_num = p_idx + 1
        mx0, my0, mx1, my1 = mb
        pw, ph = max(1.0, mx1 - mx0), max(1.0, my1 - my0)
        annots_m = re.search(rb'/Annots\s*\[([^\]]+)\]', p_body)
        if not annots_m:
            continue

        links_out = []
        for ref in re.findall(rb'(\d+)\s+0\s+R', annots_m.group(1)):
            abody = objs.get(int(ref), b"")
            if not re.search(rb'/Subtype\s*/Link\b', abody):
                continue
            rect_m = re.search(rb'/Rect\s*\[\s*([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\s*\]', abody)
            if not rect_m:
                continue
            x0, y0, x1, y1 = [float(rect_m.group(i)) for i in range(1, 5)]
            if x1 <= x0 or y1 <= y0:
                continue

            left_pct = round(max(0.0, min(100.0, (x0 - mx0) / pw * 100.0)), 3)
            top_pct = round(max(0.0, min(100.0, (my1 - y1) / ph * 100.0)), 3)
            width_pct = round(max(0.4, min(100.0 - left_pct, (x1 - x0) / pw * 100.0)), 3)
            height_pct = round(max(0.6, min(100.0 - top_pct, (y1 - y0) / ph * 100.0)), 3)

            label = _decode_pdf_contents(abody)
            uri_m = re.search(rb'/URI\s*\(([^)]+)\)', abody)
            dest_m = re.search(rb'/Dest\s*\[\s*(\d+)\s+0\s+R', abody)

            if dest_m:
                target_page = oid_to_page.get(int(dest_m.group(1)))
                if target_page:
                    sec_name = _section_for_page(target_page)
                    links_out.append({
                        "kind": "internal",
                        "target_page": target_page,
                        "target_section": sec_name,
                        "label": label or sec_name,
                        "tooltip": f"Jump to Page {target_page} ({sec_name})",
                        "left_pct": left_pct,
                        "top_pct": top_pct,
                        "width_pct": width_pct,
                        "height_pct": height_pct,
                    })
            elif uri_m:
                raw_uri = uri_m.group(1).decode('latin1', errors='ignore').strip()
                links_out.append({
                    "kind": "external",
                    "url": raw_uri,
                    "label": label or raw_uri,
                    "tooltip": f"Open {raw_uri}",
                    "left_pct": left_pct,
                    "top_pct": top_pct,
                    "width_pct": width_pct,
                    "height_pct": height_pct,
                })

        if links_out:
            page_links[p_num] = links_out
    return page_links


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

    # 2. Check if pages & manifest exist and are fresh (and contain interactive link hotspots)
    if not force_rebuild and manifest_file.exists() and pages_dir.exists():
        existing_pages = sorted(pages_dir.glob("page-*.png"))
        if existing_pages and manifest_file.stat().st_mtime >= pdf_file.stat().st_mtime:
            try:
                with open(manifest_file, "r", encoding="utf-8") as mf:
                    cached = json.load(mf)
                cached_pages = cached.get("pages") or []
                if cached_pages and "links" in cached_pages[0]:
                    return cached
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
            if "Technical Similarities" not in seen and re.search(r'Technical\s+Similarities', txt, re.IGNORECASE):
                sections.append({"name": "2. Technical Similarities", "page": p})
                seen.add("Technical Similarities")
            if "Brief Description" not in seen and re.search(r'Brief\s+description\s+of\s+the\s+Channel', txt, re.IGNORECASE):
                sections.append({"name": "Brief Description", "page": p})
                seen.add("Brief Description")
            if "Observations" not in seen and re.search(r'Observations\s+based\s+on\s+web', txt, re.IGNORECASE):
                sections.append({"name": "Observations & Flow Diagram", "page": p})
                seen.add("Observations")
            if "Userbase Details" not in seen and re.search(r'\b\d+\.\s*Userbase\s+Details\b', txt, re.IGNORECASE):
                sections.append({"name": "Userbase Details", "page": p})
                seen.add("Userbase Details")
            if "Screenshots" not in seen and re.search(r'\b\d+\.\s*Screenshots\b', txt, re.IGNORECASE):
                sections.append({"name": "Screenshots", "page": p})
                seen.add("Screenshots")
            if "Network Analysis" not in seen and re.search(r'\b\d+\.\s*Network\s+Analysis\b', txt, re.IGNORECASE):
                sections.append({"name": "Network Analysis", "page": p})
                seen.add("Network Analysis")
            if "Evidence Index" not in seen and re.search(r'Evidence\s+Index\s+Annexure', txt, re.IGNORECASE):
                sections.append({"name": "Annexure I (Evidence Index)", "page": p})
                seen.add("Evidence Index")
            if "Annexure - II" not in seen and re.search(r'^\s*Annexure\s*-\s*II\b', txt, re.IGNORECASE | re.MULTILINE):
                sections.append({"name": "Annexure II (Emergency Blocking)", "page": p})
                seen.add("Annexure - II")
            if "Annexure - III" not in seen and re.search(r'^\s*Annexure\s*-\s*III\b', txt, re.IGNORECASE | re.MULTILINE):
                sections.append({"name": "Annexure III (Similarity Matrix)", "page": p})
                seen.add("Annexure - III")
        except Exception:
            pass

    page_links = _extract_pdf_page_links(pdf_file.resolve(), sections)

    now_ts = int(time.time())
    manifest = {
        "task_id": str(task_id),
        "total_pages": total_pages,
        "pdf_filename": "court_evidence_report.pdf",
        "docx_filename": "evidence_report.docx",
        "updated_at": now_ts,
        "pages": [
            {
                "page_number": idx + 1,
                "filename": f.name,
                "url": f"/api/tasks/{task_id}/report/docx-page/{idx + 1}?v={int(f.stat().st_mtime)}",
                "title": f"Page {idx + 1}",
                "links": page_links.get(idx + 1, []),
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
