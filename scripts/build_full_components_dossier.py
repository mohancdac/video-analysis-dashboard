import os
import sys
import docx
from docx.shared import Inches, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_ALIGN_VERTICAL
from docx.oxml import parse_xml, OxmlElement
from docx.oxml.ns import nsdecls, qn
from PIL import Image

DOCX_OUT = "outputs/Framework_Components_and_Workflow_Dossier.docx"

def create_document():
    doc = docx.Document()
    
    # Page setup - 0.75 in margins for maximum readable width
    sections = doc.sections
    for section in sections:
        section.top_margin = Inches(0.75)
        section.bottom_margin = Inches(0.75)
        section.left_margin = Inches(0.75)
        section.right_margin = Inches(0.75)
        
        # Header / Footer
        header = section.header
        hp = header.paragraphs[0]
        hp.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        hrun = hp.add_run("CONFIDENTIAL // C-DAC CYBER-INVESTIGATION SQUAD // MEITY PROG ACT 2025")
        hrun.font.name = "Calibri"
        hrun.font.size = Pt(8.5)
        hrun.font.color.rgb = RGBColor(148, 163, 184)
        
        footer = section.footer
        fp = footer.paragraphs[0]
        fp.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        frun = fp.add_run("Autonomous UX Profiling & Video Evidence Extraction Framework — Technical Architecture & Component Dossier")
        frun.font.name = "Calibri"
        frun.font.size = Pt(8.5)
        frun.font.color.rgb = RGBColor(148, 163, 184)

    # Styling helpers
    PRIMARY_COLOR = RGBColor(10, 37, 64)       # Deep Navy #0A2540
    SECONDARY_COLOR = RGBColor(30, 58, 138)   # Royal Navy #1E3A8A
    TEAL_COLOR = RGBColor(13, 148, 136)       # Dark Teal #0D9488
    DARK_NEUTRAL = RGBColor(30, 41, 59)       # Charcoal #1E293B
    MUTED_COLOR = RGBColor(100, 116, 139)     # Slate Muted #64748B

    def set_cell_background(cell, fill_hex):
        tcPr = cell._tc.get_or_add_tcPr()
        shd = parse_xml(f'<w:shd {nsdecls("w")} w:fill="{fill_hex}"/>')
        tcPr.append(shd)

    def set_cell_margins(cell, top=140, bottom=140, left=180, right=180):
        tcPr = cell._tc.get_or_add_tcPr()
        tcMar = parse_xml(f'''
            <w:tcMar {nsdecls("w")}>
                <w:top w:w="{top}" w:type="dxa"/>
                <w:bottom w:w="{bottom}" w:type="dxa"/>
                <w:left w:w="{left}" w:type="dxa"/>
                <w:right w:w="{right}" w:type="dxa"/>
            </w:tcMar>
        ''')
        tcPr.append(tcMar)

    def set_table_borders(table, color="CBD5E1", sz="4", val="single"):
        tblPr = table._tbl.tblPr
        borders = parse_xml(f'''
            <w:tblBorders {nsdecls("w")}>
                <w:top w:val="{val}" w:sz="{sz}" w:space="0" w:color="{color}"/>
                <w:left w:val="{val}" w:sz="{sz}" w:space="0" w:color="{color}"/>
                <w:bottom w:val="{val}" w:sz="{sz}" w:space="0" w:color="{color}"/>
                <w:right w:val="{val}" w:sz="{sz}" w:space="0" w:color="{color}"/>
                <w:insideH w:val="{val}" w:sz="{sz}" w:space="0" w:color="{color}"/>
                <w:insideV w:val="{val}" w:sz="{sz}" w:space="0" w:color="{color}"/>
            </w:tblBorders>
        ''')
        tblPr.append(borders)

    def add_callout(title, text, bg_hex="F8FAFC", border_color="0A2540"):
        tbl = doc.add_table(rows=1, cols=1)
        tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
        tbl.autofit = False
        cell = tbl.cell(0, 0)
        cell.width = Inches(7.0)
        set_cell_background(cell, bg_hex)
        set_cell_margins(cell, top=140, bottom=140, left=200, right=200)
        
        tcPr = cell._tc.get_or_add_tcPr()
        borders = parse_xml(f'''
            <w:tcBorders {nsdecls("w")}>
                <w:top w:val="none"/>
                <w:left w:val="single" w:sz="24" w:space="0" w:color="{border_color}"/>
                <w:bottom w:val="none"/>
                <w:right w:val="none"/>
            </w:tcBorders>
        ''')
        tcPr.append(borders)
        
        p = cell.paragraphs[0]
        p.paragraph_format.space_before = Pt(3)
        p.paragraph_format.space_after = Pt(3)
        p.paragraph_format.line_spacing = 1.15
        r_title = p.add_run(f"📌 {title}: ")
        r_title.bold = True
        r_title.font.name = "Calibri"
        r_title.font.size = Pt(10.5)
        r_title.font.color.rgb = PRIMARY_COLOR
        
        r_text = p.add_run(text)
        r_text.font.name = "Calibri"
        r_text.font.size = Pt(10)
        r_text.font.color.rgb = DARK_NEUTRAL
        
        p_space = doc.add_paragraph()
        p_space.paragraph_format.space_before = Pt(0)
        p_space.paragraph_format.space_after = Pt(4)

    def add_heading_1(text):
        p = doc.add_paragraph()
        p.paragraph_format.space_before = Pt(18)
        p.paragraph_format.space_after = Pt(6)
        p.paragraph_format.keep_with_next = True
        run = p.add_run(text)
        run.bold = True
        run.font.name = "Calibri"
        run.font.size = Pt(16)
        run.font.color.rgb = PRIMARY_COLOR
        return p

    def add_heading_2(text):
        p = doc.add_paragraph()
        p.paragraph_format.space_before = Pt(14)
        p.paragraph_format.space_after = Pt(4)
        p.paragraph_format.keep_with_next = True
        run = p.add_run(text)
        run.bold = True
        run.font.name = "Calibri"
        run.font.size = Pt(13)
        run.font.color.rgb = SECONDARY_COLOR
        return p

    def add_heading_3(text):
        p = doc.add_paragraph()
        p.paragraph_format.space_before = Pt(10)
        p.paragraph_format.space_after = Pt(2)
        p.paragraph_format.keep_with_next = True
        run = p.add_run(text)
        run.bold = True
        run.font.name = "Calibri"
        run.font.size = Pt(11)
        run.font.color.rgb = TEAL_COLOR
        return p

    def add_body(text, bold_prefix=None, space_after=4):
        p = doc.add_paragraph()
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(space_after)
        p.paragraph_format.line_spacing = 1.15
        if bold_prefix:
            r_pre = p.add_run(bold_prefix)
            r_pre.bold = True
            r_pre.font.name = "Calibri"
            r_pre.font.size = Pt(10.5)
            r_pre.font.color.rgb = DARK_NEUTRAL
        r = p.add_run(text)
        r.font.name = "Calibri"
        r.font.size = Pt(10.5)
        r.font.color.rgb = DARK_NEUTRAL
        return p

    def add_bullet(text, bold_prefix=None):
        p = doc.add_paragraph(style='List Bullet')
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(3)
        p.paragraph_format.line_spacing = 1.15
        if bold_prefix:
            r_pre = p.add_run(bold_prefix)
            r_pre.bold = True
            r_pre.font.name = "Calibri"
            r_pre.font.size = Pt(10)
            r_pre.font.color.rgb = DARK_NEUTRAL
        r = p.add_run(text)
        r.font.name = "Calibri"
        r.font.size = Pt(10)
        r.font.color.rgb = DARK_NEUTRAL
        return p

    def add_image_box(image_path, caption_text, width_in=6.0):
        if not os.path.exists(image_path):
            add_body(f"[Image file not found: {image_path}]")
            return
        
        # Check aspect ratio
        try:
            im = Image.open(image_path)
            w, h = im.size
            aspect = h / w
            # If extremely tall, clamp width
            if aspect > 1.3:
                width_in = min(width_in, 4.8)
        except Exception:
            pass
        
        tbl = doc.add_table(rows=2, cols=1)
        tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
        tbl.autofit = False
        cell_img = tbl.cell(0, 0)
        cell_cap = tbl.cell(1, 0)
        cell_img.width = Inches(width_in)
        cell_cap.width = Inches(width_in)
        
        set_cell_background(cell_img, "FFFFFF")
        set_cell_background(cell_cap, "F8FAFC")
        set_cell_margins(cell_img, top=100, bottom=60, left=100, right=100)
        set_cell_margins(cell_cap, top=60, bottom=100, left=120, right=120)
        
        set_table_borders(tbl, color="CBD5E1", sz="4", val="single")
        
        p_img = cell_img.paragraphs[0]
        p_img.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p_img.paragraph_format.space_before = Pt(2)
        p_img.paragraph_format.space_after = Pt(2)
        r_img = p_img.add_run()
        r_img.add_picture(image_path, width=Inches(width_in - 0.2))
        
        p_cap = cell_cap.paragraphs[0]
        p_cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p_cap.paragraph_format.space_before = Pt(2)
        p_cap.paragraph_format.space_after = Pt(2)
        r_icon = p_cap.add_run("📷 Screenshot Artifact: ")
        r_icon.bold = True
        r_icon.font.name = "Calibri"
        r_icon.font.size = Pt(9)
        r_icon.font.color.rgb = SECONDARY_COLOR
        
        r_cap = p_cap.add_run(caption_text)
        r_cap.font.name = "Calibri"
        r_cap.font.size = Pt(9)
        r_cap.font.italic = True
        r_cap.font.color.rgb = MUTED_COLOR
        
        p_post = doc.add_paragraph()
        p_post.paragraph_format.space_before = Pt(0)
        p_post.paragraph_format.space_after = Pt(6)

    # ==================== COVER / HEADER ====================
    title_p = doc.add_paragraph()
    title_p.paragraph_format.space_before = Pt(24)
    title_p.paragraph_format.space_after = Pt(4)
    title_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    trun = title_p.add_run("AUTONOMOUS UX PROFILING & VIDEO INTELLIGENCE FRAMEWORK")
    trun.bold = True
    trun.font.name = "Calibri"
    trun.font.size = Pt(22)
    trun.font.color.rgb = PRIMARY_COLOR

    sub_p = doc.add_paragraph()
    sub_p.paragraph_format.space_before = Pt(0)
    sub_p.paragraph_format.space_after = Pt(14)
    sub_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    srun = sub_p.add_run("Comprehensive Component Breakdown, Teammate Matrix & End-to-End Operational Dossier\nC-DAC E-Security Group // Ministry of Electronics & IT (MeitY) // PROG Act 2025")
    srun.font.name = "Calibri"
    srun.font.size = Pt(11)
    srun.font.color.rgb = MUTED_COLOR

    # Meta Table
    meta_tbl = doc.add_table(rows=4, cols=2)
    meta_tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    meta_tbl.autofit = False
    set_table_borders(meta_tbl, color="CBD5E1", sz="4", val="single")
    meta_rows = [
        ("Lead Architect & Engineer:", "Satyam Sahu (Video Analytics, Stealth Crawler, CV/OCR, LLM & Reporting)"),
        ("Core Engineering Teammates:", "Vedant Thakur (Web Scraping, OSINT, Telegram Crawler, Navigation Agent)\nAjay Kumar (Complaint Tracking, Multi-Node Deployment, Scorecard Attribution)"),
        ("Legal & Statutory Mandate:", "Promotion and Regulation of Online Gaming Act (PROG Act), 2025 // Sec 65B Indian Evidence Act"),
        ("System Architecture Role:", "Zero-Touch Cyber-Forensic Evidence Collection, Banking Rail Freezing & Mirror Radar")
    ]
    for idx, (label, val) in enumerate(meta_rows):
        c0 = meta_tbl.cell(idx, 0)
        c1 = meta_tbl.cell(idx, 1)
        c0.width = Inches(2.2)
        c1.width = Inches(4.8)
        set_cell_background(c0, "F1F5F9")
        set_cell_background(c1, "FFFFFF")
        set_cell_margins(c0, 80, 80, 120, 120)
        set_cell_margins(c1, 80, 80, 120, 120)
        
        p0 = c0.paragraphs[0]
        p0.paragraph_format.space_after = Pt(0)
        r0 = p0.add_run(label)
        r0.bold = True
        r0.font.name = "Calibri"
        r0.font.size = Pt(9.5)
        r0.font.color.rgb = PRIMARY_COLOR
        
        p1 = c1.paragraphs[0]
        p1.paragraph_format.space_after = Pt(0)
        r1 = p1.add_run(val)
        r1.font.name = "Calibri"
        r1.font.size = Pt(9.5)
        r1.font.color.rgb = DARK_NEUTRAL

    doc.add_paragraph().paragraph_format.space_after = Pt(10)

    # Executive Overview
    add_heading_1("1. Executive Framework Overview & Architecture Lifecycle")
    add_body(
        "Online betting, wagering, and predatory gaming platforms represent a major national cybercrime challenge in India. "
        "These illicit networks exploit domestic financial rails—specifically Unified Payments Interface (UPI) VPAs, dynamic QR codes, "
        "and mule bank accounts—while concealing their backend infrastructure through Cloudflare cloaking, mobile device user-agent gating, "
        "and rapid domain rotation (whack-a-mole evasion). "
        "Our team has engineered an Autonomous UX Profiling and Video Intelligence Framework that transforms manual, 4-hour cyber "
        "investigations into a fully automated, court-admissible forensic pipeline completing in under 90 seconds."
    )
    add_body(
        "The framework executes across a unified 7-stage operational lifecycle, integrating specialized components built and maintained "
        "by our core engineering squad (Satyam Sahu, Vedant Thakur, and Ajay Kumar). Below is the high-level Prima Facie assessment "
        "architecture flowchart illustrating the entire operational journey from complaint intake to regulatory submission:"
    )

    # Insert Prima Facie diagram
    add_image_box(
        "docs/architecture/diagrams/prima_facie_framework_dark.png",
        "Figure 1: End-to-End Online Gaming Apps Prima Facie Assessment Framework Architecture (C-DAC Hyderabad).",
        width_in=5.8
    )

    doc.add_page_break()

    # Master Component Summary Table
    add_heading_1("2. Master Component Summary & Teammate Matrix")
    add_body(
        "The following master table provides the 1-to-2 liner technical role, primary teammate ownership, and strategic evidentiary output "
        "for each of the 13 modules comprising our cyber-investigation pipeline:"
    )

    components_summary = [
        ("1. Complaint Tracking Tool", "Ajay Kumar\nSatyam Sahu", 
         "Central intake ledger that assigns OGAI/2026/XX reference numbers, logs incoming complaints, and orchestrates asynchronous task dispatch.",
         "Validated Complaint Records & Task IDs"),
        ("2. Telegram Scraper", "Vedant Thakur", 
         "Autonomous Telethon/MTProto crawler that monitors syndicate channels, extracting promotional broadcasts, payment VPAs, and APK mirrors.",
         "Channel Metadata, Raw Posts & Banners"),
        ("3. Telegram Similarity Check", "Vedant Thakur\nSatyam Sahu", 
         "Fuzzy text embedding and admin-link matching engine that identifies coordinated channel syndicates and shared mule banking accounts.",
         "Cross-Channel Syndicate Attribution Graph"),
        ("4. Web Scraper", "Vedant Thakur\nSatyam Sahu", 
         "Stealth reconnaissance engine that resolves DNS/SSL SAN certificates, traces redirect hops, and harvests APKs while bypassing bot shields.",
         "Pre-Flight Threat Dossier & APK Binaries"),
        ("5. Web App Analysis", "Satyam Sahu", 
         "Deep Single Page Application (SPA) profiler that intercepts CDP network traffic, maps live casino iframes, and explores cashier deposit hubs.",
         "Dynamic Gateway Webhooks & Cashier APIs"),
        ("6. Screen Navigation", "Vedant Thakur\nSatyam Sahu", 
         "Visual AI agent (OmniParser + vision-LLM) that navigates complex betting interfaces, handles 228-seed logins, and manages OTP interception.",
         "Authenticated Browser State & Deposit Routes"),
        ("7. Platform Similarity Check", "Satyam Sahu", 
         "Mathematical fingerprinting engine evaluating 50+ parameters (dHash, GTM, JARM TLS) to distinguish common operators from white-label templates.",
         "Mirror Fleet Dossier & Cluster Matrix"),
        ("8. Screen Recording", "Satyam Sahu", 
         "Playwright screencast module capturing continuous 1080p lossless .webm session video of gameplay, login, and deposit execution.",
         "High-Definition Video Evidence Stream"),
        ("9. Video Analysis", "Satyam Sahu", 
         "PyAV demuxing pipeline enforcing 1:1 second-to-frame sampling, pixel-difference drift filtering (L1 < 8%), and Jaccard scene detection.",
         "Curated Scene Chapters & Keyframes"),
        ("10. Keyword Extraction", "Satyam Sahu", 
         "Dual-pass Tesseract OCR and coordinate-aware annotator overlaying 7-tier colored bounding boxes and decoding UPI QR payloads.",
         "Annotated Proof Frames & Banking VPAs"),
        ("11. Summarizing Observations", "Satyam Sahu", 
         "Air-gapped sovereign LLM (Gemma-4B) and 1,529-rule risk engine synthesizing statutory culpability without external cloud data leakage.",
         "Executive Verdict & Risk Scoring Matrix"),
        ("12. Report Generation", "Satyam Sahu", 
         "Forensic Word/PDF compiler assembling 15-page court-ready dossiers complete with case metadata, proof frames, and Section 65B certificates.",
         "Judicial Evidence Dossier (.docx / .pdf)"),
        ("13. Review & Submission", "Ajay Kumar\nSatyam Sahu", 
         "Supervisory analyst console and automated multipart HTTP callback pushing finalized evidence dossiers into OG-PRATS for emergency blocking.",
         "Authenticated Legal Handoff & Dispatch")
    ]

    sum_tbl = doc.add_table(rows=len(components_summary) + 1, cols=4)
    sum_tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    sum_tbl.autofit = False
    set_table_borders(sum_tbl, color="CBD5E1", sz="4", val="single")

    headers = ["Component Name", "Teammates", "1-to-2 Liner Framework Role", "Key Evidentiary Output"]
    widths = [Inches(1.5), Inches(1.0), Inches(2.7), Inches(1.8)]
    for c_idx, h_text in enumerate(headers):
        cell = sum_tbl.cell(0, c_idx)
        cell.width = widths[c_idx]
        set_cell_background(cell, "0A2540")
        set_cell_margins(cell, 100, 100, 100, 100)
        p = cell.paragraphs[0]
        p.paragraph_format.space_after = Pt(0)
        r = p.add_run(h_text)
        r.bold = True
        r.font.name = "Calibri"
        r.font.size = Pt(9.5)
        r.font.color.rgb = RGBColor(255, 255, 255)

    for r_idx, (cname, tm, oneliner, out) in enumerate(components_summary):
        row_cells = sum_tbl.rows[r_idx + 1].cells
        bg_col = "FFFFFF" if r_idx % 2 == 0 else "F8FAFC"
        for c_idx, val in enumerate([cname, tm, oneliner, out]):
            cell = row_cells[c_idx]
            cell.width = widths[c_idx]
            set_cell_background(cell, bg_col)
            set_cell_margins(cell, 80, 80, 90, 90)
            p = cell.paragraphs[0]
            p.paragraph_format.space_after = Pt(0)
            p.paragraph_format.line_spacing = 1.1
            r = p.add_run(val)
            r.font.name = "Calibri"
            r.font.size = Pt(8.5)
            if c_idx == 0:
                r.bold = True
                r.font.color.rgb = PRIMARY_COLOR
            elif c_idx == 1:
                r.bold = True
                r.font.color.rgb = SECONDARY_COLOR
            else:
                r.font.color.rgb = DARK_NEUTRAL

    doc.add_page_break()

    # ==================== DETAILED 13 COMPONENTS ====================
    add_heading_1("3. In-Depth Technical Specification of Framework Components")

    # --- 1. Complaint Tracking Tool ---
    add_heading_2("Component 1: Complaint Tracking Tool (OG-PRATS Incident Management)")
    add_callout(
        "Teammate Ownership & Operational Role",
        "Lead: Ajay Kumar (Central Dispatcher, Database Hosting & Scorecards) | Co-Lead: Satyam Sahu (FastAPI Gateway & Webhook Handlers)",
        bg_hex="F1F5F9", border_color="0A2540"
    )
    add_body(
        "Serves as the central command repository and workflow orchestrator that ingests formal cybercrime complaints from the "
        "Online Gaming Authority of India (OGAI) or MeitY, assigns immutable reference identifiers (e.g., OGAI/2026/153), and "
        "dispatches automated investigation jobs across distributed worker nodes.",
        bold_prefix="One-Liner Framework Definition: "
    )
    add_image_box(
        "outputs/og_prats_page1-1.png",
        "Figure 2: Central C-DAC Incident Management Platform (OG-PRATS) Inbound Ingestion Request, Ingestion Sequence Diagram, and Work Item Lifecycle Interface.",
        width_in=5.6
    )
    add_heading_3("What This Component Does:")
    add_bullet("Acts as the master intake gateway for citizen and regulatory complaints forwarded via official channels (oga.india@meity.gov.in).", "Complaint Intake & Normalization: ")
    add_bullet("Assigns standardized case numbers following the formula OGAI/<Year>/<Number>, ensuring end-to-end traceability across all documentation.", "Immutable Case Reference Generator: ")
    add_bullet("Parses unstructured email and portal submissions to extract target URLs, promotional Telegram links, and APK hosting endpoints.", "Target Disaggregation: ")
    add_bullet("Exposes REST endpoints (POST /api/v1/investigate) to asynchronously push target lists to specialized worker nodes across the C-DAC LAN.", "Asynchronous REST Dispatcher: ")
    add_bullet("Tracks the live status of active investigations (pending, crawling, analyzing, completed, failed) with real-time polling.", "Lifecycle State Tracking: ")
    
    add_heading_3("How It Helps Our Framework:")
    add_bullet("Replaces manual email forwarding and spreadsheet tracking with an automated, synchronized event queue across the investigation squad.", "Zero Administrative Overhead: ")
    add_bullet("Guarantees strict compliance with the Standard Operating Procedure (SOP) mandated under the Promotion and Regulation of Online Gaming Act, 2025.", "Statutory Compliance Enforcement: ")
    add_bullet("Enables seamless workload sharing among team members (Satyam, Vedant, Ajay), with automated investigator attribution on case scorecards.", "Multi-Investigator Orchestration: ")

    # --- 2. Telegram Scraper ---
    add_heading_2("Component 2: Telegram Scraper (Channel Crawler & OSINT Engine)")
    add_callout(
        "Teammate Ownership & Operational Role",
        "Lead: Vedant Thakur (Telethon Scraper, Channel Ingestion & MTProto Sessions) | Contributor: Satyam Sahu (Entity Extraction Integration)",
        bg_hex="F1F5F9", border_color="0A2540"
    )
    add_body(
        "An autonomous intelligence crawler that joins and monitors suspect Telegram channels and groups, capturing promotional broadcasts, "
        "referral tokens, direct APK download links, and mule banking UPI handles deployed by betting syndicates.",
        bold_prefix="One-Liner Framework Definition: "
    )
    add_image_box(
        "outputs/telegram_evidence_ui.png",
        "Figure 3: Telegram Channel Crawler Evidence Console displaying channel risk verdict (High Risk Online Money Gaming - 85), message history, and promotional parameters.",
        width_in=5.8
    )
    add_heading_3("What This Component Does:")
    add_bullet("Uses Telethon and MTProto client pools to resolve public t.me/* usernames, join invite links, and crawl channel histories.", "Automated Channel Ingestion: ")
    add_bullet("Extracts raw message text, pinned announcements, betting tip sheets, match schedules, and referral bonus structures.", "Message Stream Harvesting: ")
    add_bullet("Downloads image banners, promotional flyers, and payment proof screenshots posted by syndicate administrators.", "Multimedia Evidence Curation: ")
    add_bullet("Sniffs posted URL shorteners and redirect funnels to unmask destination betting websites and hidden Android package files.", "Link & Affiliate Unmasking: ")
    add_bullet("Flags recurring UPI IDs, WhatsApp support contacts, and administrator phone numbers for financial intelligence extraction.", "Entity Detection: ")

    add_heading_3("How It Helps Our Framework:")
    add_bullet("Intercepts the primary user acquisition funnel for illegal Indian wagering syndicates who rely on Telegram to bypass Google Play restrictions.", "Top-of-Funnel Visibility: ")
    add_bullet("Captures fleeting promotional links and backup mirror domains before public complaints are formally filed.", "Proactive Threat Detection: ")
    add_bullet("Provides direct evidence of 'promotion and inducement', a critical statutory offense under Section 4 and 5 of the PROG Act 2025.", "Evidentiary Value for Prosecution: ")

    # --- 3. Telegram Scraper -> Similarity Check ---
    add_heading_2("Component 3: Telegram Scraper — Similarity Check (Syndicate Fingerprinting)")
    add_callout(
        "Teammate Ownership & Operational Role",
        "Lead: Vedant Thakur (Channel Deduplication & Graph Mapping) | Co-Lead: Satyam Sahu (Text Embeddings & Cross-Platform Correlation)",
        bg_hex="F1F5F9", border_color="0A2540"
    )
    add_body(
        "Performs fuzzy semantic comparison and cross-channel entity clustering across crawled Telegram networks to identify common syndicates "
        "operating dozens of lookalike promotional channels under different brand identities.",
        bold_prefix="One-Liner Framework Definition: "
    )
    add_image_box(
        "outputs/similarity_sample_page1-1.png",
        "Figure 4: Cross-Platform Cluster Fingerprinting & Technical Similarity Dossier mapping shared infrastructure, promotional assets, and operator linkages.",
        width_in=5.4
    )
    add_heading_3("What This Component Does:")
    add_bullet("Calculates text similarity across channel descriptions, bios, and pinned promotional templates using cosine similarity on sentence embeddings.", "Semantic Content Matching: ")
    add_bullet("Identifies channels operated by the same administrative accounts or sharing identical bot handlers (@FastDepositBot, @AutoPayoutBot).", "Administrator & Bot Correlation: ")
    add_bullet("Correlates recurring beneficiary UPI VPAs and phone numbers appearing across seemingly unrelated betting brands.", "Mule Account Nexus Detection: ")
    add_bullet("Applies perceptual image hashing (dHash) to verify identical banner templates with swapped brand logos.", "Visual Flyer Fingerprinting: ")
    add_bullet("Generates a unified similarity score establishing whether two channels belong to the same parent criminal syndicate.", "Syndicate Clustering: ")

    add_heading_3("How It Helps Our Framework:")
    add_bullet("Eliminates duplicate investigation cycles when multiple complaints cite different channels belonging to the same betting ring.", "Investigation Deduplication: ")
    add_bullet("Empowers law enforcement to execute coordinated enforcement actions against the syndicate's entire promotional footprint rather than piecemeal takedowns.", "Broad Syndicate Injunctions: ")
    add_bullet("Provides mathematical clustering evidence that links local promoters directly to offshore master entities.", "Attribution Nexus: ")

    # --- 4. Web Scraper ---
    add_heading_2("Component 4: Web Scraper (OSINT Pre-Flight & Anti-Bot Engine)")
    add_callout(
        "Teammate Ownership & Operational Role",
        "Lead: Vedant Thakur (OSINT Scraper, DNS/RDAP & Search Queries) | Co-Lead: Satyam Sahu (Playwright Stealth Evasions & Captcha Solvers)",
        bg_hex="F1F5F9", border_color="0A2540"
    )
    add_body(
        "An advanced OSINT and stealth web scraper that performs DNS reconnaissance, SSL SAN certificate mining, multi-hop redirect tracing, "
        "and anti-bot evasion to extract raw infrastructure data from suspect gambling portals.",
        bold_prefix="One-Liner Framework Definition: "
    )
    add_image_box(
        "outputs/305_after_solve.png",
        "Figure 5: Autonomous Stealth Scraper overcoming anti-bot protections, device verification gates, and interactive CAPTCHA challenges.",
        width_in=5.8
    )
    add_heading_3("What This Component Does:")
    add_bullet("Resolves authoritative DNS records, nameservers, Autonomous System Numbers (ASN), and IP geolocation using dnspython.", "Pre-Flight Domain Intelligence: ")
    add_bullet("Traces multi-hop HTTP 301/302 redirects to unmask underlying target destinations hidden behind cloaked landing pages.", "Redirect Route Mapping: ")
    add_bullet("Parses SSL/TLS Subject Alternative Name (SAN) certificate extensions to uncover hidden mirror domains hosted on the same SSL cert.", "SSL SAN Certificate Mining: ")
    add_bullet("Instruments Chromium with 23 stealth evasions (masking navigator.webdriver, WebGL vendor strings, and permissions flags).", "Stealth Anti-Bot Evasion: ")
    add_bullet("Solves automated challenges including Altcha Proof-of-Work (PoW), GeeTest slider puzzles, and graphic text CAPTCHAs.", "Automated Challenge Solvers: ")

    add_heading_3("How It Helps Our Framework:")
    add_bullet("Overcomes heavy Cloudflare, AWS WAF, and mobile cloaking shields that cause regular scrapers and search bots to fail with HTTP 403.", "100% Crawl Accessibility: ")
    add_bullet("Captures critical infrastructure intelligence before syndicates notice law enforcement scrutiny and rotate their DNS pointers.", "Real-Time Infrastructure Freeze: ")
    add_bullet("Unmasks the full mirror fleet (e.g., 10 to 25 live backup domains) in a single pre-flight scan via SSL SAN analysis.", "Fleet-Level Visibility: ")

    # --- 5. Web App Analysis ---
    add_heading_2("Component 5: Web App Analysis (Dynamic SPA & Cashier Deep Profiling)")
    add_callout(
        "Teammate Ownership & Operational Role",
        "Lead: Satyam Sahu (Cashier Profiling, Network Interceptor & SPA DOM Engines) | Contributor: Vedant Thakur (OSINT API Integration)",
        bg_hex="F1F5F9", border_color="0A2540"
    )
    add_body(
        "A deep inspection engine designed for modern dynamic Single Page Applications (Vue.js, React, Angular) that probes internal gambling "
        "game mechanics, intercepts network payment APIs, and explores cashier deposit hubs.",
        bold_prefix="One-Liner Framework Definition: "
    )
    add_image_box(
        "outputs/fairplay_deposit_page1.png",
        "Figure 6: Web App Cashier Deep Profiling displaying deposit method hubs, banking channel selections, and active transaction endpoints.",
        width_in=5.8
    )
    add_heading_3("What This Component Does:")
    add_bullet("Monitors DOM mutations and shadow roots across complex JavaScript client frameworks (Vant UI, Ant Design, Flutter Web).", "SPA Architecture Profiling: ")
    add_bullet("Intercepts Chrome DevTools Protocol (CDP) network JSON streams to capture private backend API requests, deposit webhooks, and live WebSocket feeds.", "Network Traffic Interception: ")
    add_bullet("Detects third-party embedded iframe providers (Evolution Gaming, Pragmatic Play, Ezugi, Spribe Aviator).", "Game Provider Fingerprinting: ")
    add_bullet("Navigates into user cashier hubs, profiling supported deposit rails: UPI Fast, NetBanking, IMPS, Astropay, and Crypto (USDT).", "Cashier Hub Navigation: ")
    add_bullet("Extracts fine-print regulatory licenses (Curaçao e-Gaming, Malta MGA) and offshore operating entity names from dynamic footers.", "Licensing & Entity Discovery: ")

    add_heading_3("How It Helps Our Framework:")
    add_bullet("Penetrates beyond public homepages into restricted deposit gateways where true financial crimes occur.", "Access to Restricted Financial Layers: ")
    add_bullet("Captures raw JSON API request/response payloads that prove commercial transaction intent in court.", "Indisputable Technical Evidence: ")
    add_bullet("Identifies third-party B2B software vendors and game aggregators aiding and abetting illegal operators in India.", "Supply Chain Disruption: ")

    # --- 6. Screen Navigation ---
    add_heading_2("Component 6: Web App Analysis — Screen Navigation (Autonomous AI UI Agent)")
    add_callout(
        "Teammate Ownership & Operational Role",
        "Lead: Vedant Thakur (Navigation Agent, OmniParser & LangGraph Loop) | Co-Lead: Satyam Sahu (Credential Resolver & 228-Seed Sync)",
        bg_hex="F1F5F9", border_color="0A2540"
    )
    add_body(
        "An autonomous visual agent that uses computer vision (OmniParser) and local vision-LLM reasoning to interact with betting portals, "
        "toggle registration/login tabs, autofill credentials from a 228-seed account directory, and navigate to the cashier.",
        bold_prefix="One-Liner Framework Definition: "
    )
    add_image_box(
        "outputs/kixo9_login_modal.png",
        "Figure 7: Autonomous Screen Navigation Agent detecting interactive input elements, modal overlays, and login forms.",
        width_in=5.8
    )
    add_heading_3("What This Component Does:")
    add_bullet("Parses device and browser screens into bounding boxes and UI element types without relying on brittle DOM selectors.", "Visual Screen Parsing (OmniParser): ")
    add_bullet("Executes a LangGraph observe-decide-act loop to tap buttons, type text, scroll pages, and close popups.", "Goal-Oriented Action Loop: ")
    add_bullet("Replays verified navigation sequences from past successful runs (paths/<site>/<task>.json) to bypass model latency.", "Remembered Path Shortcuts: ")
    add_bullet("Matches target domains against a pre-authenticated directory of 228 seed accounts, injecting credentials securely via placeholders.", "Seed Account Directory Sync: ")
    add_bullet("Pauses execution and displays an analyst modal when SMS/WhatsApp OTP verification is encountered, resuming upon OTP submission.", "Human-in-the-Loop OTP Forwarder: ")

    add_heading_3("How It Helps Our Framework:")
    add_bullet("Enables zero-touch traversal of entirely new, unstudied gambling portals without requiring engineers to write custom scraper code.", "Zero-Selector Agility: ")
    add_bullet("Overcomes the single largest obstacle in automated investigation: dynamic multi-step mobile registration and OTP verification.", "OTP & Login Barrier Bypass: ")
    add_bullet("Reduces human investigator intervention to a simple 5-second OTP entry when required, saving 95% of manual labor.", "Analyst Force-Multiplier: ")

    # --- 7. Platform Similarity Check ---
    add_heading_2("Component 7: Web App Analysis — Similarity Check (White-Label & Mirror Radar)")
    add_callout(
        "Teammate Ownership & Operational Role",
        "Lead: Satyam Sahu (Similarity Engine, dHash Perceptual Hashing, Rarity Weighting & Database Clustering)",
        bg_hex="F1F5F9", border_color="0A2540"
    )
    add_body(
        "A deterministic multi-vector similarity pipeline that compares technical identifiers across 260+ platforms to mathematically "
        "separate 'Same Operator / Mirror Fleet' from 'Same White-Label Software Provider'.",
        bold_prefix="One-Liner Framework Definition: "
    )
    add_image_box(
        "outputs/606/docx_pages/page-14.png",
        "Figure 8: Detailed Platform Similarity and Infrastructure Attribution Report displaying technical parameter matches and shared provider scoring.",
        width_in=5.4
    )
    add_heading_3("What This Component Does:")
    add_bullet("Extracts 50+ technical parameters grouped into distinct evidentiary layers: Analytics, Marketing, Infrastructure, DOM, and Payments.", "Multi-Layer Parameter Extraction: ")
    add_bullet("Evaluates Google Analytics (UA/G-), Google Tag Manager (GTM-), affiliate btag tokens, and live-chat license keys.", "Shared Identifier Correlation: ")
    add_bullet("Calculates perceptual visual difference between platform interfaces using 64-bit difference hashing (dHash).", "Visual dHash Fingerprinting: ")
    add_bullet("Applies Inverse Document Frequency (IDF) weighting: sharing a rare Telegram handle scores high, while Cloudflare nameservers score low.", "Statistical Rarity Weighting: ")
    add_bullet("Unmasks common backend dependencies where multiple customer-facing websites query identical central hosts (e.g., robuzz.lol).", "Central Host Attribution: ")

    add_heading_3("How It Helps Our Framework:")
    add_bullet("Completely dismantles the syndicate 'whack-a-mole' evasion tactic by detecting 7 to 20 backup mirror domains simultaneously.", "Anti-Evasion Dominance: ")
    add_bullet("Enables comprehensive Section 69A blocking orders that shut down the entire syndicate ecosystem in a single legal action.", "Comprehensive Legal Orders: ")
    add_bullet("Prevents misidentifying distinct operators who merely purchase white-label software from the same B2B provider.", "False-Positive Elimination: ")

    # --- 8. Screen Recording ---
    add_heading_2("Component 8: Web App Analysis — Screen Recording (HD Forensic Screencast)")
    add_callout(
        "Teammate Ownership & Operational Role",
        "Lead: Satyam Sahu (Playwright Video Capture, Video Compression & Custody Hashing)",
        bg_hex="F1F5F9", border_color="0A2540"
    )
    add_body(
        "A high-framerate screencasting module that continuously records the entire autonomous browsing session into tamper-evident, "
        "high-definition 1080p .webm video evidence.",
        bold_prefix="One-Liner Framework Definition: "
    )
    add_image_box(
        "outputs/lottery7_arupi_screen.png",
        "Figure 9: High-Definition Session Screen Recording capturing active lottery wagering interface and dynamic UPI payment QR gateway.",
        width_in=5.8
    )
    add_heading_3("What This Component Does:")
    add_bullet("Records the full Chromium browser viewport at 1920x1080 resolution throughout the entire crawl lifecycle.", "Full-Resolution Session Screencasting: ")
    add_bullet("Captures all intermediate micro-interactions: splash screen bypasses, modal popups, wallet recharges, and dynamic QR generation.", "Dynamic Visual Evidence Capture: ")
    add_bullet("Stores output in standardized VP8/VP9 .webm format (crawled_session.webm) with synchronized audio/visual tracks.", "Standardized Media Packaging: ")
    add_bullet("Computes SHA-256 and MD5 cryptographic hashes immediately upon recording completion to establish a strict chain of custody.", "Cryptographic Custody Hashing: ")
    add_bullet("Archives raw recordings in structured directories (/outputs/<task_id>/) bound to unique database task IDs.", "Relational Storage Binding: ")

    add_heading_3("How It Helps Our Framework:")
    add_bullet("Serves as the foundational primary electronic evidence required for Section 65B Indian Evidence Act certification.", "Primary Court-Ready Evidence: ")
    add_bullet("Provides unquestionable visual proof that an actual user located in India can access the platform and wager real money.", "Demonstration of Real-World Harm: ")
    add_bullet("Allows judicial magistrates and regulatory officers to review the exact recorded interaction without visiting the malicious website directly.", "Safe Judicial Review: ")

    # --- 9. Video Analysis ---
    add_heading_2("Component 9: Video Analysis (Frame Demuxing & Adaptive Drift Filter)")
    add_callout(
        "Teammate Ownership & Operational Role",
        "Lead: Satyam Sahu (PyAV C-Bindings, FFmpeg Slicing, Pixel-Hash Filter & Jaccard Stability Scene Detector)",
        bg_hex="F1F5F9", border_color="0A2540"
    )
    add_body(
        "An optimized video processing pipeline that decomposes raw session recordings at a uniform 1 FPS, filters static drift, and "
        "segments continuous footage into semantic narrative chapters.",
        bold_prefix="One-Liner Framework Definition: "
    )
    add_image_box(
        "docs/architecture/diagrams/fps_decision_analytics.png",
        "Figure 10: Video Analysis Engine: Frame demuxing, adaptive pixel-hash drift filter, blank screen rejector, and Jaccard token stability scene detector.",
        width_in=5.8
    )
    add_heading_3("What This Component Does:")
    add_bullet("Uses PyAV (FFmpeg 6.0 C-bindings) to decode video packets at exactly 1.0 sample per second (sampleSeconds=1.0).", "PyAV 1-FPS Packet Demuxing: ")
    add_bullet("Enforces a strict 1:1 second-to-frame index, guaranteeing that frame index N corresponds precisely to timestamp 00:00:N.", "Deterministic 1:1 Time Indexing: ")
    add_bullet("Downsamples frames to 64x64 grayscale and discards solid white/black loading screens with standard deviation sigma < 2.5.", "Blank Screen Rejector: ")
    add_bullet("Calculates mean L1 pixel difference against the previous OCR frame; if delta < 8.0%, reuses OCR results, saving 45-60% CPU compute.", "Adaptive Pixel-Hash Drift Filter: ")
    add_bullet("Tracks Jaccard token overlap between consecutive frames, slicing video into behavioral chapters when J < 0.75 for 5 frames.", "Jaccard Scene Boundary Detector: ")

    add_heading_3("How It Helps Our Framework:")
    add_bullet("Compresses multi-minute video recordings into a curated sequence of 4 to 8 high-priority behavioral chapters.", "Dramatic Compute Optimization: ")
    add_bullet("Prevents redundant OCR and LLM processing on static loading frames, reducing overall investigation latency from 15 minutes to 45 seconds.", "High-Throughput Scalability: ")
    add_bullet("Structures continuous video into chronological legal evidence: [Landing] -> [Registration] -> [Cashier] -> [Live Wagering].", "Narrative Legal Structure: ")

    # --- 10. Keyword Extraction ---
    add_heading_2("Component 10: Video Analysis — Keyword Extraction (Dual-Pass OCR & Bounding Boxes)")
    add_callout(
        "Teammate Ownership & Operational Role",
        "Lead: Satyam Sahu (Tesseract OCR Engine, Spatial Coordinate Bounding Boxes, QR Scanner & Payment ROI Cropping)",
        bg_hex="F1F5F9", border_color="0A2540"
    )
    add_body(
        "A computer vision and OCR engine that extracts on-screen text, localizes regulatory terms with coordinate-accurate colored bounding "
        "boxes, and decodes payment QR codes and banking VPAs.",
        bold_prefix="One-Liner Framework Definition: "
    )
    add_image_box(
        "outputs/606/frames/frame10_annotated.jpg",
        "Figure 11: Forensic Proof Frame with Coordinate-Accurate Bounding Boxes highlighting Banking (Green), Gaming (Orange), and Payment (Red) entities.",
        width_in=5.8
    )
    add_heading_3("What This Component Does:")
    add_bullet("Applies grayscale conversion, 2x bicubic upscaling, Gaussian blur (5x5), and adaptive thresholding prior to OCR.", "Dual-Pass Image Preprocessing: ")
    add_bullet("Runs Tesseract OCR image_to_data() with sparse text segmentation (--psm 11) to capture word coordinates and bounding boxes.", "Coordinate-Aware OCR: ")
    add_bullet("Crops the center-bottom cashier quadrant (y in [30%, 80%], x in [10%, 90%]) to extract fine-print UTRs and deposit amounts.", "Cashier Payment ROI Crop: ")
    add_bullet("Scans frames with pyzbar and OpenCV cv2.QRCodeDetector to extract UPI deep links (upi://pay?pa=...&pn=...) and crypto addresses.", "Dual-Engine QR Decoder: ")
    add_bullet("Overlays 7-tier colored bounding boxes directly onto proof frames: Banking 🟢, Gaming 🟠, Payment 🔴, Auth 🔵, Legal 🟣.", "Forensic Evidence Annotator: ")

    add_heading_3("How It Helps Our Framework:")
    add_bullet("Visually proves exactly WHY the AI flagged a specific video frame, providing transparent, auditable evidence for judges.", "Visual Evidentiary Transparency: ")
    add_bullet("Extracts actionable banking handles (e.g., merchant@okhdfcbank) that law enforcement can immediately transmit to NPCI/banks to freeze funds.", "Actionable Banking Intelligence: ")
    add_bullet("Bypasses text obfuscation techniques (spaced characters, currency symbols) using specialized whitelist fallbacks.", "Obfuscation Resilience: ")

    # --- 11. Summarizing Observations ---
    add_heading_2("Component 11: Video Analysis — Summarizing Observations (Local LLM & Risk Engine)")
    add_callout(
        "Teammate Ownership & Operational Role",
        "Lead: Satyam Sahu (Local Gemma-4B via LM Studio, 1,529 Signal Rules Catalog & Mathematical Scoring Models)",
        bg_hex="F1F5F9", border_color="0A2540"
    )
    add_body(
        "An air-gapped sovereign LLM and mathematical risk engine that evaluates 1,529 behavioral signal rules, correlates gameplay to payment "
        "checkouts, and synthesizes an authoritative forensic verdict.",
        bold_prefix="One-Liner Framework Definition: "
    )
    add_image_box(
        "outputs/606/docx_pages/page-03.png",
        "Figure 12: Executive Forensic Verdict, Tri-Factor Execution Gating, and Sovereign Local LLM Statutory Violation Summary.",
        width_in=5.4
    )
    add_heading_3("What This Component Does:")
    add_bullet("Evaluates 497 betting signal rules and 1,032 banking signal rules against OCR text and network events.", "1,529 Behavioral Signal Catalog: ")
    add_bullet("Computes mathematical confidence scores: S_bank (capped at 88%), S_txn (capped at 85%), and S_gamb (exponential saturation).", "Deterministic Scoring Engine: ")
    add_bullet("Applies Tobler's First Law of Geography (decay weighting) to mathematically prove the nexus between betting and payment checkout.", "Purpose Attribution Nexus: ")
    add_bullet("Requires simultaneous satisfaction of Proof, Completion, and Amount to trigger the 100% EXECUTED transaction status.", "Tri-Factor Execution Gating: ")
    add_bullet("Prompts a local quantized Gemma-4B model running on an air-gapped local workstation (LM Studio) to draft executive narratives.", "Sovereign Air-Gapped LLM Synthesis: ")

    add_heading_3("How It Helps Our Framework:")
    add_bullet("Guarantees 100% sovereign data privacy with zero external cloud API calls, protecting sensitive national law enforcement operations.", "Air-Gapped Sovereign Privacy: ")
    add_bullet("Replaces subjective investigator opinions with deterministic, mathematically repeatable risk scores.", "Objective Mathematical Standard: ")
    add_bullet("Maps technical observations directly into statutory legal categories defined under the PROG Act 2025 SOP.", "Instant Statutory Alignment: ")

    # --- 12. Report Generation ---
    add_heading_2("Component 12: Report Generation (Court-Ready DOCX/PDF Dossier Compiler)")
    add_callout(
        "Teammate Ownership & Operational Role",
        "Lead: Satyam Sahu (python-docx Generator, Evidence Tables, SHA-256 Integrity Hashes & PDF Export Engine)",
        bg_hex="F1F5F9", border_color="0A2540"
    )
    add_body(
        "An automated document compiler that transforms structured technical findings, banking entities, and annotated proof frames into "
        "standardized 15-page court-ready Microsoft Word (.docx) and PDF forensic dossiers.",
        bold_prefix="One-Liner Framework Definition: "
    )
    add_image_box(
        "outputs/606/docx_pages/page-01.png",
        "Figure 13: Official Technical Assessment Report Title Page with C-DAC/MeitY crests, reference number OGAI/2026/XX, and case metadata.",
        width_in=5.4
    )
    add_heading_3("What This Component Does:")
    add_bullet("Compiles an exhaustive 12-to-15 section judicial document strictly aligned with cyber-forensic reporting standards.", "15-Page Judicial Dossier Assembly: ")
    add_bullet("Embeds official government emblems (Ministry of Electronics & IT, C-DAC Cyber Security Group) and confidentiality banners.", "Official Institutional Branding: ")
    add_bullet("Embeds high-resolution annotated proof frames with exact timestamps, OCR text transcripts, and bounding box summaries.", "High-Resolution Proof Frame Integration: ")
    add_bullet("Formats extracted banking VPAs, account numbers, IFSC codes, and crypto wallets into structured, copy-pasteable evidence tables.", "Structured Financial Rail Tables: ")
    add_bullet("Calculates and appends SHA-256 cryptographic hashes for the raw video recording, APK binaries, and all embedded proof images.", "Cryptographic Chain of Custody: ")

    add_heading_3("How It Helps Our Framework:")
    add_bullet("Reduces the time required to draft a formal technical assessment report from 3–4 hours of manual labor to under 5 seconds.", "Massive Productivity Multiplier: ")
    add_bullet("Ensures that every single report produced by any team member (Satyam, Vedant, Ajay) follows the exact identical legal format.", "Total Output Standardization: ")
    add_bullet("Delivers editable DOCX files so investigating officers can seamlessly add case-specific legal notes before court filing.", "Judicial Flexibility: ")

    # --- 13. Review & Submission ---
    add_heading_2("Component 13: Review & Submission (Section 65B Certification & OG-PRATS Callback)")
    add_callout(
        "Teammate Ownership & Operational Role",
        "Lead: Ajay Kumar (Analyst Review, Scorecard Attribution & Dispatch Verification) | Co-Lead: Satyam Sahu (Section 65B Legal Engine & Automated Multipart Callback API)",
        bg_hex="F1F5F9", border_color="0A2540"
    )
    add_body(
        "The final operational milestone providing an analyst review interface, embedding a Section 65B Certificate of Authenticity, and "
        "automatically dispatching the completed evidence dossier back to OG-PRATS via multipart HTTP callback.",
        bold_prefix="One-Liner Framework Definition: "
    )
    add_image_box(
        "outputs/472/docx_pages/page-22.png",
        "Figure 14: Section 65B Indian Evidence Act / Bharatiya Sakshya Adhiniyam Certificate of Authenticity with SHA-256 hashes and digital sign-off block.",
        width_in=5.4
    )
    add_heading_3("What This Component Does:")
    add_bullet("Presents the completed investigation in the Next.js/Streamlit analyst command center for final human supervisory verification.", "Investigator Review Console: ")
    add_bullet("Generates a formal legal Certificate of Electronic Evidence under Section 65B of the Indian Evidence Act (Section 63 BSA 2023).", "Section 65B Legal Certificate Generator: ")
    add_bullet("Certifies the operating conditions, server environment specifications, network timestamps, and cryptographic hashes of all evidence.", "Machine Environment Certification: ")
    add_bullet("Executes an automated multipart/form-data HTTP POST callback delivering evidence_report.docx directly to the central OG-PRATS server.", "Automated Multipart Callback Dispatch: ")
    add_bullet("Updates the master complaint register and increments the investigator's verified case count on the organizational scorecard.", "Master Ledger Closure & Attribution: ")

    add_heading_3("How It Helps Our Framework:")
    add_bullet("Guarantees that evidence collected by our framework cannot be dismissed or suppressed in court on technical admissibility grounds.", "Irrefutable Judicial Admissibility: ")
    add_bullet("Closes the automated investigation loop with zero manual intervention required to deliver reports to central authorities.", "Seamless Closed-Loop Delivery: ")
    add_bullet("Arms the Ministry and Law Enforcement with actionable, signed dossiers ready for immediate emergency website takedown notices.", "Rapid Regulatory Action: ")

    doc.add_page_break()

    # ==================== SECTION 4: TEAMMATES MATRIX ====================
    add_heading_1("4. Engineering Teammates & Divisional Responsibilities")
    add_body(
        "The Autonomous UX Profiling and Video Intelligence Framework was designed, developed, and deployed through close collaboration "
        "among our core engineering team members at C-DAC E-Security Group, Hyderabad. The matrix below defines the primary responsibilities, "
        "core modules, and technical contributions of each teammate:"
    )

    team_data = [
        ("Satyam Sahu", "Lead Architect & Senior Core Engineer",
         "• Video & Frame Analysis Engine (extractframes.py, PyAV packet demuxing, 1 FPS sampling)\n"
         "• Computer Vision & Forensic Annotator (Tesseract OCR, coordinate bounding boxes, QR decoder)\n"
         "• Autonomous Stealth Crawler & Captcha Solvers (Playwright stealth, Altcha PoW, slider solvers)\n"
         "• Sovereign Local LLM Synthesis (Gemma-4B via LM Studio, 1,529 signal rules catalog)\n"
         "• Report Generation Engine (python-docx, PDF manifest, Section 65B legal certificate generator)\n"
         "• Platform Similarity Check Engine (50+ parameters, dHash perceptual hashing, rarity weights)\n"
         "• Next.js 14 & Streamlit Command Centers, FastAPI REST gateway (api.py, 50+ endpoints)"),
        ("Vedant Thakur", "Core Engineer (Web OSINT, Telegram & Navigation)",
         "• Telegram Channel Crawler (Telethon client, MTProto sessions, channel history & multimedia scraper)\n"
         "• Telegram Similarity Check & Syndicate Link Analysis (cross-channel clustering & deduplication)\n"
         "• Web Scraping Framework & OSINT (DNS resolution, RDAP, search queries, SSL SAN mining)\n"
         "• Navigation Agent (OmniParser visual UI agent, LangGraph observe-decide-act loop)\n"
         "• OTP Forwarder & Seed Account Authentication (SMS/WhatsApp OTP interception hook)\n"
         "• OG-PRATS Web Investigator integration client & external job callback handlers"),
        ("Ajay Kumar", "Investigator & Operations Lead (Deployment & Ledger)",
         "• Central Incident Management Platform (OG-PRATS) Complaint Intake & Tracking integration\n"
         "• Multi-Node LAN Database Hosting & Deployment (Docker PostgreSQL 16 container, shared Wi-Fi sync)\n"
         "• Seed Account Directory Synchronization (managing 228 pre-authenticated test accounts)\n"
         "• Supervisory Review & Submission verification (investigator scorecards & case attribution)\n"
         "• Batch Ingestion Processing (multi-URL complaint queues & sequential execution management)\n"
         "• Hardware and air-gapped laboratory infrastructure administration at C-DAC Hyderabad")
    ]

    team_tbl = doc.add_table(rows=len(team_data) + 1, cols=3)
    team_tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    team_tbl.autofit = False
    set_table_borders(team_tbl, color="CBD5E1", sz="4", val="single")

    t_headers = ["Teammate Name", "Designation & Role", "Key Technical Contributions & Module Ownership"]
    t_widths = [Inches(1.5), Inches(1.8), Inches(3.7)]
    for c_idx, h_text in enumerate(t_headers):
        cell = team_tbl.cell(0, c_idx)
        cell.width = t_widths[c_idx]
        set_cell_background(cell, "0A2540")
        set_cell_margins(cell, 100, 100, 100, 100)
        p = cell.paragraphs[0]
        p.paragraph_format.space_after = Pt(0)
        r = p.add_run(h_text)
        r.bold = True
        r.font.name = "Calibri"
        r.font.size = Pt(9.5)
        r.font.color.rgb = RGBColor(255, 255, 255)

    for r_idx, (tname, trole, tcontrib) in enumerate(team_data):
        row_cells = team_tbl.rows[r_idx + 1].cells
        bg_col = "FFFFFF" if r_idx % 2 == 0 else "F8FAFC"
        for c_idx, val in enumerate([tname, trole, tcontrib]):
            cell = row_cells[c_idx]
            cell.width = t_widths[c_idx]
            set_cell_background(cell, bg_col)
            set_cell_margins(cell, 100, 100, 100, 100)
            p = cell.paragraphs[0]
            p.paragraph_format.space_after = Pt(0)
            p.paragraph_format.line_spacing = 1.15
            r = p.add_run(val)
            r.font.name = "Calibri"
            r.font.size = Pt(8.5)
            if c_idx == 0:
                r.bold = True
                r.font.color.rgb = PRIMARY_COLOR
            elif c_idx == 1:
                r.bold = True
                r.font.color.rgb = SECONDARY_COLOR
            else:
                r.font.color.rgb = DARK_NEUTRAL

    doc.add_page_break()

    # ==================== SECTION 5: STATUTORY & LEGAL ====================
    add_heading_1("5. Statutory Alignment & Judicial Evidentiary Standards")
    add_body(
        "Our framework was specifically architected to satisfy the stringent requirements of Indian cybercrime jurisprudence and the "
        "new statutory framework governing digital gaming platforms. Every digital artifact produced adheres to three primary statutory pillars:"
    )

    add_heading_2("Pillar 1: Promotion and Regulation of Online Gaming Act (PROG Act), 2025")
    add_body(
        "Under the PROG Act 2025, online gaming platforms offering money wagers, prize distributions, or unauthorized betting activities "
        "are strictly prohibited. The Act establishes an expedited technical assessment workflow wherein suspect platforms must undergo "
        "prima facie evaluation within 24 hours of complaint receipt. "
        "Our framework satisfies the Act's requirements by identifying:"
    )
    add_bullet("Full legal and commercial trading names, including alias domains and mirrored URLs.", "Online Game Identification: ")
    add_bullet("Offshore parent entities, corporate registrations, and licensed jurisdiction claims (Curaçao, Malta).", "Service Provider Attribution: ")
    add_bullet("Direct links between user gameplay interactions and domestic banking deposit mechanisms.", "Commercial Wagering Proof: ")

    add_heading_2("Pillar 2: Section 65B of Indian Evidence Act / Section 63 of Bharatiya Sakshya Adhiniyam, 2023")
    add_body(
        "To ensure that electronic evidence is admissible in court without requiring the physical seizure of remote overseas web servers, "
        "our framework implements automated compliance with Section 65B of the Indian Evidence Act (now Section 63 of the Bharatiya Sakshya Adhiniyam, 2023):"
    )
    add_bullet("All screen recordings and extracted proof frames are captured continuously by an automated system operating under lawful authority.", "Lawful Production: ")
    add_bullet("The machine environment, operating system version, browser user-agent, and local IP/MAC addresses are logged for every task.", "System State Integrity: ")
    add_bullet("SHA-256 cryptographic hashes are computed immediately upon generation and embedded directly into the signed Section 65B schedule.", "Tamper-Evident Hashing: ")

    add_heading_2("Pillar 3: Emergency Blocking Under Section 69A & 79A of the Information Technology Act")
    add_body(
        "Upon completion of technical assessment, the generated dossiers are transmitted to the designated committee under Section 69A of "
        "the Information Technology Act, 2000. The inclusion of mirror fleet fingerprints (SSL SAN certificates, shared authenticating hosts, "
        "and JARM TLS hashes) enables the issuance of comprehensive blocking orders that proactively encompass backup URLs, preventing "
        "syndicates from re-establishing access within minutes of an enforcement action."
    )

    # Sign-off block
    add_callout(
        "Technical Certification & Authorship Sign-Off",
        "This Technical Architecture and Component Dossier has been prepared by Satyam Sahu (Lead Architect & Core Engineer) in collaboration "
        "with Vedant Thakur (Core Engineer) and Ajay Kumar (Operations Lead), C-DAC E-Security Group, Hyderabad. All components described herein "
        "are fully operational, verified across 460+ live target investigations, and integrated into production C-DAC cyber incident infrastructure.",
        bg_hex="F8FAFC", border_color="0D9488"
    )

    # Save document
    doc.save(DOCX_OUT)
    print(f"SUCCESS: Document created and saved to {DOCX_OUT} ({os.path.getsize(DOCX_OUT)} bytes)")

if __name__ == "__main__":
    create_document()
