#!/usr/bin/env python3
"""
Master Interview Preparation & Q&A Generator for Cyber-Forensic Video & Platform Analysis Engine
Generates: Cyber_Forensic_Project_Interview_Master_QnA.docx
Contains exhaustive technical, architectural, behavioral, and managerial Q&As
with Dual-Answer Architecture:
  1. Technical Answer (For Tech Lead / Senior Architect)
  2. Simple / Example Answer (For Manager / Non-Tech Interviewer)
"""

import os
import sys
from docx import Document
from docx.shared import Inches, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_ALIGN_VERTICAL
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn

OUTPUT_FILE = "Cyber_Forensic_Project_Interview_Master_QnA.docx"

# Color Palette: Executive Regulatory / Cyber Forensic Dark Theme
NAVY      = RGBColor(0x0F, 0x2A, 0x4A)   # Primary brand / headers
BLUE      = RGBColor(0x1F, 0x5C, 0x99)   # Subheads / Technical accent
TEAL      = RGBColor(0x0E, 0x66, 0x55)   # Simple answer / Manager accent
DARK_GRAY = RGBColor(0x2C, 0x3E, 0x50)   # Body text
MUTED     = RGBColor(0x7F, 0x8C, 0x8D)   # Metadata / captions
WHITE     = RGBColor(0xFF, 0xFF, 0xFF)
BURGUNDY  = RGBColor(0x78, 0x28, 0x1F)   # Warning / Critical alerts
GOLD      = RGBColor(0x7D, 0x66, 0x08)   # Key highlight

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
    p.paragraph_format.space_after  = Pt(4)
    p.paragraph_format.left_indent  = Inches(0.12)
    if title:
        r_title = p.add_run(title + "\n")
        r_title.bold = True
        r_title.font.size = Pt(10.5)
        r_title.font.color.rgb = title_color
    r_body = p.add_run(text)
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
    c0.width = Inches(0.8)
    c1.width = Inches(5.7)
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
    r1.font.size = Pt(13.5)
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
        f'<w:top w:val="single" w:sz="6" w:space="0" w:color="0F2A4A"/>'
        f'<w:bottom w:val="single" w:sz="4" w:space="0" w:color="BDC3C7"/>'
        f'<w:left w:val="single" w:sz="20" w:space="0" w:color="0F2A4A"/>'
        f'<w:right w:val="none"/>'
        f'</w:tcBorders>'
    )
    tcPr.append(tcBorders)
    
    qp = q_cell.paragraphs[0]
    qp.paragraph_format.space_before = Pt(4)
    qp.paragraph_format.space_after = Pt(2)
    qp.paragraph_format.left_indent = Inches(0.1)
    
    rq_num = qp.add_run(f"Q{q_num}: {question}\n")
    rq_num.bold = True
    rq_num.font.size = Pt(11.5)
    rq_num.font.color.rgb = NAVY
    
    qp_sub = q_cell.add_paragraph()
    qp_sub.paragraph_format.space_before = Pt(0)
    qp_sub.paragraph_format.space_after = Pt(4)
    qp_sub.paragraph_format.left_indent = Inches(0.1)
    
    r_aud = qp_sub.add_run(f"🎯 Target Context: {target_audience}  |  📂 Relevant Files: {files_involved}")
    r_aud.font.size = Pt(8.5)
    r_aud.font.italic = True
    r_aud.font.color.rgb = MUTED
    
    doc.add_paragraph().paragraph_format.space_after = Pt(3)

    # 1. Technical Answer (For Tech Lead / Architect)
    add_callout(
        doc,
        text=tech_answer,
        title="🛠️ TECHNICAL ANSWER (For Tech Lead / Senior Architect)",
        border_color="1F5C99",
        bg_color="F0F4F8",
        title_color=BLUE
    )
    
    # 2. Simple / Example Answer (For Manager / Non-Tech Interviewer)
    add_callout(
        doc,
        text=simple_answer,
        title="💡 SIMPLE & INTUITIVE EXPLANATION (For Manager / Non-Deep Tech Pitch)",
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
    r_txt = p_take.add_run(key_takeaway)
    r_txt.font.size = Pt(9.5)
    r_txt.font.color.rgb = DARK_GRAY

print("Building Master Interview Q&A Generator script...")
