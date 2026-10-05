#!/usr/bin/env python3
"""
Master Document Compiler for Cyber_Forensic_Project_Interview_Master_QnA.docx
Builds an executive-styled Word document containing:
  - Executive Title & Metadata Cover Block
  - Project Overview & Architectural Matrix Table
  - 13 Detailed Architectural Sections
  - 52 Exhaustive Questions with Dual Answers (Technical + Simple) & Pitch Punchlines
"""

import os
import sys
from datetime import datetime
from docx import Document
from docx.shared import Inches, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_ALIGN_VERTICAL
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn

from qa_data import SECTIONS_DATA

OUTPUT_DOCX = "Cyber_Forensic_Project_Interview_Master_QnA.docx"

# Palette: Executive Regulatory / Cyber Forensic Dark Theme
NAVY      = RGBColor(0x0F, 0x2A, 0x4A)   # Primary brand / headers (#0F2A4A)
BLUE      = RGBColor(0x1F, 0x5C, 0x99)   # Subheads / Technical accent (#1F5C99)
TEAL      = RGBColor(0x0E, 0x66, 0x55)   # Simple answer / Manager accent (#0E6655)
DARK_GRAY = RGBColor(0x2C, 0x3E, 0x50)   # Body text (#2C3E50)
MUTED     = RGBColor(0x7F, 0x8C, 0x8D)   # Metadata / captions (#7F8C8D)
WHITE     = RGBColor(0xFF, 0xFF, 0xFF)
BURGUNDY  = RGBColor(0x78, 0x28, 0x1F)   # Warning / Critical alerts
GOLD      = RGBColor(0x7D, 0x66, 0x08)   # Key highlight (#7D6608)

import re

def clean_text(s):
    if not isinstance(s, str):
        return str(s)
    # Remove control characters that are invalid in XML: 0x00-0x08, 0x0B-0x0C, 0x0E-0x1F
    return re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f]', '', s)

def set_cell_bg(cell, fill_hex):
    tcPr = cell._tc.get_or_add_tcPr()
    shd = parse_xml(f'<w:shd {nsdecls("w")} w:fill="{fill_hex}"/>')
    tcPr.append(shd)

def set_cell_border(cell, top="CCCCCC", bottom="CCCCCC", left="CCCCCC", right="CCCCCC"):
    tcPr = cell._tc.get_or_add_tcPr()
    tcBorders = parse_xml(
        f'<w:tcBorders {nsdecls("w")}>'
        f'<w:top w:val="single" w:sz="4" w:space="0" w:color="{top}"/>'
        f'<w:bottom w:val="single" w:sz="4" w:space="0" w:color="{bottom}"/>'
        f'<w:left w:val="none"/>'
        f'<w:right w:val="none"/>'
        f'</w:tcBorders>'
    )
    tcPr.append(tcBorders)

def add_callout(doc, text, title=None, border_color="1F5C99", bg_color="EDF4FA", title_color=NAVY):
    table = doc.add_table(rows=1, cols=1)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    cell = table.rows[0].cells[0]
    cell.width = Inches(6.5)
    set_cell_bg(cell, bg_color)
    tcPr = cell._tc.get_or_add_tcPr()
    tcBorders = parse_xml(
        f'<w:tcBorders {nsdecls("w")}>'
        f'<w:top w:val="none"/>'
        f'<w:bottom w:val="none"/>'
        f'<w:left w:val="single" w:sz="24" w:space="0" w:color="{border_color}"/>'
        f'<w:right w:val="none"/>'
        f'</w:tcBorders>'
    )
    tcPr.append(tcBorders)
    p = cell.paragraphs[0]
    p.paragraph_format.space_before = Pt(4)
    p.paragraph_format.space_after  = Pt(3)
    p.paragraph_format.left_indent  = Inches(0.12)
    if title:
        r_title = p.add_run(clean_text(title) + "\n")
        r_title.bold = True
        r_title.font.size = Pt(10.5)
        r_title.font.color.rgb = title_color
    
    # Split text into paragraphs if there are double newlines
    lines = clean_text(text).strip().split("\n\n")
    for i, block in enumerate(lines):
        if i > 0:
            p_sub = cell.add_paragraph()
            p_sub.paragraph_format.space_before = Pt(2)
            p_sub.paragraph_format.space_after = Pt(2)
            p_sub.paragraph_format.left_indent = Inches(0.12)
            r_body = p_sub.add_run(clean_text(block.strip()))
        else:
            r_body = p.add_run(clean_text(block.strip()))
        r_body.font.size = Pt(9.5)
        r_body.font.color.rgb = DARK_GRAY
        
    doc.add_paragraph().paragraph_format.space_after = Pt(2)


def add_category_header(doc, section_num, title, description):
    doc.add_page_break()
    table = doc.add_table(rows=1, cols=2)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    for row in table.rows:
        for cell in row.cells:
            tcPr = cell._tc.get_or_add_tcPr()
            tcBorders = parse_xml(f'<w:tcBorders {nsdecls("w")}><w:top w:val="none"/><w:bottom w:val="none"/><w:left w:val="none"/><w:right w:val="none"/></w:tcBorders>')
            tcPr.append(tcBorders)
    c0 = table.rows[0].cells[0]
    c1 = table.rows[0].cells[1]
    c0.width = Inches(0.85)
    c1.width = Inches(5.65)
    set_cell_bg(c0, "0F2A4A")
    set_cell_bg(c1, "1F5C99")
    
    p0 = c0.paragraphs[0]
    p0.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p0.paragraph_format.space_before = Pt(8)
    p0.paragraph_format.space_after = Pt(8)
    r0 = p0.add_run(f"SEC\n{section_num:02d}")
    r0.bold = True
    r0.font.size = Pt(12)
    r0.font.color.rgb = WHITE
    
    p1 = c1.paragraphs[0]
    p1.paragraph_format.space_before = Pt(6)
    p1.paragraph_format.space_after = Pt(2)
    p1.paragraph_format.left_indent = Inches(0.1)
    r1 = p1.add_run(title)
    r1.bold = True
    r1.font.size = Pt(13)
    r1.font.color.rgb = WHITE
    
    p2 = c1.add_paragraph()
    p2.paragraph_format.space_before = Pt(0)
    p2.paragraph_format.space_after = Pt(6)
    p2.paragraph_format.left_indent = Inches(0.1)
    r2 = p2.add_run(description)
    r2.font.size = Pt(9.5)
    r2.font.color.rgb = RGBColor(0xDF, 0xEB, 0xF6)
    
    doc.add_paragraph().paragraph_format.space_after = Pt(6)

def add_qa_item(doc, q_num, question, target_audience, files_involved, tech_answer, simple_answer, key_takeaway):
    # Question Header Box
    q_table = doc.add_table(rows=1, cols=1)
    q_table.alignment = WD_TABLE_ALIGNMENT.CENTER
    q_table.autofit = False
    q_cell = q_table.rows[0].cells[0]
    q_cell.width = Inches(6.5)
    set_cell_bg(q_cell, "F2F5F8")
    
    tcPr = q_cell._tc.get_or_add_tcPr()
    tcBorders = parse_xml(
        f'<w:tcBorders {nsdecls("w")}>'
        f'<w:top w:val="single" w:sz="8" w:space="0" w:color="0F2A4A"/>'
        f'<w:bottom w:val="single" w:sz="4" w:space="0" w:color="BDC3C7"/>'
        f'<w:left w:val="single" w:sz="24" w:space="0" w:color="0F2A4A"/>'
        f'<w:right w:val="none"/>'
        f'</w:tcBorders>'
    )
    tcPr.append(tcBorders)
    
    qp = q_cell.paragraphs[0]
    qp.paragraph_format.space_before = Pt(5)
    qp.paragraph_format.space_after = Pt(2)
    qp.paragraph_format.left_indent = Inches(0.12)
    
    rq_num = qp.add_run(clean_text(f"Q{q_num}: {question}\n"))
    rq_num.bold = True
    rq_num.font.size = Pt(11.5)
    rq_num.font.color.rgb = NAVY
    
    qp_sub = q_cell.add_paragraph()
    qp_sub.paragraph_format.space_before = Pt(0)
    qp_sub.paragraph_format.space_after = Pt(5)
    qp_sub.paragraph_format.left_indent = Inches(0.12)
    
    r_aud = qp_sub.add_run(clean_text(f"🎯 Target Audience: {target_audience}  |  📂 Relevant Source Files: {files_involved}"))
    r_aud.font.size = Pt(8.5)
    r_aud.font.italic = True
    r_aud.font.color.rgb = MUTED
    
    doc.add_paragraph().paragraph_format.space_after = Pt(2)

    # 1. Technical Answer (For Tech Lead / Architect)
    add_callout(
        doc,
        text=tech_answer,
        title="🛠️ TECHNICAL ANSWER (What to say to Tech Lead / Senior Architect):",
        border_color="1F5C99",
        bg_color="F0F4F8",
        title_color=BLUE
    )
    
    # 2. Simple / Example Answer (For Manager / Non-Tech Interviewer)
    add_callout(
        doc,
        text=simple_answer,
        title="💡 SIMPLE & INTUITIVE EXPLANATION (What to say to Manager / Non-Deep Tech):",
        border_color="0E6655",
        bg_color="EEF7F4",
        title_color=TEAL
    )
    
    # 3. Key Takeaway / Elevator Punchline
    p_take = doc.add_paragraph()
    p_take.paragraph_format.left_indent = Inches(0.15)
    p_take.paragraph_format.space_before = Pt(1)
    p_take.paragraph_format.space_after = Pt(8)
    r_lbl = p_take.add_run("⚡ Pitch Punchline: ")
    r_lbl.bold = True
    r_lbl.font.size = Pt(9.5)
    r_lbl.font.color.rgb = GOLD
    r_txt = p_take.add_run(clean_text(key_takeaway))

    r_txt.font.size = Pt(9.5)
    r_txt.font.color.rgb = DARK_GRAY

def build_cover_page(doc):
    # Title Block
    p_title = doc.add_paragraph()
    p_title.paragraph_format.space_before = Pt(36)
    p_title.paragraph_format.space_after = Pt(4)
    run_pre = p_title.add_run("CYBER-FORENSIC VIDEO & PLATFORM ANALYSIS ENGINE\n")
    run_pre.bold = True
    run_pre.font.size = Pt(12)
    run_pre.font.color.rgb = BLUE
    
    run_main = p_title.add_run("Master Interview, Technical Defense &\nManagerial Presentation Guide")
    run_main.bold = True
    run_main.font.size = Pt(22)
    run_main.font.color.rgb = NAVY
    
    p_sub = doc.add_paragraph()
    p_sub.paragraph_format.space_before = Pt(4)
    p_sub.paragraph_format.space_after = Pt(20)
    r_sub = p_sub.add_run(
        "Complete System Breakdown with Dual-Answer Architecture: Deep Technical Explanations for "
        "Tech Team Leads / Senior Architects alongside Simple Intuitive Analogies for Engineering Managers & Interviewers."
    )
    r_sub.font.size = Pt(11)
    r_sub.font.color.rgb = DARK_GRAY
    
    # Metadata Badge Box
    meta_table = doc.add_table(rows=5, cols=2)
    meta_table.alignment = WD_TABLE_ALIGNMENT.CENTER
    meta_table.autofit = False
    
    meta_rows = [
        ("Platform Name", "Video Evidence Promotion & Regulatory Tracking System (Cyber-Forensic Dashboard)"),
        ("Organization & Repository", "CDAC E-Security Group  |  e-security/gaming-app-analysis"),
        ("Target System Scope", "120+ White-Label Online Betting, Sportsbook & Illegal Casino Platforms"),
        ("Document Architecture", "52 Exhaustive Questions across 13 Core Architectural Modules"),
        ("Interview Target Personas", "Technical Lead, Senior System Architect, Engineering Manager, Forensic Investigator")
    ]
    
    for i, (k, v) in enumerate(meta_rows):
        c0 = meta_table.rows[i].cells[0]
        c1 = meta_table.rows[i].cells[1]
        c0.width = Inches(2.2)
        c1.width = Inches(4.3)
        set_cell_bg(c0, "0F2A4A")
        set_cell_bg(c1, "F2F5F8")
        
        p0 = c0.paragraphs[0]
        p0.paragraph_format.space_before = Pt(3)
        p0.paragraph_format.space_after = Pt(3)
        p0.paragraph_format.left_indent = Inches(0.08)
        r0 = p0.add_run(k)
        r0.bold = True
        r0.font.size = Pt(9.5)
        r0.font.color.rgb = WHITE
        
        p1 = c1.paragraphs[0]
        p1.paragraph_format.space_before = Pt(3)
        p1.paragraph_format.space_after = Pt(3)
        p1.paragraph_format.left_indent = Inches(0.08)
        r1 = p1.add_run(v)
        r1.font.size = Pt(9.5)
        r1.font.color.rgb = DARK_GRAY
        
        set_cell_border(c0)
        set_cell_border(c1)
        
    doc.add_paragraph().paragraph_format.space_after = Pt(16)
    
    # Executive Summary Callout
    add_callout(
        doc,
        title="🌟 HOW TO USE THIS INTERVIEW & PRESENTATION GUIDE",
        text="""This document is specifically engineered to prepare you for any technical grilling, architectural review, or managerial evaluation regarding the Cyber-Forensic Video & Platform Analysis Engine.

For Every Single Question, Two Answers are Provided:
1. 🛠️ Technical Answer (What to say to Tech Team Leads / Senior Architects):
   - Focuses on exact protocols (CDP, WebAssembly, SHA-256), algorithms (OpenCV template matching, CLAHE, Dual-Pass Tesseract OCR), clean architecture boundaries, concurrency models, and resilient error recovery mechanisms.
2. 💡 Simple & Intuitive Explanation (What to say to Engineering Managers / Non-Tech Interviewers):
   - Uses real-world analogies, vivid metaphors ('digital bouncers', 'undercover detectives', 'magnifying glasses'), business impact, and crystal-clear storytelling that anyone can instantly grasp.
3. ⚡ Pitch Punchline:
   - A single, powerful summary sentence you can use as your opening or closing statement in an interview.""",
        border_color="0F2A4A",
        bg_color="EDF4FA",
        title_color=NAVY
    )

def build_summary_table(doc):
    p_hdr = doc.add_paragraph()
    p_hdr.paragraph_format.space_before = Pt(14)
    p_hdr.paragraph_format.space_after = Pt(4)
    r_hdr = p_hdr.add_run("📑 Master Architecture & Question Coverage Matrix")
    r_hdr.bold = True
    r_hdr.font.size = Pt(14)
    r_hdr.font.color.rgb = NAVY
    
    headers = ["Sec #", "Component / Segment Title", "Question Range", "Core Technologies & Concepts"]
    col_widths = [0.6, 2.3, 1.2, 2.4]
    
    rows = [
        ("01", "High-Level Architecture & Design", "Q01 - Q04", "Clean Architecture, FastAPI, Docker PostgreSQL, SQLite fallback"),
        ("02", "Autonomous Crawler & Stealth", "Q05 - Q08", "Playwright, CDP flag cloaking, WASM unthrottling, Network sniffer"),
        ("03", "Security Solvers & Captchas", "Q09 - Q12", "ALTCHA PoW (0.10s SHA-256), OpenCV sliders, Turnstile, Captcha OCR"),
        ("04", "Authentication & Seed Accounts", "Q13 - Q16", "3-Tier mobile queue, Checkbox mode shield, 3-Channel submit"),
        ("05", "Cashier & Deposit Traversal", "Q17 - Q19", "4-Hub cashier navigator, 3-Level form self-healing, Dynamic UPI QRs"),
        ("06", "Social Footprint & Legal Harvest", "Q20 - Q24", "Dual-Stage social harvest, Pre-dismissal QR scan, Offshore licenses"),
        ("07", "Video Recording & Forensic Vision", "Q25 - Q29", "1 FPS video sampling, Dual-Pass OCR, pyzbar + WeChat QR hunter"),
        ("08", "Forensic Entity Extraction", "Q30 - Q34", "UPI VPAs, Indian Bank Accounts & IFSC, TRC-20 USDT, Section 65B"),
        ("09", "Court-Ready Reporting Engine", "Q35 - Q37", "Programmatic .docx generation, X mins Y secs invariant, Evidence tables"),
        ("10", "Backend API & Orchestration", "Q38 - Q41", "FastAPI async workers, ContextVar ring buffer, Clean Architecture"),
        ("11", "Frontend User Interfaces", "Q42 - Q44", "Next.js 14 App Router, TypeScript, Tailwind, Synced video scrubber"),
        ("12", "Reliability, DevOps & Invariants", "Q45 - Q48", "Zero-Regression Invariant, 130+ account benchmark, Docker /dev/shm"),
        ("13", "Behavioral & Leadership Scenarios", "Q49 - Q52", "Crisis management, Non-tech communication, Roadmap, 10k scaling")
    ]
    
    table = doc.add_table(rows=1 + len(rows), cols=4)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    
    # Header Row
    for ci, h in enumerate(headers):
        cell = table.rows[0].cells[ci]
        cell.width = Inches(col_widths[ci])
        set_cell_bg(cell, "0F2A4A")
        p = cell.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_before = Pt(4)
        p.paragraph_format.space_after = Pt(4)
        r = p.add_run(h)
        r.bold = True
        r.font.size = Pt(9.5)
        r.font.color.rgb = WHITE
        
    # Data Rows
    for ri, row in enumerate(rows):
        bg = "F7F9FB" if ri % 2 == 0 else "FFFFFF"
        for ci, val in enumerate(row):
            cell = table.rows[ri + 1].cells[ci]
            cell.width = Inches(col_widths[ci])
            set_cell_bg(cell, bg)
            set_cell_border(cell)
            p = cell.paragraphs[0]
            p.paragraph_format.space_before = Pt(3)
            p.paragraph_format.space_after = Pt(3)
            p.paragraph_format.left_indent = Inches(0.06)
            if ci in [0, 2]:
                p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            r = p.add_run(val)
            r.font.size = Pt(9)
            r.font.color.rgb = DARK_GRAY
            if ci == 1:
                r.bold = True

def main():
    print(f"Creating Master DOCX Document: {OUTPUT_DOCX}...")
    doc = Document()
    
    # Configure 1-inch standard page margins
    for section in doc.sections:
        section.top_margin    = Inches(1.0)
        section.bottom_margin = Inches(1.0)
        section.left_margin   = Inches(1.0)
        section.right_margin  = Inches(1.0)
        section.page_width    = Inches(8.5)
        section.page_height   = Inches(11.0)
        
    # Default Normal Style
    style_normal = doc.styles["Normal"]
    style_normal.font.name = "Calibri"
    style_normal.font.size = Pt(10)
    style_normal.font.color.rgb = DARK_GRAY
    
    # 1. Build Cover & Intro
    print("Writing Cover Page & Metadata...")
    build_cover_page(doc)
    
    # 2. Build Architecture Summary Matrix Table
    print("Writing Summary Table...")
    build_summary_table(doc)
    
    # 3. Iterate through all 13 sections and 52 questions
    total_q = 0
    for sec in SECTIONS_DATA:
        sec_num = sec["section_num"]
        title   = sec["title"]
        desc    = sec["description"]
        print(f"Writing Section {sec_num:02d}: {title}...")
        add_category_header(doc, sec_num, f"Section {sec_num:02d}: {title}", desc)
        
        for q in sec["questions"]:
            total_q += 1
            add_qa_item(
                doc=doc,
                q_num=q["q_num"],
                question=q["question"],
                target_audience=q["target_audience"],
                files_involved=q["files_involved"],
                tech_answer=q["tech_answer"],
                simple_answer=q["simple_answer"],
                key_takeaway=q["key_takeaway"]
            )
            
    # Save the master Word document
    doc.save(OUTPUT_DOCX)
    size_bytes = os.path.getsize(OUTPUT_DOCX)
    print(f"✅ Successfully compiled {OUTPUT_DOCX} ({size_bytes / 1024:.1f} KB) with {total_q} questions across {len(SECTIONS_DATA)} sections!")

if __name__ == "__main__":
    main()
