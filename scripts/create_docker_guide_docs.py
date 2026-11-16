import os
import sys
import subprocess
from docx import Document
from docx.shared import Inches, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls

DOCS_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "docs"))
EXPORTS_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "exports"))
os.makedirs(DOCS_DIR, exist_ok=True)
os.makedirs(EXPORTS_DIR, exist_ok=True)

DOCX_OUTPUT_PATH = os.path.join(DOCS_DIR, "DOCKER_DATABASE_HOSTING_GUIDE.docx")
PDF_OUTPUT_PATH = os.path.join(DOCS_DIR, "DOCKER_DATABASE_HOSTING_GUIDE.pdf")

COLOR_PRIMARY = RGBColor(15, 23, 42)      # Deep Navy #0F172A
COLOR_SECONDARY = RGBColor(2, 132, 199)   # Vibrant Blue #0284C7
COLOR_ACCENT = RGBColor(13, 148, 136)     # Deep Teal #0D9488
COLOR_BODY = RGBColor(51, 65, 85)         # Slate #334155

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
    r_tag.font.color.rgb = RGBColor(56, 189, 248)
    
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
    
    doc.add_paragraph().paragraph_format.space_after = Pt(6)

def add_callout_box(doc, text, level="info", title=None):
    border_color = "0284C7"
    bg_color = "F0F9FF"
    tag = title or "NOTE"
    tag_color = RGBColor(2, 132, 199)
    if level == "success":
        border_color = "059669"
        bg_color = "ECFDF5"
        tag = title or "CONFIRMED ANSWER"
        tag_color = RGBColor(5, 150, 105)
        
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

def generate_docker_guide():
    doc = Document()
    for s in doc.sections:
        s.top_margin = Inches(0.7)
        s.bottom_margin = Inches(0.7)
        s.left_margin = Inches(0.75)
        s.right_margin = Inches(0.75)
        
    add_header_banner(
        doc,
        title="Docker Database Hosting & Standup Guide",
        subtitle="Turnkey 1-Command Setup for video_analysis_db and similarity Databases"
    )
    
    add_callout_box(
        doc,
        "YES, ABSOLUTELY! Anyone on the team or any computer in the lab can host the entire database "
        "using Docker with a single command. The container automatically creates and restores BOTH databases "
        "(video_analysis_db with 630+ cases and similarity with 297+ reference websites) from the pre-bundled dumps.",
        level="success",
        title="OPERATIONAL ANSWER"
    )
    
    format_heading(doc, "1. Two Flexible Hosting Architectures", level=1)
    add_body_p(doc, "The team can run the Docker database in either of two architectures:", bold_prefix="• ")
    add_body_p(doc, "Option 1 (Shared Team Server Mode - Recommended): One teammate (e.g., Ajay) or a common lab workstation runs the Docker container. Everyone on the C-DAC office network / Wi-Fi connects to that IP address in their .env file. Investigations and reports are synced across all team members in real-time without anyone else needing to install PostgreSQL.")
    add_body_p(doc, "Option 2 (Local Self-Hosted Mode): Any teammate runs the Docker container on their own laptop. It provides a complete, isolated local PostgreSQL environment without installing local system services.")

    format_heading(doc, "2. Command-by-Command Standup", level=1)
    add_body_p(doc, "Step 1: Start the Docker Container (1 Command):", bold_prefix="• ")
    add_code_block(doc,
        "# Using the automated helper script:\n"
        "./scripts/start_database_docker.sh start\n\n"
        "# OR using standard docker-compose:\n"
        "docker-compose up -d db"
    )

    add_body_p(doc, "Step 2: Verify Automatic Restoration:", bold_prefix="• ")
    add_code_block(doc,
        "docker-compose logs -f db\n\n"
        "# Expected Output:\n"
        "# === Initializing Video Analysis & Similarity Databases ===\n"
        "# [1/3] Creating 'similarity' database...\n"
        "# [2/3] Restoring 'video_analysis_db' (630+ cases)... OK\n"
        "# [3/3] Restoring 'similarity' database (297 reference websites)... OK\n"
        "# === Both Databases Initialized Successfully! ==="
    )

    add_body_p(doc, "Step 3: Find Host Machine's Local IP Address:", bold_prefix="• ")
    add_code_block(doc,
        "hostname -I | awk '{print $1}'\n"
        "# Example output: 10.244.1.85 (or 192.168.1.15)"
    )

    format_heading(doc, "3. Connecting Teammates' Laptops (.env)", level=1)
    add_body_p(doc, "In each teammate's .env file, configure the connection strings to point to the host machine:")
    add_code_block(doc,
        "# --- Connecting to Shared Host (replace 10.244.1.85 with host IP) ---\n"
        "DATABASE_URL=postgresql://postgres:postgres@10.244.1.85:5432/video_analysis_db\n"
        "COLLECTOR_DATABASE_URL=postgresql://postgres:postgres@10.244.1.85:5432/similarity\n\n"
        "# --- OR if running Docker locally on the laptop ---\n"
        "DATABASE_URL=postgresql://postgres:postgres@localhost:5432/video_analysis_db\n"
        "COLLECTOR_DATABASE_URL=postgresql://postgres:postgres@localhost:5432/similarity"
    )

    format_heading(doc, "4. Management & Troubleshooting Quick Reference", level=1)
    add_code_block(doc,
        "# Check container status:\n"
        "docker ps --filter \"name=video_analysis_postgres\"\n\n"
        "# Stop container:\n"
        "docker-compose stop db\n\n"
        "# If port 5432 is already occupied by local Postgres on the host, run on 5433:\n"
        "POSTGRES_PORT=5433 docker-compose up -d db\n\n"
        "# Wipe volume and rebuild completely fresh from dumps:\n"
        "docker-compose down -v && docker-compose up -d db"
    )

    doc.save(DOCX_OUTPUT_PATH)
    print(f"✅ Generated DOCX at: {DOCX_OUTPUT_PATH}")
    
    try:
        subprocess.run(["libreoffice", "--headless", "--convert-to", "pdf", "--outdir", DOCS_DIR, DOCX_OUTPUT_PATH], check=True)
        print(f"✅ Generated PDF at: {PDF_OUTPUT_PATH}")
    except Exception as e:
        print(f"⚠️ PDF generation note: {e}")
        
    try:
        import shutil
        shutil.copy2(DOCX_OUTPUT_PATH, os.path.join(EXPORTS_DIR, "DOCKER_DATABASE_HOSTING_GUIDE.docx"))
        if os.path.exists(PDF_OUTPUT_PATH):
            shutil.copy2(PDF_OUTPUT_PATH, os.path.join(EXPORTS_DIR, "DOCKER_DATABASE_HOSTING_GUIDE.pdf"))
        print("✅ Copied guides to exports/ directory.")
    except Exception as e:
        pass

if __name__ == "__main__":
    generate_docker_guide()
