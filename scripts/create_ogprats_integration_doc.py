import os
import sys
from docx import Document
from docx.shared import Inches, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_ALIGN_VERTICAL
from docx.oxml import parse_xml, OxmlElement
from docx.oxml.ns import nsdecls, qn

DOCS_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "docs"))
DOCX_OUTPUT_PATH = os.path.join(DOCS_DIR, "OG_PRATS_INTEGRATION_GUIDE.docx")
MD_OUTPUT_PATH = os.path.join(DOCS_DIR, "OG_PRATS_INTEGRATION_GUIDE.md")

# Color Palette Constants
COLOR_PRIMARY = RGBColor(15, 23, 42)      # Deep Navy #0F172A
COLOR_SECONDARY = RGBColor(2, 132, 199)   # Vibrant Blue #0284C7
COLOR_ACCENT = RGBColor(13, 148, 136)     # Deep Teal #0D9488
COLOR_BODY = RGBColor(51, 65, 85)         # Slate #334155
COLOR_MUTED = RGBColor(100, 116, 139)     # Cool Gray #64748B
COLOR_SUCCESS = RGBColor(5, 150, 105)     # Emerald #059669
COLOR_WARNING = RGBColor(217, 119, 6)     # Amber #D97706
COLOR_DANGER = RGBColor(220, 38, 38)      # Crimson #DC2626

def set_cell_background(cell, hex_color):
    """Sets background color of a docx table cell."""
    tcPr = cell._tc.get_or_add_tcPr()
    shd = parse_xml(f'<w:shd {nsdecls("w")} w:fill="{hex_color}"/>')
    tcPr.append(shd)

def set_cell_margins(cell, top=100, bottom=100, left=150, right=150):
    """Sets cell padding in dxa (1 pt = 20 dxa)."""
    tcPr = cell._tc.get_or_add_tcPr()
    tcMar = parse_xml(
        f'<w:tcMar {nsdecls("w")}>'
        f'<w:top w:w="{top}" w:type="dxa"/>'
        f'<w:bottom w:w="{bottom}" w:type="dxa"/>'
        f'<w:left w:w="{left}" w:type="dxa"/>'
        f'<w:right w:w="{right}" w:type="dxa"/>'
        f'</w:tcMar>'
    )
    tcPr.append(tcMar)

def add_header_callout(doc, title, subtitle):
    """Creates a stylized executive header banner."""
    tbl = doc.add_table(rows=1, cols=1)
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    tbl.autofit = False
    
    cell = tbl.cell(0, 0)
    cell.width = Inches(6.5)
    set_cell_background(cell, "0F172A")
    set_cell_margins(cell, top=260, bottom=260, left=300, right=300)
    
    p = cell.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.LEFT
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(4)
    
    r_tag = p.add_run("C-DAC CYBER INCIDENT INVESTIGATION INFRASTRUCTURE\n")
    r_tag.font.name = "Calibri"
    r_tag.font.size = Pt(9.5)
    r_tag.font.bold = True
    r_tag.font.color.rgb = RGBColor(56, 189, 248) # Sky blue
    
    r_title = p.add_run(f"{title}\n")
    r_title.font.name = "Calibri"
    r_title.font.size = Pt(20)
    r_title.font.bold = True
    r_title.font.color.rgb = RGBColor(255, 255, 255)
    
    r_sub = p.add_run(subtitle)
    r_sub.font.name = "Calibri"
    r_sub.font.size = Pt(11)
    r_sub.font.italic = True
    r_sub.font.color.rgb = RGBColor(226, 232, 240)
    
    p_spacer = doc.add_paragraph()
    p_spacer.paragraph_format.space_after = Pt(8)

def add_callout_box(doc, text, level="info"):
    """Adds a callout alert box with a colored left border."""
    border_color = "0284C7"
    bg_color = "F0F9FF"
    tag = "INFO"
    tag_color = RGBColor(2, 132, 199)
    
    if level == "important":
        border_color = "D97706"
        bg_color = "FFFBEB"
        tag = "IMPORTANT"
        tag_color = RGBColor(217, 119, 6)
    elif level == "success":
        border_color = "059669"
        bg_color = "ECFDF5"
        tag = "VERIFIED STATUS"
        tag_color = RGBColor(5, 150, 105)
    elif level == "diagnostic":
        border_color = "DC2626"
        bg_color = "FEF2F2"
        tag = "DIAGNOSTIC NOTICE"
        tag_color = RGBColor(220, 38, 38)
        
    tbl = doc.add_table(rows=1, cols=1)
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    tbl.autofit = False
    
    cell = tbl.cell(0, 0)
    cell.width = Inches(6.5)
    set_cell_background(cell, bg_color)
    set_cell_margins(cell, top=140, bottom=140, left=200, right=180)
    
    # Left border only
    tcPr = cell._tc.get_or_add_tcPr()
    borders = parse_xml(
        f'<w:tcBorders {nsdecls("w")}>'
        f'<w:top w:val="none"/>'
        f'<w:left w:val="single" w:sz="36" w:space="0" w:color="{border_color}"/>'
        f'<w:bottom w:val="none"/>'
        f'<w:right w:val="none"/>'
        f'</w:tcBorders>'
    )
    tcPr.append(borders)
    
    p = cell.paragraphs[0]
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(2)
    
    r_tag = p.add_run(f"[{tag}] ")
    r_tag.font.name = "Calibri"
    r_tag.font.size = Pt(10)
    r_tag.font.bold = True
    r_tag.font.color.rgb = tag_color
    
    r_text = p.add_run(text)
    r_text.font.name = "Calibri"
    r_text.font.size = Pt(10.5)
    r_text.font.color.rgb = COLOR_BODY
    
    doc.add_paragraph().paragraph_format.space_after = Pt(6)

def add_code_block(doc, code_str):
    """Adds a formatted monospace code snippet block."""
    tbl = doc.add_table(rows=1, cols=1)
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    tbl.autofit = False
    cell = tbl.cell(0, 0)
    cell.width = Inches(6.5)
    set_cell_background(cell, "F8FAFC")
    set_cell_margins(cell, top=120, bottom=120, left=180, right=180)
    
    # Gray light border
    tcPr = cell._tc.get_or_add_tcPr()
    borders = parse_xml(
        f'<w:tcBorders {nsdecls("w")}>'
        f'<w:top w:val="single" w:sz="6" w:space="0" w:color="CBD5E1"/>'
        f'<w:left w:val="single" w:sz="6" w:space="0" w:color="CBD5E1"/>'
        f'<w:bottom w:val="single" w:sz="6" w:space="0" w:color="CBD5E1"/>'
        f'<w:right w:val="single" w:sz="6" w:space="0" w:color="CBD5E1"/>'
        f'</w:tcBorders>'
    )
    tcPr.append(borders)
    
    p = cell.paragraphs[0]
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(0)
    r = p.add_run(code_str)
    r.font.name = "Consolas"
    r.font.size = Pt(9.5)
    r.font.color.rgb = RGBColor(30, 41, 59)
    
    doc.add_paragraph().paragraph_format.space_after = Pt(6)

def format_heading(doc, text, level):
    h = doc.add_heading(level=level)
    h.paragraph_format.keep_with_next = True
    run = h.add_run(text)
    run.font.name = "Calibri"
    run.bold = True
    if level == 1:
        run.font.size = Pt(15)
        run.font.color.rgb = COLOR_PRIMARY
        h.paragraph_format.space_before = Pt(16)
        h.paragraph_format.space_after = Pt(6)
    elif level == 2:
        run.font.size = Pt(13)
        run.font.color.rgb = COLOR_SECONDARY
        h.paragraph_format.space_before = Pt(12)
        h.paragraph_format.space_after = Pt(4)
    elif level == 3:
        run.font.size = Pt(11)
        run.font.color.rgb = COLOR_ACCENT
        h.paragraph_format.space_before = Pt(8)
        h.paragraph_format.space_after = Pt(3)
    return h

def add_body_p(doc, text, bold_prefix=None, space_after=4):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(space_after)
    p.paragraph_format.line_spacing = 1.15
    if bold_prefix:
        r_pre = p.add_run(bold_prefix)
        r_pre.font.name = "Calibri"
        r_pre.font.size = Pt(10.5)
        r_pre.font.bold = True
        r_pre.font.color.rgb = COLOR_PRIMARY
    r_body = p.add_run(text)
    r_body.font.name = "Calibri"
    r_body.font.size = Pt(10.5)
    r_body.font.color.rgb = COLOR_BODY
    return p

def add_bullet_p(doc, text, bold_prefix=None):
    p = doc.add_paragraph(style='List Bullet')
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(3)
    p.paragraph_format.line_spacing = 1.15
    if bold_prefix:
        r_pre = p.add_run(bold_prefix)
        r_pre.font.name = "Calibri"
        r_pre.font.size = Pt(10.5)
        r_pre.font.bold = True
        r_pre.font.color.rgb = COLOR_PRIMARY
    r_body = p.add_run(text)
    r_body.font.name = "Calibri"
    r_body.font.size = Pt(10.5)
    r_body.font.color.rgb = COLOR_BODY
    return p

def create_table(doc, headers, rows, col_widths=None):
    """Creates a cleanly styled table with header and alternate row shading."""
    tbl = doc.add_table(rows=len(rows) + 1, cols=len(headers))
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    tbl.autofit = False
    
    # Header Row
    hdr_cells = tbl.rows[0].cells
    for i, h_text in enumerate(headers):
        hdr_cells[i].text = h_text
        set_cell_background(hdr_cells[i], "0F172A")
        set_cell_margins(hdr_cells[i], top=120, bottom=120, left=140, right=140)
        p = hdr_cells[i].paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.LEFT
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(0)
        run = p.runs[0]
        run.font.name = "Calibri"
        run.font.size = Pt(10)
        run.font.bold = True
        run.font.color.rgb = RGBColor(255, 255, 255)
        if col_widths and i < len(col_widths):
            hdr_cells[i].width = col_widths[i]
            
    # Data Rows
    for r_idx, row_data in enumerate(rows):
        row_cells = tbl.rows[r_idx + 1].cells
        bg_color = "F8FAFC" if r_idx % 2 == 1 else "FFFFFF"
        for c_idx, val in enumerate(row_data):
            row_cells[c_idx].text = str(val)
            set_cell_background(row_cells[c_idx], bg_color)
            set_cell_margins(row_cells[c_idx], top=90, bottom=90, left=140, right=140)
            p = row_cells[c_idx].paragraphs[0]
            p.paragraph_format.space_before = Pt(0)
            p.paragraph_format.space_after = Pt(0)
            if len(p.runs) > 0:
                run = p.runs[0]
                run.font.name = "Calibri"
                run.font.size = Pt(9.5)
                run.font.color.rgb = COLOR_BODY
            if col_widths and c_idx < len(col_widths):
                row_cells[c_idx].width = col_widths[c_idx]
                
    # Add subtle border
    for row in tbl.rows:
        for cell in row.cells:
            tcPr = cell._tc.get_or_add_tcPr()
            borders = parse_xml(
                f'<w:tcBorders {nsdecls("w")}>'
                f'<w:top w:val="single" w:sz="4" w:space="0" w:color="E2E8F0"/>'
                f'<w:left w:val="none"/>'
                f'<w:bottom w:val="single" w:sz="4" w:space="0" w:color="E2E8F0"/>'
                f'<w:right w:val="none"/>'
                f'</w:tcBorders>'
            )
            tcPr.append(borders)
            
    doc.add_paragraph().paragraph_format.space_after = Pt(6)


def build_integration_document():
    doc = Document()
    
    # Page Margins (0.75 in)
    sections = doc.sections
    for section in sections:
        section.top_margin = Inches(0.75)
        section.bottom_margin = Inches(0.75)
        section.left_margin = Inches(0.75)
        section.right_margin = Inches(0.75)

    # -------------------------------------------------------------
    # 1. Header Banner
    # -------------------------------------------------------------
    add_header_callout(
        doc,
        title="Video Intelligence & Web Investigator\nOG-PRATS Integration Architecture",
        subtitle="End-to-End Operational Specification, API Contracts & Diagnostic Report | C-DAC"
    )

    # -------------------------------------------------------------
    # Document Metadata
    # -------------------------------------------------------------
    meta_headers = ["Parameter", "Configuration Value", "Environment Context"]
    meta_rows = [
        ["System Role", "Autonomous Web Investigator & Video Intelligence Engine", "Production Forensic Worker"],
        ["Central CMS Platform", "OG-PRATS (C-DAC Cyber Incident Management)", "Central Dispatcher & Database"],
        ["Central Server IP", "http://10.244.0.148:8000", "Internal C-DAC Subnet"],
        ["Processing Node IP", "http://10.244.1.33:8000 (API) / :8501 (Streamlit)", "Local Investigator Station"],
        ["High-Speed AI Host", "http://10.244.1.54:1234/v1 (google/gemma-4-e4b)", "Dedicated Multimodal Vision Node"],
        ["Default Evidence Artifact", "evidence_report.docx (DOCX format mandatory)", "Attached via multipart/form-data"],
        ["Verification Case Proof", "Complaint #153-2026 (Target: croreplay.com)", "Crawl complete; Report ready"],
    ]
    create_table(doc, meta_headers, meta_rows, [Inches(1.8), Inches(2.8), Inches(1.9)])

    # -------------------------------------------------------------
    # 2. Executive Summary
    # -------------------------------------------------------------
    format_heading(doc, "1. Executive Summary & Integration Purpose", level=1)
    add_body_p(
        doc,
        "This document provides the definitive architectural specification and technical walkthrough "
        "for the automated integration between the Central C-DAC Incident Management Platform (OG-PRATS) "
        "and the specialized Video Analysis & Autonomous Web Investigator engine. "
        "The objective of this integration is zero-touch evidence collection: when a cyber fraud complaint "
        "containing malicious URLs is dispatched by an officer in OG-PRATS, our engine autonomously launches a "
        "stealth browser session, navigates past landing page cloaks, records the screen as high-definition video, "
        "executes deep AI multimodal analysis (OCR, betting game detection, UPI QR code recognition), "
        "compiles a court-ready forensic Word report (.docx), and dispatches the completed report back to OG-PRATS."
    )

    add_callout_box(
        doc,
        "Key Milestone: End-to-end inbound triggering was validated on Complaint #153-2026 (croreplay.com). "
        "Our engine received the payload, recorded video '93_unknown_domain.webm', completed verdict generation, "
        "and generated 'evidence_report.docx' ready for delivery.",
        level="success"
    )

    # -------------------------------------------------------------
    # 3. System Architecture & Network Topology
    # -------------------------------------------------------------
    format_heading(doc, "2. Network Topology & Interaction Flow", level=1)
    add_body_p(
        doc,
        "The integration operates via a bidirectional asynchronous REST architecture across the C-DAC internal network:"
    )

    flow_headers = ["Phase", "Initiator", "Target Endpoint", "Data Format", "Description"]
    flow_rows = [
        [
            "Phase 1: Ingestion",
            "OG-PRATS (10.244.0.148)",
            "POST http://10.244.1.33:8000/api/v1/investigate",
            "application/json",
            "Dispatches single or batch target URLs under a Complaint ID."
        ],
        [
            "Phase 2: Execution",
            "Worker Node (10.244.1.33)",
            "Playwright + FastWhisper + Qwen2-VL / Llama Engine",
            "Local Pipeline",
            "Sequential crawl, video capture, splash bypass, OCR & AI verdict."
        ],
        [
            "Phase 3: Artifact Gen",
            "Worker Node (10.244.1.33)",
            "python-docx Engine (outputs/<task_id>/)",
            ".docx File",
            "Generates 'evidence_report.docx' with embedded screenshots & QR data."
        ],
        [
            "Phase 4: Callback",
            "Worker Node (10.244.1.33)",
            "POST http://10.244.0.148:8000/api/v1/ingestion/web-investigator/callback",
            "multipart/form-data",
            "Uploads evidence_report.docx with status, channel, and complaint ID."
        ]
    ]
    create_table(doc, flow_headers, flow_rows, [Inches(1.1), Inches(1.2), Inches(1.8), Inches(1.0), Inches(1.4)])

    # -------------------------------------------------------------
    # 4. API Contracts & Specifications
    # -------------------------------------------------------------
    format_heading(doc, "3. Complete API Specifications", level=1)
    
    format_heading(doc, "3.1 Inbound Endpoint: POST /api/v1/investigate", level=2)
    add_body_p(
        doc,
        "Invoked by OG-PRATS to trigger autonomous web investigation. Supports both multi-target batch payloads "
        "and single-target ad-hoc payloads. Multi-target requests are executed sequentially to prevent Chromium GPU/CPU contention."
    )
    
    add_body_p(doc, "Multi-Target Request Payload Schema (Recommended):", bold_prefix="JSON Schema: ")
    add_code_block(
        doc,
        '{\n'
        '  "complaint_number": "153-2026",\n'
        '  "job_id": "web-investigate-2b1ceae7-2f5f-4f44-a2e3-fc70ec03fa65",\n'
        '  "targets": [\n'
        '    {\n'
        '      "target_id": "tgt_001_croreplay",\n'
        '      "url": "https://croreplay.com"\n'
        '    }\n'
        '  ],\n'
        '  "duration": 60,\n'
        '  "callback_url": "http://10.244.0.148:8000/api/v1/ingestion/web-investigator/callback"\n'
        '}'
    )
    
    add_body_p(doc, "Immediate Acknowledgment Response (HTTP 200 OK):", bold_prefix="Response Schema: ")
    add_code_block(
        doc,
        '{\n'
        '  "status": "accepted",\n'
        '  "complaint_number": "153-2026",\n'
        '  "job_id": "web-investigate-2b1ceae7-2f5f-4f44-a2e3-fc70ec03fa65",\n'
        '  "total_targets": 1,\n'
        '  "execution_mode": "sequential",\n'
        '  "message": "Sequential investigation started for 1 target(s). Callbacks will be dispatched individually to OG-PRATS."\n'
        '}'
    )

    format_heading(doc, "3.2 Outbound Endpoint: POST /api/v1/ingestion/web-investigator/callback", level=2)
    add_body_p(
        doc,
        "Invoked by our engine upon completion of each target investigation to deliver the forensic report into OG-PRATS."
    )

    cb_headers = ["Field Name", "Type", "Required?", "Description & Example"]
    cb_rows = [
        ["complaint_number", "string", "Required", "Original complaint identifier (e.g. '153' or '153-2026')."],
        ["channel", "string", "Required", "Target URL investigated (e.g. 'https://croreplay.com'). Alias: 'url'."],
        ["status", "string", "Required", "'completed' | 'failed' (case-insensitive)."],
        ["job_id", "string", "Optional", "Echoes back the exact job_id dispatched by OG-PRATS."],
        ["target_id", "string", "Optional", "Echoes back target UUID for 1-to-1 work-item resolution."],
        ["file", "binary file", "Required if status=completed", "Forensic report attached as evidence_report.docx (application/vnd.openxmlformats-officedocument.wordprocessingml.document)."],
        ["error", "string", "Required if status=failed", "Human-readable error description if the crawl or analysis failed."]
    ]
    create_table(doc, cb_headers, cb_rows, [Inches(1.4), Inches(0.9), Inches(1.1), Inches(3.1)])

    # -------------------------------------------------------------
    # 5. Autonomous Investigation Engine Features
    # -------------------------------------------------------------
    format_heading(doc, "4. Autonomous Investigation & Engine Capabilities", level=1)
    add_bullet_p(doc, "Autonomous Headless Chromium crawler records navigation, DOM mutations, and interactions into .webm format.", "Playwright HD Screen Recording: ")
    add_bullet_p(doc, "Intelligent 5-second heuristics automatically detect and click cloaking splash screen buttons ('Enter', 'Official Website', 'Play Now', 'Continue', 'Agree 18+').", "Splash Cloak Bypass: ")
    add_bullet_p(doc, "Tesseract + OpenCV extract banking details, UPI IDs, account numbers, and betting game names dynamically.", "Multimodal Frame OCR: ")
    add_bullet_p(doc, "Automated pyzbar scanning flags UPI QR payment codes and cryptocurrency deposit addresses (USDT TRC-20, BTC).", "Payment & QR Detection: ")
    add_bullet_p(doc, "Deep reasoning summarizes overall legal violation, platform category, and forensic evidentiary chain.", "LLM Forensic Verdict: ")
    add_bullet_p(doc, "Compiles full case metadata, AI summary, chronological segment logs, and embedded 3.5\" proof screenshots into a single DOCX document.", "Word Report (.docx) Generator: ")

    # -------------------------------------------------------------
    # 6. Streamlit Command Center UI
    # -------------------------------------------------------------
    format_heading(doc, "5. Streamlit Command Center: OG-PRATS Monitor", level=1)
    add_body_p(
        doc,
        "The Streamlit dashboard (port 8501) provides an officer-friendly Command Center with three dedicated operation modes in the sidebar:"
    )
    add_bullet_p(doc, "Interactive launcher to crawl single URLs with live progress bar and step-by-step logs.", "1. Launch Autonomous Agent: ")
    add_bullet_p(doc, "Direct upload of pre-recorded video or audio evidence files for retrospective AI analysis.", "2. Manual Evidence Upload: ")
    add_bullet_p(doc, "Live control room tracking complaints ingested from OG-PRATS, target progress, and callback delivery statuses.", "3. OG-PRATS Web Investigator Monitor: ")

    add_body_p(doc, "Key features inside the OG-PRATS Monitor view:", bold_prefix="Monitor Capabilities: ")
    add_bullet_p(doc, "Real-time counters for Complaints Ingested, Targets Tracked, Active Ingestions, and DOCX Callbacks Sent.", "Live KPI Cards: ")
    add_bullet_p(doc, "Accordion grouped by Complaint Number. Features 1-click '🔍 View Evidence' and direct '📝 DOCX' download.", "Target Ledgers: ")
    add_bullet_p(doc, "Shows timestamp, complaint ID, target URL, attached file, HTTP status badge, and server response preview.", "Outbound Callback Ledger: ")
    add_bullet_p(doc, "Allows instant manual re-dispatch of any completed task's .docx report to OG-PRATS without re-crawling.", "1-Click '🔄 Dispatch' Button: ")

    # -------------------------------------------------------------
    # 7. Diagnostic Root Cause Analysis
    # -------------------------------------------------------------
    format_heading(doc, "6. Root Cause Analysis: Callback Delivery Status (HTTP 500)", level=1)
    
    add_callout_box(
        doc,
        "Executive Finding: The video recording, AI analysis, and evidence_report.docx generation for "
        "Complaint #153-2026 were 100% SUCCESSFUL on our machine. The delivery failure shown in the Outbound Ledger "
        "is caused by an unhandled HTTP 500 Internal Error on the OG-PRATS central server (10.244.0.148:8000).",
        level="diagnostic"
    )

    add_body_p(
        doc,
        "When our engine dispatches the completed report to 'http://10.244.0.148:8000/api/v1/ingestion/web-investigator/callback', "
        "the OG-PRATS FastAPI server responds with:"
    )
    add_code_block(
        doc,
        'HTTP/1.1 500 Internal Server Error\n'
        'Content-Type: application/json\n'
        '{\n'
        '  "success": false,\n'
        '  "message": "An internal error occurred.",\n'
        '  "error": { "code": "INTERNAL_ERROR" },\n'
        '  "request_id": "01f7b652-ccfc-4555-9c4b-5996e3444b9a"\n'
        '}'
    )

    add_body_p(doc, "Comparative Forensic Probing on Central Server (10.244.0.148:8000):", bold_prefix="Technical Proof: ")
    
    diag_headers = ["Endpoint Tested", "Test Payload Sent", "Response Code", "Diagnostic Conclusion"]
    diag_rows = [
        [
            "/api/v1/ingestion/telegram/callback",
            "complaint: 'test', channel: 'example.com'",
            "HTTP 404 Not Found",
            "Clean validation logic works ('No complaint matches test'). Handler is stable."
        ],
        [
            "/api/v1/ingestion/web-investigator/callback",
            "Empty body ({})",
            "HTTP 422 Validation Error",
            "FastAPI schema validation passes incoming traffic ('Field required: body.status')."
        ],
        [
            "/api/v1/ingestion/web-investigator/callback",
            "status: 'completed', complaint: '153-2026', file: evidence_report.docx",
            "HTTP 500 Internal Error",
            "The Python handler function crashes with an unhandled exception before file ingestion."
        ],
        [
            "/api/v1/ingestion/web-investigator/callback",
            "status: 'failed', error: 'test'",
            "HTTP 500 Internal Error",
            "Fails even without binary file, proving the bug is inside the route handler logic itself."
        ]
    ]
    create_table(doc, diag_headers, diag_rows, [Inches(1.8), Inches(1.8), Inches(1.3), Inches(1.6)])

    # -------------------------------------------------------------
    # 8. Action Plan for Team Lead & OG-PRATS Developers
    # -------------------------------------------------------------
    format_heading(doc, "7. Recommended Resolution & Next Steps", level=1)
    
    add_body_p(
        doc,
        "To resolve the delivery status and achieve complete end-to-end operational sign-off:",
        bold_prefix="Action Plan: "
    )
    
    add_bullet_p(
        doc,
        "Ask the OG-PRATS backend engineer to inspect their terminal or logs for request_id: '01f7b652-ccfc-4555-9c4b-5996e3444b9a'. "
        "The Python stack trace will immediately reveal the exact line number throwing the exception (e.g. an unhandled SQLAlchemy lookup, missing directory permission, or undefined variable).",
        "Step 1 (OG-PRATS Team): "
    )
    add_bullet_p(
        doc,
        "Once the OG-PRATS developer applies the patch to 'web_investigator_callback', no re-crawl is required. "
        "Simply open the Streamlit dashboard on our node and click the '🔄 Dispatch' button in Complaint #153-2026. "
        "The engine will re-send 'evidence_report.docx' and update the badge to '✅ 200 OK'.",
        "Step 2 (Instant Verification): "
    )
    add_bullet_p(
        doc,
        "Ensure both nodes have systemd unit files or Docker containers with auto-restart enabled. "
        "The processing node is fully configured to handle concurrent ingestions sequentially without crashing.",
        "Step 3 (Production Readiness): "
    )

    # Save document
    doc.save(DOCX_OUTPUT_PATH)
    print(f"✅ Successfully generated Word Document: {DOCX_OUTPUT_PATH}")

if __name__ == "__main__":
    build_integration_document()
