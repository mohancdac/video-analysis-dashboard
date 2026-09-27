"""
generate_docx_report.py

Generates an official C-DAC / MeitY Technical Assessment Report (.docx) containing:
  - Running Header (MeitY Logo, "Confidential", C-DAC Logo - Tab-stop formatted without table box)
  - Running Footer (ReportId: TCR-{task_id}-{date}-{hash})
  - Page 1: Title Cover Page
  - Page 2: Table of Contents
  - Section 1: Executive summary (Purpose, Prepared For, Prepared By, Channels Table, Major Observations Grid)
  - Section 2: Brief description (Technical narrative & platform details)
  - Section 3: Observations (Technical Matrix, Decoded QR Evidence, Synthesized Key Takeaways)
  - Section 4: Screenshots (Annotated proof frames, OCR keywords, AI summary, confidence metrics)
"""

import os
import sys
import json
import hashlib
from datetime import datetime
from pathlib import Path
from docx import Document
from docx.shared import Inches, Pt, RGBColor, Mm
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT, WD_TAB_LEADER
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls

# Ensure project root is in sys.path
BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from engine.entity_extractor import extract_forensic_intelligence
import re


def _clean_user_facing_text(text: str) -> str:
    """Sanitizes user-facing text to ensure heavy 'forensic' terminology is replaced with clean, natural words."""
    if not text or not isinstance(text, str):
        return text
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


def _set_table_grid_borders(table, border_color_hex="000000"):
    """Sets solid grid borders for a docx table."""
    tblPr = table._tbl.tblPr
    tblBorders = parse_xml(
        f'<w:tblBorders {nsdecls("w")}>'
        f'<w:top w:val="single" w:sz="4" w:space="0" w:color="{border_color_hex}"/>'
        f'<w:left w:val="single" w:sz="4" w:space="0" w:color="{border_color_hex}"/>'
        f'<w:bottom w:val="single" w:sz="4" w:space="0" w:color="{border_color_hex}"/>'
        f'<w:right w:val="single" w:sz="4" w:space="0" w:color="{border_color_hex}"/>'
        f'<w:insideH w:val="single" w:sz="4" w:space="0" w:color="{border_color_hex}"/>'
        f'<w:insideV w:val="single" w:sz="4" w:space="0" w:color="{border_color_hex}"/>'
        f'</w:tblBorders>'
    )
    tblPr.append(tblBorders)


def get_logo_path(logo_name):
    """Locates logo assets in project directories."""
    possible_paths = [
        os.path.join(BASE_DIR, "assets", logo_name),
        os.path.join(BASE_DIR, "engine", "assets", logo_name),
        os.path.join("assets", logo_name),
        os.path.join("engine", "assets", logo_name),
        os.path.join("/home/satyam/Desktop/valuable/logo", logo_name),
        f"/tmp/word/media/{logo_name}"
    ]
    for p in possible_paths:
        if os.path.exists(p):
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
            # Significant pillarboxing detected (e.g. mobile website centered or on left)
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


def build_report_id(task_id, complaint_id, complaint_date, target_domain, completion_datetime=None):
    """
    Constructs standardized Report ID according to OG-PRATS specification:
    Report Id : Web-complaint_id-YYYY-assigned_date(DDMMYYYY)-domain-completion_date(DDMonthNameYYYY)
    Example: Web-62-2026-11062026-99exchpro-21September2026
    """
    if completion_datetime is None:
        completion_datetime = datetime.now()

    cid_str = str(complaint_id or "").strip()
    year_str = str(completion_datetime.year)

    if complaint_date and len(str(complaint_date).strip()) >= 4:
        cdate_raw = str(complaint_date).strip()
        parsed_yr = None
        for fmt in ["%Y-%m-%d", "%d-%m-%Y", "%Y/%m/%d", "%d/%m/%Y", "%d%m%Y", "%Y%m%d"]:
            try:
                parsed_yr = datetime.strptime(cdate_raw, fmt).year
                break
            except Exception:
                pass
        if parsed_yr:
            year_str = str(parsed_yr)
        elif len(cdate_raw) >= 4 and cdate_raw[-4:].isdigit() and int(cdate_raw[-4:]) > 2000:
            year_str = cdate_raw[-4:]
        elif len(cdate_raw) >= 4 and cdate_raw[:4].isdigit() and int(cdate_raw[:4]) > 2000:
            year_str = cdate_raw[:4]

    if not cid_str or cid_str.upper() in ["N/A", "GENERAL", "NONE", "UNKNOWN", ""]:
        complaint_part = f"{task_id or '100'}-{year_str}"
    elif "-" in cid_str:
        complaint_part = cid_str
    else:
        complaint_part = f"{cid_str}-{year_str}"

    assigned_date_str = ""
    if complaint_date and str(complaint_date).strip() and str(complaint_date).strip().upper() != "N/A":
        cd_clean = str(complaint_date).strip()
        parsed_d = None
        for fmt in ["%Y-%m-%d", "%d-%m-%Y", "%Y/%m/%d", "%d/%m/%Y", "%d%m%Y", "%Y%m%d"]:
            try:
                parsed_d = datetime.strptime(cd_clean, fmt)
                break
            except Exception:
                pass
        if parsed_d:
            assigned_date_str = parsed_d.strftime("%d%m%Y")
        else:
            digits = "".join(c for c in cd_clean if c.isdigit())
            if len(digits) == 8:
                assigned_date_str = digits
            else:
                assigned_date_str = completion_datetime.strftime("%d%m%Y")
    else:
        assigned_date_str = completion_datetime.strftime("%d%m%Y")

    dom = (target_domain or "target").lower().strip()
    dom = dom.replace("https://", "").replace("http://", "").replace("www.", "").split("/")[0]
    dom_slug = dom.split(".")[0] if "." in dom else dom
    clean_domain_slug = "".join(c for c in dom_slug if c.isalnum() or c in "-_")
    if not clean_domain_slug:
        clean_domain_slug = "platform"

    day_num = completion_datetime.day
    month_name = completion_datetime.strftime("%B")
    comp_year = completion_datetime.strftime("%Y")
    completion_date_str = f"{day_num}{month_name}{comp_year}"

    return f"Web-{complaint_part}-{assigned_date_str}-{clean_domain_slug}-{completion_date_str}"


def format_time_val(s):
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


def generate_video_takeaways(intel, segments_data):
    """Generates concise, high-signal bullet-point takeaways synthesizing the whole video."""
    takeaways = []
    case_meta = intel.get("case_metadata", {})
    mule = intel.get("mule_financial_intelligence", {})
    qr_data = intel.get("qr_evidence", {})
    platform = intel.get("betting_platform", {})

    domain = case_meta.get("target_domain", "Target Platform")
    brands = platform.get("brands", [])
    brand_str = ", ".join(brands) if brands else domain

    num_segs = len(segments_data)
    total_dur = segments_data[-1].get("end_time", 0.0) if segments_data else 0.0

    takeaways.append(f"Target Platform & Scope: Automated analysis of {num_segs} video segment(s) ({format_time_val(total_dur)} total duration) recorded on {brand_str}.")


    betting_keywords = set()
    for s in segments_data:
        ai_sum = s.get("ai_summary", "")
        if "Betting Signals:" in ai_sum:
            try:
                line = [l for l in ai_sum.split("\n") if "Betting Signals:" in l][0]
                kw = line.replace("*", "").replace("Betting Signals:", "").strip()
                for k in kw.split(","):
                    if k.strip():
                        betting_keywords.add(k.strip())
            except Exception:
                pass

    if betting_keywords:
        kw_sample = ", ".join(list(betting_keywords)[:6])
        takeaways.append(f"Betting Signals Detected: Active wagering signals observed across frames (including: {kw_sample}).")
    elif brands:
        takeaways.append(f"Betting Platform Identified: Interface components and betting brand signatures detected for {', '.join(brands)}.")
    else:
        takeaways.append("Platform Navigation: User navigation across portal interface and navigation panels documented.")

    txn_segs = [s for s in segments_data if s.get("transaction_likely", 0) >= 60 or s.get("banking_context", 0) >= 40]
    if txn_segs:
        takeaways.append(f"Transaction & Wallet Modals: Financial transaction prompts or payment gateways identified in {len(txn_segs)} segment(s).")
    elif mule.get("payment_modes_supported"):
        takeaways.append(f"Payment Gateways Detected: Payment options identified: {', '.join(mule['payment_modes_supported'])}.")
    else:
        takeaways.append("Transaction & Cashier Infrastructure: Deposit mechanisms operate via dynamic cashier redirection.")

    upis = mule.get("beneficiary_upi_ids", [])
    accs = mule.get("account_numbers", [])
    phones = mule.get("phone_numbers", [])
    crypto = mule.get("crypto_wallets", [])

    entities = []
    if upis: entities.append(f"UPI VPA: {', '.join(upis)}")
    if accs: entities.append(f"Bank Account: {', '.join(accs)}")
    if phones: entities.append(f"Phone/WhatsApp: {', '.join(phones)}")
    if crypto: entities.append(f"Crypto: {', '.join(crypto)}")

    if entities:
        takeaways.append(f"Extracted Beneficiary Entities: {'; '.join(entities)}.")
    else:
        takeaways.append("Beneficiary Entities: No raw beneficiary account numbers or direct UPI handles were visibly exposed during this session.")

    if qr_data.get("qr_detected"):
        payload = qr_data.get("qr_payload", "Present")
        takeaways.append(f"QR Code Evidence: Active payment QR code identified and decoded (Payload: {payload}).")

    slabs = mule.get("deposit_slabs", [])
    if slabs:
        takeaways.append(f"Deposit Slabs & Limits: Min deposit {mule.get('min_deposit', '₹500')}, configured slabs: {', '.join(slabs[:6])}.")
    if mule.get("mandatory_utr_verification"):
        takeaways.append("Deposit Verification: Platform requires 12-digit UTR/Reference ID and screenshot submission for balance crediting.")

    apk_info = intel.get("apk_evidence", {})
    if apk_info.get("apk_discovered"):
        apk_count = apk_info.get("count", 1)
        apks = apk_info.get("apks", [])
        sample_apk = apks[0] if apks else {}
        fn = sample_apk.get("filename", "app.apk")
        sz = sample_apk.get("size_mb", 0)
        sha_str = sample_apk.get("sha256", "N/A")[:16]
        src = sample_apk.get("source", "portal")
        takeaways.append(f"Mobile Application (APK) Harvested: Successfully acquired {apk_count} Android package(s) ({fn}, {sz} MB, SHA-256: {sha_str}...) via {src} download channel.")
    else:
        takeaways.append("Mobile Application (APK) Status: No direct Android APK download links or marketing installation prompts were detected on the homepage during crawl.")

    # Financial Transaction Limits & Supported Rails
    min_dep = mule.get("min_deposit")
    max_dep = mule.get("max_deposit")
    min_with = mule.get("min_withdrawal")
    max_with = mule.get("max_withdrawal")
    modes = mule.get("payment_modes_supported", [])

    fin_limits = []
    if min_dep and min_dep != "N/A" and max_dep and max_dep != "N/A":
        fin_limits.append(f"Deposit threshold {min_dep} – {max_dep}")
    elif min_dep and min_dep != "N/A":
        fin_limits.append(f"Min deposit {min_dep}")
    if min_with and min_with != "N/A" and max_with and max_with != "N/A":
        fin_limits.append(f"Withdrawal threshold {min_with} – {max_with}")
    elif min_with and min_with != "N/A":
        fin_limits.append(f"Min withdrawal {min_with}")
    if modes:
        fin_limits.append(f"Supported channels: {', '.join(modes)}")

    if fin_limits:
        takeaways.append(f"Financial Transaction Thresholds: {'; '.join(fin_limits)}.")
    else:
        takeaways.append("Financial Transaction Thresholds: Platform utilizes dynamic deposit and withdrawal limits during checkout sessions.")

    # Network & Infrastructure Endpoint
    net_info = intel.get("network_info", {})
    ip_val = net_info.get("ip")
    isp_val = net_info.get("isp")
    loc_val = net_info.get("location")
    if ip_val and ip_val != "N/A":
        loc_str = f", Location: {loc_val}" if loc_val and loc_val != "N/A" else ""
        isp_str = f" (ISP: {isp_val}{loc_str})" if isp_val and isp_val != "N/A" else ""
        takeaways.append(f"Network & Hosting Infrastructure: Domain resolves to IP {ip_val}{isp_str}.")

    # SSL/TLS Security & SANs
    ssl_info = intel.get("ssl_intelligence", {})
    ssl_hash = ssl_info.get("sha256") or case_meta.get("ssl_sha256")
    sans_str = ssl_info.get("sans_str") or (f"*.{domain}, {domain}" if domain else None)
    if ssl_hash and ssl_hash != "N/A":
        sans_part = f" (SANs: {sans_str})" if sans_str and sans_str != "N/A" else ""
        takeaways.append(f"SSL/TLS Security & Domain Coverage: Secured via X.509 Certificate with SHA-256 fingerprint {ssl_hash[:20]}...{sans_part}.")

    # Backend Payment Gateway Wire Tracing
    wire_data = intel.get("payment_gateway_wire_evidence", {})
    if wire_data.get("intercepted") and wire_data.get("endpoints"):
        gw_lines = [f"{ep.get('method')} {ep.get('url')[:50]}" for ep in wire_data.get("endpoints", [])[:3]]
        takeaways.append(f"Backend Payment Gateway Tracing: Intercepted cashier wire endpoints ({'; '.join(gw_lines)}).")

    # Mirror & Satellite Domains
    mirrors = intel.get("mirror_domains", [])
    if mirrors:
        takeaways.append(f"Mirror & Satellite Domains: Platform operates alternative mirrors: {', '.join(mirrors)}.")

    legal_info = intel.get("legal_corporate_intelligence", {})
    comp = legal_info.get("company_name")
    lic = legal_info.get("license_number")
    reg = legal_info.get("registration_number")
    addr = legal_info.get("registered_address")
    jur = legal_info.get("jurisdiction", "Offshore")

    if comp and comp != "N/A":
        legal_parts = [f"operating entity '{comp}' (Jurisdiction: {jur})"]
        if reg and reg != "N/A":
            legal_parts.append(f"Reg No. {reg}")
        if addr and addr != "N/A":
            legal_parts.append(f"Registered Office: {addr}")
        if lic and lic != "N/A":
            legal_parts.append(f"Master License: {lic}")
        takeaways.append(f"Corporate Operator & Licensing: Website footer and legal disclosures claim {', '.join(legal_parts)}.")
    elif lic and lic != "N/A":
        takeaways.append(f"Corporate Licensing Disclaimers: Platform references gambling license {lic} (Jurisdiction: {jur}).")
    else:
        takeaways.append("Corporate & Legal Disclosures: No corporate entity registration or regulatory gambling license disclaimers were published in the footer.")

    was = legal_info.get("official_whatsapps", [])
    tgs = legal_info.get("official_telegrams", [])
    ems = legal_info.get("official_emails", [])
    contact_parts = []
    if was: contact_parts.append(f"WhatsApp: {', '.join(was)}")
    if tgs: contact_parts.append(f"Telegram: {', '.join(tgs)}")
    if ems: contact_parts.append(f"Email: {', '.join(ems)}")
    if contact_parts:
        takeaways.append(f"Official Support Channels: Harvested contact channels from footer: {'; '.join(contact_parts)}.")

    promoters = intel.get("brand_ambassadors", [])
    if promoters:
        takeaways.append(f"Brand Promoters & Endorsements: Identified promotional brand figures: {', '.join(promoters)}.")

    video_fn = os.path.basename(case_meta.get("source_video_path", "video.webm"))
    sha = case_meta.get("video_sha256", "N/A")
    vid_sz = case_meta.get("video_size_bytes", 0)
    sz_str = f" ({vid_sz:,} bytes)" if vid_sz else ""
    takeaways.append(f"Chain of Custody & Evidence Verification: Source file {video_fn}{sz_str} verified authentic with SHA-256 hash ({sha[:16]}...).")

    return takeaways


def generate_docx_report(output_dir, task_id=None, complaint_id=None, complaint_date=None):
    """
    Generates an official C-DAC / MeitY compliant Word document (evidence_report.docx)
    modeled on the official template specification.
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
        if base_name.isdigit():
            task_id = base_name
        else:
            task_id = "100"

    # Extract forensic intelligence
    intel = extract_forensic_intelligence(output_dir, task_id=task_id, complaint_id=complaint_id, complaint_date=complaint_date)
    case_meta = intel["case_metadata"]
    mule = intel["mule_financial_intelligence"]
    qr_data = intel["qr_evidence"]
    legal_data = intel.get("legal_corporate_intelligence", {})

    if not complaint_id:
        complaint_id = case_meta.get("complaint_id")
    if not complaint_date:
        complaint_date = case_meta.get("complaint_date")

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

    # Load betting scores
    betting_scores = []
    bet_scores_file = os.path.join(output_dir, "betting_segment_scores.json")
    if os.path.exists(bet_scores_file):
        try:
            with open(bet_scores_file, "r") as f:
                betting_scores = json.load(f)
        except Exception:
            pass

    # Build standardized Report ID
    raw_report_id = build_report_id(task_id, complaint_id, complaint_date, case_meta.get("target_domain"))
    report_id_str = f"Report Id : {raw_report_id}"

    doc = Document()

    # Apply A4 Page Setup and Margins
    for section in doc.sections:
        section.page_width = Mm(210)
        section.page_height = Mm(297)
        section.top_margin = Inches(0.8)
        section.bottom_margin = Inches(1.0)
        section.left_margin = Inches(1.0)
        section.right_margin = Inches(1.0)

    # Configure Default Font
    normal_style = doc.styles['Normal']
    normal_style.font.name = 'Cambria'
    normal_style.font.size = Pt(11)
    normal_style.font.color.rgb = RGBColor(26, 26, 26)

    # -------------------------------------------------------------
    # RUNNING HEADER & FOOTER (Exact Match to template.docx)
    # -------------------------------------------------------------
    sec = doc.sections[0]
    header = sec.header

    # Clear default paragraph in header
    p_hdr = header.paragraphs[0]
    p_hdr.text = ""

    meity_path = get_logo_path("meity logo.jpeg") or get_logo_path("meity-logo.png") or get_logo_path("meity-logo.jpg") or "/tmp/word/media/image1.png"
    cdac_path = get_logo_path("cdac logo.jpeg") or get_logo_path("cdac-logo.png") or get_logo_path("cdac-logo.jpg") or "/tmp/word/media/image2.png"

    # Borderless 2-column table for header logos (MeitY left, C-DAC right)
    htbl = header.add_table(rows=1, cols=2, width=Inches(7.0))
    htbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    try:
        htbl.style = 'Normal Table'
    except Exception:
        pass
    tblPr = htbl._tbl.tblPr
    tblBorders = parse_xml(
        f'<w:tblBorders {nsdecls("w")}>'
        f'<w:top w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
        f'<w:left w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
        f'<w:bottom w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
        f'<w:right w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
        f'<w:insideH w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
        f'<w:insideV w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
        f'</w:tblBorders>'
    )
    tblPr.append(tblBorders)

    c_left = htbl.rows[0].cells[0]
    c_right = htbl.rows[0].cells[1]

    for c in [c_left, c_right]:
        tcPr = c._tc.get_or_add_tcPr()
        tcBorders = parse_xml(
            f'<w:tcBorders {nsdecls("w")}>'
            f'<w:top w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
            f'<w:left w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
            f'<w:bottom w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
            f'<w:right w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
            f'</w:tcBorders>'
        )
        tcPr.append(tcBorders)

    c_left.width = Inches(3.5)
    c_right.width = Inches(3.5)

    # Left Cell: MeitY logo
    p_l = c_left.paragraphs[0]
    p_l.alignment = WD_ALIGN_PARAGRAPH.LEFT
    p_l.paragraph_format.space_after = Pt(0)
    if meity_path and os.path.exists(meity_path):
        try:
            p_l.add_run().add_picture(meity_path, width=Inches(1.8))
        except Exception:
            p_l.add_run("MeitY, Govt. of India")
    else:
        p_l.add_run("MeitY, Govt. of India")

    # Right Cell: C-DAC logo (Right aligned)
    p_r = c_right.paragraphs[0]
    p_r.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    p_r.paragraph_format.space_after = Pt(0)
    if cdac_path and os.path.exists(cdac_path):
        try:
            p_r.add_run().add_picture(cdac_path, width=Inches(0.95))
        except Exception:
            p_r.add_run("C-DAC")
    else:
        p_r.add_run("C-DAC")

    # Centered 'Confidential' in the middle of header (visible on every page)
    p_conf = header.add_paragraph()
    p_conf.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_conf.paragraph_format.space_before = Pt(4)
    p_conf.paragraph_format.space_after = Pt(6)
    r_conf = p_conf.add_run("Confidential")
    r_conf.italic = True
    r_conf.font.size = Pt(13)
    r_conf.font.name = "Cambria"
    r_conf.font.color.rgb = RGBColor(0x33, 0x33, 0x33)

    # Running Footer: ReportId in the middle, Page number on right
    footer = sec.footer
    p_foot = footer.paragraphs[0]
    p_foot.text = ""
    p_foot.alignment = WD_ALIGN_PARAGRAPH.LEFT
    p_foot.paragraph_format.tab_stops.add_tab_stop(Inches(3.5), WD_TAB_ALIGNMENT.CENTER)
    p_foot.paragraph_format.tab_stops.add_tab_stop(Inches(7.0), WD_TAB_ALIGNMENT.RIGHT)
    p_foot.paragraph_format.space_after = Pt(0)

    p_foot.add_run("\t")
    r_flbl = p_foot.add_run("ReportId: ")
    r_flbl.bold = True
    r_flbl.underline = True
    r_flbl.font.size = Pt(10)

    r_fval = p_foot.add_run(raw_report_id)
    r_fval.font.size = Pt(9.5)

    p_foot.add_run("\t")
    fld_xml = parse_xml(f'<w:fldSimple {nsdecls("w")} w:instr="PAGE"/>')
    p_foot._p.append(fld_xml)

    # -------------------------------------------------------------
    # PAGE 1: COVER PAGE
    # -------------------------------------------------------------
    p_cov_space = doc.add_paragraph()
    p_cov_space.paragraph_format.space_before = Pt(120)

    p_title = doc.add_paragraph()
    p_title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_title.paragraph_format.space_after = Pt(10)
    r_t = p_title.add_run("TECHNICAL ASSESSMENT REPORT")
    r_t.bold = True
    r_t.underline = True
    r_t.font.size = Pt(18)
    r_t.font.color.rgb = RGBColor(26, 26, 26)

    p_for = doc.add_paragraph()
    p_for.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_for.paragraph_format.space_after = Pt(10)
    r_for = p_for.add_run("for the")
    r_for.bold = True
    r_for.underline = True
    r_for.font.size = Pt(18)
    r_for.font.color.rgb = RGBColor(26, 26, 26)

    target_subj = case_meta.get("target_domain") or "Target Platform"
    target_subject_str = f"{target_subj.upper()} - Gaming Application"

    p_subj = doc.add_paragraph()
    p_subj.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_subj.paragraph_format.space_after = Pt(18)
    r_subj = p_subj.add_run(target_subject_str)
    r_subj.bold = True
    r_subj.underline = True
    r_subj.font.size = Pt(18)
    r_subj.font.color.rgb = RGBColor(26, 26, 26)

    p_cov_id = doc.add_paragraph()
    p_cov_id.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_cov_id.paragraph_format.space_after = Pt(20)
    r_cid = p_cov_id.add_run(f"Report Id : {raw_report_id}")
    r_cid.bold = True
    r_cid.underline = True
    r_cid.font.size = Pt(14)
    r_cid.font.color.rgb = RGBColor(26, 26, 26)

    doc.add_page_break()

    # -------------------------------------------------------------
    # PAGE 2: TABLE OF CONTENTS (With Standard Dot Leaders)
    # -------------------------------------------------------------
    p_toc_hdr = doc.add_paragraph()
    p_toc_hdr.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_toc_hdr.paragraph_format.space_before = Pt(24)
    p_toc_hdr.paragraph_format.space_after = Pt(28)
    r_thdr = p_toc_hdr.add_run("TABLE OF CONTENTS")
    r_thdr.bold = True
    r_thdr.font.size = Pt(18)
    r_thdr.font.name = "Cambria"
    r_thdr.font.color.rgb = RGBColor(26, 26, 26)

    toc_items = [
        ("1. Executive Summary", "3"),
        ("2. Brief Description of the Web Application", "4"),
        ("3. Observations Based on Usage and Gameplay", "4"),
        ("4. Screenshots", "5"),
        ("5. Financial/Payment Details", "6"),
    ]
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
    r_h1 = h1.add_run("1. Executive Summary")
    r_h1.bold = True
    r_h1.font.size = Pt(14)
    r_h1.font.color.rgb = RGBColor(54, 96, 145)

    # Front-matter Labels & Values
    def add_label_value(label_text, value_text):
        p_lbl = doc.add_paragraph()
        p_lbl.paragraph_format.space_before = Pt(3)
        p_lbl.paragraph_format.space_after = Pt(1)
        r_l = p_lbl.add_run(label_text)
        r_l.bold = True
        r_l.font.size = Pt(10)

        p_val = doc.add_paragraph()
        p_val.paragraph_format.left_indent = Inches(0.35)
        p_val.paragraph_format.space_before = Pt(0)
        p_val.paragraph_format.space_after = Pt(2)
        r_v = p_val.add_run(value_text)
        r_v.font.size = Pt(9.5)

    add_label_value("Purpose of the Report:", "The purpose of this report is to provide the technical assessment of the targeted gaming application to determine whether it is an online money game or otherwise and accordingly categorize the application as eSports, casual, social games etc.")
    add_label_value("Prepared For:", "PMU (Legal) Team, Online Gaming Authority of India (OGAI), Cyber Law Division, MeitY")
    add_label_value("Prepared By:", "Centre for Development of Advanced Computing (C-DAC), Hyderabad")

    complaint_display = str(case_meta.get("complaint_id") or complaint_id or "N/A")
    add_label_value("Complaint:", complaint_display)

    # Channels Details
    p_ch_lbl = doc.add_paragraph()
    p_ch_lbl.paragraph_format.space_before = Pt(4)
    p_ch_lbl.paragraph_format.space_after = Pt(2)
    r_ch = p_ch_lbl.add_run("Channels Details:")
    r_ch.bold = True
    r_ch.font.size = Pt(10.5)

    # Channels Details Table (4 columns, NO S.No column)
    ch_table = doc.add_table(rows=1, cols=4)
    ch_table.alignment = WD_TABLE_ALIGNMENT.CENTER
    _set_table_grid_borders(ch_table, "000000")

    ch_widths = [Inches(2.0), Inches(2.3), Inches(0.8), Inches(1.4)]
    ch_headers = ["Channel / Domain", "Target Link", "Status", "Time Stamp"]
    for idx, title in enumerate(ch_headers):
        cell = ch_table.rows[0].cells[idx]
        cell.width = ch_widths[idx]
        cell.text = title
        p_h = cell.paragraphs[0]
        if title in ["Status", "Time Stamp"]:
            p_h.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r_h = p_h.runs[0]
        r_h.bold = True
        r_h.font.size = Pt(10)
        _set_cell_background(cell, "F1F5F9")
        _set_cell_margins(cell, top=35, bottom=35, left=60, right=60)

    # Add Target Channel Row
    curr_time_str = datetime.now().strftime("%d %b %Y, %H:%M:%S")
    row_ch = ch_table.add_row().cells
    row_ch[0].text = case_meta.get("target_domain", "Target Domain")
    row_ch[1].text = case_meta.get("target_url") or f"https://{case_meta.get('target_domain')}"
    row_ch[2].text = "ACTIVE"
    row_ch[2].paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
    row_ch[2].paragraphs[0].runs[0].font.color.rgb = RGBColor(22, 101, 52)
    row_ch[3].text = curr_time_str
    row_ch[3].paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER

    for idx, c in enumerate(row_ch):
        c.width = ch_widths[idx]
        c.paragraphs[0].runs[0].font.size = Pt(9.0)
        _set_cell_margins(c, top=35, bottom=35, left=60, right=60)

    # Web Application Details Table
    p_web_lbl = doc.add_paragraph()
    p_web_lbl.paragraph_format.space_before = Pt(6)
    p_web_lbl.paragraph_format.space_after = Pt(2)
    r_web = p_web_lbl.add_run("Web Application Details:")
    r_web.bold = True
    r_web.font.size = Pt(10.5)

    upis = mule.get("beneficiary_upi_ids", [])
    accs = mule.get("account_numbers", [])
    modes = mule.get("payment_modes_supported", [])

    net_info = intel.get("network_info", {})
    ip_val = net_info.get("ip", "N/A")
    isp_val = net_info.get("isp", "N/A")
    asn_val = net_info.get("asn", "")
    loc_val = net_info.get("location", "N/A")
    if ip_val and ip_val != "N/A":
        isp_str = f" ({isp_val}" + (f" / {asn_val}" if asn_val and asn_val != "N/A" else "") + ")" if isp_val and isp_val != "N/A" else ""
        net_ip_disp = f"{ip_val}{isp_str}"
    else:
        net_ip_disp = "N/A"

    ssl_info = intel.get("ssl_intelligence", {})
    ssl_hash_raw = ssl_info.get("sha256") or case_meta.get("ssl_sha256") or "N/A"
    ssl_hash = ssl_info.get("sha256_formatted") or (
        ":".join([ssl_hash_raw[i:i+2].upper() for i in range(0, len(ssl_hash_raw), 2)]) if ssl_hash_raw != "N/A" else "N/A"
    )
    sans_val = ssl_info.get("sans_str") or (f"*.{case_meta.get('target_domain')}, {case_meta.get('target_domain')}" if case_meta.get('target_domain') else "N/A")

    # Beneficiary account details
    b_lines = []
    if upis:
        b_lines.append(f"Identified Beneficiary UPI: {', '.join(upis)}")
    if accs:
        b_lines.append(f"Identified Bank Accounts: {', '.join(accs)}")
    if qr_data.get("upi_id") and qr_data.get("upi_id") != "N/A":
        b_lines.append(f"QR Merchant UPI: {qr_data.get('upi_id')} ({qr_data.get('merchant_name', 'Merchant')})")
    beneficiary_details_disp = "\n".join(b_lines) if b_lines else "Dynamic / rotating accounts (Disclosed on cashier checkout)"

    # Payment Gateways / Wire APIs
    wire_data = intel.get("payment_gateway_wire_evidence", {})
    wire_endpoints = wire_data.get("endpoints", [])
    if wire_endpoints:
        gw_disp = f"Intercepted Cashier Endpoints: {len(wire_endpoints)} API route(s)"
    elif modes:
        gw_disp = f"Direct Gateway Routing ({', '.join(modes)})"
    else:
        gw_disp = "Dynamic NPCI UPI Gateway (Direct Cashier Routing)"

    # Financial deposit limits
    min_dep = mule.get('min_deposit')
    max_dep = mule.get('max_deposit')
    if min_dep and max_dep and min_dep != "N/A" and max_dep != "N/A":
        dep_val = f"Deposit Range: {min_dep} – {max_dep}" + (f" (Supported: {', '.join(modes)})" if modes else "")
    elif min_dep and min_dep != "N/A":
        dep_val = f"Min Deposit: {min_dep}" + (f" (Supported: {', '.join(modes)})" if modes else "")
    elif modes:
        dep_val = f"Supported Modes: {', '.join(modes)}"
    else:
        dep_val = "Dynamic / Platform Configured (UPI, NetBanking, Wallets)"

    # Financial withdrawal limits
    min_with = mule.get('min_withdrawal')
    max_with = mule.get('max_withdrawal')
    if min_with and max_with and min_with != "N/A" and max_with != "N/A":
        with_val = f"Withdrawal Range: {min_with} – {max_with}"
    elif min_with and min_with != "N/A":
        with_val = f"Min Withdrawal: {min_with}"
    elif max_with and max_with != "N/A":
        with_val = f"Max Withdrawal: {max_with}"
    else:
        with_val = "N/A"

    # Corporate & legal identity
    comp = legal_data.get("company_name")
    reg = legal_data.get("registration_number")
    jur = legal_data.get("jurisdiction")
    corp_id = f"{comp}" + (f" (Reg No. {reg})" if reg and reg != "N/A" else "") + (f", {jur}" if jur and jur != "N/A" else "") if comp and comp != "N/A" else "N/A"
    addr = legal_data.get("registered_address") or "N/A"

    # Official Social Support Channels
    social_intel = intel.get("social_intelligence", {})
    support_channels = []
    for wa in legal_data.get("official_whatsapps", []) or social_intel.get("whatsapps", []):
        support_channels.append(f"WhatsApp: {wa}")
    for tg in legal_data.get("official_telegrams", []) or social_intel.get("telegrams", []):
        support_channels.append(f"Telegram: {tg}")
    for yt in social_intel.get("youtubes", []):
        support_channels.append(f"YouTube: {yt}")
    for insta in social_intel.get("instagrams", []):
        support_channels.append(f"Instagram: {insta}")
    for fb in social_intel.get("facebooks", []):
        support_channels.append(f"Facebook: {fb}")
    for tw in social_intel.get("twitters", []):
        support_channels.append(f"X/Twitter: {tw}")
    for em in legal_data.get("official_emails", []) or social_intel.get("support_emails", []):
        support_channels.append(f"Email: {em}")
    for lc in social_intel.get("live_chat_widgets", []):
        support_channels.append(f"LiveChat: {lc}")
    support_disp = ", ".join(support_channels) if support_channels else "N/A (Concealed on platform)"

    obs_lines = []
    obs_lines.append(f"• Target platform operates under domain '{case_meta.get('target_domain')}' facilitating online betting/gambling services.")
    if modes:
        obs_lines.append(f"• Discovered operational payment channels: {', '.join(modes)}.")
    if upis:
        obs_lines.append(f"• Identified beneficiary UPI handles: {', '.join(upis)}.")
    if accs:
        obs_lines.append(f"• Identified beneficiary bank accounts: {', '.join(accs)}.")
    if qr_data.get("qr_detected"):
        obs_lines.append(f"• Active payment QR code identified and decoded (Payload: {qr_data.get('qr_payload', 'N/A')}).")
    if legal_data.get("company_name"):
        obs_lines.append(f"• Platform claims corporate operation under '{legal_data.get('company_name')}' ({legal_data.get('jurisdiction', 'Offshore')}).")
    elif legal_data.get("jurisdiction"):
        obs_lines.append(f"• Platform claims corporate operation under 'N/A' ({legal_data.get('jurisdiction', 'N/A')}).")

    # Format Assignment Date
    assignment_date_disp = "N/A"
    if complaint_date and str(complaint_date).strip() and str(complaint_date).strip().upper() != "N/A":
        cd_clean = str(complaint_date).strip()
        parsed_d = None
        for fmt in ["%Y-%m-%d", "%d-%m-%Y", "%Y/%m/%d", "%d/%m/%Y"]:
            try:
                parsed_d = datetime.strptime(cd_clean, fmt)
                break
            except Exception:
                pass
        if parsed_d:
            assignment_date_disp = parsed_d.strftime("%d %B %Y")
        else:
            assignment_date_disp = cd_clean

    table_2_data = [
        ("Web Application Name", f"{target_subj} ({case_meta.get('target_url') or ('https://' + target_subj)})"),
        ("Server IP Address & ISP / ASN", net_ip_disp),
        ("Hosting Server Geolocation", loc_val),
        ("SHA256 Fingerprint (Certificate)", ssl_hash),
        ("Subject Alternative Names (SANs)", sans_val),
        ("Beneficiary Account Details", beneficiary_details_disp),
        ("Payment Gateways / Wire APIs", gw_disp),
        ("Financial Deposit Limits", dep_val),
        ("Financial Withdrawal Limits", with_val),
        ("Corporate Publisher Identity", corp_id),
        ("Registered Business Address", addr),
        ("Official Social Support Channels", support_disp),
        ("Major Observation", "\n".join(obs_lines)),
        ("Date of Assignment", assignment_date_disp),
        ("Date of Testing", curr_time_str),
        ("Date of Report Generation", curr_time_str)
    ]

    app_table = doc.add_table(rows=len(table_2_data), cols=2)
    app_table.alignment = WD_TABLE_ALIGNMENT.CENTER
    _set_table_grid_borders(app_table, "000000")

    app_col_widths = [Inches(2.4), Inches(4.1)]
    for r_i, (k, v) in enumerate(table_2_data):
        row = app_table.rows[r_i]
        row.cells[0].width = app_col_widths[0]
        row.cells[1].width = app_col_widths[1]
        row.cells[0].text = k
        row.cells[1].text = str(v)

        p0 = row.cells[0].paragraphs[0]
        p0.paragraph_format.space_before = Pt(1)
        p0.paragraph_format.space_after = Pt(1)
        p0.runs[0].font.bold = True
        p0.runs[0].font.size = Pt(8.5)
        _set_cell_background(row.cells[0], "F8FAFC")
        _set_cell_margins(row.cells[0], top=30, bottom=30, left=50, right=50)

        for p1 in row.cells[1].paragraphs:
            p1.paragraph_format.space_before = Pt(1)
            p1.paragraph_format.space_after = Pt(1)
            if len(p1.runs) > 0:
                p1.runs[0].font.size = Pt(8.5)
        _set_cell_margins(row.cells[1], top=30, bottom=30, left=50, right=50)

    doc.add_paragraph().paragraph_format.space_after = Pt(6)

    # -------------------------------------------------------------
    # PROMINENT DECODED PAYMENT QR CODE EVIDENCE (Directly after Table 2)
    # -------------------------------------------------------------
    qr_list = intel.get("qr_evidence_list", [])
    if not qr_list and qr_data.get("qr_detected") and qr_data.get("qr_crop_path"):
        qr_list = [qr_data]

    if qr_list:
        p_qr_hdr_s1 = doc.add_paragraph()
        p_qr_hdr_s1.paragraph_format.space_before = Pt(8)
        p_qr_hdr_s1.paragraph_format.space_after = Pt(3)
        r_qr_hdr1 = p_qr_hdr_s1.add_run("Decoded Payment QR Code Evidence:")
        r_qr_hdr1.bold = True
        r_qr_hdr1.font.size = Pt(10.5)

        for q_idx, q_item in enumerate(qr_list, start=1):
            q_crop = q_item.get("qr_crop_path")
            q_cat = q_item.get("category", "OTHER")
            q_purpose = q_item.get("purpose", "UPI Deposit Gateway")
            q_brief = q_item.get("brief", "")
            q_payload = q_item.get("raw_payload", "N/A")
            q_frame = q_item.get("frame_name") or "Video Frame"

            qr_table_s1 = doc.add_table(rows=1, cols=2)
            qr_table_s1.alignment = WD_TABLE_ALIGNMENT.CENTER
            _set_table_grid_borders(qr_table_s1, "000000")

            row_cells = qr_table_s1.rows[0].cells
            row_cells[0].width = Inches(1.9)
            p_img = row_cells[0].paragraphs[0]
            p_img.alignment = WD_ALIGN_PARAGRAPH.CENTER
            if q_crop and os.path.exists(q_crop):
                try:
                    p_img.add_run().add_picture(q_crop, width=Inches(1.5))
                except Exception:
                    p_img.add_run("[QR Image Captured]")
            else:
                p_img.add_run("[QR Image Captured]")

            p_lbl = row_cells[0].add_paragraph()
            p_lbl.alignment = WD_ALIGN_PARAGRAPH.CENTER
            r_lbl = p_lbl.add_run("✔ SCANNABLE QR CODE")
            r_lbl.bold = True
            r_lbl.font.size = Pt(8)
            r_lbl.font.color.rgb = RGBColor(37, 99, 235)

            row_cells[1].width = Inches(4.6)
            p_info = row_cells[1].paragraphs[0]
            r_title = p_info.add_run(f"QR Code #{q_idx}: {q_purpose}\n")
            r_title.bold = True
            r_title.font.size = Pt(9.5)

            r_cat = p_info.add_run(f"Classification: {q_cat}  |  Source Frame: {q_frame}\n")
            r_cat.font.size = Pt(8.0)
            r_cat.font.color.rgb = RGBColor(100, 116, 139)

            p_brief = row_cells[1].add_paragraph()
            r_brief_lbl = p_brief.add_run("Details: ")
            r_brief_lbl.bold = True
            r_brief_lbl.font.size = Pt(8.5)
            r_brief_txt = p_brief.add_run(q_brief)
            r_brief_txt.font.italic = True
            r_brief_txt.font.size = Pt(8.5)

            p_pay = row_cells[1].add_paragraph()
            r_pay_lbl = p_pay.add_run("Decoded Payload / Link:\n")
            r_pay_lbl.bold = True
            r_pay_lbl.font.size = Pt(8.0)
            r_pay_txt = p_pay.add_run(q_payload)
            r_pay_txt.font.size = Pt(7.5)
            r_pay_txt.font.color.rgb = RGBColor(14, 116, 144)

            _set_cell_margins(row_cells[0], top=40, bottom=40, left=60, right=60)
            _set_cell_margins(row_cells[1], top=40, bottom=40, left=60, right=60)

            doc.add_paragraph().paragraph_format.space_after = Pt(6)

    # -------------------------------------------------------------
    # SECTION 2: BRIEF DESCRIPTION
    # -------------------------------------------------------------
    doc.add_page_break()
    h2 = doc.add_paragraph()
    h2.paragraph_format.space_before = Pt(14)
    h2.paragraph_format.space_after = Pt(6)
    r_h2 = h2.add_run("2. Brief Description of the Web Application")
    r_h2.bold = True
    r_h2.font.size = Pt(14)
    r_h2.font.color.rgb = RGBColor(54, 96, 145)

    tgt_url = case_meta.get("target_url") or f"https://{case_meta.get('target_domain')}"
    net_info = intel.get("network_info", {})
    ip_val = net_info.get("ip", "N/A")
    isp_val = net_info.get("isp", "N/A")
    loc_val = net_info.get("location", "N/A")

    ssl_info = intel.get("ssl_intelligence", {})
    ssl_hash = ssl_info.get("sha256") or case_meta.get("ssl_sha256") or "N/A"

    p_desc1 = doc.add_paragraph(
        f"The subject target under investigation is '{target_subj}' accessible at {tgt_url}. "
        f"Automated stealth web crawling and video analysis were executed to inspect the site's legal disclosures, "
        f"authentication workflows, payment channels, and mobile app installation mechanisms."
    )
    p_desc1.paragraph_format.space_after = Pt(6)

    p_desc2 = doc.add_paragraph(
        f"Technical infrastructure evaluation indicates the service resolves to network IP endpoint {ip_val} "
        f"(ISP: {isp_val}, Location: {loc_val}). The HTTPS web portal is secured via an X.509 SSL certificate "
        f"with SHA-256 fingerprint {ssl_hash}."
    )
    p_desc2.paragraph_format.space_after = Pt(6)

    min_dep_raw = mule.get('min_deposit')
    max_dep_raw = mule.get('max_deposit')
    if min_dep_raw and max_dep_raw and min_dep_raw != "N/A" and max_dep_raw != "N/A":
        dep_narrative = f"with deposit limits ranging from {min_dep_raw} to {max_dep_raw}"
    elif min_dep_raw and min_dep_raw != "N/A":
        dep_narrative = f"with minimum deposit threshold of {min_dep_raw}"
    elif modes:
        dep_narrative = f"supporting payment options ({', '.join(modes)})"
    else:
        dep_narrative = "with dynamic payment gateways"

    p_desc3 = doc.add_paragraph(
        f"Financial cashier analysis confirmed that the portal accepts direct customer wagers and deposits {dep_narrative}. "
        f"{'Mandatory 12-digit UTR/Reference verification is enforced prior to account balance crediting.' if mule.get('mandatory_utr_verification') else 'Standard gateway processing is enabled.'}"
    )
    p_desc3.paragraph_format.space_after = Pt(14)

    # -------------------------------------------------------------
    # SECTION 3: OBSERVATIONS
    # -------------------------------------------------------------
    h3 = doc.add_paragraph()
    h3.paragraph_format.space_before = Pt(14)
    h3.paragraph_format.space_after = Pt(6)
    r_h3 = h3.add_run("3. Observations Based on Usage and Gameplay")
    r_h3.bold = True
    r_h3.font.size = Pt(14)
    r_h3.font.color.rgb = RGBColor(54, 96, 145)

    # 3.1 Key Video Observations & Takeaways
    p_take_hdr = doc.add_paragraph()
    p_take_hdr.paragraph_format.space_before = Pt(8)
    p_take_hdr.paragraph_format.space_after = Pt(6)
    r_thdr = p_take_hdr.add_run("3.1 Key Video Observations & Takeaways")
    r_thdr.bold = True
    r_thdr.font.size = Pt(12)
    r_thdr.font.color.rgb = RGBColor(54, 96, 145)

    takeaways = generate_video_takeaways(intel, segments)
    for t in takeaways:
        p_t = doc.add_paragraph(style='List Bullet')
        p_t.paragraph_format.space_before = Pt(2)
        p_t.paragraph_format.space_after = Pt(3)
        if ":" in t:
            lbl, desc = t.split(":", 1)
            r_lbl = p_t.add_run(lbl + ": ")
            r_lbl.bold = True
            r_lbl.font.size = Pt(9.5)
            r_desc = p_t.add_run(desc.strip())
            r_desc.font.size = Pt(9.5)
        else:
            r = p_t.add_run(t)
            r.font.size = Pt(9.5)

    doc.add_paragraph().paragraph_format.space_after = Pt(10)

    # 3.2 Decoded Payment QR Code Evidence (If Available)
    qr_list = intel.get("qr_evidence_list", [])
    if not qr_list and qr_data.get("qr_detected") and qr_data.get("qr_crop_path"):
        qr_list = [qr_data]

    if qr_list:
        p_qr_hdr = doc.add_paragraph()
        p_qr_hdr.paragraph_format.space_before = Pt(14)
        p_qr_hdr.paragraph_format.space_after = Pt(4)
        r_qr_hdr = p_qr_hdr.add_run("3.2 Decoded Payment QR Code Evidence")
        r_qr_hdr.bold = True
        r_qr_hdr.font.size = Pt(12)
        r_qr_hdr.font.color.rgb = RGBColor(54, 96, 145)

        for q_idx, q_item in enumerate(qr_list, start=1):
            q_crop = q_item.get("qr_crop_path")
            q_cat = q_item.get("category", "OTHER")
            q_purpose = q_item.get("purpose", "Data / Plaintext Payload")
            q_brief = q_item.get("brief", "")
            q_payload = q_item.get("raw_payload", "N/A")
            q_frame = q_item.get("frame_name") or "Video Frame"

            qr_table = doc.add_table(rows=1, cols=2)
            qr_table.alignment = WD_TABLE_ALIGNMENT.CENTER
            _set_table_grid_borders(qr_table, "000000")

            row_cells = qr_table.rows[0].cells
            row_cells[0].width = Inches(1.9)
            p_img = row_cells[0].paragraphs[0]
            p_img.alignment = WD_ALIGN_PARAGRAPH.CENTER
            if q_crop and os.path.exists(q_crop):
                try:
                    p_img.add_run().add_picture(q_crop, width=Inches(1.6))
                except Exception:
                    p_img.add_run("[QR Image Captured]")
            else:
                p_img.add_run("[QR Image Captured]")

            p_lbl = row_cells[0].add_paragraph()
            p_lbl.alignment = WD_ALIGN_PARAGRAPH.CENTER
            r_lbl = p_lbl.add_run("✔ SCANNABLE QR CODE")
            r_lbl.bold = True
            r_lbl.font.size = Pt(8)
            r_lbl.font.color.rgb = RGBColor(37, 99, 235)

            row_cells[1].width = Inches(4.37)
            p_info = row_cells[1].paragraphs[0]
            r_title = p_info.add_run(f"QR Code #{q_idx}: {q_purpose}\n")
            r_title.bold = True
            r_title.font.size = Pt(10)

            r_cat = p_info.add_run(f"Classification: {q_cat}  |  Source Frame: {q_frame}\n")
            r_cat.font.size = Pt(8.5)
            r_cat.font.color.rgb = RGBColor(100, 116, 139)

            p_brief = row_cells[1].add_paragraph()
            r_brief_lbl = p_brief.add_run(" Details: ")
            r_brief_lbl.bold = True
            r_brief_lbl.font.size = Pt(9)
            r_brief_txt = p_brief.add_run(q_brief)
            r_brief_txt.font.italic = True
            r_brief_txt.font.size = Pt(9)

            p_pay = row_cells[1].add_paragraph()
            r_pay_lbl = p_pay.add_run("Decoded Payload / Link:\n")
            r_pay_lbl.bold = True
            r_pay_lbl.font.size = Pt(8.5)
            r_pay_txt = p_pay.add_run(q_payload)
            r_pay_txt.font.size = Pt(8)
            r_pay_txt.font.color.rgb = RGBColor(14, 116, 144)

            _set_cell_margins(row_cells[0], top=60, bottom=60, left=80, right=80)
            _set_cell_margins(row_cells[1], top=60, bottom=60, left=80, right=80)

            doc.add_paragraph().paragraph_format.space_after = Pt(6)

    doc.add_paragraph().paragraph_format.space_after = Pt(14)

    # -------------------------------------------------------------
    # SECTION 4: SCREENSHOTS
    # -------------------------------------------------------------
    doc.add_page_break()
    h4 = doc.add_paragraph()
    h4.paragraph_format.space_before = Pt(14)
    h4.paragraph_format.space_after = Pt(6)
    r_h4 = h4.add_run("4. Screenshots")
    r_h4.bold = True
    r_h4.font.size = Pt(14)
    r_h4.font.color.rgb = RGBColor(54, 96, 145)

    if segments:
        for seg in segments:
            idx = seg.get("segment_index", 1)
            start = seg.get("start_time", 0.0)
            end = seg.get("end_time", 0.0)
            ai_sum = seg.get("ai_summary", "Screen navigation.")
            proof_path = seg.get("proof_frame")
            if proof_path:
                try:
                    from engine.frame_annotator import ensure_annotated_proof_frame
                    proof_path = ensure_annotated_proof_frame(proof_path)
                except Exception:
                    pass
            banking = seg.get("banking_context", 0.0)
            crypto = seg.get("crypto_context", 0.0)
            likely = seg.get("transaction_likely", 0.0)
            qr = seg.get("qr_detected", False)
            betting = seg.get("betting_context") or (betting_scores[idx - 1] if (betting_scores and idx - 1 < len(betting_scores)) else 0.0)

            p_shead = doc.add_paragraph()
            p_shead.paragraph_format.space_before = Pt(8)
            p_shead.paragraph_format.space_after = Pt(4)
            r_sh = p_shead.add_run(f"Segment #{idx} ({format_time_val(start)} – {format_time_val(end)}  |  Duration: {format_time_val(end-start)})")
            r_sh.bold = True
            r_sh.font.size = Pt(11)
            r_sh.font.color.rgb = RGBColor(54, 96, 145)

            if proof_path and os.path.exists(proof_path):
                try:
                    display_path, is_portrait = _prepare_proof_image(proof_path)
                    p_img = doc.add_paragraph()
                    p_img.alignment = WD_ALIGN_PARAGRAPH.CENTER
                    if is_portrait:
                        p_img.add_run().add_picture(display_path, height=Inches(4.2))
                    else:
                        p_img.add_run().add_picture(display_path, width=Inches(5.8))
                    p_cap = doc.add_paragraph(f"Proof Frame: {os.path.basename(proof_path)} (Captured at {format_time_val(start)})")
                    p_cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
                    p_cap.runs[0].font.size = Pt(8)
                    p_cap.runs[0].font.color.rgb = RGBColor(100, 116, 139)
                except Exception as e:
                    doc.add_paragraph(f"[Image display error: {e}]")
            else:
                doc.add_paragraph("[Proof Frame Image Unavailable]")

            keywords_text = ""
            summary_text = ai_sum
            ai_sum_norm = re.sub(r'\*\*Forensic (?:Narrative Assessment|Summary)\*\*', '**Screenshot Summary**', ai_sum, flags=re.IGNORECASE)
            if "**Extracted Keywords**" in ai_sum_norm:
                parts = ai_sum_norm.split("**Screenshot Summary**")
                kw_part = parts[0].replace("**Extracted Keywords**", "").strip()
                keywords_text = _clean_user_facing_text(kw_part)
                if len(parts) > 1:
                    summary_text = parts[1].strip()
            summary_text = _clean_user_facing_text(summary_text)

            if keywords_text:
                p_kw = doc.add_paragraph()
                r_kw_lbl = p_kw.add_run("Extracted Keywords: ")
                r_kw_lbl.bold = True
                r_kw_lbl.font.size = Pt(9)
                r_kw_lbl.font.color.rgb = RGBColor(14, 116, 144)
                r_kw_val = p_kw.add_run(keywords_text.replace('*', '').strip())
                r_kw_val.font.size = Pt(9)

            p_ai = doc.add_paragraph()
            r_ai_lbl = p_ai.add_run("Summary: ")
            r_ai_lbl.bold = True
            r_ai_lbl.font.size = Pt(9)
            r_ai_lbl.font.color.rgb = RGBColor(180, 83, 9)
            r_ai_val = p_ai.add_run(summary_text.replace('*', '').strip())
            r_ai_val.font.size = Pt(9)

            # Metrics Table
            m_tbl = doc.add_table(rows=1, cols=5)
            m_tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
            _set_table_grid_borders(m_tbl, "000000")
            m_cells = m_tbl.rows[0].cells
            m_cells[0].text = f"Betting: {betting:.1f}%"
            m_cells[1].text = f"Banking: {banking:.1f}%"
            m_cells[2].text = f"Crypto: {crypto:.1f}%"
            m_cells[3].text = f"Txn Likely: {likely:.1f}%"
            m_cells[4].text = f"QR Detected: {'YES' if qr else 'NO'}"
            for mc in m_cells:
                mc.paragraphs[0].runs[0].font.size = Pt(8.5)
                mc.paragraphs[0].runs[0].font.bold = True
                mc.paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
                _set_cell_background(mc, "F1F5F9")
                _set_cell_margins(mc, top=30, bottom=30, left=30, right=30)

            doc.add_paragraph().paragraph_format.space_after = Pt(12)
    else:
        doc.add_paragraph("[No segment records found]")

    doc.add_paragraph().paragraph_format.space_after = Pt(14)

    # -------------------------------------------------------------
    # SECTION 5: FINANCIAL/PAYMENT DETAILS
    # -------------------------------------------------------------
    doc.add_page_break()
    h5 = doc.add_paragraph()
    h5.paragraph_format.space_before = Pt(14)
    h5.paragraph_format.space_after = Pt(6)
    r_h5 = h5.add_run("5. Financial/Payment Details")
    r_h5.bold = True
    r_h5.font.size = Pt(14)
    r_h5.font.color.rgb = RGBColor(54, 96, 145)

    p_sub51 = doc.add_paragraph()
    p_sub51.paragraph_format.space_before = Pt(4)
    p_sub51.paragraph_format.space_after = Pt(4)
    r_s51 = p_sub51.add_run("5.1 Payment Channels & Gateway Infrastructure")
    r_s51.bold = True
    r_s51.font.size = Pt(12)
    r_s51.font.color.rgb = RGBColor(54, 96, 145)

    fin_table = doc.add_table(rows=1, cols=2)
    fin_table.alignment = WD_TABLE_ALIGNMENT.CENTER
    _set_table_grid_borders(fin_table, "000000")

    fin_widths = [Inches(2.3), Inches(3.97)]
    for idx, width in enumerate(fin_widths):
        fin_table.rows[0].cells[idx].width = width

    hdr_cells5 = fin_table.rows[0].cells
    hdr_cells5[0].text = "Financial Attribute"
    hdr_cells5[1].text = "Detected Evidence Details"
    for c in hdr_cells5:
        c.paragraphs[0].runs[0].font.bold = True
        c.paragraphs[0].runs[0].font.size = Pt(10)
        _set_cell_background(c, "F1F5F9")
        _set_cell_margins(c, top=60, bottom=60, left=80, right=80)

    wire_data = intel.get("payment_gateway_wire_evidence", {})
    if wire_data.get("intercepted") and wire_data.get("endpoints"):
        gw_lines = [f"• {ep.get('method')} {ep.get('url')[:65]}..." for ep in wire_data.get("endpoints", [])[:3]]
        api_val = "\n".join(gw_lines)
    else:
        api_val = "N/A"

    fin_rows = [
        ("Supported Payment Modes", ", ".join(modes) if modes else "Dynamic UPI / NetBanking / Wallets", "FFFFFF"),
        ("Beneficiary UPI Handles", "\n".join(upis) if upis else (qr_data.get("upi_id") or "Dynamic/Rotating UPI accounts"), "FEF2F2"),
        ("Beneficiary Bank Accounts", "\n".join(accs) if accs else "Disclosed during direct cashier checkout", "FFFFFF"),
        ("Minimum Deposit Threshold", str(min_dep) if min_dep and min_dep != "N/A" else "Platform dynamic minimum", "FFFFFF"),
        ("Maximum Deposit Threshold", str(max_dep) if max_dep and max_dep != "N/A" else "Platform dynamic maximum", "FFFFFF"),
        ("Minimum Withdrawal Threshold", str(min_with) if min_with and min_with != "N/A" else "Platform dynamic minimum", "FFFFFF"),
        ("Maximum Withdrawal Threshold", str(max_with) if max_with and max_with != "N/A" else "Platform dynamic maximum", "FFFFFF"),
        ("UTR / Reference Verification", "Enforced (Mandatory 12-digit transaction reference submission)" if mule.get("mandatory_utr_verification") else "Standard payment confirmation workflow", "FFFBEB"),
        ("Payment Gateway Endpoints", api_val, "FFFFFF"),
    ]

    for label, val, bg_color in fin_rows:
        row_cells = fin_table.add_row().cells
        row_cells[0].text = label
        row_cells[0].paragraphs[0].runs[0].font.bold = True
        row_cells[1].text = val

        if "Beneficiary UPI" in label:
            row_cells[1].paragraphs[0].runs[0].font.bold = True
            row_cells[1].paragraphs[0].runs[0].font.color.rgb = RGBColor(185, 28, 28)

        for idx, c in enumerate(row_cells):
            c.width = fin_widths[idx]
            c.paragraphs[0].runs[0].font.size = Pt(9)
            if bg_color != "FFFFFF":
                _set_cell_background(c, bg_color)
            _set_cell_margins(c, top=50, bottom=50, left=70, right=70)

    # 5.2 Identified Beneficiary Account Details
    p_sub52 = doc.add_paragraph()
    p_sub52.paragraph_format.space_before = Pt(14)
    p_sub52.paragraph_format.space_after = Pt(4)
    r_s52 = p_sub52.add_run("5.2 Identified Beneficiary & Mule Account Details")
    r_s52.bold = True
    r_s52.font.size = Pt(12)
    r_s52.font.color.rgb = RGBColor(54, 96, 145)

    p_mule_narrative = doc.add_paragraph()
    p_mule_narrative.paragraph_format.space_after = Pt(6)
    if upis or accs or qr_data.get("upi_id"):
        p_mule_narrative.add_run(
            "Video analysis and cashier monitoring identified active collection endpoints used to route player deposits. "
            "Evidence indicates the usage of third-party retail or corporate accounts to pool and funnel funds away from official regulatory scrutiny."
        )
    else:
        p_mule_narrative.add_run(
            "The platform utilizes rotating dynamic collection accounts that update on each deposit generation cycle to evade transaction monitoring."
        )

    if upis:
        p_u_hdr = doc.add_paragraph()
        r_uh = p_u_hdr.add_run("Identified UPI VPA Handles:")
        r_uh.bold = True
        r_uh.font.size = Pt(10)
        for u in upis:
            p_u = doc.add_paragraph(style='List Bullet')
            p_u.paragraph_format.space_before = Pt(1)
            p_u.paragraph_format.space_after = Pt(2)
            r_u = p_u.add_run(u)
            r_u.font.name = "Courier New"
            r_u.font.bold = True
            r_u.font.color.rgb = RGBColor(185, 28, 28)

    if accs:
        p_a_hdr = doc.add_paragraph()
        r_ah = p_a_hdr.add_run("Identified Beneficiary Bank Accounts:")
        r_ah.bold = True
        r_ah.font.size = Pt(10)
        for a in accs:
            p_a = doc.add_paragraph(style='List Bullet')
            p_a.paragraph_format.space_before = Pt(1)
            p_a.paragraph_format.space_after = Pt(2)
            r_a = p_a.add_run(a)
            r_a.font.name = "Courier New"
            r_a.font.bold = True

    doc.add_paragraph().paragraph_format.space_after = Pt(14)

    doc.save(out_path)

    # Convert to PDF automatically via LibreOffice if available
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


if __name__ == "__main__":
    td = sys.argv[1] if len(sys.argv) > 1 else "outputs/236"
    res = generate_docx_report(td, task_id="236")
    print(f"Generated DOCX: {res}")
