import os
import sys
import subprocess
from docx import Document
from docx.shared import Inches, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_ALIGN_VERTICAL
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls

DOCS_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "docs"))
EXPORTS_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "exports"))
os.makedirs(DOCS_DIR, exist_ok=True)
os.makedirs(EXPORTS_DIR, exist_ok=True)

DOCX_OUTPUT_PATH = os.path.join(DOCS_DIR, "LAPTOP_DEPLOYMENT_COMMAND_GUIDE.docx")
PDF_OUTPUT_PATH = os.path.join(DOCS_DIR, "LAPTOP_DEPLOYMENT_COMMAND_GUIDE.pdf")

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

def add_header_banner(doc, title, subtitle):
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
    r_title.font.size = Pt(17)
    r_title.font.bold = True
    r_title.font.color.rgb = RGBColor(255, 255, 255)
    
    r_sub = p.add_run(subtitle)
    r_sub.font.name = "Calibri"
    r_sub.font.size = Pt(10)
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
    set_cell_margins(cell, top=130, bottom=130, left=170, right=170)
    
    tcPr = cell._tc.get_or_add_tcPr()
    borders = parse_xml(
        f'<w:tcBorders {nsdecls("w")}>'
        f'<w:top w:val="none"/>'
        f'<w:left w:val="single" w:sz="32" w:space="0" w:color="{border_color}"/>'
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
    r_tag.font.size = Pt(9.5)
    r_tag.font.bold = True
    r_tag.font.color.rgb = tag_color
    
    r_text = p.add_run(text)
    r_text.font.name = "Calibri"
    r_text.font.size = Pt(9.5)
    r_text.font.color.rgb = COLOR_BODY
    
    doc.add_paragraph().paragraph_format.space_after = Pt(4)

def add_code_block(doc, code_str):
    tbl = doc.add_table(rows=1, cols=1)
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    tbl.autofit = False
    cell = tbl.cell(0, 0)
    cell.width = Inches(6.5)
    set_cell_background(cell, "F8FAFC")
    set_cell_margins(cell, top=110, bottom=110, left=150, right=150)
    
    tcPr = cell._tc.get_or_add_tcPr()
    borders = parse_xml(
        f'<w:tcBorders {nsdecls("w")}>'
        f'<w:top w:val="single" w:sz="6" w:space="0" w:color="CBD5E1"/>'
        f'<w:left w:val="single" w:sz="20" w:space="0" w:color="0284C7"/>'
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
    r.font.size = Pt(9)
    r.font.color.rgb = RGBColor(15, 23, 42)
    
    doc.add_paragraph().paragraph_format.space_after = Pt(4)

def format_heading(doc, text, level=1):
    h = doc.add_heading(text, level=level)
    h.paragraph_format.keep_with_next = True
    h.paragraph_format.space_before = Pt(13 if level == 1 else 9)
    h.paragraph_format.space_after = Pt(3)
    run = h.runs[0]
    run.font.name = "Calibri"
    if level == 1:
        run.font.size = Pt(13.5)
        run.font.bold = True
        run.font.color.rgb = COLOR_PRIMARY
    elif level == 2:
        run.font.size = Pt(11.5)
        run.font.bold = True
        run.font.color.rgb = COLOR_SECONDARY
    elif level == 3:
        run.font.size = Pt(10.5)
        run.font.bold = True
        run.font.color.rgb = COLOR_ACCENT

def add_body_p(doc, text, bold_prefix=None):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(3)
    p.paragraph_format.line_spacing = 1.15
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

def add_bullet_item(doc, bold_title, description):
    p = doc.add_paragraph()
    p.paragraph_format.left_indent = Inches(0.2)
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(2)
    p.paragraph_format.line_spacing = 1.15
    
    r_bullet = p.add_run("• ")
    r_bullet.font.name = "Calibri"
    r_bullet.font.size = Pt(10)
    r_bullet.font.bold = True
    r_bullet.font.color.rgb = COLOR_SECONDARY
    
    r_title = p.add_run(f"{bold_title}: ")
    r_title.font.name = "Calibri"
    r_title.font.size = Pt(10)
    r_title.font.bold = True
    r_title.font.color.rgb = COLOR_PRIMARY
    
    r_desc = p.add_run(description)
    r_desc.font.name = "Calibri"
    r_desc.font.size = Pt(10)
    r_desc.font.color.rgb = COLOR_BODY

def create_table_styled(doc, headers, rows_data, col_widths=None):
    tbl = doc.add_table(rows=len(rows_data) + 1, cols=len(headers))
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    tbl.autofit = False
    
    for i, h in enumerate(headers):
        cell = tbl.cell(0, i)
        set_cell_background(cell, "1E293B") # Dark slate
        set_cell_margins(cell, top=100, bottom=100, left=130, right=130)
        p = cell.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.LEFT
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(0)
        r = p.add_run(h)
        r.font.name = "Calibri"
        r.font.size = Pt(9.5)
        r.font.bold = True
        r.font.color.rgb = RGBColor(255, 255, 255)
        if col_widths and i < len(col_widths):
            cell.width = col_widths[i]
            
    for row_idx, r_data in enumerate(rows_data):
        bg = "FFFFFF" if row_idx % 2 == 0 else "F8FAFC"
        for col_idx, val in enumerate(r_data):
            cell = tbl.cell(row_idx + 1, col_idx)
            set_cell_background(cell, bg)
            set_cell_margins(cell, top=80, bottom=80, left=130, right=130)
            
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
            
            p = cell.paragraphs[0]
            p.alignment = WD_ALIGN_PARAGRAPH.LEFT
            p.paragraph_format.space_before = Pt(0)
            p.paragraph_format.space_after = Pt(0)
            r = p.add_run(str(val))
            r.font.name = "Calibri"
            r.font.size = Pt(9.5)
            r.font.color.rgb = COLOR_BODY
            if col_widths and col_idx < len(col_widths):
                cell.width = col_widths[col_idx]
                
    doc.add_paragraph().paragraph_format.space_after = Pt(6)

def generate_laptop_deployment_guide():
    doc = Document()
    for section in doc.sections:
        section.top_margin = Inches(0.7)
        section.bottom_margin = Inches(0.7)
        section.left_margin = Inches(0.75)
        section.right_margin = Inches(0.75)
        
    add_header_banner(
        doc,
        title="Laptop Deployment & Standup Guide",
        subtitle="Complete Command-by-Command (CMD-Wise) Terminal Setup for Ubuntu / Linux / WSL2"
    )
    
    add_callout_box(
        doc,
        "This document contains exact copy-pasteable terminal commands to stand up the entire C-DAC "
        "Video Analysis & Forensic Web Investigation Dashboard on any fresh laptop or development computer. "
        "Follow each phase in sequential order from Phase 1 through Phase 8.",
        level="success",
        title="OPERATIONAL BRIEF"
    )
    
    # Quick Reference Table
    format_heading(doc, "System Architecture & Requirements Summary", level=1)
    headers = ["Component", "Requirement", "Default Port", "Operational Purpose"]
    rows = [
        ["OS", "Ubuntu 22.04 / 24.04 / WSL2", "-", "Host operating system environment"],
        ["Python Runtime", "Python 3.10 to 3.12", "-", "FastAPI backend & OpenCV / Playwright engine"],
        ["Node.js Runtime", "Node.js v18+ or v20 LTS", "-", "Next.js 16 high-performance dashboard UI"],
        ["FastAPI Backend", "Python Uvicorn server", "8000", "Core REST API, forensic crawler, report engine"],
        ["Next.js Frontend", "React / Tailwind / Next.js", "3000", "Interactive analyst dashboard & review studio"],
        ["Database Option", "SQLite (zero-config)", "Embedded", "All historical cases & scorecards with zero setup"]
    ]
    col_widths = [Inches(1.4), Inches(1.8), Inches(1.0), Inches(2.3)]
    create_table_styled(doc, headers, rows, col_widths)

    # Phase 1
    format_heading(doc, "Phase 1: Install System Prerequisites & OS Packages", level=1)
    add_body_p(doc, "Open your laptop terminal and install core build tools, Python packages, FFmpeg, Tesseract OCR, and LibreOffice for document conversion:")
    add_code_block(doc, 
        "# 1.1 Update package repository index\n"
        "sudo apt update && sudo apt upgrade -y\n\n"
        "# 1.2 Install core build tools, Python 3, venv, git, curl, and network diagnostic tools\n"
        "sudo apt install -y python3 python3-pip python3-venv git curl wget lsof build-essential\n\n"
        "# 1.3 Install media processing & computer vision libraries (FFmpeg, Tesseract, and QR scanner)\n"
        "sudo apt install -y ffmpeg tesseract-ocr tesseract-ocr-eng libzbar0\n\n"
        "# 1.4 Install PDF rasterizer (poppler-utils) and LibreOffice (for automated DOCX -> PDF generation)\n"
        "sudo apt install -y poppler-utils libreoffice libreoffice-writer"
    )

    # Phase 2
    format_heading(doc, "Phase 2: Install Node.js (v20 LTS) & npm", level=1)
    add_body_p(doc, "The dashboard UI is built with Next.js 16 and requires Node.js v18 or v20 LTS:")
    add_code_block(doc,
        "# 2.1 Download and run NodeSource Node.js 20 LTS setup script\n"
        "curl -fsSL https://deb.nodesource.com/setup_20.x | sudo -E bash -\n\n"
        "# 2.2 Install Node.js and npm\n"
        "sudo apt install -y nodejs\n\n"
        "# 2.3 Verify installation versions\n"
        "node -v   # Expected: v20.x.x\n"
        "npm -v    # Expected: 10.x.x\n"
        "python3 --version  # Expected: Python 3.10, 3.11, or 3.12"
    )

    # Phase 3
    format_heading(doc, "Phase 3: Get the Framework Code (ZIP Package vs Git Clone)", level=1)
    add_body_p(doc, "You can either copy the portable 23 MB ZIP package directly to the laptop, or clone via Git:")
    
    format_heading(doc, "Option A: Portable ZIP Package (RECOMMENDED — FASTEST & NO GIT REQUIRED)", level=2)
    add_callout_box(doc,
        "Copy video_analysis_framework_package.zip (23 MB) via USB pendrive, LAN, or download. "
        "It already includes the complete source code, zero-config SQLite database (video_analysis.db with 630+ past cases), "
        "and pre-configured .env, so you can stand up the entire framework in minutes without needing Git or SSH credentials!",
        level="success",
        title="PORTABLE ZIP ADVANTAGE"
    )
    add_code_block(doc,
        "# 3.1 Unzip the framework package:\n"
        "unzip video_analysis_framework_package.zip\n\n"
        "# 3.2 Enter the newly extracted directory:\n"
        "cd video-analysis-dashboard"
    )

    format_heading(doc, "Option B: From C-DAC Internal GitLab (Inside C-DAC / VPN)", level=2)
    add_code_block(doc,
        "# Using SSH keys:\n"
        "git clone git@git-hyd.hyderabad.cdac.in:e-security/gaming-app-analysis.git\n\n"
        "# OR using HTTPS:\n"
        "git clone http://git-hyd.hyderabad.cdac.in/e-security/gaming-app-analysis.git\n\n"
        "# Navigate into the framework folder:\n"
        "cd gaming-app-analysis/video-analysis-dashboard"
    )
    format_heading(doc, "Option C: From GitHub Mirror", level=2)
    add_code_block(doc,
        "git clone https://github.com/sahusatyam050/video-analysis-dashboard.git\n"
        "cd video-analysis-dashboard"
    )

    # Phase 4
    format_heading(doc, "Phase 4: Python Virtual Environment & Playwright Setup", level=1)
    add_body_p(doc, "Create an isolated Python virtual environment and install Playwright's headless browser engine:")
    add_code_block(doc,
        "# 4.1 Create virtual environment named 'venv'\n"
        "python3 -m venv venv\n\n"
        "# 4.2 Activate the virtual environment\n"
        "source venv/bin/activate\n\n"
        "# 4.3 Upgrade pip packaging tools\n"
        "pip install --upgrade pip setuptools wheel\n\n"
        "# 4.4 Install all project dependencies from requirements.txt\n"
        "pip install -r requirements.txt\n\n"
        "# 4.5 Install Playwright Chromium headless browser with system libraries\n"
        "playwright install --with-deps chromium"
    )

    # Phase 5
    format_heading(doc, "Phase 5: Setup Next.js Frontend", level=1)
    add_body_p(doc, "Install frontend packages and verify that the TypeScript application compiles with zero errors:")
    add_code_block(doc,
        "# 5.1 Navigate to frontend folder\n"
        "cd frontend\n\n"
        "# 5.2 Install Node dependencies\n"
        "npm install\n\n"
        "# 5.3 Test build compilation\n"
        "npm run build\n\n"
        "# 5.4 Return back to project root directory\n"
        "cd .."
    )

    # Phase 6
    format_heading(doc, "Phase 6: Database Setup (Zero-Config SQLite vs PostgreSQL)", level=1)
    add_body_p(doc, "You have two database deployment options depending on convenience and performance needs:")
    format_heading(doc, "Option A: Zero-Config SQLite (Instant Setup - Recommended for Laptops)", level=2)
    add_callout_box(doc,
        "SQLite requires no server installation, no passwords, and zero RAM overhead. "
        "Copying the provided export database immediately populates all 630+ past cases, user scorecards, and historical findings.",
        level="success",
        title="ZERO-CONFIG ADVANTAGE"
    )
    add_code_block(doc,
        "# Copy the provided pre-packaged database to active location:\n"
        "cp video_analysis_export.db video_analysis.db\n\n"
        "# If starting completely fresh with a new empty database:\n"
        "python3 -c \"from database import init_db; init_db(); print('Clean database initialized!')\""
    )

    format_heading(doc, "Option B: Local PostgreSQL Server (Alternative)", level=2)
    add_code_block(doc,
        "# Install and start PostgreSQL service\n"
        "sudo apt install -y postgresql postgresql-contrib\n"
        "sudo systemctl start postgresql && sudo systemctl enable postgresql\n\n"
        "# Create database user and schema\n"
        "sudo -u postgres psql -c \"CREATE USER postgres WITH PASSWORD 'postgres' SUPERUSER;\"\n"
        "sudo -u postgres psql -c \"CREATE DATABASE video_analysis_db OWNER postgres;\""
    )

    # Phase 7
    format_heading(doc, "Phase 7: Configure Environment Variables (.env)", level=1)
    add_body_p(doc, "Create your local .env configuration file in the project root with the following command:")
    add_code_block(doc,
        "cat << 'EOF' > .env\n"
        "# ==============================================================================\n"
        "# C-DAC Video Analysis & Autonomous Web Investigator Configuration\n"
        "# ==============================================================================\n\n"
        "# --- Database Connection ---\n"
        "# Option A: Zero-config SQLite (Recommended for laptop)\n"
        "DATABASE_URL=sqlite:///./video_analysis.db\n\n"
        "# Option B: PostgreSQL (Uncomment if using PostgreSQL)\n"
        "# DATABASE_URL=postgresql://postgres:postgres@localhost:5432/video_analysis_db\n\n"
        "# --- Security & Port Configuration ---\n"
        "SECRET_KEY=cdac-cyber-investigation-secret-key-change-in-prod\n"
        "ALGORITHM=HS256\n"
        "PORT=8000\n"
        "FRONTEND_PORT=3000\n\n"
        "# --- C-DAC Internal Lab Microservices (Air-Gapped Network) ---\n"
        "OG_PRATS_SERVER=http://10.244.0.148:8000\n"
        "OG_PRATS_CALLBACK_URL=http://10.244.0.148:8000/api/v1/ingestion/web-investigator/callback\n"
        "LM_STUDIO_URL=http://10.244.1.54:1234/v1\n"
        "LOCAL_LLM_URL=http://10.244.1.54:1234/v1\n"
        "OMNIPARSER_URL=http://10.244.1.202:8000/parse\n\n"
        "# --- Flowchart in Reports Toggle ---\n"
        "INCLUDE_WORKFLOW_DIAGRAM_IN_DOCX=false\n\n"
        "# --- Web Traffic & Radar API Keys (Optional) ---\n"
        "CLOUDFLARE_RADAR_TOKEN=\n"
        "EOF"
    )

    # Phase 8
    format_heading(doc, "Phase 8: Launch Framework Services", level=1)
    add_body_p(doc, "Ensure your virtual environment is active (source venv/bin/activate). You can launch using the automated script or manual terminals:")
    
    format_heading(doc, "Method 1: Built-In Process Manager (./dev.sh) - RECOMMENDED", level=2)
    add_code_block(doc,
        "# Make script executable:\n"
        "chmod +x dev.sh\n\n"
        "# Launch both Backend (port 8000) and Frontend (port 3000) in background:\n"
        "./dev.sh start\n\n"
        "# Other handy management commands:\n"
        "./dev.sh status        # Check status of ports 8000, 3000 and running tasks\n"
        "./dev.sh logs          # Tail both backend and frontend logs live\n"
        "./dev.sh restart       # Gracefully restart all services\n"
        "./dev.sh stop          # Stop all services and release ports"
    )

    format_heading(doc, "Method 2: Manual Interactive Terminals", level=2)
    add_body_p(doc, "Terminal 1 (Backend - FastAPI):", bold_prefix="• ")
    add_code_block(doc,
        "cd gaming-app-analysis/video-analysis-dashboard\n"
        "source venv/bin/activate\n"
        "uvicorn api:app --host 0.0.0.0 --port 8000 --reload"
    )
    add_body_p(doc, "Terminal 2 (Frontend - Next.js):", bold_prefix="• ")
    add_code_block(doc,
        "cd gaming-app-analysis/video-analysis-dashboard/frontend\n"
        "npm run dev"
    )

    # Phase 9
    format_heading(doc, "Phase 9: Verification & Smoke Test", level=1)
    add_body_p(doc, "Open your laptop browser and confirm both endpoints are responding:")
    add_bullet_item(doc, "Dashboard Web Interface", "Navigate to http://localhost:3000 in your browser.")
    add_bullet_item(doc, "FastAPI Interactive Docs", "Navigate to http://localhost:8000/docs (Swagger UI).")
    add_bullet_item(doc, "CLI Health Check", "Run: curl -I http://localhost:8000/health")

    # Phase 10
    format_heading(doc, "Phase 10: Troubleshooting Quick Fixes", level=1)
    tbl_trouble_headers = ["Symptom / Error", "Root Cause", "Immediate Terminal Fix"]
    tbl_trouble_rows = [
        [
            "Port 8000 or 3000 in use",
            "Previous uvicorn or next process hanging",
            "./dev.sh clean-ports  # or fuser -k 8000/tcp"
        ],
        [
            "Playwright browser crash",
            "Missing system-level shared libraries",
            "playwright install --with-deps chromium"
        ],
        [
            "SQLite lock / permission error",
            "File ownership or permission mismatch",
            "chmod 664 video_analysis.db"
        ],
        [
            "Next.js build failure",
            "Stale cache or missing node_modules",
            "cd frontend && rm -rf .next node_modules && npm i"
        ]
    ]
    create_table_styled(doc, tbl_trouble_headers, tbl_trouble_rows, [Inches(1.8), Inches(2.2), Inches(2.5)])

    # Save document
    doc.save(DOCX_OUTPUT_PATH)
    print(f"✅ Generated DOCX Deployment Guide at: {DOCX_OUTPUT_PATH}")

    # Convert to PDF via LibreOffice
    print("[*] Converting DOCX to PDF via LibreOffice...")
    try:
        cmd = [
            "libreoffice",
            "--headless",
            "--convert-to", "pdf",
            "--outdir", DOCS_DIR,
            DOCX_OUTPUT_PATH
        ]
        res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, check=True)
        print(f"✅ Generated PDF Deployment Guide at: {PDF_OUTPUT_PATH}")
    except Exception as e:
        print(f"⚠️ LibreOffice PDF conversion notice: {e}")

    # Copy to exports
    try:
        import shutil
        shutil.copy2(DOCX_OUTPUT_PATH, os.path.join(EXPORTS_DIR, "LAPTOP_DEPLOYMENT_COMMAND_GUIDE.docx"))
        if os.path.exists(PDF_OUTPUT_PATH):
            shutil.copy2(PDF_OUTPUT_PATH, os.path.join(EXPORTS_DIR, "LAPTOP_DEPLOYMENT_COMMAND_GUIDE.pdf"))
        print("✅ Copied deployment guide documents to exports/ directory.")
    except Exception as e_cp:
        print(f"⚠️ Copy to exports notice: {e_cp}")

if __name__ == "__main__":
    generate_laptop_deployment_guide()
