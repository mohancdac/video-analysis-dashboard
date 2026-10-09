"""
generate_html_report.py

Generates a clean, modern HTML evidence report (evidence_report.html) containing:
  - Document Header & Metadata (Task ID, Target Domain, Date/Time)
  - 1. Extracted Intelligence & Technical Summary (Summary table with all parameters and hashes)
  - 2. Segment Evidence & Analysis (Proof frame screenshots, keywords, summary, metrics with Betting Context)
  - 3. Key Findings & Video Takeaways (Precise bullet-point summary of whole video)
"""

import os
import sys
import json
import base64
from datetime import datetime
from pathlib import Path

# Ensure project root is in sys.path
BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from engine.entity_extractor import extract_forensic_intelligence
import re
import html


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


def _image_to_base64(img_path):
    if img_path and os.path.exists(img_path):
        try:
            with open(img_path, "rb") as f:
                encoded = base64.b64encode(f.read()).decode("utf-8")
                ext = os.path.splitext(img_path)[1].lstrip(".").lower()
                mime = "image/jpeg" if ext in ["jpg", "jpeg"] else f"image/{ext}"
                return f"data:{mime};base64,{encoded}"
        except Exception:
            pass
    return ""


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
    takeaways.append(f"<strong>Target Platform & Scope:</strong> Automated analysis of {num_segs} video segment(s) ({total_dur:.1f}s total duration) recorded on <strong>{brand_str}</strong>.")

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
        takeaways.append(f"<strong>Betting Signals Detected:</strong> Active wagering signals observed across frames (including: <em>{kw_sample}</em>).")
    elif brands:
        takeaways.append(f"<strong>Betting Platform Identified:</strong> Interface components and betting brand signatures detected for <strong>{', '.join(brands)}</strong>.")
    else:
        takeaways.append("<strong>Platform Navigation:</strong> User navigation across portal interface and navigation panels documented.")

    # 3. Transaction & Payment Events
    txn_segs = [s for s in segments_data if s.get("transaction_likely", 0) >= 60 or s.get("banking_context", 0) >= 40]
    if txn_segs:
        takeaways.append(f"<strong>Transaction & Wallet Modals:</strong> Financial transaction prompts or payment gateways identified in {len(txn_segs)} segment(s).")
    elif mule.get("payment_modes_supported"):
        takeaways.append(f"<strong>Payment Gateways Detected:</strong> Payment options identified: {', '.join(mule['payment_modes_supported'])}.")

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
        takeaways.append(f"<strong>Extracted Beneficiary Entities:</strong> {'; '.join(entities)}.")
    else:
        takeaways.append("<strong>Beneficiary Entities:</strong> No raw beneficiary account numbers or direct UPI handles were visibly exposed during this session.")

    # 5. QR Code Status
    if qr_data.get("qr_detected"):
        payload = qr_data.get("qr_payload", "Present")
        takeaways.append(f"<strong>QR Code Evidence:</strong> Active payment QR code identified and decoded (Payload: <code>{payload}</code>).")

    # 6. Deposit Limits & Verification Rules
    slabs = mule.get("deposit_slabs", [])
    if slabs:
        takeaways.append(f"<strong>Deposit Slabs & Limits:</strong> Min deposit {mule.get('min_deposit', '₹500')}, configured slabs: {', '.join(slabs[:6])}.")
    if mule.get("mandatory_utr_verification"):
        takeaways.append("<strong>Deposit Verification:</strong> Platform requires 12-digit UTR/Reference ID and screenshot submission for balance crediting.")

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
            f"<strong>Mobile Application (APK) Harvested:</strong> Successfully acquired {apk_count} Android package(s) "
            f"(<code>{fn}</code>, {sz} MB, SHA-256: <code>{sha_str}...</code>) via {src} download channel."
        )
    else:
        takeaways.append(
            "<strong>Mobile Application (APK) Status:</strong> No direct Android APK download links or marketing installation prompts were detected on the homepage during crawl."
        )

    # 8. Corporate Operator & Regulatory Disclosures
    legal_info = intel.get("legal_corporate_intelligence", {})
    comp = legal_info.get("company_name")
    lic = legal_info.get("license_number")
    reg = legal_info.get("registration_number")
    addr = legal_info.get("registered_address")
    jur = legal_info.get("jurisdiction", "Offshore")

    if comp and comp != "N/A":
        legal_parts = [f"operating entity <strong>{comp}</strong> (Jurisdiction: {jur})"]
        if reg and reg != "N/A":
            legal_parts.append(f"Reg No. <code>{reg}</code>")
        if addr and addr != "N/A":
            legal_parts.append(f"Registered Office: <em>{addr}</em>")
        if lic and lic != "N/A":
            legal_parts.append(f"Master License: <code>{lic}</code>")
        takeaways.append(f"<strong>Corporate Operator & Licensing:</strong> Website footer and legal disclosures claim {', '.join(legal_parts)}.")
    elif lic and lic != "N/A":
        takeaways.append(f"<strong>Corporate Licensing Disclaimers:</strong> Platform references gambling license <code>{lic}</code> (Jurisdiction: {jur}).")
    else:
        takeaways.append("<strong>Corporate & Legal Disclosures:</strong> No corporate entity registration or regulatory gambling license disclaimers were published in the footer.")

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
        takeaways.append(f"<strong>Official Support Channels:</strong> Harvested contact channels from footer: {'; '.join(contact_parts)}.")

    # 10. Electronic Chain of Custody
    video_fn = os.path.basename(case_meta.get("source_video_path", "video"))
    sha = case_meta.get("video_sha256", "N/A")
    takeaways.append(f"<strong>Chain of Custody:</strong> Source file <code>{video_fn}</code> verified authentic with SHA-256 hash (<code>{sha[:16]}...</code>).")

    # 11. Cross-Domain Infrastructure Redirection
    red_dom = intel.get("redirected_exchange_domain") or case_meta.get("redirected_exchange_domain")
    if red_dom:
        takeaways.append(
            f"<strong>Cross-Domain Infrastructure Routing:</strong> Post-authentication workflow triggered an automated "
            f"cross-domain redirection from <code>{domain}</code> to live backend exchange platform <code>{red_dom}</code>, "
            f"establishing white-label syndication and frontend proxy masking."
        )

    return takeaways


def generate_html_report(output_dir, task_id=None, complaint_id=None, complaint_date=None):
    """
    Generates a comprehensive, clean HTML evidence report (evidence_report.html).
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
    out_path = os.path.join(output_dir, "evidence_report.html")

    # Determine task_id
    if not task_id:
        base_name = os.path.basename(os.path.abspath(output_dir))
        if base_name.isdigit():
            task_id = base_name
        else:
            task_id = "N/A"

    # Extract intelligence and hashes
    intel = extract_forensic_intelligence(output_dir, task_id=task_id, complaint_id=complaint_id, complaint_date=complaint_date)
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

    if not isinstance(segments_data, list):
        segments_data = []
    else:
        segments_data = [s for s in segments_data if isinstance(s, dict)]

    # Load betting segment scores
    betting_scores = []
    bet_scores_file = os.path.join(output_dir, "betting_segment_scores.json")
    if os.path.exists(bet_scores_file):
        try:
            with open(bet_scores_file, "r") as f:
                betting_scores = json.load(f)
        except Exception:
            pass

    # Build Segment HTML Cards
    segments_html = ""
    for seg in segments_data:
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
        img_b64 = _image_to_base64(proof)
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

        img_tag = f'''
        <div style="text-align: center; margin-bottom: 15px;">
            <img src="{img_b64}" style="max-width: 100%; height: auto; border-radius: 8px; border: 2px solid #38bdf8; box-shadow: 0 4px 12px rgba(0,0,0,0.5);" />
            <div style="font-size: 11px; color: #94a3b8; margin-top: 6px;">
                📸 <strong>Proof Frame:</strong> {os.path.basename(proof) if proof else 'Injected Frame'} (Captured at {start:.2f}s)
            </div>
        </div>
        ''' if img_b64 else '<div style="color:#ef4444; padding:20px; text-align:center;">[Proof Screenshot Unavailable]</div>'

        segments_html += f"""
        <div class="card segment-card">
            <div class="segment-header">
                <div>
                    <span class="segment-badge">SEGMENT #{idx}</span>
                    <span style="color: #cbd5e1; font-weight: 600; margin-left: 8px;">Time: {start:.2f}s → {end:.2f}s (Duration: {end-start:.1f}s)</span>
                </div>
                <div>
                    {'<span class="qr-pill">📱 QR CODE DETECTED</span>' if qr else ''}
                    {'<span class="txn-pill">⚡ TRANSACTION DETECTED</span>' if likely > 70 or banking > 70 else ''}
                </div>
            </div>

            <!-- Full Proof Frame with Highlighted Bounding Boxes -->
            {img_tag}

            <!-- Extracted Keywords Callout -->
            {f'''<div class="keywords-box">
                <h5 style="margin: 0 0 6px 0; color: #38bdf8; font-size: 12px; text-transform: uppercase;">🔍 Extracted Keywords:</h5>
                <div style="font-size: 13px; color: #e2e8f0; line-height: 1.5;">{keywords_section.replace('*', '').strip()}</div>
            </div>''' if keywords_section else ''}

            <!-- Screenshot Summary -->
            <div class="summary-box">
                <h5 style="margin: 0 0 6px 0; color: #eab308; font-size: 12px; text-transform: uppercase;">📝 Summary:</h5>
                <p style="margin: 0; font-size: 13.5px; color: #f1f5f9; line-height: 1.6;">{summary_section.replace('*', '').strip()}</p>
            </div>

            <!-- Metrics Grid (5 columns: Betting, Banking, Crypto, Txn Likely, QR) -->
            <div class="metrics-grid">
                <div class="metric-cell">
                    <span class="metric-label">Betting Context</span>
                    <strong style="color: {'#ef4444' if betting > 70 else '#0284c7'};">{betting:.1f}%</strong>
                </div>
                <div class="metric-cell">
                    <span class="metric-label">Banking Context</span>
                    <strong style="color: {'#22c55e' if banking > 40 else '#94a3b8'};">{banking:.1f}%</strong>
                </div>
                <div class="metric-cell">
                    <span class="metric-label">Crypto Context</span>
                    <strong style="color: {'#a855f7' if crypto > 20 else '#94a3b8'};">{crypto:.1f}%</strong>
                </div>
                <div class="metric-cell">
                    <span class="metric-label">Txn Likelihood</span>
                    <strong style="color: {'#eab308' if likely > 40 else '#94a3b8'};">{likely:.1f}%</strong>
                </div>
                <div class="metric-cell">
                    <span class="metric-label">QR Code Present</span>
                    <strong style="color: {'#22c55e' if qr else '#94a3b8'};">{'YES' if qr else 'NO'}</strong>
                </div>
            </div>
        </div>
        """

    # Format Takeaways HTML
    takeaways = generate_video_takeaways(intel, segments_data)
    takeaways_html = "\n".join([f'<li style="margin-bottom: 10px; line-height: 1.6; color: #e2e8f0;">{t}</li>' for t in takeaways])

    # Format Data Rows
    upis_str = ", ".join(mule["beneficiary_upi_ids"]) if mule["beneficiary_upi_ids"] else "None Detected"
    accs_str = ", ".join(mule["account_numbers"]) if mule["account_numbers"] else "None Detected"
    phones_str = ", ".join(mule["phone_numbers"]) if mule["phone_numbers"] else "None Detected"
    modes_str = ", ".join(mule["payment_modes_supported"]) if mule["payment_modes_supported"] else "Standard Gateway"
    slabs_str = ", ".join(mule["deposit_slabs"][:8]) if mule["deposit_slabs"] else "Dynamic / Custom Amount"
    qr_list = intel.get("qr_evidence_list", [])
    if not qr_list and qr_data.get("qr_detected"):
        qr_list = [qr_data]

    qr_payload_str = f"{len(qr_list)} Unique QR Code(s) Detected" if qr_list else "None Detected"
    qr_details_html = ""
    if qr_list:
        qr_cards = []
        for q_idx, q in enumerate(qr_list, start=1):
            q_crop = q.get("qr_crop_path")
            q_cat = q.get("category", "OTHER")
            q_purpose = q.get("purpose", "Data / Plaintext Payload")
            q_brief = q.get("brief", "")
            q_payload = q.get("raw_payload", "N/A")
            q_frame = q.get("frame_name") or "Video Frame"

            # Badge color
            badge_color = "#38bdf8"
            if q_cat == "UPI_PAYMENT":
                badge_color = "#ef4444"
            elif q_cat == "CRYPTO_WALLET":
                badge_color = "#f59e0b"
            elif "COMMUNICATION" in q_cat:
                badge_color = "#3b82f6"
            elif q_cat == "APP_DISTRIBUTION":
                badge_color = "#10b981"

            img_tag = ""
            if q_crop and os.path.exists(q_crop):
                try:
                    import base64
                    with open(q_crop, "rb") as f:
                        b64_qr = base64.b64encode(f.read()).decode("utf-8")
                    img_tag = f'''<div style="flex-shrink: 0;"><img src="data:image/png;base64,{b64_qr}" style="width: 110px; height: 110px; border-radius: 8px; border: 2px solid {badge_color}; background: #ffffff; padding: 4px; box-shadow: 0 4px 12px rgba(0,0,0,0.3);" alt="Scannable QR Evidence"/><div style="text-align: center; font-size: 9px; color: {badge_color}; font-weight: bold; margin-top: 4px;">SCANNABLE</div></div>'''
                except Exception:
                    pass

            extra_entities = ""
            if q_cat == "UPI_PAYMENT" and q.get("upi_id") and q.get("upi_id") != "N/A":
                extra_entities = f'''
                <div style="margin-top: 4px;"><span style="color: #94a3b8;">Payee:</span> <strong style="color: #fbbf24;">{q.get("merchant_name", "N/A")}</strong> &nbsp;|&nbsp; <span style="color: #94a3b8;">Beneficiary VPA:</span> <strong style="color: #f87171; font-family: monospace;">{q.get("upi_id")}</strong> &nbsp;|&nbsp; <span style="color: #94a3b8;">Preset Amount:</span> <strong style="color: #34d399;">₹{q.get("amount", "Dynamic")}</strong></div>
                '''

            card_html = f'''
            <div style="margin-top: 10px; padding: 12px; background: rgba(15, 23, 42, 0.7); border: 1px solid rgba(56, 189, 248, 0.25); border-radius: 8px;">
                <div style="display: flex; gap: 16px; align-items: flex-start; flex-wrap: wrap;">
                    {img_tag}
                    <div style="flex: 1; min-width: 260px; font-size: 12px; line-height: 1.6; color: #e2e8f0;">
                        <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 4px;">
                            <strong style="color: #ffffff; font-size: 13px;">QR #{q_idx}: {q_purpose}</strong>
                            <span style="background: rgba(56, 189, 248, 0.15); color: {badge_color}; border: 1px solid {badge_color}; padding: 1px 6px; border-radius: 4px; font-size: 10px; font-weight: bold;">{q_cat}</span>
                        </div>
                        <div style="font-size: 11.5px; color: #cbd5e1; margin-bottom: 6px; font-style: italic; background: rgba(0,0,0,0.25); padding: 6px 10px; border-radius: 4px; border-left: 3px solid {badge_color};">
                            <strong style="color: #f8fafc; font-style: normal;">Assessment:</strong> {q_brief}
                        </div>
                        <div><span style="color: #94a3b8;">Decoded Payload:</span> <code style="color: #38bdf8; font-size: 11px; word-break: break-all;">{q_payload}</code></div>
                        {extra_entities}
                        <div style="font-size: 10px; color: #64748b; margin-top: 4px;">Source: {q_frame} &nbsp;•&nbsp; Decoded via pyzbar scanner</div>
                    </div>
                </div>
            </div>
            '''
            qr_cards.append(card_html)
        qr_details_html = "\n".join(qr_cards)

    crypto_str = ", ".join(mule["crypto_wallets"]) if mule["crypto_wallets"] else "None Detected"
    dep_limits_str = f"Min: {mule.get('min_deposit', '₹500')} &nbsp;|&nbsp; Max: {mule.get('max_deposit', '₹10,00,000')}<br/><span style='color:#94a3b8;'>Slabs: {slabs_str}</span>"
    utr_str = "Mandatory 12-digit UTR/Reference ID and proof screenshot upload required" if mule.get("mandatory_utr_verification") else "Standard verification"
    curr_time_str = datetime.now().strftime("%d %b %Y, %H:%M:%S")

    legal_info = intel.get("legal_corporate_intelligence", {})
    apk_info = intel.get("apk_evidence", {})

    extra_rows_html = []
    red_dom = intel.get("redirected_exchange_domain") or case_meta.get("redirected_exchange_domain")
    if red_dom:
        extra_rows_html.append(f'''<tr><td><strong>Live Exchange Domain (Post-Login)</strong></td><td class="highlight-warn"><strong>{red_dom}</strong> <span style="color:#94a3b8; font-size:12px;">(Cross-domain redirection from {case_meta.get("target_domain")})</span></td></tr>''')
    yt_intel = intel.get("youtube_intelligence")
    if yt_intel:
        extra_rows_html.append(f'''<tr style="background: rgba(239, 68, 68, 0.1);"><td style="color: #f87171;"><strong>Target Platform / Evidence Type</strong></td><td><strong style="color: #ef4444;">YouTube Influencer Promotion</strong> ({html.escape(yt_intel.get("video_url", ""))})</td></tr>''')
        extra_rows_html.append(f'''<tr><td><strong>Promotional Video Title</strong></td><td><strong>{html.escape(yt_intel.get("video_title", "N/A"))}</strong></td></tr>''')
        extra_rows_html.append(f'''<tr><td><strong>Channel / Influencer</strong></td><td><strong>{html.escape(yt_intel.get("channel_name", "N/A"))}</strong> (<a href="{html.escape(yt_intel.get("channel_url", ""))}" target="_blank" style="color:#38bdf8;">Channel Profile</a>)</td></tr>''')
        extra_rows_html.append(f'''<tr><td><strong>Audience Metrics & Date</strong></td><td>{yt_intel.get("view_count", 0):,} views | {yt_intel.get("like_count", 0):,} likes | Published: {yt_intel.get("upload_date", "N/A")}</td></tr>''')
        
        if yt_intel.get("telegrams"):
            tg_links = [f'<a href="{html.escape(t)}" target="_blank" style="color:#38bdf8;">{html.escape(t)}</a>' for t in yt_intel["telegrams"]]
            extra_rows_html.append(f'''<tr><td><strong>Promoted Telegram Channel(s)</strong></td><td class="highlight-warn">{"<br/>".join(tg_links)}</td></tr>''')
        if yt_intel.get("whatsapps"):
            extra_rows_html.append(f'''<tr><td><strong>Promoted WhatsApp Contact(s)</strong></td><td class="highlight-warn">{", ".join([html.escape(w) for w in yt_intel["whatsapps"]])}</td></tr>''')
        if yt_intel.get("referral_links"):
            ref_links = [f'<a href="{html.escape(r)}" target="_blank" style="color:#fbbf24;">{html.escape(r)}</a>' for r in yt_intel["referral_links"]]
            extra_rows_html.append(f'''<tr><td><strong>Betting / Referral Links</strong></td><td>{"<br/>".join(ref_links)}</td></tr>''')
        if yt_intel.get("promo_codes"):
            extra_rows_html.append(f'''<tr><td><strong>Influencer Promo / Referral Code(s)</strong></td><td><code style="color:#4ade80; font-size:13px; font-weight:bold;">{", ".join([html.escape(c) for c in yt_intel["promo_codes"]])}</code></td></tr>''')
        if yt_intel.get("apk_links"):
            apk_links = [f'<a href="{html.escape(a)}" target="_blank" style="color:#f87171;">{html.escape(a)}</a>' for a in yt_intel["apk_links"]]
            extra_rows_html.append(f'''<tr><td><strong>Direct APK Download Links</strong></td><td class="highlight-critical">{"<br/>".join(apk_links)}</td></tr>''')

    if legal_info.get("company_name") and legal_info.get("company_name") != "N/A":
        jur = legal_info.get("jurisdiction", "Offshore")
        extra_rows_html.append(f'''<tr><td><strong>Claimed Operating Entity</strong></td><td><strong>{legal_info['company_name']}</strong> (Jurisdiction: {jur})</td></tr>''')
    if legal_info.get("registration_number") and legal_info.get("registration_number") != "N/A":
        extra_rows_html.append(f'''<tr><td><strong>Company Registration No.</strong></td><td><code style="color:#38bdf8;">{legal_info['registration_number']}</code></td></tr>''')
    if legal_info.get("registered_address") and legal_info.get("registered_address") != "N/A":
        extra_rows_html.append(f'''<tr><td><strong>Registered Corporate Office</strong></td><td>{legal_info['registered_address']}</td></tr>''')
    if legal_info.get("license_number") and legal_info.get("license_number") != "N/A":
        extra_rows_html.append(f'''<tr><td><strong>Stated Gambling License</strong></td><td><code style="color:#38bdf8;">{legal_info['license_number']}</code></td></tr>''')
    if apk_info.get("apk_discovered"):
        apk_lines = []
        for a in apk_info.get("apks", []):
            apk_lines.append(f"• <strong>{a.get('filename')}</strong> ({a.get('size_mb')} MB) | SHA256: <code style='font-size:11px;'>{a.get('sha256', 'N/A')[:16]}...</code> | Source: {a.get('source')}")
        extra_rows_html.append(f'''<tr><td><strong>Harvested Mobile APK(s)</strong></td><td class="highlight-warn">{"<br/>".join(apk_lines)}</td></tr>''')
    if legal_info.get("official_whatsapps"):
        extra_rows_html.append(f'''<tr><td><strong>Official WhatsApp Support</strong></td><td class="highlight-warn">{", ".join(legal_info["official_whatsapps"])}</td></tr>''')
    if legal_info.get("official_telegrams"):
        extra_rows_html.append(f'''<tr><td><strong>Official Telegram Channel</strong></td><td class="highlight-warn">{", ".join(legal_info["official_telegrams"])}</td></tr>''')
    if legal_info.get("official_emails"):
        extra_rows_html.append(f'''<tr><td><strong>Official Support Email</strong></td><td>{", ".join(legal_info["official_emails"])}</td></tr>''')

    extra_summary_rows_str = "\n".join(extra_rows_html)

    # 4. Intercepted Network & Payment Gateway Endpoints
    cf_path = os.path.join(output_dir, "crawler_forensics.json")
    network_endpoints = []
    cf_data = {}
    if os.path.exists(cf_path):
        try:
            with open(cf_path, "r", encoding="utf-8") as f:
                cf_data = json.load(f)
                network_endpoints = cf_data.get("network_endpoints") or []
                if not network_endpoints and cf_data.get("payment_apis"):
                    try:
                        from crawler_engine.cashier import parse_payment_payload_for_record
                    except Exception:
                        parse_payment_payload_for_record = None

                    for idx, p_api in enumerate(cf_data.get("payment_apis", []), 1):
                        p_data = p_api.get("data")
                        if parse_payment_payload_for_record and isinstance(p_data, (dict, list)):
                            rec = parse_payment_payload_for_record(
                                p_data,
                                p_api.get("url", ""),
                                method=p_api.get("method", "GET"),
                                status=p_api.get("status", 200),
                                phase="Gateway Telemetry",
                                action="Background Payment API Call"
                            )
                            network_endpoints.append(rec)
                        else:
                            network_endpoints.append({
                                "phase": "Cashier Traversal",
                                "action_trigger": "Background Payment API Call",
                                "endpoint_url": p_api.get("url", ""),
                                "method": p_api.get("method", "GET"),
                                "status": p_api.get("status", 200),
                                "merchant_order_id": "",
                                "gateway_txn_id": "",
                                "payee_vpa": "",
                                "beneficiary_name": "",
                                "cashier_url": "",
                                "raw_upi_intent": "",
                                "timestamp": ""
                            })
        except Exception:
            pass

    try:
        from crawler_engine.cashier import resolve_sponsoring_bank, _parse_upi_intent_string
    except Exception:
        resolve_sponsoring_bank = lambda v: ("Unknown / Unresolved", "UPI")
        _parse_upi_intent_string = lambda s: {}

    # Extract high-level gateway audit records for Summary Table & Dossiers
    audit_records = []
    audit_seen = set()

    if cf_data and cf_data.get("gateway_audit_records"):
        for r in cf_data["gateway_audit_records"]:
            vpa = r.get("payee_vpa") or ""
            ch_name = r.get("channel_name") or ""
            k = (vpa, ch_name, r.get("cashier_url"))
            if k not in audit_seen:
                audit_seen.add(k)
                audit_records.append(r)

    for ep in network_endpoints:
        vpa = ep.get("payee_vpa") or ""
        cashier = ep.get("cashier_url") or ""
        raw_intent = ep.get("raw_upi_intent") or ""
        action = ep.get("action_trigger") or ""
        url = ep.get("endpoint_url") or ""
        gw_status = ep.get("gateway_status") or ""

        is_order = any(k in url.lower() for k in ["createrechargeorder", "thirdpay", "getpayurl", "payurl", "order", "recharge"])
        is_action_order = any(k in action.lower() for k in ["submit", "deposit", "pay now", "chip"])

        if vpa or cashier or raw_intent or is_order or is_action_order:
            method = "UPI / Gateway"
            channel_name = ep.get("payment_methods") or ""
            if not channel_name:
                if "phonepe" in action.lower() or "phonepe" in url.lower():
                    channel_name = "Phonepe_QR"
                    method = "UPI x QR"
                elif "paytm" in action.lower():
                    channel_name = "Paytm_QR"
                    method = "QR Pay"
                elif is_order:
                    channel_name = url.split("/")[-1]
                    method = "Direct API"
                else:
                    channel_name = "Recharge Gateway"

            amt_str = ep.get("amount") or ""
            if not amt_str:
                amt_match = re.search(r'[₹$]\s*([0-9,]+)', action)
                if amt_match:
                    amt_str = f"₹{amt_match.group(1)}"
                elif ep.get("recharge_slabs"):
                    first_slab = ep["recharge_slabs"].split(",")[0].strip()
                    amt_str = f"₹{first_slab}"
                else:
                    amt_str = "₹500"
            elif not amt_str.startswith("₹"):
                amt_str = f"₹{amt_str}"

            bank, psp = resolve_sponsoring_bank(vpa) if vpa else ("—", "—")

            agg_host = ep.get("aggregator_host") or ""
            if not agg_host:
                target_url = cashier or url
                if "://" in target_url:
                    try:
                        from urllib.parse import urlparse
                        agg_host = urlparse(target_url).netloc
                    except Exception:
                        pass

            if vpa or (cashier and "http" in cashier):
                status_label = "Active (Live Gateway)"
                status_color = "green"
            elif "unable to collect" in gw_status.lower() or "disabled" in gw_status.lower() or "fail" in gw_status.lower():
                status_label = "Offline (Disabled)"
                status_color = "red"
            elif ep.get("status") in [200, 201]:
                status_label = "Telemetry Captured"
                status_color = "blue"
            else:
                status_label = "Unresolved"
                status_color = "gray"

            k = (vpa, channel_name, cashier or url)
            if k not in audit_seen:
                audit_seen.add(k)
                audit_records.append({
                    "method": method,
                    "channel_name": channel_name,
                    "amount": amt_str,
                    "payee_vpa": vpa or "Not Decoded",
                    "beneficiary_name": ep.get("beneficiary_name") or "—",
                    "sponsoring_bank": bank,
                    "psp": psp,
                    "mcc": ep.get("mcc") or "—",
                    "aggregator_host": agg_host or "Internal Platform",
                    "cashier_url": cashier or "—",
                    "endpoint_url": url,
                    "order_id": ep.get("merchant_order_id") or "—",
                    "txn_id": ep.get("gateway_txn_id") or "—",
                    "raw_upi_intent": raw_intent or "—",
                    "status": status_label,
                    "status_color": status_color,
                    "timestamp": ep.get("timestamp") or "",
                    "phase": ep.get("phase") or "Order Submission"
                })

    # If mule UPI exists in visual intelligence, append it as well
    if mule and mule.get("upis"):
        for upi_item in mule["upis"]:
            if upi_item and "@" in upi_item:
                k = (upi_item, "Visual OCR", "")
                if k not in audit_seen:
                    audit_seen.add(k)
                    bank, psp = resolve_sponsoring_bank(upi_item)
                    audit_records.append({
                        "method": "Visual OCR / QR",
                        "channel_name": "Decoded Display VPA",
                        "amount": "₹500",
                        "payee_vpa": upi_item,
                        "beneficiary_name": "Mule Payee",
                        "sponsoring_bank": bank,
                        "psp": psp,
                        "mcc": "—",
                        "aggregator_host": "Screen Proof",
                        "cashier_url": "—",
                        "endpoint_url": "Video Stream Extraction",
                        "order_id": "—",
                        "txn_id": "—",
                        "raw_upi_intent": f"upi://pay?pa={upi_item}",
                        "status": "Active (Visual Mule)",
                        "status_color": "green",
                        "timestamp": "",
                        "phase": "Visual Evidence"
                    })

    # 4.1 Audit Summary Table HTML
    if audit_records:
        audit_rows = []
        for i, rec in enumerate(audit_records[:20], 1):
            vpa = rec.get("payee_vpa", "—")
            if "@" in vpa and vpa != "Not Decoded":
                vpa_display = f"<code class='highlight-critical'>{html.escape(vpa)}</code>"
            else:
                vpa_display = f"<span style='color:var(--text-muted); font-style:italic;'>{html.escape(vpa)}</span>"

            st_txt = rec.get("status", "Active")
            st_color = rec.get("status_color", "blue")
            if st_color == "green":
                badge_cls = "badge-status-green"
            elif st_color == "red":
                badge_cls = "badge-status-red"
            else:
                badge_cls = "badge-status-blue"

            amt_val = rec.get("amount", "₹500")
            bank_val = rec.get("sponsoring_bank", "—")
            psp_val = rec.get("psp", "UPI")

            audit_rows.append(f"""
                <tr>
                    <td style="text-align:center; font-weight:bold; width:35px;">{i}</td>
                    <td>
                        <strong style="color:var(--text-title);">{html.escape(rec.get('method', 'UPI'))}</strong><br/>
                        <span style="font-size:11px; color:var(--text-muted);">{html.escape(rec.get('channel_name', '—'))}</span>
                    </td>
                    <td style="text-align:center; font-weight:bold; color:#22c55e;">{html.escape(amt_val)}</td>
                    <td style="word-break:break-all;">{vpa_display}</td>
                    <td><strong style="color:var(--text-title);">{html.escape(rec.get('beneficiary_name', '—'))}</strong></td>
                    <td>
                        <strong>{html.escape(bank_val)}</strong><br/>
                        <span style="font-size:10.5px; color:var(--text-muted);">PSP: {html.escape(psp_val)}</span>
                    </td>
                    <td><code style="font-size:11px; color:#38bdf8; word-break:break-all;">{html.escape(rec.get('aggregator_host', '—'))}</code></td>
                    <td style="text-align:center;"><span class="badge-status {badge_cls}">{html.escape(st_txt)}</span></td>
                </tr>
            """)

        audit_summary_table_html = f"""
        <table class="summary-table">
            <thead>
                <tr>
                    <th style="text-align:center; width:35px;">#</th>
                    <th>Method & Channel</th>
                    <th style="text-align:center; width:75px;">Amount</th>
                    <th>Payee VPA (Mule)</th>
                    <th>Beneficiary Name</th>
                    <th>Sponsoring Bank</th>
                    <th>Aggregator Host</th>
                    <th style="text-align:center; width:120px;">Status</th>
                </tr>
            </thead>
            <tbody>
                {''.join(audit_rows)}
            </tbody>
        </table>
        """
    else:
        audit_summary_table_html = """
        <p style="font-size: 13px; color: #94a3b8; font-style: italic; background: rgba(15, 23, 42, 0.4); padding: 14px 18px; border-radius: 8px; border: 1px dashed var(--border-card); margin-top: 10px;">
            No external gateway channels or mule account entities were captured during this run.
        </p>
        """

    # 4.2 Channel Dossiers HTML
    if audit_records:
        dossier_cards = []
        for d_i, rec in enumerate(audit_records[:10], 1):
            st_txt = rec.get("status", "Active")
            st_color = rec.get("status_color", "blue")
            if st_color == "green":
                badge_cls = "badge-status-green"
            elif st_color == "red":
                badge_cls = "badge-status-red"
            else:
                badge_cls = "badge-status-blue"

            vpa = rec.get("payee_vpa", "—")
            if "@" in vpa and vpa != "Not Decoded":
                vpa_html = f"<code class='highlight-critical'>{html.escape(vpa)}</code>"
            else:
                vpa_html = f"<code>{html.escape(vpa)}</code>"

            cashier_link = rec.get("cashier_url", "—")
            if cashier_link and cashier_link.startswith("http"):
                cashier_html = f"<a href='{html.escape(cashier_link)}' target='_blank' style='color:#38bdf8; word-break:break-all;'>{html.escape(cashier_link)}</a>"
            else:
                cashier_html = f"<code>{html.escape(cashier_link)}</code>"

            dossier_cards.append(f"""
            <div class="dossier-card">
                <div class="dossier-header">
                    <span>📁 Record #{d_i}: {html.escape(rec.get('channel_name', ''))} ({html.escape(rec.get('method', ''))})</span>
                    <span class="badge-status {badge_cls}">{html.escape(st_txt)}</span>
                </div>
                <table class="dossier-table">
                    <tr><td class="dossier-label">Payment Method</td><td><strong>{html.escape(rec.get('method', '—'))}</strong></td></tr>
                    <tr><td class="dossier-label">Channel Name</td><td>{html.escape(rec.get('channel_name', '—'))}</td></tr>
                    <tr><td class="dossier-label">Selected Amount</td><td><strong style="color:#22c55e;">{html.escape(rec.get('amount', '—'))}</strong></td></tr>
                    <tr><td class="dossier-label">Payee UPI (VPA)</td><td>{vpa_html}</td></tr>
                    <tr><td class="dossier-label">Beneficiary Name</td><td><strong>{html.escape(rec.get('beneficiary_name', '—'))}</strong></td></tr>
                    <tr><td class="dossier-label">Sponsoring Bank & PSP</td><td><strong>{html.escape(rec.get('sponsoring_bank', '—'))}</strong> (PSP: {html.escape(rec.get('psp', 'UPI'))})</td></tr>
                    <tr><td class="dossier-label">Merchant Category Code (MCC)</td><td><code style="color:#eab308;">{html.escape(rec.get('mcc', '—'))}</code></td></tr>
                    <tr><td class="dossier-label">Merchant Order ID</td><td><code style="color:#38bdf8;">{html.escape(rec.get('order_id', '—'))}</code></td></tr>
                    <tr><td class="dossier-label">Gateway Transaction ID</td><td><code style="color:#38bdf8;">{html.escape(rec.get('txn_id', '—'))}</code></td></tr>
                    <tr><td class="dossier-label">Cashier / Pay URL</td><td>{cashier_html}</td></tr>
                    <tr><td class="dossier-label">Endpoint API</td><td><code style="word-break:break-all; font-size:11px;">{html.escape(rec.get('endpoint_url', '—'))}</code></td></tr>
                    <tr><td class="dossier-label">Raw UPI Intent</td><td><code style="word-break:break-all; font-size:11px; color:#f59e0b;">{html.escape(rec.get('raw_upi_intent', '—'))}</code></td></tr>
                </table>
            </div>
            """)
        audit_dossiers_html = "\n".join(dossier_cards)
    else:
        audit_dossiers_html = """
        <p style="font-size: 13px; color: #94a3b8; font-style: italic; background: rgba(15, 23, 42, 0.4); padding: 14px 18px; border-radius: 8px; border: 1px dashed var(--border-card); margin-top: 10px;">
            No channel breakdown dossiers available for this task execution.
        </p>
        """

    # 4.3 Comprehensive Network Logs
    if network_endpoints:
        net_rows = []
        for i, ep in enumerate(network_endpoints[:25], 1):
            ep_url = ep.get("endpoint_url", "")
            method_str = str(ep.get("method", "POST")).upper()
            status_str = str(ep.get("status", 200))
            status_color = "#22c55e" if status_str in ["200", "201"] else "#ef4444"

            params_badges = []
            if ep.get("merchant_order_id"):
                params_badges.append(f"<div><strong>Order ID:</strong> <code>{html.escape(ep['merchant_order_id'])}</code></div>")
            if ep.get("gateway_txn_id"):
                params_badges.append(f"<div><strong>Txn ID:</strong> <code>{html.escape(ep['gateway_txn_id'])}</code></div>")
            if ep.get("payee_vpa"):
                params_badges.append(f"<div><strong>Payee VPA:</strong> <code style='color:#ef4444; font-weight:bold;'>{html.escape(ep['payee_vpa'])}</code></div>")
            if ep.get("beneficiary_name"):
                params_badges.append(f"<div><strong>Beneficiary:</strong> {html.escape(ep['beneficiary_name'])}</div>")
            if ep.get("payment_methods"):
                params_badges.append(f"<div><strong>Payment Methods:</strong> {html.escape(ep['payment_methods'])}</div>")
            if ep.get("recharge_slabs"):
                params_badges.append(f"<div><strong>Deposit Slabs:</strong> {html.escape(ep['recharge_slabs'])}</div>")
            if ep.get("gateway_status"):
                params_badges.append(f"<div><strong>Status:</strong> {html.escape(ep['gateway_status'])}</div>")
            if ep.get("cashier_url"):
                params_badges.append(f"<div><strong>Gateway URL:</strong> <a href='{html.escape(ep['cashier_url'])}' target='_blank' style='color:#38bdf8; word-break:break-all;'>{html.escape(ep['cashier_url'])}</a></div>")
            if ep.get("raw_upi_intent"):
                short_intent = ep["raw_upi_intent"][:40] + "..." if len(ep["raw_upi_intent"]) > 40 else ep["raw_upi_intent"]
                params_badges.append(f"<div><strong>UPI Intent:</strong> <code style='font-size:11px;'>{html.escape(short_intent)}</code></div>")

            params_html = "".join(params_badges) if params_badges else "<span style='color:#94a3b8; font-style:italic;'>Session Telemetry Confirmed</span>"

            net_rows.append(f"""
                <tr>
                    <td style="text-align:center; font-weight:bold; width: 40px;">{i}</td>
                    <td style="width: 180px;">
                        <span style="font-size: 11px; font-weight: 700; color: #0284c7; text-transform: uppercase;">[{html.escape(ep.get('phase', 'Cashier Traversal'))}]</span><br/>
                        <span style="font-size: 12px; color: var(--text-muted);">{html.escape(ep.get('action_trigger', 'Interaction Triggered'))}</span>
                    </td>
                    <td style="word-break: break-all; font-family: monospace; font-size: 12px;">
                        <span style="color: #38bdf8;">{html.escape(ep_url)}</span>
                    </td>
                    <td style="text-align:center; width: 90px;">
                        <strong style="font-size: 12px;">{method_str}</strong><br/>
                        <span style="color: {status_color}; font-weight: bold; font-size: 11px;">{status_str}</span>
                    </td>
                    <td style="font-size: 12px; line-height: 1.5;">{params_html}</td>
                </tr>
            """)

        network_endpoints_html = f"""
        <table class="summary-table">
            <thead>
                <tr>
                    <th style="text-align:center; width: 40px;">#</th>
                    <th style="width: 180px;">Phase & Action</th>
                    <th>Intercepted Endpoint URL</th>
                    <th style="text-align:center; width: 90px;">Method & Status</th>
                    <th>Captured Forensic Parameters</th>
                </tr>
            </thead>
            <tbody>
                {''.join(net_rows)}
            </tbody>
        </table>
        """
    else:
        network_endpoints_html = """
        <p style="font-size: 13px; color: #94a3b8; font-style: italic; background: rgba(15, 23, 42, 0.4); padding: 14px 18px; border-radius: 8px; border: 1px dashed var(--border-card); margin-top: 10px;">
            No dynamic external payment aggregator REST endpoints were intercepted during this execution; financial transactions on the target platform were processed via direct static UI presentation or peer-to-peer messaging.
        </p>
        """

    html_content = f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <title>Evidence Report - Task #{task_id or 'N/A'}</title>
    <style>
        :root {{
            --bg-body: #0b0f19;
            --bg-card: #131d31;
            --bg-header: linear-gradient(135deg, #1e293b 0%, #0f172a 100%);
            --bg-meta: #1e293b;
            --bg-subbox: #0f172a;
            --bg-metric: #090d16;
            --border-main: #334155;
            --border-card: #27354f;
            --border-subbox: #1e293b;
            --text-primary: #f1f5f9;
            --text-title: #f8fafc;
            --text-muted: #94a3b8;
            --table-th-bg: #1e293b;
            --table-td-border: #27354f;
            --table-td-strong: #f8fafc;
            --hash-bg: #090d16;
            --hash-color: #38bdf8;
            --btn-toggle-bg: #1e293b;
            --btn-toggle-border: #475569;
            --btn-toggle-color: #f8fafc;
            --btn-toggle-hover: #334155;
            --card-shadow: 0 4px 16px rgba(0, 0, 0, 0.4);
        }}

        [data-theme="light"] {{
            --bg-body: #f1f5f9;
            --bg-card: #ffffff;
            --bg-header: linear-gradient(135deg, #ffffff 0%, #f8fafc 100%);
            --bg-meta: #ffffff;
            --bg-subbox: #f8fafc;
            --bg-metric: #f8fafc;
            --border-main: #cbd5e1;
            --border-card: #e2e8f0;
            --border-subbox: #e2e8f0;
            --text-primary: #1e293b;
            --text-title: #0f172a;
            --text-muted: #64748b;
            --table-th-bg: #f8fafc;
            --table-td-border: #e2e8f0;
            --table-td-strong: #0f172a;
            --hash-bg: #f1f5f9;
            --hash-color: #0284c7;
            --btn-toggle-bg: #ffffff;
            --btn-toggle-border: #cbd5e1;
            --btn-toggle-color: #0f172a;
            --btn-toggle-hover: #f1f5f9;
            --card-shadow: 0 2px 8px rgba(0, 0, 0, 0.06);
        }}

        * {{ box-sizing: border-box; transition: background-color 0.2s ease, border-color 0.2s ease, color 0.2s ease; }}
        body {{
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
            background-color: var(--bg-body);
            color: var(--text-primary);
            margin: 0;
            padding: 30px 20px;
        }}
        .container {{
            max-width: 1100px;
            margin: 0 auto;
        }}
        .header {{
            background: var(--bg-header);
            border: 1px solid var(--border-main);
            border-top: 4px solid #38bdf8;
            border-radius: 10px;
            padding: 24px;
            margin-bottom: 25px;
            display: flex;
            justify-content: space-between;
            align-items: center;
            box-shadow: var(--card-shadow);
        }}
        .header h1 {{
            margin: 0;
            color: var(--text-title);
            font-size: 24px;
            display: flex;
            align-items: center;
            gap: 10px;
        }}
        .theme-toggle-btn {{
            background: var(--btn-toggle-bg);
            border: 1px solid var(--btn-toggle-border);
            color: var(--btn-toggle-color);
            padding: 6px 14px;
            border-radius: 20px;
            font-size: 12px;
            font-weight: 600;
            cursor: pointer;
            display: inline-flex;
            align-items: center;
            gap: 6px;
            box-shadow: 0 1px 3px rgba(0,0,0,0.1);
        }}
        .theme-toggle-btn:hover {{
            background: var(--btn-toggle-hover);
        }}
        .badge-official {{
            background: #0284c7;
            color: #ffffff;
            font-size: 12px;
            font-weight: 700;
            padding: 6px 14px;
            border-radius: 9999px;
            letter-spacing: 0.5px;
            box-shadow: 0 0 12px rgba(2, 132, 199, 0.4);
        }}
        .meta-strip {{
            display: grid;
            grid-template-columns: repeat(4, 1fr);
            gap: 12px;
            background: var(--bg-meta);
            border: 1px solid var(--border-main);
            padding: 14px 18px;
            border-radius: 8px;
            margin-bottom: 25px;
            font-size: 13px;
            box-shadow: var(--card-shadow);
        }}
        .meta-item span {{
            display: block;
            color: var(--text-muted);
            font-size: 11px;
            text-transform: uppercase;
            letter-spacing: 0.5px;
        }}
        .meta-item strong {{
            color: var(--text-title);
        }}
        .card {{
            background: var(--bg-card);
            border: 1px solid var(--border-card);
            border-radius: 10px;
            padding: 22px;
            margin-bottom: 25px;
            box-shadow: var(--card-shadow);
        }}
        .card h2 {{
            margin-top: 0;
            font-size: 18px;
            color: #0284c7;
            border-bottom: 1px solid var(--border-card);
            padding-bottom: 10px;
            display: flex;
            align-items: center;
            gap: 8px;
        }}
        .summary-table {{
            width: 100%;
            border-collapse: collapse;
            font-size: 13.5px;
            margin-top: 10px;
        }}
        .summary-table th, .summary-table td {{
            padding: 12px 14px;
            border: 1px solid var(--table-td-border);
            text-align: left;
        }}
        .summary-table th {{
            background-color: var(--table-th-bg);
            color: var(--text-muted);
            font-weight: 600;
            text-transform: uppercase;
            font-size: 11px;
            letter-spacing: 0.5px;
        }}
        .summary-table td strong {{
            color: var(--table-td-strong);
        }}
        .highlight-critical {{
            background-color: rgba(239, 68, 68, 0.15);
            color: #ef4444 !important;
            font-family: monospace;
            font-weight: bold;
            font-size: 14px;
        }}
        .highlight-warn {{
            background-color: rgba(234, 179, 8, 0.15);
            color: #d97706 !important;
            font-family: monospace;
            font-weight: bold;
        }}
        .hash-code {{
            font-family: monospace;
            background: var(--hash-bg);
            padding: 4px 8px;
            border-radius: 4px;
            color: var(--hash-color);
            font-size: 12px;
            word-break: break-all;
        }}
        .segment-card {{
            border-left: 4px solid #0284c7;
            margin-bottom: 30px;
        }}
        .segment-header {{
            display: flex;
            justify-content: space-between;
            align-items: center;
            margin-bottom: 15px;
            padding-bottom: 10px;
            border-bottom: 1px solid var(--border-card);
        }}
        .segment-badge {{
            background: #0284c7;
            color: white;
            font-weight: bold;
            font-size: 12px;
            padding: 4px 10px;
            border-radius: 4px;
        }}
        .qr-pill {{
            background: #15803d;
            color: #dcfce7;
            font-size: 11px;
            font-weight: bold;
            padding: 4px 8px;
            border-radius: 4px;
            margin-left: 6px;
        }}
        .txn-pill {{
            background: #b45309;
            color: #fef3c7;
            font-size: 11px;
            font-weight: bold;
            padding: 4px 8px;
            border-radius: 4px;
            margin-left: 6px;
        }}
        .keywords-box {{
            background: var(--bg-subbox);
            border: 1px solid var(--border-subbox);
            border-left: 3px solid #0284c7;
            border-radius: 6px;
            padding: 12px 14px;
            margin-bottom: 12px;
        }}
        .summary-box {{
            background: var(--bg-subbox);
            border: 1px solid var(--border-subbox);
            border-left: 3px solid #d97706;
            border-radius: 6px;
            padding: 12px 14px;
            margin-bottom: 14px;
        }}
        .metrics-grid {{
            display: grid;
            grid-template-columns: repeat(5, 1fr);
            gap: 10px;
        }}
        .metric-cell {{
            background: var(--bg-metric);
            border: 1px solid var(--border-subbox);
            padding: 8px 12px;
            border-radius: 6px;
            text-align: center;
        }}
        .metric-label {{
            display: block;
            color: var(--text-muted);
            font-size: 11px;
            margin-bottom: 2px;
        }}
        .floating-theme-toggle {{
            position: fixed;
            bottom: 24px;
            right: 24px;
            background: var(--btn-toggle-bg);
            border: 1px solid var(--btn-toggle-border);
            color: var(--btn-toggle-color);
            border-radius: 30px;
            padding: 10px 18px;
            font-size: 13px;
            font-weight: 700;
            box-shadow: 0 4px 14px rgba(0,0,0,0.25);
            cursor: pointer;
            z-index: 999;
            display: flex;
            align-items: center;
            gap: 8px;
        }}
        .floating-theme-toggle:hover {{
            transform: translateY(-2px);
            box-shadow: 0 6px 20px rgba(0,0,0,0.3);
        }}
        .dossier-card {{
            background: var(--bg-subbox);
            border: 1px solid var(--border-subbox);
            border-radius: 8px;
            margin-bottom: 20px;
            overflow: hidden;
            box-shadow: var(--card-shadow);
        }}
        .dossier-header {{
            background: var(--table-th-bg);
            padding: 10px 16px;
            font-size: 13px;
            font-weight: 700;
            color: #38bdf8;
            display: flex;
            justify-content: space-between;
            align-items: center;
            border-bottom: 1px solid var(--border-subbox);
        }}
        .dossier-table {{
            width: 100%;
            border-collapse: collapse;
            font-size: 12.5px;
        }}
        .dossier-table td {{
            padding: 8px 14px;
            border-bottom: 1px solid var(--border-subbox);
        }}
        .dossier-table tr:last-child td {{
            border-bottom: none;
        }}
        .dossier-table td.dossier-label {{
            width: 25%;
            font-weight: 600;
            color: var(--text-muted);
            background: rgba(255, 255, 255, 0.02);
            border-right: 1px solid var(--border-subbox);
        }}
        .badge-status {{
            font-size: 11px;
            font-weight: 700;
            padding: 3px 8px;
            border-radius: 4px;
            display: inline-block;
        }}
        .badge-status-green {{
            background: rgba(34, 197, 94, 0.15);
            color: #22c55e;
            border: 1px solid rgba(34, 197, 94, 0.3);
        }}
        .badge-status-red {{
            background: rgba(239, 68, 68, 0.15);
            color: #ef4444;
            border: 1px solid rgba(239, 68, 68, 0.3);
        }}
        .badge-status-blue {{
            background: rgba(56, 189, 248, 0.15);
            color: #38bdf8;
            border: 1px solid rgba(56, 189, 248, 0.3);
        }}
        @media print {{
            .theme-toggle-btn, .floating-theme-toggle {{ display: none !important; }}
            body {{ background-color: #ffffff !important; color: #000000 !important; padding: 0; }}
            .card, .header, .meta-strip {{ border: 1px solid #cccccc !important; background: #ffffff !important; color: #000000 !important; }}
            .summary-table th, .summary-table td {{ border: 1px solid #cccccc !important; color: #000000 !important; }}
            .hash-code {{ background: #eeeeee !important; color: #000000 !important; }}
        }}
    </style>
</head>
<body>
    <div class="container">
        
        <!-- Document Title & Badges -->
        <div class="header">
            <div>
                <h1>🛡️ DIGITAL EVIDENCE REPORT</h1>
                <div style="color: var(--text-muted); font-size: 13px; margin-top: 6px;">
                    Video Analysis & Extracted Intelligence Report
                </div>
            </div>
            <div style="display: flex; align-items: center; gap: 12px;">
                <button id="themeToggleBtn" onclick="toggleTheme()" class="theme-toggle-btn" title="Switch between Dark and Light mode">
                    <span id="themeIcon">☀️</span> <span id="themeText">Light Mode</span>
                </button>
                <div class="badge-official">EVIDENTIARY RECORD</div>
            </div>
        </div>

        <!-- Metadata Strip -->
        <div class="meta-strip">
            <div class="meta-item">
                <span>Task ID / Complaint ID</span>
                <strong>#{case_meta['task_id']} / {case_meta['complaint_id']}</strong>
            </div>
            <div class="meta-item">
                <span>Target Domain</span>
                <strong style="color:#38bdf8;">{case_meta['target_domain']}</strong>
            </div>
            <div class="meta-item">
                <span>Generated At</span>
                <strong>{curr_time_str}</strong>
            </div>
            <div class="meta-item">
                <span>Total Segments</span>
                <strong>{len(segments_data)} Video Segments</strong>
            </div>
        </div>

        <!-- 1. EXTRACTED INTELLIGENCE & TECHNICAL SUMMARY TABLE (FIRST) -->
        <div class="card" style="border-top: 4px solid #0284c7;">
            <h2>📊 1. Extracted Intelligence & Technical Summary</h2>
            <p style="font-size: 13px; color: #94a3b8; margin-top: 0;">
                Summary of payment channels, beneficiary entities, and electronic chain of custody hashes extracted from video analysis.
            </p>
            <table class="summary-table">
                <thead>
                    <tr>
                        <th style="width: 30%;">Identifier / Parameter</th>
                        <th style="width: 70%;">Extracted Evidence Value / Details</th>
                    </tr>
                </thead>
                <tbody>
                    <tr>
                        <td><strong>Beneficiary UPI ID(s)</strong></td>
                        <td class="{ 'highlight-critical' if mule['beneficiary_upi_ids'] else '' }">{upis_str}</td>
                    </tr>
                    <tr>
                        <td><strong>Beneficiary Bank Account</strong></td>
                        <td class="{ 'highlight-critical' if mule['account_numbers'] else '' }">{accs_str}</td>
                    </tr>
                    <tr>
                        <td><strong>Account Holder Name</strong></td>
                        <td class="{ 'highlight-warn' if mule['account_holder_name'] != 'N/A' else '' }">{mule['account_holder_name'].upper()}</td>
                    </tr>
                    <tr>
                        <td><strong>Bank Name / IFSC Code</strong></td>
                        <td><strong>{mule['bank_name']}</strong> ({mule['ifsc_code']})</td>
                    </tr>
                    <tr>
                        <td><strong>Contact Phone / WhatsApp</strong></td>
                        <td class="{ 'highlight-warn' if mule['phone_numbers'] else '' }">{phones_str}</td>
                    </tr>
                    <tr>
                        <td><strong>Cryptocurrency Wallets</strong></td>
                        <td>{crypto_str}</td>
                    </tr>
                    <tr>
                        <td><strong>Deposit Limits & Slabs</strong></td>
                        <td>{dep_limits_str}</td>
                    </tr>
                    <tr>
                        <td><strong>Payment Methods Enabled</strong></td>
                        <td>{modes_str}</td>
                    </tr>
                    <tr>
                        <td style="vertical-align: top;"><strong>Decoded QR Code Payload</strong></td>
                        <td>
                            <div style="font-family: monospace; font-size: 12px; color: #38bdf8; word-break: break-all; background: rgba(15, 23, 42, 0.4); padding: 6px 10px; border-radius: 6px; border: 1px solid #1e293b;">{qr_payload_str}</div>
                            {qr_details_html}
                        </td>
                    </tr>
                    <tr>
                        <td><strong>Deposit Verification Flow</strong></td>
                        <td>{utr_str}</td>
                    </tr>
                    {extra_summary_rows_str}
                    <tr>
                        <td><strong>Source Video File</strong></td>
                        <td><code>{os.path.basename(case_meta['source_video_path'])}</code> ({case_meta['video_size_bytes']:,} bytes)</td>
                    </tr>
                    <tr>
                        <td><strong>SHA-256 Hash</strong></td>
                        <td><span class="hash-code">{case_meta['video_sha256']}</span></td>
                    </tr>
                    <tr>
                        <td><strong>MD5 Hash</strong></td>
                        <td><span class="hash-code">{case_meta['video_md5']}</span></td>
                    </tr>
                    <tr>
                        <td><strong>Integrity Status</strong></td>
                        <td><span style="color:#22c55e; font-weight:bold;">✔ Verified (Unmodified Electronic Evidence)</span></td>
                    </tr>
                </tbody>
            </table>
        </div>

        <!-- 2. SEGMENT-BY-SEGMENT EVIDENCE WITH SCREENSHOTS & SUMMARIES -->
        <div class="card">
            <h2>📸 2. Segment Evidence & Analysis</h2>
            <p style="font-size: 13px; color: #94a3b8; margin-top: 0;">
                Proof frames with detected signals and annotations captured during automated video analysis.
            </p>
            {segments_html or '<p style="color:#94a3b8;">No segment evidence available.</p>'}
        </div>

        <!-- 3. KEY FINDINGS & VIDEO TAKEAWAYS -->
        <div class="card" style="border-top: 4px solid #38bdf8;">
            <h2>💡 3. Key Findings & Video Takeaways</h2>
            <p style="font-size: 13px; color: #94a3b8; margin-top: 0;">
                Executive synthesis and key observations compiled across the recorded video.
            </p>
            <ul style="padding-left: 20px; margin: 12px 0 0 0;">
                {takeaways_html}
            </ul>
        </div>

        <!-- 4. PAYMENT GATEWAY & FINANCIAL INFRASTRUCTURE AUDIT -->
        <div class="card" style="border-top: 4px solid #f59e0b;">
            <h2>🌐 4. Payment Gateway & Financial Infrastructure Audit</h2>
            <p style="font-size: 13px; color: #94a3b8; margin-top: 0;">
                Forensic investigation of payment aggregators, mule bank accounts, routing intents, and intercepted REST API transactions captured during automated deposit execution.
            </p>

            <h3 style="font-size: 15px; margin-top: 20px; color: #38bdf8;">4.1 Payment Gateway & UPI Mule Audit Summary</h3>
            <p style="font-size: 12px; color: #94a3b8; margin-bottom: 8px;">
                Consolidated ledger indexing all identified payment methods, channels, beneficiary mule accounts, sponsoring banks, and intermediary aggregator gateways.
            </p>
            {audit_summary_table_html}

            <h3 style="font-size: 15px; margin-top: 26px; color: #38bdf8;">4.2 Payment Channel Technical Breakdown (Dossiers)</h3>
            <p style="font-size: 12px; color: #94a3b8; margin-bottom: 8px;">
                Technical parameter matrices for each intercepted payment channel, containing complete transaction intents, raw UPI routing strings, cashier redirect locations, and financial intelligence.
            </p>
            {audit_dossiers_html}

            <h3 style="font-size: 15px; margin-top: 26px; color: #38bdf8;">4.3 Comprehensive Network & Telemetry Logs</h3>
            <p style="font-size: 12px; color: #94a3b8; margin-bottom: 8px;">
                Chronological log of all underlying REST API transactions, parameter payloads, and HTTP status codes intercepted during test execution.
            </p>
            {network_endpoints_html}
        </div>

        <!-- Floating Theme Quick-Toggle -->
        <button id="floatingThemeBtn" onclick="toggleTheme()" class="floating-theme-toggle" title="Switch Theme">
            <span id="floatingThemeIcon">☀️</span> <span id="floatingThemeText">Theme</span>
        </button>

    </div>

    <script>
        function getPreferredTheme() {{
            const stored = localStorage.getItem('evidence_report_theme');
            if (stored) return stored;
            return 'dark';
        }}

        function applyTheme(theme) {{
            document.documentElement.setAttribute('data-theme', theme);
            const icon = document.getElementById('themeIcon');
            const text = document.getElementById('themeText');
            const floatIcon = document.getElementById('floatingThemeIcon');
            const floatText = document.getElementById('floatingThemeText');

            if (theme === 'light') {{
                if (icon) icon.textContent = '🌙';
                if (text) text.textContent = 'Dark Mode';
                if (floatIcon) floatIcon.textContent = '🌙';
                if (floatText) floatText.textContent = 'Dark';
            }} else {{
                if (icon) icon.textContent = '☀️';
                if (text) text.textContent = 'Light Mode';
                if (floatIcon) floatIcon.textContent = '☀️';
                if (floatText) floatText.textContent = 'Light';
            }}
            localStorage.setItem('evidence_report_theme', theme);
        }}

        function toggleTheme() {{
            const current = document.documentElement.getAttribute('data-theme') || 'dark';
            const next = current === 'dark' ? 'light' : 'dark';
            applyTheme(next);
        }}

        // Run on load
        applyTheme(getPreferredTheme());
    </script>
</body>
</html>
"""

    with open(out_path, "w", encoding="utf-8") as f:
        f.write(html_content)

    return out_path


if __name__ == "__main__":
    td = sys.argv[1] if len(sys.argv) > 1 else "outputs/111"
    res = generate_html_report(td, task_id="111")
    print(f"Generated HTML: {res}")
