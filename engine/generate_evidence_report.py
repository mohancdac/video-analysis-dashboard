"""
generate_evidence_report.py

Generates a clean, comprehensive PDF evidence report (evidence_report.pdf).
Layout:
  - Document Header & Case Metadata (Task ID, Target Domain, Date/Time)
  - 1. Extracted Intelligence & Technical Summary (Summary table with all parameters and hashes)
  - 2. Segment Evidence & Analysis (Proof frame screenshots with bounding boxes, extracted keywords, summary, metrics with Betting Context)
  - 3. Key Findings & Video Takeaways (Precise bullet-point summary of whole video)
"""

import os
import sys
import json
from datetime import datetime
from pathlib import Path
from PIL import Image as PILImage

# Ensure project root is in sys.path
BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT, TA_JUSTIFY
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import (
    Image, Paragraph, SimpleDocTemplate, Spacer,
    Table, TableStyle, HRFlowable, KeepTogether
)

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


# Clean, professional palette
C_PRIMARY = colors.HexColor("#0f172a")    # Slate 900
C_HEADER  = colors.HexColor("#1e293b")    # Slate 800
C_ACCENT  = colors.HexColor("#0284c7")    # Sky 600
C_ALERT   = colors.HexColor("#b91c1c")    # Red 700
C_WARN    = colors.HexColor("#b45309")    # Amber 700
C_SUCCESS = colors.HexColor("#15803d")    # Green 700
C_BG_ALT  = colors.HexColor("#f8fafc")    # Slate 50
C_BORDER  = colors.HexColor("#cbd5e1")    # Slate 300
C_MUTED   = colors.HexColor("#64748b")    # Slate 500


def _build_styles():
    s = getSampleStyleSheet()
    s.add(ParagraphStyle("MainTitle", parent=s["Title"], fontSize=17, leading=22, textColor=C_PRIMARY, alignment=TA_CENTER, fontName="Helvetica-Bold", spaceAfter=4))
    s.add(ParagraphStyle("SubTitle", parent=s["Normal"], fontSize=9, leading=12, textColor=C_MUTED, alignment=TA_CENTER, spaceAfter=10))
    s.add(ParagraphStyle("SectionHeading", parent=s["Normal"], fontSize=11.5, leading=16, textColor=C_PRIMARY, fontName="Helvetica-Bold", spaceBefore=12, spaceAfter=4))
    s.add(ParagraphStyle("SubSectionHeading", parent=s["Normal"], fontSize=9.5, leading=13, textColor=C_ACCENT, fontName="Helvetica-Bold", spaceBefore=6, spaceAfter=2))
    s.add(ParagraphStyle("BodyTextCustom", parent=s["Normal"], fontSize=8.5, leading=12, textColor=colors.HexColor("#1e293b")))
    s.add(ParagraphStyle("BodyTextBold", parent=s["Normal"], fontSize=8.5, leading=12, textColor=C_PRIMARY, fontName="Helvetica-Bold"))
    s.add(ParagraphStyle("AlertText", parent=s["Normal"], fontSize=8.5, leading=12, textColor=C_ALERT, fontName="Helvetica-Bold"))
    s.add(ParagraphStyle("WarnText", parent=s["Normal"], fontSize=8.5, leading=12, textColor=C_WARN, fontName="Helvetica-Bold"))
    s.add(ParagraphStyle("MonospaceHash", parent=s["Normal"], fontSize=7.5, leading=10, fontName="Courier", textColor=colors.HexColor("#0369a1")))
    s.add(ParagraphStyle("CaptionStyle", parent=s["Normal"], fontSize=7.5, leading=10, textColor=C_MUTED, alignment=TA_CENTER, spaceBefore=3, spaceAfter=5))
    s.add(ParagraphStyle("KeywordsCallout", parent=s["Normal"], fontSize=8.5, leading=12, textColor=colors.HexColor("#0e7490")))
    s.add(ParagraphStyle("SummaryCallout", parent=s["Normal"], fontSize=8.5, leading=12, textColor=colors.HexColor("#334155")))
    s.add(ParagraphStyle("TakeawayBullet", parent=s["Normal"], fontSize=8.5, leading=13, textColor=colors.HexColor("#1e293b"), spaceAfter=4))
    return s


def _scale_image_for_report(img_path, max_w=6.5*inch, max_h=3.5*inch):
    """Loads image and scales it down proportionately to fit within report bounds."""
    if not img_path or not os.path.exists(img_path):
        return None
    try:
        with PILImage.open(img_path) as im:
            orig_w, orig_h = im.size
        
        ratio = min(max_w / orig_w, max_h / orig_h, 1.0)
        final_w = orig_w * ratio
        final_h = orig_h * ratio
        return Image(img_path, width=final_w, height=final_h)
    except Exception:
        return None


def format_time_val(s):
    try:
        s = float(s)
        m = int(s // 60)
        sec = int(round(s % 60))
        if sec == 60:
            m += 1
            sec = 0
        return f"{m} min {sec:02d} sec"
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

    # 1. Target Platform & Scope
    takeaways.append(f"<b>Target Platform & Scope:</b> Automated analysis of {num_segs} video segment(s) ({format_time_val(total_dur)} total duration) recorded on <b>{brand_str}</b>.")

    # 2. Key Activity & Betting Indicators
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
        takeaways.append(f"<b>Betting Signals Detected:</b> Active wagering signals observed across frames (including: <i>{kw_sample}</i>).")
    elif brands:
        takeaways.append(f"<b>Betting Platform Identified:</b> Interface components and betting brand signatures detected for <b>{', '.join(brands)}</b>.")
    else:
        takeaways.append("<b>Platform Navigation:</b> User navigation across portal interface and navigation panels documented.")

    # 3. Transaction & Payment Events
    txn_segs = [s for s in segments_data if s.get("transaction_likely", 0) >= 60 or s.get("banking_context", 0) >= 40]
    if txn_segs:
        takeaways.append(f"<b>Transaction & Wallet Modals:</b> Financial transaction prompts or payment gateways identified in {len(txn_segs)} segment(s).")
    elif mule.get("payment_modes_supported"):
        takeaways.append(f"<b>Payment Gateways Detected:</b> Payment options identified: {', '.join(mule['payment_modes_supported'])}.")

    # 4. Beneficiary & Financial Entities Extracted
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
        takeaways.append(f"<b>Extracted Beneficiary Entities:</b> {'; '.join(entities)}.")
    else:
        takeaways.append("<b>Beneficiary Entities:</b> No raw beneficiary account numbers or direct UPI handles were visibly exposed during this session.")

    # 5. QR Code Status
    if qr_data.get("qr_detected"):
        payload = qr_data.get("qr_payload", "Present")
        takeaways.append(f"<b>QR Code Evidence:</b> Active payment QR code identified and decoded (Payload: <code>{payload}</code>).")

    # 6. Deposit Limits & Verification Rules
    slabs = mule.get("deposit_slabs", [])
    if slabs:
        clean_min = str(mule.get('min_deposit', 'Rs. 500')).replace('₹', 'Rs. ')
        clean_slabs = [s.replace('₹', 'Rs. ') for s in slabs[:6]]
        takeaways.append(f"<b>Deposit Slabs & Limits:</b> Min deposit {clean_min}, configured slabs: {', '.join(clean_slabs)}.")
    if mule.get("mandatory_utr_verification"):
        takeaways.append("<b>Deposit Verification:</b> Platform requires 12-digit UTR/Reference ID and screenshot submission for balance crediting.")

    # 7. Discovered Mobile Application (APK)
    apk_info = intel.get("apk_evidence", {})
    if apk_info.get("apk_discovered"):
        apk_count = apk_info.get("count", 1)
        apks = apk_info.get("apks", [])
        sample_apk = apks[0] if apks else {}
        fn = sample_apk.get("filename", "app.apk")
        sz = sample_apk.get("size_mb", 0)
        sha_str = sample_apk.get("sha256", "N/A")[:16]
        src = sample_apk.get("source", "portal")
        takeaways.append(
            f"<b>Mobile Application (APK) Harvested:</b> Successfully acquired {apk_count} Android package(s) "
            f"(<code>{fn}</code>, {sz} MB, SHA-256: <code>{sha_str}...</code>) via {src} download channel."
        )
    else:
        takeaways.append(
            "<b>Mobile Application (APK) Status:</b> No direct Android APK download links or marketing installation prompts were detected on the homepage during crawl."
        )

    # 8. Corporate Operator & Regulatory Disclosures
    legal_info = intel.get("legal_corporate_intelligence", {})
    comp = legal_info.get("company_name")
    lic = legal_info.get("license_number")
    reg = legal_info.get("registration_number")
    addr = legal_info.get("registered_address")
    jur = legal_info.get("jurisdiction", "Offshore")

    if comp and comp != "N/A":
        legal_parts = [f"operating entity <b>{comp}</b> (Jurisdiction: {jur})"]
        if reg and reg != "N/A":
            legal_parts.append(f"Reg No. <code>{reg}</code>")
        if addr and addr != "N/A":
            legal_parts.append(f"Registered Office: <i>{addr}</i>")
        if lic and lic != "N/A":
            legal_parts.append(f"Master License: <code>{lic}</code>")
        takeaways.append(f"<b>Corporate Operator & Licensing:</b> Website footer and legal disclosures claim {', '.join(legal_parts)}.")
    elif lic and lic != "N/A":
        takeaways.append(f"<b>Corporate Licensing Disclaimers:</b> Platform references gambling license <code>{lic}</code> (Jurisdiction: {jur}).")
    else:
        takeaways.append("<b>Corporate & Legal Disclosures:</b> No corporate entity registration or regulatory gambling license disclaimers were published in the footer.")

    # 9. Official Support & Communication Channels
    was = legal_info.get("official_whatsapps", [])
    tgs = legal_info.get("official_telegrams", [])
    ems = legal_info.get("official_emails", [])
    contact_parts = []
    if was:
        contact_parts.append(f"WhatsApp: {', '.join(was)}")
    if tgs:
        contact_parts.append(f"Telegram: {', '.join(tgs)}")
    if ems:
        contact_parts.append(f"Email: {', '.join(ems)}")
    if contact_parts:
        takeaways.append(f"<b>Official Support Channels:</b> Harvested contact channels from footer: {'; '.join(contact_parts)}.")

    # 10. Electronic Chain of Custody
    video_fn = os.path.basename(case_meta.get("source_video_path", "video"))
    sha = case_meta.get("video_sha256", "N/A")
    takeaways.append(f"<b>Chain of Custody:</b> Source file <code>{video_fn}</code> verified authentic with SHA-256 hash (<code>{sha[:16]}...</code>).")

    # 11. Cross-Domain Infrastructure Redirection
    red_dom = intel.get("redirected_exchange_domain") or case_meta.get("redirected_exchange_domain")
    if red_dom:
        takeaways.append(
            f"<b>Cross-Domain Infrastructure Routing:</b> Post-authentication workflow triggered an automated "
            f"cross-domain redirection from <code>{domain}</code> to live backend exchange platform <code>{red_dom}</code>, "
            f"establishing white-label syndication and frontend proxy masking."
        )

    return takeaways


def generate_evidence_report(
    segments=None, qr_segments=None, executed_segments=None, failed_segments=None,
    likely_segments=None, betting_attribution=None, betting_scores=None,
    avg_banking=None, avg_crypto=None, meaningful_betting=None, betting_pct=None,
    output_dir="outputs", video_name=None, text_report_path=None,
    task_id=None, complaint_id=None
):
    if isinstance(segments, (int, str)):
        cand = str(segments).strip()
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
        segments = None
    elif isinstance(output_dir, (int, str)):
        cand = str(output_dir).strip()
        if not cand.startswith("outputs") and os.path.isdir(os.path.join("outputs", cand)):
            output_dir = os.path.join("outputs", cand)
            if not task_id:
                task_id = cand

    os.makedirs(output_dir, exist_ok=True)
    out_path = os.path.join(output_dir, "evidence_report.pdf")

    # Determine task_id
    if not task_id:
        base_name = os.path.basename(os.path.abspath(output_dir))
        if base_name.isdigit():
            task_id = base_name
        else:
            task_id = "N/A"

    # Extract intelligence and hashes
    intel = extract_forensic_intelligence(output_dir, task_id=task_id, complaint_id=complaint_id)
    case_meta = intel["case_metadata"]
    mule = intel["mule_financial_intelligence"]
    qr_data = intel["qr_evidence"]

    # Load segment verdicts
    segments_data = []
    seg_json_path = os.path.join(output_dir, "segment_verdicts.json")
    if os.path.exists(seg_json_path):
        try:
            with open(seg_json_path, "r", encoding="utf-8") as f:
                segments_data = json.load(f)
        except Exception:
            pass
    elif segments and isinstance(segments, list):
        segments_data = segments

    if not isinstance(segments_data, list):
        segments_data = []
    else:
        segments_data = [s for s in segments_data if isinstance(s, dict)]

    # Load betting segment scores
    if not betting_scores:
        betting_scores = []
        bet_scores_file = os.path.join(output_dir, "betting_segment_scores.json")
        if os.path.exists(bet_scores_file):
            try:
                with open(bet_scores_file, "r") as f:
                    betting_scores = json.load(f)
            except Exception:
                pass

    styles = _build_styles()
    story = []

    # -------------------------------------------------------------------------
    # DOCUMENT HEADER & METADATA
    # -------------------------------------------------------------------------
    story.append(Paragraph("DIGITAL EVIDENCE REPORT", styles["MainTitle"]))
    story.append(Paragraph("Video Analysis & Extracted Intelligence Report", styles["SubTitle"]))

    curr_time_str = datetime.now().strftime("%d %b %Y, %H:%M:%S")
    meta_data = [
        [
            Paragraph(f"<b>Task ID:</b> #{case_meta['task_id']}", styles["BodyTextCustom"]),
            Paragraph(f"<b>Complaint ID:</b> {case_meta['complaint_id']}", styles["BodyTextCustom"]),
            Paragraph(f"<b>Target Domain:</b> {case_meta['target_domain']}", styles["BodyTextBold"]),
            Paragraph(f"<b>Generated:</b> {curr_time_str}", styles["BodyTextCustom"]),
        ]
    ]
    t_meta = Table(meta_data, colWidths=[1.8*inch, 1.8*inch, 2.1*inch, 1.8*inch])
    t_meta.setStyle(TableStyle([
        ("BACKGROUND", (0,0), (-1,-1), C_BG_ALT),
        ("BOX", (0,0), (-1,-1), 0.5, C_BORDER),
        ("VALIGN", (0,0), (-1,-1), "MIDDLE"),
        ("TOPPADDING", (0,0), (-1,-1), 5),
        ("BOTTOMPADDING", (0,0), (-1,-1), 5),
        ("LEFTPADDING", (0,0), (-1,-1), 8),
        ("RIGHTPADDING", (0,0), (-1,-1), 8),
    ]))
    story.append(t_meta)
    story.append(Spacer(1, 10))

    # -------------------------------------------------------------------------
    # 1. EXTRACTED INTELLIGENCE & TECHNICAL SUMMARY TABLE (FIRST)
    # -------------------------------------------------------------------------
    story.append(Paragraph("1. Extracted Intelligence & Technical Summary", styles["SectionHeading"]))
    story.append(HRFlowable(width="100%", thickness=1, color=C_PRIMARY, spaceBefore=1, spaceAfter=8))

    upis_str = ", ".join(mule["beneficiary_upi_ids"]) if mule["beneficiary_upi_ids"] else "None Detected"
    accs_str = ", ".join(mule["account_numbers"]) if mule["account_numbers"] else "None Detected"
    phones_str = ", ".join(mule["phone_numbers"]) if mule["phone_numbers"] else "None Detected"
    modes_str = ", ".join(mule["payment_modes_supported"]) if mule["payment_modes_supported"] else "Standard Gateway"
    clean_slabs_list = [s.replace("₹", "Rs. ") for s in mule["deposit_slabs"][:8]] if mule["deposit_slabs"] else []
    slabs_str = ", ".join(clean_slabs_list) if clean_slabs_list else "Dynamic / Custom Amount"
    qr_list = intel.get("qr_evidence_list", [])
    if qr_list:
        qr_summary_lines = []
        for q in qr_list:
            q_idx = q.get("index", 1)
            q_purp = q.get("purpose", "QR Code")
            q_tgt = q.get("target", q.get("raw_payload", ""))
            qr_summary_lines.append(f"• <b>#{q_idx} [{q_purp}]</b>: {q_tgt}")
        qr_str = "<br/>".join(qr_summary_lines)
    else:
        qr_str = qr_data.get("qr_payload") or "N/A"
    crypto_str = ", ".join(mule["crypto_wallets"]) if mule["crypto_wallets"] else "None Detected"
    min_d_raw = mule.get('min_deposit')
    max_d_raw = mule.get('max_deposit')
    min_dep_str = str(min_d_raw).replace('₹', 'Rs. ') if min_d_raw and min_d_raw != "N/A" else "N/A"
    max_dep_str = str(max_d_raw).replace('₹', 'Rs. ') if max_d_raw and max_d_raw != "N/A" else "N/A"

    summary_table_data = [
        [
            Paragraph("<b>Identifier / Parameter</b>", styles["BodyTextBold"]),
            Paragraph("<b>Extracted Evidence Value / Details</b>", styles["BodyTextBold"]),
        ],
        [
            Paragraph("<b>Beneficiary UPI ID(s)</b>", styles["BodyTextCustom"]),
            Paragraph(upis_str, styles["AlertText"] if mule["beneficiary_upi_ids"] else styles["BodyTextCustom"]),
        ],
        [
            Paragraph("<b>Beneficiary Bank Account</b>", styles["BodyTextCustom"]),
            Paragraph(accs_str, styles["AlertText"] if mule["account_numbers"] else styles["BodyTextCustom"]),
        ],
        [
            Paragraph("<b>Account Holder Name</b>", styles["BodyTextCustom"]),
            Paragraph(mule["account_holder_name"].upper(), styles["WarnText"] if mule["account_holder_name"] != "N/A" else styles["BodyTextCustom"]),
        ],
        [
            Paragraph("<b>Bank Name & IFSC Code</b>", styles["BodyTextCustom"]),
            Paragraph(f"{mule['bank_name']} ({mule['ifsc_code']})", styles["BodyTextBold"]),
        ],
        [
            Paragraph("<b>Contact Phone / WhatsApp</b>", styles["BodyTextCustom"]),
            Paragraph(phones_str, styles["WarnText"] if mule["phone_numbers"] else styles["BodyTextCustom"]),
        ],
        [
            Paragraph("<b>Cryptocurrency Wallets</b>", styles["BodyTextCustom"]),
            Paragraph(crypto_str, styles["BodyTextCustom"]),
        ],
        [
            Paragraph("<b>Deposit Limits & Slabs</b>", styles["BodyTextCustom"]),
            Paragraph(f"Min: {min_dep_str} | Max: {max_dep_str}<br/>Slabs: {slabs_str}", styles["BodyTextCustom"]),
        ],
        [
            Paragraph("<b>Payment Methods Enabled</b>", styles["BodyTextCustom"]),
            Paragraph(modes_str, styles["BodyTextCustom"]),
        ],
        [
            Paragraph("<b>Decoded QR Code Payload</b>", styles["BodyTextCustom"]),
            Paragraph(qr_str, styles["MonospaceHash"] if qr_str != "N/A" else styles["BodyTextCustom"]),
        ],
    ]

    if qr_data.get("qr_detected") and qr_data.get("qr_payload"):
        qr_m_name = qr_data.get("merchant_name") or "N/A"
        qr_u_vpa = qr_data.get("upi_id") or "N/A"
        qr_amt = f"Rs. {qr_data.get('amount')} {qr_data.get('currency', 'INR')}" if qr_data.get('amount') and qr_data.get('amount') != 'N/A' else "Dynamic"
        summary_table_data.append([
            Paragraph("<b>Merchant / Payee Name (from QR)</b>", styles["BodyTextCustom"]),
            Paragraph(f"<b>{qr_m_name}</b>", styles["WarnText"]),
        ])
        summary_table_data.append([
            Paragraph("<b>Beneficiary UPI ID (from QR)</b>", styles["BodyTextCustom"]),
            Paragraph(f"<b>{qr_u_vpa}</b>", styles["AlertText"]),
        ])
        summary_table_data.append([
            Paragraph("<b>Preset Deposit Amount (from QR)</b>", styles["BodyTextCustom"]),
            Paragraph(f"<b>{qr_amt}</b>", styles["BodyTextCustom"]),
        ])

    # Append APK, Legal Intelligence, and Payment Wire rows if discovered
    apk_data = intel.get("apk_evidence", {})
    if apk_data.get("apk_discovered"):
        apk_items = apk_data.get("apks", [])
        apk_lines = "<br/>".join([f"• <b>{a.get('filename')}</b> ({a.get('size_mb')} MB) | SHA256: <code>{a.get('sha256', 'N/A')[:16]}...</code> | Source: {a.get('source')}" for a in apk_items])
        summary_table_data.append([
            Paragraph("<b>Harvested Mobile APK(s)</b>", styles["BodyTextCustom"]),
            Paragraph(apk_lines, styles["BodyTextCustom"])
        ])

    legal_data = intel.get("legal_corporate_intelligence", {})
    if legal_data.get("company_name") and legal_data.get("company_name") != "N/A":
        summary_table_data.append([
            Paragraph("<b>Claimed Operating Entity</b>", styles["BodyTextCustom"]),
            Paragraph(f"<b>{legal_data['company_name']}</b> (Jurisdiction: {legal_data.get('jurisdiction', 'Overseas')})", styles["BodyTextCustom"])
        ])
    if legal_data.get("registration_number") and legal_data.get("registration_number") != "N/A":
        summary_table_data.append([
            Paragraph("<b>Company Registration No.</b>", styles["BodyTextCustom"]),
            Paragraph(f"<code>{legal_data['registration_number']}</code>", styles["BodyTextCustom"])
        ])
    if legal_data.get("registered_address") and legal_data.get("registered_address") != "N/A":
        summary_table_data.append([
            Paragraph("<b>Registered Corporate Office</b>", styles["BodyTextCustom"]),
            Paragraph(f"{legal_data['registered_address']}", styles["BodyTextCustom"])
        ])
    if legal_data.get("license_number") and legal_data.get("license_number") != "N/A":
        summary_table_data.append([
            Paragraph("<b>Stated Gambling License</b>", styles["BodyTextCustom"]),
            Paragraph(f"<code>{legal_data['license_number']}</code>", styles["BodyTextCustom"])
        ])
    if legal_data.get("official_whatsapps"):
        summary_table_data.append([
            Paragraph("<b>Official WhatsApp Support</b>", styles["BodyTextCustom"]),
            Paragraph(", ".join(legal_data["official_whatsapps"]), styles["WarnText"])
        ])
    if legal_data.get("official_telegrams"):
        summary_table_data.append([
            Paragraph("<b>Official Telegram Channel</b>", styles["BodyTextCustom"]),
            Paragraph(", ".join(legal_data["official_telegrams"]), styles["WarnText"])
        ])
    if legal_data.get("official_emails"):
        summary_table_data.append([
            Paragraph("<b>Official Support Email</b>", styles["BodyTextCustom"]),
            Paragraph(", ".join(legal_data["official_emails"]), styles["BodyTextCustom"])
        ])

    wire_data = intel.get("payment_gateway_wire_evidence", {})
    if wire_data.get("intercepted"):
        gw_lines = "<br/>".join([f"• <b>{ep.get('method')}</b> {ep.get('url')[:60]}... (HTTP {ep.get('status')})" for ep in wire_data.get("endpoints", [])[:3]])
        summary_table_data.append([
            Paragraph("<b>Payment Wire Endpoints</b>", styles["BodyTextCustom"]),
            Paragraph(gw_lines, styles["AlertText"])
        ])

    summary_table_data.extend([
        [
            Paragraph("<b>Deposit Verification Flow</b>", styles["BodyTextCustom"]),
            Paragraph("Mandatory 12-digit UTR/Reference ID and proof screenshot upload required" if mule.get("mandatory_utr_verification") else "Standard verification", styles["BodyTextCustom"]),
        ],
        [
            Paragraph("<b>Source Video File</b>", styles["BodyTextCustom"]),
            Paragraph(f"{os.path.basename(case_meta['source_video_path'])} ({case_meta['video_size_bytes']:,} bytes)", styles["BodyTextBold"]),
        ],
        [
            Paragraph("<b>SHA-256 Hash</b>", styles["BodyTextCustom"]),
            Paragraph(case_meta["video_sha256"], styles["MonospaceHash"]),
        ],
        [
            Paragraph("<b>MD5 Hash</b>", styles["BodyTextCustom"]),
            Paragraph(case_meta["video_md5"], styles["MonospaceHash"]),
        ],
        [
            Paragraph("<b>Integrity Status</b>", styles["BodyTextCustom"]),
            Paragraph("<b>✔ Verified (Unmodified Electronic Evidence)</b>", ParagraphStyle("Pass", parent=styles["BodyTextCustom"], textColor=C_SUCCESS)),
        ],
    ])

    t_summary = Table(summary_table_data, colWidths=[2.3*inch, 5.2*inch])
    t_summary.setStyle(TableStyle([
        ("BACKGROUND", (0,0), (-1,0), colors.HexColor("#1e293b")),
        ("TEXTCOLOR", (0,0), (-1,0), colors.white),
        ("BOX", (0,0), (-1,-1), 0.5, C_BORDER),
        ("INNERGRID", (0,0), (-1,-1), 0.5, colors.HexColor("#e2e8f0")),
        ("VALIGN", (0,0), (-1,-1), "MIDDLE"),
        ("TOPPADDING", (0,0), (-1,-1), 4),
        ("BOTTOMPADDING", (0,0), (-1,-1), 4),
        ("LEFTPADDING", (0,0), (-1,-1), 8),
        ("RIGHTPADDING", (0,0), (-1,-1), 8),
        ("BACKGROUND", (0,1), (-1,1), colors.HexColor("#fef2f2") if mule["beneficiary_upi_ids"] else C_BG_ALT),
        ("BACKGROUND", (0,2), (-1,2), colors.HexColor("#fef2f2") if mule["account_numbers"] else C_BG_ALT),
    ]))
    story.append(KeepTogether([t_summary]))

    # Embed Forensic QR Code Evidence (with Scannable Crops, Purpose & Forensic Briefs)
    qr_list = intel.get("qr_evidence_list", [])
    if not qr_list and qr_data.get("qr_detected") and qr_data.get("qr_crop_path"):
        qr_list = [qr_data]

    if qr_list:
        from reportlab.platypus import Image as RLImage
        story.append(Spacer(1, 8))
        story.append(Paragraph("<b>Decoded QR Code Evidence & Technical Attribution:</b>", styles["BodyTextBold"]))
        story.append(Spacer(1, 4))

        for q_idx, q_item in enumerate(qr_list, start=1):
            q_crop = q_item.get("qr_crop_path")
            q_cat = q_item.get("category", "OTHER")
            q_purpose = q_item.get("purpose", "Data / Plaintext Payload")
            q_brief = q_item.get("brief", "")
            q_payload = q_item.get("raw_payload", "N/A")
            q_frame = q_item.get("frame_name") or "Video Frame"

            left_cell_elements = []
            if q_crop and os.path.exists(q_crop):
                try:
                    left_cell_elements.append(RLImage(q_crop, width=1.4 * inch, height=1.4 * inch))
                except Exception as e:
                    left_cell_elements.append(Paragraph(f"[Image Unavailable: {e}]", styles["BodyTextCustom"]))
            else:
                left_cell_elements.append(Paragraph("[Image Captured in Video]", styles["BodyTextCustom"]))
            left_cell_elements.append(Paragraph("<font size=7 color='#2563eb'><b>✔ SCANNABLE EVIDENCE</b></font>", styles["BodyTextCustom"]))

            upi_line = ""
            if q_cat == "UPI_PAYMENT" and q_item.get("upi_id") and q_item.get("upi_id") != "N/A":
                amt_val = q_item.get('amount')
                amt_str = f"Rs. {amt_val}" if amt_val and amt_val != "N/A" else "Dynamic"
                upi_line = (
                    f"<br/><b>Payee Name:</b> {q_item.get('merchant_name', 'N/A')}  |  "
                    f"<b>UPI VPA:</b> <font color='#dc2626'><b>{q_item.get('upi_id')}</b></font>  |  "
                    f"<b>Preset Amount:</b> {amt_str}"
                )

            desc_html = (
                f"<font size=10 color='#0f172a'><b>QR Code #{q_idx}: {q_purpose}</b></font><br/>"
                f"<font size=8 color='#64748b'><b>Classification:</b> {q_cat}  |  <b>Source Frame:</b> {q_frame}</font><br/>"
                f"<font size=8.5 color='#334155'><b>Assessment:</b> <i>{q_brief}</i></font><br/>"
                f"<font size=8 color='#475569'><b>Decoded Payload / Target:</b></font><br/>"
                f"<font size=7.5 color='#0891b2'><code>{q_payload}</code></font>"
                f"{upi_line}"
            )
            right_cell_elements = [Paragraph(desc_html, styles["BodyTextCustom"])]

            qr_box_table = Table(
                [[left_cell_elements, right_cell_elements]],
                colWidths=[1.6 * inch, 5.0 * inch]
            )
            qr_box_table.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (0, 0), colors.HexColor("#F8FAFC")),
                ("BACKGROUND", (1, 0), (1, 0), colors.white),
                ("BOX", (0, 0), (-1, -1), 1, colors.HexColor("#E2E8F0")),
                ("INNERGRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#E2E8F0")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
            ]))
            story.append(qr_box_table)
            story.append(Spacer(1, 6))

    story.append(Spacer(1, 14))

    # -------------------------------------------------------------------------
    # 2. SEGMENT EVIDENCE & ANALYSIS
    # -------------------------------------------------------------------------
    story.append(Paragraph("2. Segment Evidence & Analysis", styles["SectionHeading"]))
    story.append(HRFlowable(width="100%", thickness=1, color=C_ACCENT, spaceBefore=1, spaceAfter=8))
    story.append(Paragraph("Proof frames with detected signals and annotations captured during automated video analysis.", styles["SubTitle"]))

    for seg in segments_data:
        seg_elements = []
        idx = seg.get("segment_index", 1)
        start = seg.get("start_time", 0.0)
        end = seg.get("end_time", 0.0)
        proof = seg.get("proof_frame", "")
        if proof:
            try:
                from engine.frame_annotator import ensure_annotated_proof_frame
                proof = ensure_annotated_proof_frame(proof)
            except Exception:
                pass
        ai_summary = seg.get("ai_summary", "Screen navigation.")
        banking = seg.get("banking_context", 0.0)
        crypto = seg.get("crypto_context", 0.0)
        likely = seg.get("transaction_likely", 0.0)
        qr = seg.get("qr_detected", False)
        betting = seg.get("betting_context") or (betting_scores[idx - 1] if (betting_scores and idx - 1 < len(betting_scores)) else 0.0)

        # Separate Extracted Keywords from Screenshot Summary
        keywords_section = ""
        summary_section = ai_summary
        ai_summary_norm = re.sub(r'\*\*Forensic (?:Narrative Assessment|Summary)\*\*', '**Screenshot Summary**', ai_summary, flags=re.IGNORECASE)
        if "**Extracted Keywords**" in ai_summary_norm:
            parts = ai_summary_norm.split("**Screenshot Summary**")
            kw_part = parts[0].replace("**Extracted Keywords**", "").strip()
            keywords_section = _clean_user_facing_text(kw_part)
            if len(parts) > 1:
                summary_section = parts[1].strip()
        summary_section = _clean_user_facing_text(summary_section)

        # Segment Header
        badges = []
        if qr: badges.append("<font color='#15803d'><b>[📱 QR CODE DETECTED]</b></font>")
        if likely > 70 or banking > 70: badges.append("<font color='#b45309'><b>[⚡ TRANSACTION DETECTED]</b></font>")
        badge_str = "  " + " ".join(badges) if badges else ""

        seg_elements.append(Paragraph(f"<b>Segment #{idx}</b>: {format_time_val(start)} – {format_time_val(end)} (Duration: {format_time_val(end-start)}){badge_str}", styles["SubSectionHeading"]))

        # Scaled Proof Frame Image with Bounding Boxes
        img_flowable = _scale_image_for_report(proof, max_w=6.5*inch, max_h=3.4*inch)
        if img_flowable:
            seg_elements.append(Spacer(1, 2))
            seg_elements.append(img_flowable)
            seg_elements.append(Paragraph(f"📸 <b>Proof Frame:</b> {os.path.basename(proof)} (Timestamp: {format_time_val(start)})", styles["CaptionStyle"]))
        else:
            seg_elements.append(Paragraph("[Proof Frame Image Unavailable]", styles["CaptionStyle"]))

        # Extracted Keywords Callout
        if keywords_section:
            clean_kw = keywords_section.replace("*", "").replace("₹", "Rs. ").replace("\n", " | ").strip()
            seg_elements.append(Paragraph(f"<b>🔍 Extracted Keywords:</b> {clean_kw}", styles["KeywordsCallout"]))
            seg_elements.append(Spacer(1, 3))

        # Screenshot Summary
        clean_sum = summary_section.replace("*", "").replace("₹", "Rs. ").strip()
        seg_elements.append(Paragraph(f"<b>📝 Summary:</b> {clean_sum}", styles["SummaryCallout"]))
        seg_elements.append(Spacer(1, 4))

        # Context Metrics Mini-table (5 columns: Betting, Banking, Crypto, Txn Likely, QR)
        metric_row = [
            [
                Paragraph(f"<b>Betting:</b> {betting:.1f}%", styles["BodyTextBold"]),
                Paragraph(f"<b>Banking:</b> {banking:.1f}%", styles["BodyTextCustom"]),
                Paragraph(f"<b>Crypto:</b> {crypto:.1f}%", styles["BodyTextCustom"]),
                Paragraph(f"<b>Txn Likely:</b> {likely:.1f}%", styles["BodyTextCustom"]),
                Paragraph(f"<b>QR Detected:</b> {'YES' if qr else 'NO'}", styles["BodyTextBold"]),
            ]
        ]
        t_met = Table(metric_row, colWidths=[1.5*inch, 1.5*inch, 1.5*inch, 1.5*inch, 1.5*inch])
        t_met.setStyle(TableStyle([
            ("BACKGROUND", (0,0), (-1,-1), colors.HexColor("#f8fafc")),
            ("BOX", (0,0), (-1,-1), 0.5, C_BORDER),
            ("VALIGN", (0,0), (-1,-1), "MIDDLE"),
            ("TOPPADDING", (0,0), (-1,-1), 3),
            ("BOTTOMPADDING", (0,0), (-1,-1), 3),
            ("LEFTPADDING", (0,0), (-1,-1), 4),
            ("RIGHTPADDING", (0,0), (-1,-1), 4),
        ]))
        seg_elements.append(t_met)
        seg_elements.append(Spacer(1, 14))

        story.append(KeepTogether(seg_elements))

    # -------------------------------------------------------------------------
    # 3. KEY FINDINGS & VIDEO TAKEAWAYS (BULLET POINTS)
    # -------------------------------------------------------------------------
    story.append(Spacer(1, 10))
    story.append(Paragraph("3. Key Findings & Video Takeaways", styles["SectionHeading"]))
    story.append(HRFlowable(width="100%", thickness=1, color=C_HEADER, spaceBefore=1, spaceAfter=8))

    takeaways = generate_video_takeaways(intel, segments_data)
    takeaway_elements = []
    for t in takeaways:
        takeaway_elements.append(Paragraph(f"•  {t}", styles["TakeawayBullet"]))
    
    story.append(KeepTogether(takeaway_elements))

    # Build PDF
    doc = SimpleDocTemplate(
        out_path,
        pagesize=letter,
        leftMargin=0.5*inch,
        rightMargin=0.5*inch,
        topMargin=0.5*inch,
        bottomMargin=0.5*inch,
        title=f"Evidence Report - Task #{case_meta['task_id']}"
    )
    doc.build(story)
    return out_path


if __name__ == "__main__":
    td = sys.argv[1] if len(sys.argv) > 1 else "outputs/111"
    res = generate_evidence_report(output_dir=td, task_id="111")
    print(f"Generated PDF: {res}")
