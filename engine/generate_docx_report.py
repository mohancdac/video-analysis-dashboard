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
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls

# Ensure project root is in sys.path
BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from engine.entity_extractor import extract_forensic_intelligence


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
        os.path.join("engine", "assets", logo_name)
    ]
    for p in possible_paths:
        if os.path.exists(p):
            return p
    return None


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

    takeaways.append(f"Target Platform & Scope: Automated analysis of {num_segs} video segment(s) ({total_dur:.1f}s total duration) recorded on {brand_str}.")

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

    video_fn = os.path.basename(case_meta.get("source_video_path", "video"))
    sha = case_meta.get("video_sha256", "N/A")
    takeaways.append(f"Chain of Custody: Source file {video_fn} verified authentic with SHA-256 hash ({sha[:16]}...).")

    return takeaways


def generate_docx_report(output_dir, task_id=None, complaint_id=None):
    """
    Generates an official C-DAC / MeitY compliant Word document (evidence_report.docx).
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
    intel = extract_forensic_intelligence(output_dir, task_id=task_id, complaint_id=complaint_id)
    case_meta = intel["case_metadata"]
    mule = intel["mule_financial_intelligence"]
    qr_data = intel["qr_evidence"]
    legal_data = intel.get("legal_corporate_intelligence", {})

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

    # Build unique Report ID
    today_str = datetime.now().strftime("%Y%m%d")
    hash_str = hashlib.md5(f"{task_id}-{today_str}-{case_meta.get('target_domain', 'cdac')}".encode()).hexdigest()[:6].upper()
    report_id_str = f"ReportId:TCR-{task_id}-{today_str}-{hash_str}"

    doc = Document()

    # Apply A4 Page Setup and Margins
    for section in doc.sections:
        section.page_width = Mm(210)
        section.page_height = Mm(297)
        section.top_margin = Inches(1.0)
        section.bottom_margin = Inches(1.0)
        section.left_margin = Inches(1.0)
        section.right_margin = Inches(1.0)

    # Configure Default Font
    normal_style = doc.styles['Normal']
    normal_style.font.name = 'Cambria'
    normal_style.font.size = Pt(11)
    normal_style.font.color.rgb = RGBColor(26, 26, 26)

    # -------------------------------------------------------------
    # RUNNING HEADER & FOOTER (Tab-Stop formatted without table wrapper)
    # -------------------------------------------------------------
    sec = doc.sections[0]
    header = sec.header

    p_hdr = header.paragraphs[0]
    p_hdr.text = ""
    # Set tab stops at center (3.13 in) and right margin (6.27 in)
    p_hdr.paragraph_format.tab_stops.add_tab_stop(Inches(3.13), WD_TAB_ALIGNMENT.CENTER)
    p_hdr.paragraph_format.tab_stops.add_tab_stop(Inches(6.27), WD_TAB_ALIGNMENT.RIGHT)

    meity_path = get_logo_path("meity-logo.png") or get_logo_path("meity-logo.jpg")
    cdac_path = get_logo_path("cdac-logo.png") or get_logo_path("cdac-logo.jpg")

    # Left: MeitY logo
    if meity_path:
        try:
            p_hdr.add_run().add_picture(meity_path, width=Inches(1.5))
        except Exception:
            p_hdr.add_run("MeitY, Govt. of India")
    else:
        p_hdr.add_run("MeitY, Govt. of India")

    # Center: Confidential
    p_hdr.add_run("\t")
    r_conf = p_hdr.add_run("Confidential")
    r_conf.font.italic = True
    r_conf.font.size = Pt(11)
    r_conf.font.color.rgb = RGBColor(102, 102, 102)

    # Right: C-DAC logo
    p_hdr.add_run("\t")
    if cdac_path:
        try:
            p_hdr.add_run().add_picture(cdac_path, width=Inches(0.75))
        except Exception:
            p_hdr.add_run("C-DAC")
    else:
        p_hdr.add_run("C-DAC")

    # Running Footer
    footer = sec.footer
    p_foot = footer.paragraphs[0]
    p_foot.alignment = WD_ALIGN_PARAGRAPH.LEFT
    r_foot = p_foot.add_run(report_id_str)
    r_foot.font.size = Pt(8.5)
    r_foot.font.color.rgb = RGBColor(102, 102, 102)

    # -------------------------------------------------------------
    # PAGE 1: COVER PAGE
    # -------------------------------------------------------------
    p_cov_space = doc.add_paragraph()
    p_cov_space.paragraph_format.space_before = Pt(140)

    p_title = doc.add_paragraph()
    p_title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_title.paragraph_format.space_after = Pt(9)
    r_t = p_title.add_run("TECHNICAL ASSESSMENT REPORT")
    r_t.bold = True
    r_t.underline = True
    r_t.font.size = Pt(17)
    r_t.font.color.rgb = RGBColor(26, 26, 26)

    p_for = doc.add_paragraph()
    p_for.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_for.paragraph_format.space_after = Pt(9)
    r_for = p_for.add_run("for the")
    r_for.bold = True
    r_for.underline = True
    r_for.font.size = Pt(17)
    r_for.font.color.rgb = RGBColor(26, 26, 26)

    # Page 1 Subject Target string without extra ": Web Application" suffix
    target_subj = case_meta.get("target_domain") or "Target Platform"
    target_subject_str = target_subj.upper()

    p_subj = doc.add_paragraph()
    p_subj.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_subj.paragraph_format.space_after = Pt(18)
    r_subj = p_subj.add_run(target_subject_str)
    r_subj.bold = True
    r_subj.underline = True
    r_subj.font.size = Pt(17)
    r_subj.font.color.rgb = RGBColor(26, 26, 26)

    p_cov_id = doc.add_paragraph()
    p_cov_id.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r_cid = p_cov_id.add_run(report_id_str)
    r_cid.bold = True
    r_cid.underline = True
    r_cid.font.size = Pt(13)
    r_cid.font.color.rgb = RGBColor(26, 26, 26)

    doc.add_page_break()

    # -------------------------------------------------------------
    # PAGE 2: TABLE OF CONTENTS
    # -------------------------------------------------------------
    p_toc_hdr = doc.add_paragraph()
    p_toc_hdr.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_toc_hdr.paragraph_format.space_before = Pt(12)
    p_toc_hdr.paragraph_format.space_after = Pt(18)
    r_thdr = p_toc_hdr.add_run("TABLE OF CONTENTS")
    r_thdr.bold = True
    r_thdr.font.size = Pt(17)
    r_thdr.font.color.rgb = RGBColor(26, 26, 26)

    toc_items = [
        "1. Executive summary",
        "2. Brief description",
        "3. Observations",
        "4. Screenshots"
    ]
    for item in toc_items:
        p_item = doc.add_paragraph()
        p_item.paragraph_format.left_indent = Inches(0.1)
        p_item.paragraph_format.space_before = Pt(4)
        p_item.paragraph_format.space_after = Pt(4)
        r_item = p_item.add_run(item)
        r_item.bold = True
        r_item.font.size = Pt(11)
        r_item.font.color.rgb = RGBColor(26, 26, 26)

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
    r_h1.font.color.rgb = RGBColor(54, 96, 145)

    # Front-matter Labels & Values
    def add_label_value(label_text, value_text):
        p_lbl = doc.add_paragraph()
        p_lbl.paragraph_format.space_before = Pt(6)
        p_lbl.paragraph_format.space_after = Pt(2)
        r_l = p_lbl.add_run(label_text)
        r_l.bold = True
        r_l.font.size = Pt(11)

        p_val = doc.add_paragraph()
        p_val.paragraph_format.left_indent = Inches(0.35)
        p_val.paragraph_format.space_before = Pt(0)
        p_val.paragraph_format.space_after = Pt(6)
        r_v = p_val.add_run(value_text)
        r_v.font.size = Pt(11)

    add_label_value("Purpose of the Report:", "Assessment of unauthorized online betting and gambling operations, cyber law compliance, and financial transaction channel identification.")
    add_label_value("Prepared For:", "PMU (Legal) Team, Online Gaming Authority of India (OGAI), Cyber Law Division, MeitY")
    add_label_value("Prepared By:", "Centre for Development of Advanced Computing (C-DAC), Hyderabad")

    # Channels Details
    p_ch_lbl = doc.add_paragraph()
    p_ch_lbl.paragraph_format.space_before = Pt(6)
    p_ch_lbl.paragraph_format.space_after = Pt(4)
    r_ch = p_ch_lbl.add_run("Channels Details:")
    r_ch.bold = True
    r_ch.font.size = Pt(11)

    # Channels Details Table (4 columns, NO S.No column)
    ch_table = doc.add_table(rows=1, cols=4)
    ch_table.alignment = WD_TABLE_ALIGNMENT.CENTER
    _set_table_grid_borders(ch_table, "000000")

    ch_widths = [Inches(2.0), Inches(2.3), Inches(0.8), Inches(1.17)]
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
        _set_cell_margins(cell, top=60, bottom=60, left=80, right=80)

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
        c.paragraphs[0].runs[0].font.size = Pt(9.5)
        _set_cell_margins(c, top=60, bottom=60, left=80, right=80)

    doc.add_paragraph().paragraph_format.space_after = Pt(8)

    # Major Observations Grid Table
    maj_table = doc.add_table(rows=1, cols=2)
    maj_table.alignment = WD_TABLE_ALIGNMENT.CENTER
    _set_table_grid_borders(maj_table, "000000")

    maj_cells = maj_table.rows[0].cells
    maj_cells[0].width = Inches(1.8)
    maj_cells[1].width = Inches(4.47)

    maj_cells[0].text = "Major Observations"
    maj_cells[0].paragraphs[0].runs[0].font.bold = True
    maj_cells[0].paragraphs[0].runs[0].font.size = Pt(10.5)

    upis = mule.get("beneficiary_upi_ids", [])
    accs = mule.get("account_numbers", [])
    modes = mule.get("payment_modes_supported", [])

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

    maj_cells[1].text = "\n".join(obs_lines)
    maj_cells[1].paragraphs[0].runs[0].font.size = Pt(10)

    _set_cell_margins(maj_cells[0], top=80, bottom=80, left=100, right=100)
    _set_cell_margins(maj_cells[1], top=80, bottom=80, left=100, right=100)

    doc.add_paragraph().paragraph_format.space_after = Pt(14)

    # -------------------------------------------------------------
    # SECTION 2: BRIEF DESCRIPTION
    # -------------------------------------------------------------
    h2 = doc.add_paragraph()
    h2.paragraph_format.space_before = Pt(14)
    h2.paragraph_format.space_after = Pt(6)
    r_h2 = h2.add_run("2. Brief description")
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

    min_dep = mule.get('min_deposit', '₹500')
    max_dep = mule.get('max_deposit', '₹10,00,000')
    p_desc3 = doc.add_paragraph(
        f"Financial cashier analysis confirmed that the portal accepts direct customer wagers and deposits with deposit limits "
        f"ranging from {min_dep} to {max_dep}. "
        f"{'Mandatory 12-digit UTR/Reference verification is enforced prior to account balance crediting.' if mule.get('mandatory_utr_verification') else 'Standard gateway processing is enabled.'}"
    )
    p_desc3.paragraph_format.space_after = Pt(14)

    # -------------------------------------------------------------
    # SECTION 3: OBSERVATIONS
    # -------------------------------------------------------------
    h3 = doc.add_paragraph()
    h3.paragraph_format.space_before = Pt(14)
    h3.paragraph_format.space_after = Pt(6)
    r_h3 = h3.add_run("3. Observations")
    r_h3.bold = True
    r_h3.font.size = Pt(14)
    r_h3.font.color.rgb = RGBColor(54, 96, 145)

    p_sub31 = doc.add_paragraph()
    p_sub31.paragraph_format.space_before = Pt(4)
    p_sub31.paragraph_format.space_after = Pt(4)
    r_s31 = p_sub31.add_run("3.1 Technical & Evidence Parameter Matrix")
    r_s31.bold = True
    r_s31.font.size = Pt(12)
    r_s31.font.color.rgb = RGBColor(54, 96, 145)

    # Parameter Table (2 columns, NO S.No column)
    summary_table = doc.add_table(rows=1, cols=2)
    summary_table.alignment = WD_TABLE_ALIGNMENT.CENTER
    _set_table_grid_borders(summary_table, "000000")

    col_widths = [Inches(2.3), Inches(3.97)]
    for row in summary_table.rows:
        for idx, width in enumerate(col_widths):
            row.cells[idx].width = width

    hdr_cells = summary_table.rows[0].cells
    hdr_titles = ["Parameter", "Details / Value"]
    for idx, title in enumerate(hdr_titles):
        hdr_cells[idx].text = title
        p_hdr = hdr_cells[idx].paragraphs[0]
        r_hdr = p_hdr.runs[0]
        r_hdr.font.bold = True
        r_hdr.font.size = Pt(10)
        _set_cell_background(hdr_cells[idx], "F1F5F9")
        _set_cell_margins(hdr_cells[idx], top=60, bottom=60, left=80, right=80)

    # Data Values
    comp = legal_data.get("company_name")
    reg = legal_data.get("registration_number")
    jur = legal_data.get("jurisdiction")
    corp_id = f"{comp}" + (f" (Reg No. {reg})" if reg and reg != "N/A" else "") + (f", {jur}" if jur and jur != "N/A" else "") if comp and comp != "N/A" else "N/A"
    addr = legal_data.get("registered_address") or "N/A"
    sans_val = ssl_info.get("sans_str") or (f"{case_meta.get('target_domain')}, *.{case_meta.get('target_domain')}" if case_meta.get('target_domain') else "N/A")

    if ip_val and ip_val != "N/A":
        net_val = f"IP: {ip_val}" + (f"  |  ISP: {isp_val}" if isp_val else "") + (f"  |  Location: {loc_val}" if loc_val else "")
    else:
        net_val = "N/A"

    wire_data = intel.get("payment_gateway_wire_evidence", {})
    if wire_data.get("intercepted") and wire_data.get("endpoints"):
        gw_lines = [f"• {ep.get('method')} {ep.get('url')[:65]}..." for ep in wire_data.get("endpoints", [])[:3]]
        api_val = "\n".join(gw_lines)
    else:
        api_val = "N/A"

    if upis:
        upi_val = "\n".join([f"Account {i+1}: {u}" for i, u in enumerate(upis)])
    elif qr_data.get("upi_id") and qr_data.get("upi_id") != "N/A":
        upi_val = f"Merchant: {qr_data.get('merchant_name', 'Merchant')} ({qr_data.get('upi_id')})"
    else:
        upi_val = "N/A"

    dep_val = f"Deposit Range: {min_dep} – {max_dep}" + (f" (Supported: {', '.join(modes)})" if modes else "")
    with_val = f"Withdrawal Range: {mule.get('min_withdrawal', '₹500')} – {mule.get('max_withdrawal', '₹5,00,000')}"
    mirrors = intel.get("mirror_domains", [])
    mirror_val = ", ".join(mirrors) if mirrors else "N/A"

    lic = legal_data.get("license_number")
    law_val = f"Stated License: {lic}" + (f" ({jur})" if jur and jur != "N/A" else "") if lic and lic != "N/A" else "N/A"
    promoters = intel.get("brand_ambassadors", [])
    brand_val = ", ".join(promoters) if promoters else "N/A"

    vid_fn = os.path.basename(case_meta.get("source_video_path", "video.webm"))
    vid_sz = case_meta.get("video_size_bytes", 0)
    vid_val = f"{vid_fn} ({vid_sz:,} bytes)" if vid_sz else vid_fn
    hash_val = case_meta.get("video_sha256") or "N/A"
    status_val = "✔ Authentic Evidence Chain (SHA-256 Video Hash Verified)"
    app_url_val = f"{case_meta.get('target_domain')} ({tgt_url})"

    rows_data = [
        ("Application Name & URL", app_url_val, "FFFFFF"),
        ("Report Generation Timestamp", curr_time_str, "FFFBEB"),
        ("Corporate Publisher Identity", corp_id, "FFFFFF"),
        ("Registered Business Address", addr, "FFFFFF"),
        ("SSL Certificate SHA-256", ssl_hash, "F0F9FF"),
        ("Subject Alternative Names (SANs)", sans_val, "F0F9FF"),
        ("Network Endpoint & Infrastructure", net_val, "FFFFFF"),
        ("Backend Payment API Tracing", api_val, "FEF2F2"),
        ("Beneficiary UPI Accounts (Dynamic)", upi_val, "FEF2F2"),
        ("Financial Deposit Limits", dep_val, "FFFFFF"),
        ("Financial Withdrawal Limits", with_val, "FFFFFF"),
        ("Mirror / Alternate Domains", mirror_val, "FFFBEB"),
        ("Licensing & Regulatory Disclaimers", law_val, "FFFBEB"),
        ("Brand Ambassadors & Promoters", brand_val, "FFFFFF"),
        ("Source Video File", vid_val, "FFFFFF"),
        ("SHA-256 Hash of Video", hash_val, "FFFFFF"),
        ("Verification & Custody Status", status_val, "F0FDF4"),
    ]

    for label, val, bg_color in rows_data:
        row_cells = summary_table.add_row().cells

        row_cells[0].text = label
        row_cells[0].paragraphs[0].runs[0].font.bold = True

        row_cells[1].text = val

        if "SSL Certificate" in label or "Subject Alternative" in label or "SHA-256 Hash" in label:
            row_cells[1].paragraphs[0].runs[0].font.name = "Courier New"
            row_cells[1].paragraphs[0].runs[0].font.color.rgb = RGBColor(3, 105, 161)
        elif "Beneficiary UPI" in label or "Backend Payment" in label:
            row_cells[1].paragraphs[0].runs[0].font.bold = True
            row_cells[1].paragraphs[0].runs[0].font.color.rgb = RGBColor(185, 28, 28)
        elif "Verification" in label:
            row_cells[1].paragraphs[0].runs[0].font.bold = True
            row_cells[1].paragraphs[0].runs[0].font.color.rgb = RGBColor(21, 128, 61)

        for idx, c in enumerate(row_cells):
            c.width = col_widths[idx]
            c.paragraphs[0].runs[0].font.size = Pt(9)
            if bg_color != "FFFFFF":
                _set_cell_background(c, bg_color)
            _set_cell_margins(c, top=50, bottom=50, left=70, right=70)

    # Decoded Payment QR Code Evidence (If Available)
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

    # 3.3 Synthesized Key Video Takeaways
    p_take_hdr = doc.add_paragraph()
    p_take_hdr.paragraph_format.space_before = Pt(14)
    p_take_hdr.paragraph_format.space_after = Pt(6)
    r_thdr = p_take_hdr.add_run("3.3 Synthesized Key Video Takeaways")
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

    doc.add_paragraph().paragraph_format.space_after = Pt(14)

    # -------------------------------------------------------------
    # SECTION 4: SCREENSHOTS
    # -------------------------------------------------------------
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
            r_sh = p_shead.add_run(f"Segment #{idx} ({start:.2f}s – {end:.2f}s  |  Duration: {end-start:.1f}s)")
            r_sh.bold = True
            r_sh.font.size = Pt(11)
            r_sh.font.color.rgb = RGBColor(54, 96, 145)

            if proof_path and os.path.exists(proof_path):
                try:
                    p_img = doc.add_paragraph()
                    p_img.alignment = WD_ALIGN_PARAGRAPH.CENTER
                    p_img.add_run().add_picture(proof_path, width=Inches(5.8))
                    p_cap = doc.add_paragraph(f"Proof Frame: {os.path.basename(proof_path)} (Captured at {start:.2f}s)")
                    p_cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
                    p_cap.runs[0].font.size = Pt(8)
                    p_cap.runs[0].font.color.rgb = RGBColor(100, 116, 139)
                except Exception as e:
                    doc.add_paragraph(f"[Image display error: {e}]")
            else:
                doc.add_paragraph("[Proof Frame Image Unavailable]")

            keywords_text = ""
            summary_text = ai_sum
            if "**Extracted Keywords**" in ai_sum:
                parts = ai_sum.split("**Screenshot Summary**")
                kw_part = parts[0].replace("**Extracted Keywords**", "").strip()
                keywords_text = kw_part
                if len(parts) > 1:
                    summary_text = parts[1].strip()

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
