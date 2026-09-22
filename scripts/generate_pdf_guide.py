import os
import re
from reportlab.lib.pagesizes import letter
from reportlab.lib import colors
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, HRFlowable
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle

DOCS_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "docs"))
md_path = os.path.join(DOCS_DIR, "OG_PRATS_INTEGRATION_GUIDE.md")
pdf_path = os.path.join(DOCS_DIR, "OG_PRATS_INTEGRATION_GUIDE.pdf")

if os.path.exists(md_path):
    with open(md_path, "r", encoding="utf-8") as f:
        lines = f.readlines()

    pdf_doc = SimpleDocTemplate(
        pdf_path,
        pagesize=letter,
        rightMargin=36,
        leftMargin=36,
        topMargin=36,
        bottomMargin=36
    )
    styles = getSampleStyleSheet()

    title_style = ParagraphStyle(
        'DocTitle', parent=styles['Heading1'], fontSize=16, leading=20, textColor=colors.HexColor('#0F172A'), spaceAfter=8
    )
    h2_style = ParagraphStyle(
        'DocH2', parent=styles['Heading2'], fontSize=12, leading=15, textColor=colors.HexColor('#0284C7'), spaceBefore=10, spaceAfter=4
    )
    h3_style = ParagraphStyle(
        'DocH3', parent=styles['Heading3'], fontSize=10.5, leading=13.5, textColor=colors.HexColor('#0369A1'), spaceBefore=6, spaceAfter=3
    )
    body_style = ParagraphStyle(
        'DocBody', parent=styles['Normal'], fontSize=9, leading=12.5, textColor=colors.HexColor('#334155'), spaceAfter=4
    )
    bullet_style = ParagraphStyle(
        'DocBullet', parent=styles['Normal'], fontSize=9, leading=12.5, textColor=colors.HexColor('#334155'), leftIndent=12, spaceAfter=2
    )
    code_style = ParagraphStyle(
        'DocCode', parent=styles['Normal'], fontName='Courier', fontSize=8, leading=10, textColor=colors.HexColor('#1E293B'), spaceAfter=3
    )

    story = []
    in_code = False
    for line in lines:
        line_s = line.strip()
        if line_s.startswith("```"):
            in_code = not in_code
            continue
        if not line_s or line_s == "---":
            continue
        if in_code:
            clean = line_s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            story.append(Paragraph(clean, code_style))
            continue
            
        clean_text = line_s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        clean_text = re.sub(r'\*\*(.*?)\*\*', r'<b>\1</b>', clean_text)
        clean_text = re.sub(r'\*(.*?)\*', r'<i>\1</i>', clean_text)
        clean_text = re.sub(r'`(.*?)`', r'<font face="Courier"><b>\1</b></font>', clean_text)
        
        if line_s.startswith("# "):
            story.append(Paragraph(clean_text[2:], title_style))
            story.append(HRFlowable(width="100%", thickness=1, color=colors.HexColor("#CBD5E1"), spaceAfter=8))
        elif line_s.startswith("## "):
            story.append(Paragraph(clean_text[3:], h2_style))
        elif line_s.startswith("### "):
            story.append(Paragraph(clean_text[4:], h3_style))
        elif line_s.startswith("- ") or line_s.startswith("* "):
            story.append(Paragraph(f"• {clean_text[2:]}", bullet_style))
        elif line_s.startswith("|"):
            continue
        else:
            story.append(Paragraph(clean_text, body_style))

    pdf_doc.build(story)
    print(f"✅ Generated {pdf_path}")
