import os
import sys
import subprocess
from docx import Document
from docx.shared import Inches, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_ALIGN_VERTICAL
from docx.oxml import parse_xml, OxmlElement
from docx.oxml.ns import nsdecls, qn

DOCS_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "docs"))
EXPORTS_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "exports"))
os.makedirs(DOCS_DIR, exist_ok=True)
os.makedirs(EXPORTS_DIR, exist_ok=True)

DOCX_OUTPUT_PATH = os.path.join(DOCS_DIR, "TEAMMATE_FRAMEWORK_HANDOVER_GUIDE.docx")
PDF_OUTPUT_PATH = os.path.join(DOCS_DIR, "TEAMMATE_FRAMEWORK_HANDOVER_GUIDE.pdf")

# Palette
COLOR_PRIMARY = RGBColor(15, 23, 42)      # Deep Navy #0F172A
COLOR_SECONDARY = RGBColor(2, 132, 199)   # Vibrant Blue #0284C7
COLOR_ACCENT = RGBColor(13, 148, 136)     # Deep Teal #0D9488
COLOR_BODY = RGBColor(51, 65, 85)         # Slate #334155
COLOR_MUTED = RGBColor(100, 116, 139)     # Cool Gray #64748B
COLOR_SUCCESS = RGBColor(5, 150, 105)     # Emerald #059669
COLOR_WARNING = RGBColor(217, 119, 6)     # Amber #D97706

def set_cell_background(cell, hex_color):
    tcPr = cell._tc.get_or_add_tcPr()
    shd = parse_xml(f'<w:shd {nsdecls("w")} w:fill="{hex_color}"/>')
    tcPr.append(shd)

def set_cell_margins(cell, top=100, bottom=100, left=150, right=150):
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
    tbl = doc.add_table(rows=1, cols=1)
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    tbl.autofit = False
    
    cell = tbl.cell(0, 0)
    cell.width = Inches(6.5)
    set_cell_background(cell, "0F172A")
    set_cell_margins(cell, top=260, bottom=260, left=280, right=280)
    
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
    r_title.font.size = Pt(18)
    r_title.font.bold = True
    r_title.font.color.rgb = RGBColor(255, 255, 255)
    
    r_sub = p.add_run(subtitle)
    r_sub.font.name = "Calibri"
    r_sub.font.size = Pt(10.5)
    r_sub.font.italic = True
    r_sub.font.color.rgb = RGBColor(226, 232, 240)
    
    p_spacer = doc.add_paragraph()
    p_spacer.paragraph_format.space_after = Pt(6)

def add_callout_box(doc, text, level="info", title=None):
    border_color = "0284C7"
    bg_color = "F0F9FF"
    tag = title or "NOTE"
    tag_color = RGBColor(2, 132, 199)
    
    if level == "important":
        border_color = "D97706"
        bg_color = "FFFBEB"
        tag = title or "IMPORTANT REQUIREMENT"
        tag_color = RGBColor(217, 119, 6)
    elif level == "success":
        border_color = "059669"
        bg_color = "ECFDF5"
        tag = title or "RECOMMENDED METHOD"
        tag_color = RGBColor(5, 150, 105)
    elif level == "warning":
        border_color = "DC2626"
        bg_color = "FEF2F2"
        tag = title or "CRITICAL WARNING"
        tag_color = RGBColor(220, 38, 38)
        
    tbl = doc.add_table(rows=1, cols=1)
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    tbl.autofit = False
    
    cell = tbl.cell(0, 0)
    cell.width = Inches(6.5)
    set_cell_background(cell, bg_color)
    set_cell_margins(cell, top=140, bottom=140, left=180, right=180)
    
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
    r_text.font.size = Pt(10)
    r_text.font.color.rgb = COLOR_BODY
    
    doc.add_paragraph().paragraph_format.space_after = Pt(4)

def add_code_block(doc, code_str):
    tbl = doc.add_table(rows=1, cols=1)
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    tbl.autofit = False
    cell = tbl.cell(0, 0)
    cell.width = Inches(6.5)
    set_cell_background(cell, "F8FAFC")
    set_cell_margins(cell, top=120, bottom=120, left=160, right=160)
    
    tcPr = cell._tc.get_or_add_tcPr()
    borders = parse_xml(
        f'<w:tcBorders {nsdecls("w")}>'
        f'<w:top w:val="single" w:sz="8" w:space="0" w:color="CBD5E1"/>'
        f'<w:left w:val="single" w:sz="24" w:space="0" w:color="64748B"/>'
        f'<w:bottom w:val="single" w:sz="8" w:space="0" w:color="CBD5E1"/>'
        f'<w:right w:val="single" w:sz="8" w:space="0" w:color="CBD5E1"/>'
        f'</w:tcBorders>'
    )
    tcPr.append(borders)
    
    p = cell.paragraphs[0]
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(0)
    r = p.add_run(code_str)
    r.font.name = "Consolas"
    r.font.size = Pt(9.5)
    r.font.color.rgb = RGBColor(15, 23, 42)
    
    doc.add_paragraph().paragraph_format.space_after = Pt(4)

def format_heading(doc, text, level=1):
    h = doc.add_heading(text, level=level)
    h.paragraph_format.keep_with_next = True
    h.paragraph_format.space_before = Pt(14 if level == 1 else 10)
    h.paragraph_format.space_after = Pt(4)
    run = h.runs[0]
    run.font.name = "Calibri"
    if level == 1:
        run.font.size = Pt(14)
        run.font.bold = True
        run.font.color.rgb = COLOR_PRIMARY
    elif level == 2:
        run.font.size = Pt(12)
        run.font.bold = True
        run.font.color.rgb = COLOR_SECONDARY
    elif level == 3:
        run.font.size = Pt(11)
        run.font.bold = True
        run.font.color.rgb = COLOR_ACCENT

def add_body_p(doc, text, bold_prefix=None):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(4)
    p.paragraph_format.line_spacing = 1.15
    if bold_prefix:
        r_pre = p.add_run(bold_prefix)
        r_pre.font.name = "Calibri"
        r_pre.font.size = Pt(10.5)
        r_pre.font.bold = True
        r_pre.font.color.rgb = COLOR_PRIMARY
    r_body = p.add_run(text)
    r_body.font.name = "Calibri"
    r_body.font.size = Pt(10)
    r_body.font.color.rgb = COLOR_BODY

def add_bullet_p(doc, text, bold_prefix=None):
    p = doc.add_paragraph(style="List Bullet")
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(2)
    p.paragraph_format.line_spacing = 1.12
    if bold_prefix:
        r_pre = p.add_run(bold_prefix)
        r_pre.font.name = "Calibri"
        r_pre.font.size = Pt(10)
        r_pre.font.bold = True
        r_pre.font.color.rgb = COLOR_PRIMARY
    r_body = p.add_run(text)
    r_body.font.name = "Calibri"
    r_body.font.size = Pt(10)
    r_body.font.color.rgb = COLOR_BODY

def add_styled_table(doc, headers, rows):
    tbl = doc.add_table(rows=len(rows) + 1, cols=len(headers))
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    tbl.autofit = False
    
    # Format header row
    hdr_cells = tbl.rows[0].cells
    for i, h_text in enumerate(headers):
        hdr_cells[i].text = h_text
        set_cell_background(hdr_cells[i], "1E293B")
        set_cell_margins(hdr_cells[i], top=100, bottom=100, left=120, right=120)
        p = hdr_cells[i].paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.LEFT
        for run in p.runs:
            run.font.name = "Calibri"
            run.font.size = Pt(9.5)
            run.font.bold = True
            run.font.color.rgb = RGBColor(255, 255, 255)
            
    # Format data rows
    for r_idx, row_data in enumerate(rows):
        row_cells = tbl.rows[r_idx + 1].cells
        bg_col = "F8FAFC" if r_idx % 2 == 1 else "FFFFFF"
        for c_idx, cell_value in enumerate(row_data):
            row_cells[c_idx].text = str(cell_value)
            set_cell_background(row_cells[c_idx], bg_col)
            set_cell_margins(row_cells[c_idx], top=80, bottom=80, left=120, right=120)
            p = row_cells[c_idx].paragraphs[0]
            for run in p.runs:
                run.font.name = "Calibri"
                run.font.size = Pt(9)
                run.font.color.rgb = COLOR_BODY
                
    doc.add_paragraph().paragraph_format.space_after = Pt(4)


def build_handover_guide():
    doc = Document()
    
    # 0.75-inch margins
    for sec in doc.sections:
        sec.top_margin = Inches(0.75)
        sec.bottom_margin = Inches(0.75)
        sec.left_margin = Inches(0.75)
        sec.right_margin = Inches(0.75)
        
    # Header Banner
    add_header_callout(
        doc,
        title="Teammate Framework Handover & Operational Guide",
        subtitle="1-Week Temporary Setup, Running, Case Investigation & OG-PRATS Integration\nPrepared by: Satyam | For: Teammates & Analysts | Version: 2.4 Production"
    )
    
    # Section 1
    format_heading(doc, "1. Executive Overview — What is This Framework?", level=1)
    add_body_p(
        doc,
        "This platform is an automated cyber forensic investigation engine developed for C-DAC and the Central Incident Management Platform (OG-PRATS). "
        "It replaces manual evidence gathering on illegal gaming, wagering, and cyber fraud websites."
    )
    add_body_p(doc, "What the platform autonomously handles on your computer:", bold_prefix="Core Capabilities: ")
    add_bullet_p(doc, "Stealth Headless Chromium Browser that bypasses Cloudflare Turnstile, bot gates, and splash screens without being blocked.", "1. Stealth Crawling: ")
    add_bullet_p(doc, "Records the entire browser session into high-definition .webm video evidence.", "2. Video Screen Recording: ")
    add_bullet_p(doc, "Scans every frame for payment QR codes (UPI), banking IDs, merchant VPAs, and Android APK download links.", "3. Vision & OCR Detection: ")
    add_bullet_p(doc, "Synthesizes evidence into Section 65B-compliant Word (.docx) & PDF court dossiers.", "4. AI Evidence Summaries: ")
    add_bullet_p(doc, "Delivers investigation reports directly into OG-PRATS (10.244.0.148) via automated multipart HTTP callbacks.", "5. Central Dispatch: ")
    
    add_callout_box(
        doc,
        "You are receiving this framework to run investigations on your computer for 1 week. "
        "You do NOT need to set up complex infrastructure — you can pull the code from GitLab, plug in the provided database file, and start investigating immediately.",
        level="success",
        title="PURPOSE OF THIS HANDOVER"
    )
    
    # Section 2
    format_heading(doc, "2. Quick-Start Architecture & Requirements", level=1)
    add_body_p(doc, "Before starting, ensure your system has the following basic tools installed:")
    
    req_headers = ["Component", "Required Version", "Installation Check Command", "Purpose"]
    req_rows = [
        ["Python", "3.10, 3.11, or 3.12", "python3 --version", "Backend FastAPI and crawler engine"],
        ["Node.js & npm", "Node 18+ / npm 9+", "node -v && npm -v", "Modern Next.js web dashboard"],
        ["Git", "2.25+", "git --version", "Cloning repository from C-DAC GitLab"],
        ["Google Chrome / Chromium", "Latest", "google-chrome --version", "Headless browser automation"]
    ]
    add_styled_table(doc, req_headers, req_rows)

    # Section 3
    format_heading(doc, "3. Step-by-Step Setup Guide", level=1)
    
    format_heading(doc, "Step 1: Clone the Source Code from GitLab", level=2)
    add_body_p(doc, "Clone the project repository to your local development directory:")
    add_code_block(
        doc,
        "# Method A (Recommended - C-DAC Internal GitLab via SSH):\n"
        "git clone git@git-hyd.hyderabad.cdac.in:e-security/gaming-app-analysis.git\n\n"
        "# Method B (C-DAC GitLab via HTTPS):\n"
        "git clone http://git-hyd.hyderabad.cdac.in/e-security/gaming-app-analysis.git\n\n"
        "# Method C (GitHub Backup Mirror):\n"
        "git clone https://github.com/sahusatyam050/video-analysis-dashboard.git\n\n"
        "# Enter the project directory:\n"
        "cd gaming-app-analysis/video-analysis-dashboard"
    )

    format_heading(doc, "Step 2: Plug in the Provided Database (Zero-Config Method)", level=2)
    add_body_p(
        doc,
        "To save you from setting up and configuring PostgreSQL on your laptop, the user has exported a complete standalone database. "
        "You have two options:"
    )
    
    add_callout_box(
        doc,
        "RECOMMENDED FOR 1-WEEK RUN: Use Option A (SQLite Standalone). It requires ZERO database installation, ZERO passwords, and all 630 historical cases and scorecard metrics load in under 1 second.",
        level="success",
        title="ZERO-CONFIG DATABASE (FASTEST)"
    )

    add_body_p(doc, "Option A: Standalone SQLite Database (No Postgres required):", bold_prefix="Easiest: ")
    add_bullet_p(doc, "Unzip the provided database package zip.", "1. Extract: ")
    add_bullet_p(doc, "Copy video_analysis_export.db into your project root folder and rename it to video_analysis.db.", "2. Copy File: ")
    add_bullet_p(doc, "Set DATABASE_URL=sqlite:///./video_analysis.db in your .env file.", "3. Set in .env: ")
    add_code_block(
        doc,
        "# From the unzipped database package:\n"
        "cp video_analysis_database_package/2_SQLite_Standalone/video_analysis_export.db ./video_analysis.db"
    )

    add_body_p(doc, "Option B: Full PostgreSQL Database Restore (If you prefer PostgreSQL):", bold_prefix="Alternative: ")
    add_code_block(
        doc,
        "# 1. Create the database:\n"
        "createdb -U postgres video_analysis_db\n\n"
        "# 2. Restore from the compressed dump:\n"
        "gunzip -c video_analysis_database_package/1_PostgreSQL_Dump/video_analysis_db_dump.sql.gz | psql -U postgres -d video_analysis_db\n\n"
        "# 3. (Optional) Restore Network & Mirror DB:\n"
        "createdb -U postgres similarity\n"
        "gunzip -c video_analysis_database_package/1_PostgreSQL_Dump/similarity_db_dump.sql.gz | psql -U postgres -d similarity"
    )

    format_heading(doc, "Step 3: Setup Python Environment & Dependencies", level=2)
    add_body_p(doc, "Create an isolated virtual environment and install dependencies:")
    add_code_block(
        doc,
        "# 1. Create Python virtual environment:\n"
        "python3 -m venv venv\n\n"
        "# 2. Activate virtual environment:\n"
        "source venv/bin/activate  # (On Windows use: venv\\Scripts\\activate)\n\n"
        "# 3. Install Python dependencies:\n"
        "pip install --upgrade pip\n"
        "pip install -r requirements.txt\n\n"
        "# 4. Install Playwright stealth Chromium browser engine:\n"
        "playwright install chromium"
    )

    format_heading(doc, "Step 4: Configure the Environment (.env)", level=2)
    add_body_p(doc, "Copy the template and verify your environment parameters:")
    add_code_block(
        doc,
        "cp .env.example .env\n"
        "# Edit .env and verify the following lines:"
    )
    add_code_block(
        doc,
        "# --- Database Configuration ---\n"
        "# If using SQLite Option A (Recommended):\n"
        "DATABASE_URL=sqlite:///./video_analysis.db\n\n"
        "# If using PostgreSQL Option B:\n"
        "# DATABASE_URL=postgresql://postgres:postgres@localhost:5432/video_analysis_db\n\n"
        "# --- C-DAC Lab AI & OG-PRATS Endpoints ---\n"
        "LM_STUDIO_URL=http://10.244.1.54:1234/v1\n"
        "OMNIPARSER_URL=http://10.244.1.202:8000/parse\n"
        "OG_PRATS_CALLBACK_URL=http://10.244.0.148:8000/api/v1/ingestion/web-investigator/callback"
    )

    format_heading(doc, "Step 5: Setup the Next.js Frontend Dashboard", level=2)
    add_body_p(doc, "Navigate to the frontend folder and install npm packages:")
    add_code_block(
        doc,
        "cd frontend\n"
        "npm install\n"
        "cd .."
    )

    # Section 4
    format_heading(doc, "4. How to Run the Platform Daily", level=1)
    add_body_p(doc, "To run the platform, you will open **two terminal tabs**:")
    
    add_body_p(doc, "Terminal 1: Start the Backend FastAPI Engine", bold_prefix="Step A: ")
    add_code_block(
        doc,
        "cd /path/to/gaming-app-analysis/video-analysis-dashboard\n"
        "source venv/bin/activate\n"
        "uvicorn api:app --host 0.0.0.0 --port 8000 --reload"
    )
    add_body_p(doc, "Backend will be live at: http://localhost:8000 (API Docs at http://localhost:8000/docs)")

    add_body_p(doc, "Terminal 2: Start the Next.js Frontend Dashboard", bold_prefix="Step B: ")
    add_code_block(
        doc,
        "cd /path/to/gaming-app-analysis/video-analysis-dashboard/frontend\n"
        "npm run dev"
    )
    add_body_p(doc, "Open your Google Chrome browser and visit: http://localhost:3000")

    # Section 5
    format_heading(doc, "5. 1-Week Operational Playbook (How to Use It)", level=1)
    
    format_heading(doc, "A. User Account & Attribution (Credit on Your Scorecard)", level=2)
    add_body_p(
        doc,
        "When investigating cases, make sure your user account is selected in the top-right header so all cases and statistics attribute to your profile:"
    )
    add_bullet_p(doc, "Click your profile pill at the top right of the dashboard.", "1. Profile Switch: ")
    add_bullet_p(doc, "Select your name (e.g. Ajay Kumar / @ajay or Ajay / @cdac).", "2. Select Account: ")
    add_bullet_p(doc, "The green badge in Web Investigator will display: 'Investigator on Duty: Ajay Kumar @ajay'.", "3. Verified Attribution: ")
    add_bullet_p(doc, "All investigations you launch will now increment your individual case count in the Users & Team scorecard.", "4. Scorecard Credit: ")

    format_heading(doc, "B. Investigating a Single Target Website or Video", level=2)
    add_bullet_p(doc, "Navigate to the Web Investigator tab in the left sidebar.", "1. Open Tab: ")
    add_bullet_p(doc, "Paste any target URL (e.g. https://khelking.buzz or YouTube video link).", "2. Enter Target: ")
    add_bullet_p(doc, "Click 'Start Investigation (Web / YouTube)'.", "3. Launch: ")
    add_bullet_p(doc, "The autonomous crawler launches Chromium in stealth mode, bypasses bot verification, records the session, extracts QR codes, and runs the forensic AI summarizer.", "4. Autonomous Run: ")
    add_bullet_p(doc, "Live progress and status will be displayed on the screen.", "5. Monitor: ")

    format_heading(doc, "C. What to Do If a Website Requires an OTP", level=2)
    add_body_p(
        doc,
        "If the target website requires SMS/WhatsApp OTP login, the crawler detects the OTP field automatically and pauses. "
        "A popup modal will appear on your dashboard screen saying 'Waiting for OTP'. Enter the OTP received by the mobile seed account, "
        "click Submit OTP, and the crawler will automatically resume."
    )

    format_heading(doc, "D. Batch Ingestion & Complaint Processing", level=2)
    add_body_p(doc, "If you have a formal complaint containing multiple URLs (e.g. 5 betting mirrors):")
    add_bullet_p(doc, "Click the 'Batch Processing' sub-tab inside Web Investigator.", "1. Batch Tab: ")
    add_bullet_p(doc, "Enter Complaint ID (e.g. 317-2026).", "2. Complaint Number: ")
    add_bullet_p(doc, "Paste all URLs (one per line).", "3. URLs List: ")
    add_bullet_p(doc, "Click 'Launch Batch Investigation'. The engine processes each URL sequentially to ensure zero CPU/GPU contention.", "4. Run: ")

    format_heading(doc, "E. Downloading Court-Admissible Reports", level=2)
    add_body_p(doc, "Once an investigation finishes:")
    add_bullet_p(doc, "Click on the Reports tab inside the case overview.", "1. Reports Tab: ")
    add_bullet_p(doc, "Click 'Download DOCX' to download the court-ready Word document with high-res screenshots and Section 65B Certificate.", "2. Word Report: ")
    add_bullet_p(doc, "Click 'Download PDF' for the official signed court PDF dossier.", "3. PDF Report: ")
    add_bullet_p(doc, "Click 'Dispatch OG-PRATS' to push the callback report directly to the central C-DAC server.", "4. Central Dispatch: ")

    format_heading(doc, "F. Using the Seed Account Directory (228 Pre-Configured Accounts)", level=2)
    add_body_p(
        doc,
        "Under Web Investigator -> 'Seed Sync & Directory', there are 228 pre-synced test accounts for platforms like Indoplay, Puntit, Cricway, etc. "
        "You can click the 'Investigate' button beside any platform to launch an automated investigation using those pre-authenticated credentials."
    )

    # Section 6
    format_heading(doc, "6. Key Network Endpoints (C-DAC Infrastructure)", level=1)
    net_headers = ["Service Name", "IP & Port", "Protocol / Path", "Role in System"]
    net_rows = [
        ["OG-PRATS Central Incident Server", "10.244.0.148:8000", "HTTP /api/v1/ingestion/...", "Inbound complaints & callback delivery"],
        ["Air-Gapped LM Studio LLM", "10.244.1.54:1234", "HTTP /v1/chat/completions", "Local Gemma-4B AI forensic analysis"],
        ["OmniParser UI Detector", "10.244.1.202:8000", "HTTP /parse", "Visual detection of buttons, inputs & QR"],
        ["Local Backend API", "localhost:8000", "HTTP /api/...", "Our Python FastAPI backend service"],
        ["Local Web Dashboard", "localhost:3000", "HTTP (Next.js)", "Our analyst command center frontend"]
    ]
    add_styled_table(doc, net_headers, net_rows)

    # Section 7
    format_heading(doc, "7. Troubleshooting & Common Questions", level=1)
    
    add_body_p(doc, "Q1: 'Address already in use' (Port 8000 or 3000 error)", bold_prefix="Issue 1: ")
    add_body_p(doc, "A previous background instance is still running. Free the ports with:")
    add_code_block(doc, "fuser -k 8000/tcp\nfuser -k 3000/tcp")

    add_body_p(doc, "Q2: 'Playwright executable does not exist'", bold_prefix="Issue 2: ")
    add_body_p(doc, "The Chromium browser binary has not been installed into your virtual environment. Run:")
    add_code_block(doc, "source venv/bin/activate\nplaywright install chromium")

    add_body_p(doc, "Q3: 'Database connection failed'", bold_prefix="Issue 3: ")
    add_body_p(doc, "Check your .env file. If using the zero-config SQLite database, ensure video_analysis.db is in the root directory and your .env line is: DATABASE_URL=sqlite:///./video_analysis.db")

    add_body_p(doc, "Q4: How do I export my new cases after my 1-week run?", bold_prefix="Issue 4: ")
    add_body_p(doc, "When your 1-week usage is complete, you can generate an updated database package containing all your new cases by running:")
    add_code_block(doc, "source venv/bin/activate\npython scripts/export_database.py")
    add_body_p(doc, "This will automatically package all new cases into exports/video_analysis_database_package.zip so you can hand it back seamlessly!")

    # Section 8
    format_heading(doc, "8. Contact & Handover Sign-off", level=1)
    add_body_p(doc, "Primary Contact / Lead Developer: Satyam (sahusatyam050@gmail.com)")
    add_body_p(doc, "Team / Division: C-DAC Cyber Security & E-Security Team, Hyderabad")
    add_body_p(doc, "Handover Duration: 1 Week (Active Operational License)")
    
    doc.save(DOCX_OUTPUT_PATH)
    print(f"✅ Generated DOCX Handover Guide at: {DOCX_OUTPUT_PATH}")
    
    # Copy to exports folder as well
    export_docx = os.path.join(EXPORTS_DIR, "TEAMMATE_FRAMEWORK_HANDOVER_GUIDE.docx")
    import shutil
    shutil.copy(DOCX_OUTPUT_PATH, export_docx)
    
    # Convert to PDF via LibreOffice
    print(f"[*] Converting DOCX to PDF via LibreOffice...")
    cmd = ["libreoffice", "--headless", "--convert-to", "pdf", DOCX_OUTPUT_PATH, "--outdir", DOCS_DIR]
    res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if res.returncode == 0:
        print(f"✅ Generated PDF Handover Guide at: {PDF_OUTPUT_PATH}")
        export_pdf = os.path.join(EXPORTS_DIR, "TEAMMATE_FRAMEWORK_HANDOVER_GUIDE.pdf")
        shutil.copy(PDF_OUTPUT_PATH, export_pdf)
    else:
        print(f"⚠️ LibreOffice conversion warning: {res.stderr}")

if __name__ == "__main__":
    build_handover_guide()
