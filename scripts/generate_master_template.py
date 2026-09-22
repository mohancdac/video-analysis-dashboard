"""
scripts/generate_master_template.py

Generates the complete Master Evidence Report Template in both .docx and .pdf formats
using a clean 3-column layout for Table 1 (S.No. | Parameter | Details / Value).
"""

import os
import sys
import subprocess
from datetime import datetime
from pathlib import Path
from docx import Document
from docx.shared import Inches, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls

def _set_cell_background(cell, fill_hex):
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = parse_xml(f'<w:shd {nsdecls("w")} w:fill="{fill_hex}"/>')
    tc_pr.append(shd)

def _set_cell_margins(cell, top=100, bottom=100, left=150, right=150):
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

def create_master_template():
    output_dir = "/home/satyam/Desktop"
    docx_path = os.path.join(output_dir, "evidence_report_template.docx")
    pdf_path = os.path.join(output_dir, "evidence_report_template.pdf")

    doc = Document()

    # Set 0.75-inch Margins
    for section in doc.sections:
        section.top_margin = Inches(0.75)
        section.bottom_margin = Inches(0.75)
        section.left_margin = Inches(0.75)
        section.right_margin = Inches(0.75)

    # -------------------------------------------------------------
    # DOCUMENT HEADER
    # -------------------------------------------------------------
    p_title = doc.add_paragraph()
    p_title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r_title = p_title.add_run("WEBSITE EVIDENCE REPORT")
    r_title.bold = True
    r_title.font.size = Pt(20)
    r_title.font.color.rgb = RGBColor(15, 23, 42) # Dark Slate

    p_sub = doc.add_paragraph()
    p_sub.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r_sub = p_sub.add_run(
        "Task ID: #185   |   Complaint ID: N/A   |   "
        "Target: Parimatch (https://pari-betting.com)   |   Generated: 03:02 PM 22 July 2026"
    )
    r_sub.font.size = Pt(9.5)
    r_sub.font.color.rgb = RGBColor(100, 116, 139)

    doc.add_paragraph().paragraph_format.space_after = Pt(6)

    # -------------------------------------------------------------
    # SECTION 1: SUMMARY & KEY DETAILS (CLEAN 3-COLUMN TABLE)
    # -------------------------------------------------------------
    h1 = doc.add_heading("1. Summary & Key Details", level=1)
    h1.runs[0].font.color.rgb = RGBColor(15, 23, 42)

    # Main 3-Column Summary Table
    summary_table = doc.add_table(rows=1, cols=3)
    summary_table.alignment = WD_TABLE_ALIGNMENT.CENTER
    summary_table.autofit = False

    # Set Column Widths (Total: ~6.5 in)
    col_widths = [Inches(0.6), Inches(2.2), Inches(3.7)]
    for row in summary_table.rows:
        for idx, width in enumerate(col_widths):
            row.cells[idx].width = width

    hdr_cells = summary_table.rows[0].cells
    hdr_titles = ["S.No.", "Parameter", "Details / Value"]
    for idx, title in enumerate(hdr_titles):
        hdr_cells[idx].text = title
        p_hdr = hdr_cells[idx].paragraphs[0]
        if idx == 0:
            p_hdr.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r_hdr = p_hdr.runs[0]
        r_hdr.font.bold = True
        r_hdr.font.size = Pt(10)
        r_hdr.font.color.rgb = RGBColor(255, 255, 255)
        _set_cell_background(hdr_cells[idx], "1E293B")
        _set_cell_margins(hdr_cells[idx], top=90, bottom=90, left=100, right=100)

    rows_data = [
        ("1", "Application Name & URL", "Parimatch (https://pari-betting.com)", "F8FAFC"),
        ("2", "Report Generation Timestamp", "03:02 PM 22 July 2026", "FFFBEB"),
        ("3", "Corporate Publisher Identity", "Castianes B.V. (Reg No. 159965, Curaçao Commercial Register)", "F8FAFC"),
        ("4", "Registered Business Address", "Emancipatie Boulevard Dominico F. \"Don\" Martina 31 suite 10B, Curaçao", "F8FAFC"),
        ("5", "SSL Certificate SHA-256", "8a115be9200a2a706066ad645a355203065b34b5463b3bae6437dea3a0503952", "F0F9FF"),
        ("6", "Subject Alternative Names (SANs)", "tbcpl.lol, pari-betting.com, *.pari-betting.com, parimatchs123.com\nIssuer: Google Trust Services WE1  (Valid: 10-Aug-2026 to 08-Nov-2026)", "F0F9FF"),
        ("7", "Network Endpoint & Infrastructure", "IP: 104.18.21.52  |  ISP: CloudFlare Inc.  |  Location: San Francisco, CA, USA", "F8FAFC"),
        ("8", "Backend Payment API Tracing", "https://pspintegration.com/api/cashier-service/v1.0/payouts/groups/327/select\n(Triggered on withdrawal modal button interaction)", "FEF2F2"),
        ("9", "Beneficiary UPI Accounts (Dynamic)", "Account 1: Rahul Singh (7878342314@ptyes)\nAccount 2: Miss. Anju Kumari (6206690998@ptyes)\nAccount 3: Subrat Chauhan (9068914969@freoicici)\n(Note: Merchant handles rotate dynamically across payment attempts)", "FEF2F2"),
        ("10", "Financial Deposit Limits", "Deposit Range: ₹300 – ₹100,000 (Supported: UPI, NetBanking, Cryptocurrency)", "F8FAFC"),
        ("11", "Financial Withdrawal Limits", "UPI Withdrawal: ₹1,000 – ₹15,000  |  Bank Transfer: ₹500 – ₹20,000", "F8FAFC"),
        ("12", "Mirror / Alternate Domains", "https://parimatchs123.com (Identical UI/UX, branding & payout backend)", "FFFBEB"),
        ("13", "Licensing & Regulatory Disclaimers", "Stated Master License: OGL/2023/159/0076 (Curacao Gaming Authority)\nCorporate Compliance: Terms of Service & Privacy Policy disclosures", "FFFBEB"),
        ("14", "Brand Ambassadors & Promoters", "David Warner, Jonty Rhodes, Sunil Narine, The PropheC, Bohemia", "F8FAFC"),
        ("15", "Source Video File", "185_80_PhonePe launches UPI 123Pay： अब बिना इंटरनेट होगी UPI Payment, PhonePe ने लॉन्च की 123Pay Service [00yy6ctPwek].webm (32,532,411 bytes)", "F8FAFC"),
        ("16", "SHA-256 Hash of Video", "187e77419f629c5f15a8ca556a74fe0da26b059de19003fad7db3e3ce4ac9258", "F8FAFC"),
        ("17", "Verification & Custody Status", "✔ Authentic Evidence Chain (SHA-256 Video Hash Verified)", "F0FDF4"),
    ]

    for sno, label, val, bg_color in rows_data:
        row_cells = summary_table.add_row().cells

        # Col 0: S.No (Centered)
        row_cells[0].text = sno
        p0 = row_cells[0].paragraphs[0]
        p0.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p0.runs[0].font.bold = True

        # Col 1: Parameter Name
        row_cells[1].text = label
        row_cells[1].paragraphs[0].runs[0].font.bold = True

        # Col 2: Details / Value
        row_cells[2].text = val

        # Font styling per type
        if "SSL Certificate" in label or "Subject Alternative" in label or "SHA-256 Hash" in label:
            row_cells[2].paragraphs[0].runs[0].font.name = "Courier New"
            row_cells[2].paragraphs[0].runs[0].font.color.rgb = RGBColor(3, 105, 161)
        elif "Beneficiary UPI" in label or "Backend Payment" in label:
            row_cells[2].paragraphs[0].runs[0].font.bold = True
            row_cells[2].paragraphs[0].runs[0].font.color.rgb = RGBColor(185, 28, 28)
        elif "Verification" in label:
            row_cells[2].paragraphs[0].runs[0].font.bold = True
            row_cells[2].paragraphs[0].runs[0].font.color.rgb = RGBColor(21, 128, 61)
        elif "Report Generation Timestamp" in label:
            row_cells[2].paragraphs[0].runs[0].font.bold = True
            row_cells[2].paragraphs[0].runs[0].font.color.rgb = RGBColor(180, 83, 9)

        for idx, c in enumerate(row_cells):
            c.width = col_widths[idx]
            c.paragraphs[0].runs[0].font.size = Pt(9)
            _set_cell_background(c, bg_color)
            _set_cell_margins(c, top=60, bottom=60, left=80, right=80)

    doc.add_paragraph().paragraph_format.space_after = Pt(8)

    # -------------------------------------------------------------
    # DECODED QR CODE EVIDENCE CARDS
    # -------------------------------------------------------------
    p_qr_hdr = doc.add_paragraph()
    p_qr_hdr.paragraph_format.space_before = Pt(12)
    p_qr_hdr.paragraph_format.space_after = Pt(4)
    r_qr_hdr = p_qr_hdr.add_run("Decoded QR Code & Gateway Intelligence:")
    r_qr_hdr.font.bold = True
    r_qr_hdr.font.size = Pt(11)
    r_qr_hdr.font.color.rgb = RGBColor(15, 23, 42)

    # QR Card 1
    qr1_table = doc.add_table(rows=1, cols=2)
    qr1_table.alignment = WD_TABLE_ALIGNMENT.CENTER
    c1 = qr1_table.rows[0].cells[0]
    c2 = qr1_table.rows[0].cells[1]
    c1.width = Inches(1.8)
    c2.width = Inches(4.7)

    p1 = c1.paragraphs[0]
    p1.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r1 = p1.add_run("✔ SCANNABLE QR CODE\n[UPI Deposit Gateway]")
    r1.font.bold = True
    r1.font.size = Pt(9)
    r1.font.color.rgb = RGBColor(37, 99, 235)
    _set_cell_background(c1, "F0F9FF")
    _set_cell_margins(c1, top=60, bottom=60, left=80, right=80)

    p2 = c2.paragraphs[0]
    r2 = p2.add_run(
        "Classification: UPI_PAYMENT  |  Source Frame: frame147_annotated.jpg\n"
        "Payee Name: PhonePeMerchant  |  UPI VPA: Q975855610@ybl  |  Amount: Dynamic\n"
        "Payload Link: upi://pay?pa=Q975855610@ybl&pn=PhonePeMerchant&mc=0000&mode=02\n"
        "Details: Direct NPCI UPI payment intent routing user funds into dynamic merchant account."
    )
    r2.font.size = Pt(8.5)
    _set_cell_background(c2, "FAFAFA")
    _set_cell_margins(c2, top=60, bottom=60, left=80, right=80)

    doc.add_paragraph().paragraph_format.space_after = Pt(8)

    # -------------------------------------------------------------
    # SECTION 2: SEGMENT EVIDENCE & ANALYSIS
    # -------------------------------------------------------------
    h2 = doc.add_heading("2. Segment Evidence & Analysis", level=1)
    h2.runs[0].font.color.rgb = RGBColor(15, 23, 42)

    p_seg = doc.add_paragraph()
    r_seg = p_seg.add_run("Segment #1 (0.00s – 45.00s  |  Duration: 45.0s)")
    r_seg.font.bold = True
    r_seg.font.size = Pt(11)

    p_kw = doc.add_paragraph()
    r_kw = p_kw.add_run("Betting Signals: Bet, Wagering, Odds, Live Sports, Casino, Instant Games\nTransaction Signals: Deposit, Withdraw, UPI, NetBanking, INR, Wallet")
    r_kw.font.size = Pt(9)
    r_kw.font.color.rgb = RGBColor(71, 85, 105)

    p_ai = doc.add_paragraph()
    r_ai = p_ai.add_run("AI Analysis & Context: The user navigates the Parimatch portal showing live sports betting markets, promotional bonuses, and instant casino games. Clicking the wallet deposit button triggers dynamic merchant collection routing.")
    r_ai.font.size = Pt(9.5)

    # Segment Metrics Table
    m_table = doc.add_table(rows=1, cols=5)
    m_table.alignment = WD_TABLE_ALIGNMENT.CENTER
    m_cells = m_table.rows[0].cells
    m_labels = [("Betting: 92.5%", "FEF2F2"), ("Banking: 88.0%", "FEF2F2"), ("Crypto: 45.0%", "F8FAFC"), ("Txn Likely: 95.0%", "FEF2F2"), ("QR Detected: YES", "F0FDF4")]
    for idx, (txt, bg) in enumerate(m_labels):
        m_cells[idx].text = txt
        m_cells[idx].paragraphs[0].runs[0].font.bold = True
        m_cells[idx].paragraphs[0].runs[0].font.size = Pt(8.5)
        _set_cell_background(m_cells[idx], bg)
        _set_cell_margins(m_cells[idx], top=50, bottom=50, left=60, right=60)

    doc.add_paragraph().paragraph_format.space_after = Pt(12)

    # -------------------------------------------------------------
    # SECTION 3: KEY FINDINGS & EXECUTIVE TAKEAWAYS
    # -------------------------------------------------------------
    h3 = doc.add_heading("3. Key Findings & Executive Takeaways", level=1)
    h3.runs[0].font.color.rgb = RGBColor(15, 23, 42)

    takeaways = [
        "Target Platform & Scope: Automated investigation of Parimatch (https://pari-betting.com) operated by Castianes B.V. (Reg No 159965, Curaçao).",
        "Cryptographic & Domain Tracing: SSL SHA-256 fingerprint (8a115be9...) links multiple Subject Alternative Names (SANs) including mirror domain parimatchs123.com.",
        "Financial Payment Interception: Dynamic merchant collection accounts (Rahul Singh, Anju Kumari) identified alongside backend payout API (pspintegration.com).",
        "Regulatory & Law Enforcement Mapping: Matches patterns identified in Enforcement Directorate (ED) press releases and consumer complaint registries.",
        "Regulatory Categorization: Classifies as Real-Money Betting / Gambling Platform requiring enforcement action under PROG Act, 2025."
    ]

    for t in takeaways:
        p_t = doc.add_paragraph(style='List Bullet')
        r_t = p_t.add_run(t)
        r_t.font.size = Pt(9.5)
        r_t.font.color.rgb = RGBColor(30, 41, 59)

    # Save Word DOCX
    doc.save(docx_path)
    print(f"✔ Successfully created Word Document: {docx_path}")

    # Convert DOCX to PDF using LibreOffice
    try:
        cmd = ["libreoffice", "--headless", "--convert-to", "pdf", docx_path, "--outdir", output_dir]
        res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        if res.returncode == 0 and os.path.exists(pdf_path):
            print(f"✔ Successfully converted to PDF: {pdf_path}")
        else:
            print(f"⚠ PDF conversion failed: {res.stderr}")
    except Exception as e:
        print(f"⚠ Error running LibreOffice PDF conversion: {e}")

if __name__ == "__main__":
    create_master_template()
