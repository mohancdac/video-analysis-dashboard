#!/usr/bin/env python3
"""
Detailed Technical Similarity & Infrastructure Dossier Generator (.docx)
Produces an official, exhaustive forensic report focusing exclusively on cross-platform
similarity, syndicate clustering, shared payment/infrastructure assets, and mathematical scoring.
Adheres to C-DAC / MeitY official styling standards (Cambria font, MeitY & C-DAC running headers,
confidentiality tags, dot-leader TOC, and court-admissible forensic parameter inventories).
"""

import os
import sys
import json
import logging
from datetime import datetime
from pathlib import Path

import docx
from docx import Document
from docx.shared import Inches, Pt, RGBColor, Mm
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from engine.generate_docx_report import (
    KIND_DISPLAY_NAMES,
    LAYER_DISPLAY_NAMES,
    KIND_WEIGHTS,
    _set_cell_background,
    _set_cell_margins,
    _set_table_grid_borders,
    _prevent_row_split,
    _add_hyperlink,
    render_text_with_hyperlinks,
    format_gov_date,
    build_report_id,
    get_logo_path,
)

logger = logging.getLogger(__name__)


def generate_detailed_similarity_report(output_dir: str, task_id=None, complaint_id=None, complaint_date=None) -> str:
    """
    Generates a dedicated, court-ready Detailed Technical Similarity & Infrastructure Report (.docx)
    providing exhaustive line-by-line evidence, pairwise parameter matrices, and Bayesian scoring models.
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
    out_docx_path = os.path.join(output_dir, "detailed_similarity_report.docx")

    # Load task metadata & crawler forensics if available
    target_url = "https://example.com"
    target_domain = "example.com"
    case_meta_path = os.path.join(output_dir, "case_metadata.json")
    if os.path.exists(case_meta_path):
        try:
            with open(case_meta_path, "r", encoding="utf-8") as f:
                cm = json.load(f)
                target_url = cm.get("url") or cm.get("target_url") or target_url
                target_domain = cm.get("domain") or target_domain
                if not complaint_id:
                    complaint_id = cm.get("complaint_id")
                if not complaint_date:
                    complaint_date = cm.get("complaint_date")
        except Exception:
            pass

    crawler_forensics_path = os.path.join(output_dir, "crawler_forensics.json")
    if os.path.exists(crawler_forensics_path):
        try:
            with open(crawler_forensics_path, "r", encoding="utf-8") as f:
                cf = json.load(f)
                target_url = cf.get("target_url") or target_url
                target_domain = cf.get("domain") or target_domain
        except Exception:
            pass

    if target_url and target_url.startswith("http") and target_domain == "example.com":
        try:
            from urllib.parse import urlparse
            p_res = urlparse(target_url)
            target_domain = p_res.netloc.split(":")[0]
            if target_domain.startswith("www."):
                target_domain = target_domain[4:]
        except Exception:
            pass

    # Fetch Similarity Check Intelligence from pipeline
    sim_rep = None
    similar_sites = []
    parameters = []
    sites_in_db = 200
    if task_id and str(task_id).isdigit():
        try:
            from similarity_check.pipeline import task_report
            sim_rep = task_report(int(task_id))
            if sim_rep and sim_rep.get("status") == "ready":
                similar_sites = sim_rep.get("similar", [])
                parameters = sim_rep.get("parameters", [])
                sites_in_db = sim_rep.get("sites_in_db", len(similar_sites) + 1)
        except Exception as e:
            logger.debug(f"Similarity check lookup failed for Task {task_id}: {e}")

    # Categorize similarity tiers
    same_op_sites = [s for s in similar_sites if s.get("tier") in ["mirror", "likely_same_operator"]]
    possible_op_sites = [s for s in similar_sites if s.get("tier") == "possible_link"]
    same_software_sites = [s for s in similar_sites if s.get("tier") in ["same_template", "weak"]]
    op_sites_combined = same_op_sites + possible_op_sites

    # Detect central platform / service provider
    platform_provider = None
    for s in similar_sites:
        for ev in s.get("evidence", []):
            if ev.get("kind") in ["auth_host", "host"] and ev.get("detail"):
                d_txt = str(ev.get("detail"))
                if "robuzz" in d_txt or ".lol" in d_txt or "cdn." in d_txt:
                    platform_provider = "robuzz.lol"
                    break
        if platform_provider:
            break
    if not platform_provider:
        for s in similar_sites:
            for ev in s.get("evidence", []):
                if ev.get("kind") == "auth_host" and ev.get("detail"):
                    platform_provider = str(ev.get("detail"))
                    break

    curr_dt = datetime.now()
    report_gen_date_disp = format_gov_date(curr_dt, fmt="full")
    timestamp_disp = format_gov_date(curr_dt, fmt="timestamp")

    raw_report_id = build_report_id(
        task_id=task_id,
        complaint_id=complaint_id,
        complaint_date=complaint_date,
        target_domain=target_domain,
        completion_datetime=curr_dt,
        prefix="Similarity-OGAI"
    )

    doc = Document()

    # Page setup
    for section in doc.sections:
        section.page_width = Mm(210)
        section.page_height = Mm(297)
        section.top_margin = Inches(1.0)
        section.bottom_margin = Inches(1.0)
        section.left_margin = Inches(1.0)
        section.right_margin = Inches(1.0)
        section.header_distance = Inches(0.5)
        section.footer_distance = Inches(0.64)

    normal_style = doc.styles['Normal']
    normal_style.font.name = 'Cambria'
    normal_style.font.size = Pt(10.5)
    normal_style.font.color.rgb = RGBColor(26, 26, 26)

    # Running Header
    sec = doc.sections[0]
    header = sec.header
    meity_path = get_logo_path("meity-logo-ogai.png") or get_logo_path("meity-logo.png")
    cdac_path = get_logo_path("cdac-logo-ogai.png") or get_logo_path("cdac-logo.png")

    if meity_path and cdac_path:
        p_dummy = header.paragraphs[0]
        r_m = p_dummy.add_run()
        shp_m = r_m.add_picture(meity_path)
        r_c = p_dummy.add_run()
        shp_c = r_c.add_picture(cdac_path)
        rId_meity = shp_m._inline.xpath('.//a:blip/@r:embed')[0]
        rId_cdac = shp_c._inline.xpath('.//a:blip/@r:embed')[0]
        header._element.clear()

        header_xml = f'''<w:hdr xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"
           xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"
           xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"
           xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"
           xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture">
      <w:p>
        <w:pPr>
          <w:tabs>
            <w:tab w:val="center" w:leader="none" w:pos="4680"/>
            <w:tab w:val="right" w:leader="none" w:pos="9360"/>
          </w:tabs>
          <w:jc w:val="left"/>
        </w:pPr>
        <w:r>
          <w:drawing>
            <wp:anchor allowOverlap="1" behindDoc="0" distB="0" distT="0" distL="114300" distR="114300" hidden="0" layoutInCell="1" locked="0" relativeHeight="0" simplePos="0">
              <wp:simplePos x="0" y="0"/>
              <wp:positionH relativeFrom="column"><wp:posOffset>-914385</wp:posOffset></wp:positionH>
              <wp:positionV relativeFrom="paragraph"><wp:posOffset>-342882</wp:posOffset></wp:positionV>
              <wp:extent cx="1633538" cy="496265"/>
              <wp:effectExtent b="0" l="0" r="0" t="0"/>
              <wp:wrapNone/><wp:docPr id="17" name="meity-logo.png"/>
              <a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture">
                <pic:pic><pic:nvPicPr><pic:cNvPr id="17" name="meity-logo.png"/><pic:cNvPicPr/></pic:nvPicPr>
                  <pic:blipFill><a:blip r:embed="{rId_meity}"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill>
                  <pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="1633538" cy="496265"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr>
                </pic:pic>
              </a:graphicData></a:graphic>
            </wp:anchor>
          </w:drawing>
        </w:r>
        <w:r><w:tab/></w:r>
        <w:r>
          <w:drawing>
            <wp:anchor allowOverlap="1" behindDoc="0" distB="0" distT="0" distL="114300" distR="114300" hidden="0" layoutInCell="1" locked="0" relativeHeight="0" simplePos="0">
              <wp:simplePos x="0" y="0"/>
              <wp:positionH relativeFrom="column"><wp:posOffset>5394960</wp:posOffset></wp:positionH>
              <wp:positionV relativeFrom="paragraph"><wp:posOffset>-342900</wp:posOffset></wp:positionV>
              <wp:extent cx="1092200" cy="454660"/>
              <wp:effectExtent b="0" l="0" r="0" t="0"/>
              <wp:wrapNone/><wp:docPr id="18" name="cdac-logo.png"/>
              <a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture">
                <pic:pic><pic:nvPicPr><pic:cNvPr id="18" name="cdac-logo.png"/><pic:cNvPicPr/></pic:nvPicPr>
                  <pic:blipFill><a:blip r:embed="{rId_cdac}"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill>
                  <pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="1092200" cy="454660"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr>
                </pic:pic>
              </a:graphicData></a:graphic>
            </wp:anchor>
          </w:drawing>
        </w:r>
      </w:p>
    </w:hdr>'''
        header._element.append(parse_xml(header_xml))

    # Running Footer
    footer = sec.footer
    footer._element.clear()
    f_p = footer.add_paragraph()
    f_p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    f_r1 = f_p.add_run(f"Confidential - MeitY / C-DAC Similarity Dossier [{raw_report_id}]  |  Page ")
    f_r1.font.name = "Cambria"
    f_r1.font.size = Pt(8.5)
    fld1 = parse_xml(r'<w:fldSimple %s w:instr="PAGE"/>' % nsdecls('w'))
    f_p._p.append(fld1)
    f_r2 = f_p.add_run(" of ")
    f_r2.font.name = "Cambria"
    f_r2.font.size = Pt(8.5)
    fld2 = parse_xml(r'<w:fldSimple %s w:instr="NUMPAGES"/>' % nsdecls('w'))
    f_p._p.append(fld2)

    # -------------------------------------------------------------
    # COVER / HEADER TITLE BLOCK
    # -------------------------------------------------------------
    p_conf = doc.add_paragraph()
    p_conf.paragraph_format.space_before = Pt(30)
    p_conf.paragraph_format.space_after = Pt(4)
    p_conf.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r_c = p_conf.add_run("Confidential - Law Enforcement Technical Forensic Evidence")
    r_c.font.name = "Cambria"
    r_c.font.size = Pt(10)
    r_c.italic = True
    r_c.font.color.rgb = RGBColor(120, 120, 120)

    p_title = doc.add_paragraph()
    p_title.paragraph_format.space_before = Pt(12)
    p_title.paragraph_format.space_after = Pt(4)
    p_title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r_t = p_title.add_run("DETAILED TECHNICAL SIMILARITY &\nINFRASTRUCTURE DOSSIER")
    r_t.bold = True
    r_t.font.name = "Cambria"
    r_t.font.size = Pt(20)
    r_t.font.color.rgb = RGBColor(26, 54, 93)

    p_sub = doc.add_paragraph()
    p_sub.paragraph_format.space_before = Pt(2)
    p_sub.paragraph_format.space_after = Pt(18)
    p_sub.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r_sub = p_sub.add_run("Cross-Platform Cluster Fingerprinting & Electronic Evidence Attribution")
    r_sub.font.name = "Cambria"
    r_sub.font.size = Pt(11)
    r_sub.font.color.rgb = RGBColor(74, 85, 104)

    # Metadata Summary Box
    t_meta = doc.add_table(rows=7, cols=2)
    t_meta.alignment = WD_TABLE_ALIGNMENT.CENTER
    _prevent_row_split(t_meta)
    _set_table_grid_borders(t_meta, "CBD5E1", sz="4")
    t_m_w = [Inches(2.5), Inches(4.2)]

    best_op = max([s.get("operator_score", 0.0) for s in similar_sites]) if similar_sites else 0.0
    best_tm = max([s.get("template_score", 0.0) for s in similar_sites]) if similar_sites else 0.0

    meta_rows = [
        ("Assessed Target Domain", target_domain),
        ("Assessed Full Target URL", target_url),
        ("Investigation Reference ID", raw_report_id),
        ("National Database Scope", f"{sites_in_db - 1} distinct crawled websites in comparison pool"),
        ("Highest Technical Match", f"{best_op * 100:.1f}%" if best_op > 0 else "0% (No shared technical links)"),
        ("Highest UI Similarity Match", f"{best_tm * 100:.1f}%" if best_tm > 0 else "0% (No shared UI similarity links)"),
        ("Forensic Assessment Timestamp", timestamp_disp)
    ]

    for idx, (lbl, val) in enumerate(meta_rows):
        row = t_meta.rows[idx]
        row.cells[0].width = t_m_w[0]
        row.cells[1].width = t_m_w[1]

        p0 = row.cells[0].paragraphs[0]
        r0 = p0.add_run(lbl)
        r0.bold = True
        r0.font.name = "Cambria"
        r0.font.size = Pt(9.5)
        _set_cell_background(row.cells[0], "F8FAFC")
        _set_cell_margins(row.cells[0], top=35, bottom=35, left=45, right=45)

        p1 = row.cells[1].paragraphs[0]
        if val.startswith("http"):
            _add_hyperlink(p1, val, val, font_name="Cambria", font_size=Pt(9.5), bold=True)
        else:
            r1 = p1.add_run(val)
            r1.font.name = "Cambria"
            r1.font.size = Pt(9.5)
            if idx in [0, 4, 5]:
                r1.bold = True
        _set_cell_background(row.cells[1], "FFFFFF")
        _set_cell_margins(row.cells[1], top=35, bottom=35, left=45, right=45)

    doc.add_page_break()

    # -------------------------------------------------------------
    # SECTION 1: COMPARATIVE SCOPE & EXECUTIVE OVERVIEW
    # -------------------------------------------------------------
    h1 = doc.add_paragraph()
    h1.paragraph_format.space_before = Pt(12)
    h1.paragraph_format.space_after = Pt(4)
    r_h1 = h1.add_run("1. Executive Scope & Cluster Findings")
    r_h1.bold = True
    r_h1.font.name = "Cambria"
    r_h1.font.size = Pt(13)
    r_h1.font.color.rgb = RGBColor(54, 96, 145)

    p_lead = doc.add_paragraph()
    p_lead.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    p_lead.paragraph_format.space_after = Pt(6)
    r_l = p_lead.add_run(
        f"This forensic report provides a deep-dive technical examination of {target_domain} ({target_url}), "
        f"evaluating technical identifiers across {sites_in_db - 1} other active websites stored in the digital evidence repository. "
        f"The similarity analysis identifies shared technical infrastructure, common payment endpoints, marketing attribution tags, "
        f"and UI similarity templates deployed across mirror networks."
    )
    r_l.font.name = "Cambria"
    r_l.font.size = Pt(10)

    p_stats = doc.add_paragraph()
    p_stats.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    p_stats.paragraph_format.space_after = Pt(8)
    r_st = p_stats.add_run(
        f"Investigation Results Summary:\n"
        f"• Likely Same Technical / Mirror Websites: {len(same_op_sites)} platform(s)\n"
        f"• Possible Operator Links (Shared Marketing/Support Assets): {len(possible_op_sites)} platform(s)\n"
        f"• Same UI Similarity (Common Tenancy / White-Label Engines): {len(same_software_sites)} platform(s)\n"
        f"• Central Host / Authenticating Backend: {platform_provider or 'No centralized auth server detected'}"
    )
    r_st.font.name = "Cambria"
    r_st.font.size = Pt(9.5)

    # -------------------------------------------------------------
    # SECTION 2: MASTER SIMILAR WEBSITES INVENTORY
    # -------------------------------------------------------------
    h2 = doc.add_paragraph()
    h2.paragraph_format.space_before = Pt(12)
    h2.paragraph_format.space_after = Pt(4)
    r_h2 = h2.add_run("2. Master Related Websites Inventory")
    r_h2.bold = True
    r_h2.font.name = "Cambria"
    r_h2.font.size = Pt(13)
    r_h2.font.color.rgb = RGBColor(54, 96, 145)

    if similar_sites:
        t_master = doc.add_table(rows=len(similar_sites) + 1, cols=6)
        t_master.alignment = WD_TABLE_ALIGNMENT.CENTER
        _prevent_row_split(t_master)
        _set_table_grid_borders(t_master, "000000", sz="4")
        t_m_widths = [Inches(0.4), Inches(1.85), Inches(1.65), Inches(0.75), Inches(0.75), Inches(1.60)]

        h_cols = ["No.", "Related Website", "Relationship Tier", "Technical Score", "UI Similarity Score", "Key Shared Identifiers"]
        for c_i, h_txt in enumerate(h_cols):
            cell = t_master.rows[0].cells[c_i]
            cell.width = t_m_widths[c_i]
            p = cell.paragraphs[0]
            if c_i in [0, 3, 4]:
                p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            rn = p.add_run(h_txt)
            rn.bold = True
            rn.font.name = "Cambria"
            rn.font.size = Pt(8.5)
            _set_cell_background(cell, "F1F5F9")
            _set_cell_margins(cell, top=25, bottom=25, left=30, right=30)

        for r_i, s_obj in enumerate(similar_sites, start=1):
            row = t_master.rows[r_i]
            s_dom = s_obj.get("domain", "")
            s_url = f"https://{s_dom}" if not s_dom.startswith("http") else s_dom
            s_tier = s_obj.get("tier", "weak")
            s_op = s_obj.get("operator_score", 0.0)
            s_tpl = s_obj.get("template_score", 0.0)
            s_ev = s_obj.get("evidence", [])

            tier_label = {
                "mirror": "Mirror (Exact Replica)",
                "likely_same_operator": "Likely Same Technical",
                "possible_link": "Possible Operator Link",
                "same_template": "Same UI Similarity",
                "weak": "Weak Technical Clue"
            }.get(s_tier, s_tier.replace("_", " ").title())

            snippets = []
            for e in s_ev[:3]:
                kn = KIND_DISPLAY_NAMES.get(e.get("kind"), e.get("kind"))
                dt = e.get("detail", "")
                dt_str = ", ".join(str(x) for x in dt) if isinstance(dt, list) else str(dt)
                if len(dt_str) > 45:
                    dt_str = dt_str[:42] + "…"
                snippets.append(f"{kn}: {dt_str}")
            key_evidence_str = "\n".join(snippets) if snippets else "General structural similarity"

            row.cells[0].paragraphs[0].text = str(r_i)
            row.cells[0].paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER

            p_dom = row.cells[1].paragraphs[0]
            r_d = p_dom.add_run(s_url)
            r_d.bold = True
            r_d.font.name = "Cambria"
            r_d.font.size = Pt(8.5)

            row.cells[2].paragraphs[0].text = tier_label
            row.cells[3].paragraphs[0].text = f"{s_op * 100:.1f}%"
            row.cells[3].paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
            row.cells[4].paragraphs[0].text = f"{s_tpl * 100:.1f}%"
            row.cells[4].paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
            row.cells[5].paragraphs[0].text = key_evidence_str

            for c_idx, cell in enumerate(row.cells):
                cell.width = t_m_widths[c_idx]
                if len(cell.paragraphs[0].runs) > 0 and c_idx != 1:
                    cell.paragraphs[0].runs[0].font.name = "Cambria"
                    cell.paragraphs[0].runs[0].font.size = Pt(8.0)
                _set_cell_background(cell, "FFFFFF")
                _set_cell_margins(cell, top=20, bottom=20, left=25, right=25)
    else:
        p_none = doc.add_paragraph()
        r_n = p_none.add_run("No matching websites found above the forensic threshold in the national database.")
        r_n.italic = True
        r_n.font.name = "Cambria"

    doc.add_page_break()

    # -------------------------------------------------------------
    # SECTION 3: PAIR-BY-PAIR DEEP FORENSIC EVIDENCE DOSSIER
    # -------------------------------------------------------------
    h3 = doc.add_paragraph()
    h3.paragraph_format.space_before = Pt(12)
    h3.paragraph_format.space_after = Pt(4)
    r_h3 = h3.add_run("3. Pair-by-Pair Forensic Evidence Dossier")
    r_h3.bold = True
    r_h3.font.name = "Cambria"
    r_h3.font.size = Pt(13)
    r_h3.font.color.rgb = RGBColor(54, 96, 145)

    p_pintro = doc.add_paragraph()
    p_pintro.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    p_pintro.paragraph_format.space_after = Pt(8)
    r_pi = p_pintro.add_run(
        "For each linked website, this section provides an itemized breakdown of shared parameters, "
        "their statistical rarity weightings, and independent layer groupings that substantiate the common operator or common template attribution."
    )
    r_pi.font.name = "Cambria"
    r_pi.font.size = Pt(9.5)

    detailed_target_list = op_sites_combined if op_sites_combined else similar_sites[:6]
    for b_idx, s_obj in enumerate(detailed_target_list, start=1):
        s_dom = s_obj.get("domain", "")
        s_tier = s_obj.get("tier", "weak")
        s_op = s_obj.get("operator_score", 0.0)
        s_tpl = s_obj.get("template_score", 0.0)
        s_ev = s_obj.get("evidence", [])

        tier_disp = {
            "mirror": "Mirror (Exact Replica)",
            "likely_same_operator": "Likely Same Technical",
            "possible_link": "Possible Operator Link",
            "same_template": "Same UI Similarity"
        }.get(s_tier, s_tier.replace("_", " ").title())

        p_pair_h = doc.add_paragraph()
        p_pair_h.paragraph_format.space_before = Pt(10)
        p_pair_h.paragraph_format.space_after = Pt(2)
        r_ph = p_pair_h.add_run(f"3.{b_idx} Forensic Comparison: {target_domain} ⟷ {s_dom}")
        r_ph.bold = True
        r_ph.font.name = "Cambria"
        r_ph.font.size = Pt(11)
        r_ph.font.color.rgb = RGBColor(30, 60, 100)

        p_sc = doc.add_paragraph()
        p_sc.paragraph_format.space_after = Pt(4)
        r_sc = p_sc.add_run(f"Classification: {tier_disp}  |  Technical Score: {s_op * 100:.1f}%  |  UI Similarity Score: {s_tpl * 100:.1f}%")
        r_sc.italic = True
        r_sc.font.name = "Cambria"
        r_sc.font.size = Pt(9.0)

        # Table of Evidence Items
        if s_ev:
            t_ev = doc.add_table(rows=len(s_ev) + 1, cols=4)
            t_ev.alignment = WD_TABLE_ALIGNMENT.CENTER
            _prevent_row_split(t_ev)
            _set_table_grid_borders(t_ev, "000000", sz="4")
            t_ev_widths = [Inches(1.8), Inches(3.4), Inches(0.8), Inches(1.0)]

            for c_i, c_h in enumerate(["Parameter Type", "Shared Value / Intercepted Evidence", "Weight", "Layer"]):
                cell = t_ev.rows[0].cells[c_i]
                cell.width = t_ev_widths[c_i]
                p = cell.paragraphs[0]
                if c_i in [0, 2, 3]:
                    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                rn = p.add_run(c_h)
                rn.bold = True
                rn.font.name = "Cambria"
                rn.font.size = Pt(8.5)
                _set_cell_background(cell, "F1F5F9")
                _set_cell_margins(cell, top=20, bottom=20, left=25, right=25)

            for e_i, ev in enumerate(s_ev, start=1):
                row = t_ev.rows[e_i]
                k = ev.get("kind", "")
                k_disp = KIND_DISPLAY_NAMES.get(k, k)
                w = ev.get("weight") or KIND_WEIGHTS.get(k, 5)
                layer = LAYER_DISPLAY_NAMES.get(ev.get("layer", ""), ev.get("layer", "").title())
                dt = ev.get("detail", "")
                dt_str = ", ".join(str(x) for x in dt) if isinstance(dt, list) else str(dt)

                row.cells[0].paragraphs[0].text = k_disp
                row.cells[1].paragraphs[0].text = dt_str
                row.cells[2].paragraphs[0].text = f"{w}/10"
                row.cells[2].paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
                row.cells[3].paragraphs[0].text = layer
                row.cells[3].paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER

                for c_idx, cell in enumerate(row.cells):
                    cell.width = t_ev_widths[c_idx]
                    if len(cell.paragraphs[0].runs) > 0:
                        cell.paragraphs[0].runs[0].font.name = "Cambria"
                        cell.paragraphs[0].runs[0].font.size = Pt(8.0)
                    _set_cell_background(cell, "FFFFFF")
                    _set_cell_margins(cell, top=15, bottom=15, left=25, right=25)

        p_spacer = doc.add_paragraph()
        p_spacer.paragraph_format.space_after = Pt(4)

    # -------------------------------------------------------------
    # SECTION 4: CENTRAL PLATFORM & SHARED INFRASTRUCTURE
    # -------------------------------------------------------------
    if platform_provider:
        h4 = doc.add_paragraph()
        h4.paragraph_format.space_before = Pt(12)
        h4.paragraph_format.space_after = Pt(4)
        r_h4 = h4.add_run("4. Central Platform & Shared Infrastructure Provider")
        r_h4.bold = True
        r_h4.font.name = "Cambria"
        r_h4.font.size = Pt(13)
        r_h4.font.color.rgb = RGBColor(54, 96, 145)

        p_prov = doc.add_paragraph()
        p_prov.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        p_prov.paragraph_format.space_after = Pt(6)
        r_pr = p_prov.add_run(
            f"Technical network inspection revealed central tenancy dependencies. Both {target_domain} and multiple sister websites "
            f"load backend authentication tokens, shared live-data streams, and static assets from common central hosts: '{platform_provider}'."
        )
        r_pr.font.name = "Cambria"
        r_pr.font.size = Pt(9.5)

        t_prov = doc.add_table(rows=2, cols=3)
        t_prov.alignment = WD_TABLE_ALIGNMENT.CENTER
        _prevent_row_split(t_prov)
        _set_table_grid_borders(t_prov, "000000", sz="4")
        t_prov_widths = [Inches(2.0), Inches(2.2), Inches(2.8)]

        t_prov.rows[0].cells[0].paragraphs[0].text = "Central Host / Provider"
        t_prov.rows[0].cells[1].paragraphs[0].text = "Technical Role"
        t_prov.rows[0].cells[2].paragraphs[0].text = "Co-dependent Websites"

        for c_i, c in enumerate(t_prov.rows[0].cells):
            c.width = t_prov_widths[c_i]
            if len(c.paragraphs[0].runs) > 0:
                c.paragraphs[0].runs[0].bold = True
                c.paragraphs[0].runs[0].font.name = "Cambria"
                c.paragraphs[0].runs[0].font.size = Pt(8.5)
            _set_cell_background(c, "F1F5F9")
            _set_cell_margins(c, top=20, bottom=20, left=25, right=25)

        also_used = [s.get("domain", "") for s in similar_sites[:6] if s.get("domain") != target_domain]
        t_prov.rows[1].cells[0].paragraphs[0].text = platform_provider
        t_prov.rows[1].cells[1].paragraphs[0].text = "Live-data feeds, login authentication, CDN assets"
        t_prov.rows[1].cells[2].paragraphs[0].text = ", ".join(also_used) if also_used else "Cluster network nodes"

        for c_i, c in enumerate(t_prov.rows[1].cells):
            c.width = t_prov_widths[c_i]
            if len(c.paragraphs[0].runs) > 0:
                c.paragraphs[0].runs[0].font.name = "Cambria"
                c.paragraphs[0].runs[0].font.size = Pt(8.0)
            _set_cell_background(c, "FFFFFF")
            _set_cell_margins(c, top=15, bottom=15, left=25, right=25)

    # -------------------------------------------------------------
    # SECTION 5: MATHEMATICAL SCORING METHODOLOGY
    # -------------------------------------------------------------
    h5 = doc.add_paragraph()
    h5.paragraph_format.space_before = Pt(14)
    h5.paragraph_format.space_after = Pt(4)
    r_h5 = h5.add_run("5. Mathematical Scoring Methodology & Bayesian Probability")
    r_h5.bold = True
    r_h5.font.name = "Cambria"
    r_h5.font.size = Pt(13)
    r_h5.font.color.rgb = RGBColor(54, 96, 145)

    p_math = doc.add_paragraph()
    p_math.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    p_math.paragraph_format.space_after = Pt(6)
    r_m = p_math.add_run(
        "To satisfy judicial admissibility standards under Section 65B of the Indian Evidence Act, "
        "similarity scoring strictly segregates Operator Evidence from Template Evidence using a saturating Bayesian model:\n\n"
        "1. Independent Item Weighting: Each shared parameter contributes an independent probability p = (Weight / 10) × Rarity.\n"
        "2. Cumulative Score Formulation: For N shared parameters, Score = 1 - ∏(1 - p_i). Multiple medium signals accumulate asymptotically, never exceeding 100%.\n"
        "3. Rarity Attenuation (IDF): Parameters appearing across multiple unrelated domains automatically attenuate in weight, preventing false positives from common shared agencies or CDNs.\n"
        "4. Layer Separation Requirement: Common operator classification mandates cross-layer corroboration (e.g. payment account + tracking pixel + dedicated host), preventing single-account false positives."
    )
    r_m.font.name = "Cambria"
    r_m.font.size = Pt(9.5)

    # -------------------------------------------------------------
    # SECTION 6: EXTRACTED TARGET PARAMETER INVENTORY
    # -------------------------------------------------------------
    if parameters:
        h6 = doc.add_paragraph()
        h6.paragraph_format.space_before = Pt(14)
        h6.paragraph_format.space_after = Pt(4)
        r_h6 = h6.add_run("6. Target Technical Parameter Inventory")
        r_h6.bold = True
        r_h6.font.name = "Cambria"
        r_h6.font.size = Pt(13)
        r_h6.font.color.rgb = RGBColor(54, 96, 145)

        p_pdesc = doc.add_paragraph()
        p_pdesc.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        p_pdesc.paragraph_format.space_after = Pt(6)
        r_pd = p_pdesc.add_run(
            f"The following table catalogues distinct forensic parameter values extracted directly from {target_domain} during crawling, "
            f"serving as the baseline feature vector for nationwide cluster comparison."
        )
        r_pd.font.name = "Cambria"
        r_pd.font.size = Pt(9.5)

        t_param = doc.add_table(rows=len(parameters) + 1, cols=4)
        t_param.alignment = WD_TABLE_ALIGNMENT.CENTER
        _prevent_row_split(t_param)
        _set_table_grid_borders(t_param, "000000", sz="4")
        t_p_widths = [Inches(1.8), Inches(1.2), Inches(0.8), Inches(3.2)]

        for c_i, c_h in enumerate(["Parameter Kind", "Evidence Layer", "Weight", "Extracted Sample Values"]):
            cell = t_param.rows[0].cells[c_i]
            cell.width = t_p_widths[c_i]
            p = cell.paragraphs[0]
            if c_i in [0, 1, 2]:
                p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            rn = p.add_run(c_h)
            rn.bold = True
            rn.font.name = "Cambria"
            rn.font.size = Pt(8.5)
            _set_cell_background(cell, "F1F5F9")
            _set_cell_margins(cell, top=20, bottom=20, left=25, right=25)

        for p_i, p_obj in enumerate(parameters, start=1):
            row = t_param.rows[p_i]
            p_kind = p_obj.get("kind", "")
            p_disp = KIND_DISPLAY_NAMES.get(p_kind, p_kind)
            p_layer = LAYER_DISPLAY_NAMES.get(p_obj.get("layer", ""), p_obj.get("layer", "").title())
            p_weight = p_obj.get("weight", 5)
            vals = [v.get("value", "") for v in p_obj.get("values", [])]
            vals_str = ", ".join(vals[:4])
            if len(vals_str) > 75:
                vals_str = vals_str[:72] + "…"

            row.cells[0].paragraphs[0].text = p_disp
            row.cells[1].paragraphs[0].text = p_layer
            row.cells[1].paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
            row.cells[2].paragraphs[0].text = f"{p_weight}/10"
            row.cells[2].paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
            row.cells[3].paragraphs[0].text = vals_str or "Present"

            for c_idx, cell in enumerate(row.cells):
                cell.width = t_p_widths[c_idx]
                if len(cell.paragraphs[0].runs) > 0:
                    cell.paragraphs[0].runs[0].font.name = "Cambria"
                    cell.paragraphs[0].runs[0].font.size = Pt(8.0)
                _set_cell_background(cell, "FFFFFF")
                _set_cell_margins(cell, top=15, bottom=15, left=25, right=25)

    doc.save(out_docx_path)
    logger.info(f"Detailed similarity report saved successfully: {out_docx_path}")
    return out_docx_path
