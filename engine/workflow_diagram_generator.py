#!/usr/bin/env python3
"""
engine/workflow_diagram_generator.py

Generates professional technical architecture and user journey workflow diagrams
matching the official MeitY / C-DAC Hyderabad 'Deeper Analysis' standard
(as mandated in Section 5.4 & ANN-07 of Mandatory Requirement for TA - CDAC Hyderabad).

Features:
  - Truly adaptive multi-pillar canvas rendering (supports 1, 2, 3, or 4 columns).
  - Dynamically renders target-specific architectures:
      * Betting Exchanges (In-play Back/Lay markets, Indian live casino, Master Agent credit).
      * Satta / Matka Bazaar portals (2-pillar Satta charts + Online Khaiwal WhatsApp desk).
      * Mobile APK platforms (APK download & installation root + Fantasy squad + Real-money casual).
      * Multi-vertical Casino & Sportsbook portals.
  - Generates 300 DPI high-definition PNG and native editable Draw.io (.drawio) XML.
"""

import os
import html
from typing import List, Dict, Any, Optional
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch


def generate_workflow_diagram(
    domain: str = "pari-betting.com",
    url: str = "https://pari-betting.com/",
    app_type: str = "Online Money Game / Wagering Service",
    archetype_label: str = "Technical Architecture & User Journey",
    root_nodes: Optional[List[Dict[str, Any]]] = None,
    pillars: Optional[List[Dict[str, Any]]] = None,
    # Fallback legacy parameters for backwards compatibility
    detected_games: Optional[list] = None,
    sports_categories: Optional[list] = None,
    payment_methods: Optional[list] = None,
    merchant_details: Optional[str] = None,
    deposit_limits: Optional[str] = None,
    output_path: str = "outputs/workflow_diagram_sample.png"
) -> str:
    """
    Renders a 300 DPI high-definition workflow diagram customized to the target website structure.
    """
    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    
    clean_domain = domain.replace("https://", "").replace("http://", "").split("/")[0].strip()
    if not clean_domain:
        clean_domain = domain

    # Build default root nodes if not provided
    if not root_nodes:
        root_nodes = [
            {"text": f"Run URL -\n{clean_domain} to open the Web App", "bold": True, "terminal": True, "h": 5.0, "w": 48},
            {"text": "User is on Home\nPage", "h": 4.5, "w": 28},
            {"text": "Tap on 'Log In /\nRegistration'", "h": 4.5, "w": 28},
            {"text": "Game launch home\nscreen (Lobby)", "bold": True, "terminal": True, "h": 4.5, "w": 30}
        ]

    # Build default pillars if not provided
    if not pillars:
        d_games = detected_games or ["Aviator (Crash Game)", "JetX Multiplier", "Andar Bahar / Teen Patti", "Mega Wheel / 777 Slots"]
        d_sports = sports_categories or ["Cricket", "Football", "Tennis", "Basketball", "Esports", "Others"]
        d_pay = payment_methods or ["UPI", "Bank Transfer", "QR Payment", "Cryptocurrency"]
        dep_slab = deposit_limits or "₹300 - ₹50,000"

        pillars = [
            {
                "title": "Casino / Instant Games",
                "nodes": [
                    {"text": "Select Instant Game", "bold": False},
                    {"text": d_games[0] if len(d_games) > 0 else "Aviator", "bold": True},
                    {"text": d_games[1] if len(d_games) > 1 else "JetX", "bold": False},
                    {"text": d_games[2] if len(d_games) > 2 else "Andar Bahar Live", "bold": False},
                    {"text": d_games[3] if len(d_games) > 3 else "Mega Wheel / Slots", "bold": False},
                    {"text": "Play Game\n(Real Money Wager)", "bold": True, "terminal": True}
                ]
            },
            {
                "title": "Sports",
                "nodes": [
                    {"text": "Select Category", "bold": True, "bullets": d_sports[:6]},
                    {"text": "Select Tournament &\nMatch Event", "bold": False},
                    {"text": "Choose Betting Market\n(Match Odds / Fancy / Session)", "bold": False},
                    {"text": "Odds Displayed\nEnter Stake Amount\nClick 'Bet'", "bold": False},
                    {"text": "Place Bet", "bold": True},
                    {"text": "Bet Added to\n'My Bets'", "bold": True, "terminal": True}
                ]
            },
            {
                "title": "Wallet / Deposit",
                "nodes": [
                    {"text": "Tap Wallet Balance (₹0.00)\nTap Deposit", "bold": False},
                    {"text": f"Select Deposit Amount\n({dep_slab})", "bold": False},
                    {"text": "Choose Payment Method", "bold": True, "bullets": d_pay[:4]},
                    {"text": "Merchant UPI ID /\nQR Code Generated", "bold": True},
                    {"text": "Complete Payment\nvia Banking App", "bold": False},
                    {"text": "Submit 12-Digit UTR /\nRef Number", "bold": False},
                    {"text": "Wallet Balance Updated\n(Funds Available for Bets)", "bold": True, "terminal": True}
                ]
            }
        ]

    num_pillars = len(pillars)

    # 10 x 13.5 inch canvas (matches standard 3:4 / letter publication proportion)
    fig, ax = plt.subplots(figsize=(10, 13.5), dpi=300)
    ax.set_xlim(0, 100)
    ax.set_ylim(0, 135)
    ax.axis("off")

    # Official C-DAC / MeitY Evidentiary Mint Palette
    BOX_FACE = "#F2F9F3"
    BOX_EDGE = "#48A366"
    BOX_EDGE_ACCENT = "#2D6A4F"
    ARROW_COLOR = "#D9534F"
    TEXT_COLOR = "#1B4332"
    TEXT_MUTED = "#333333"

    def draw_box(x, y, w, h, text, fontsize=8.8, bold=False, facecolor=BOX_FACE, edgecolor=BOX_EDGE, bullet_items=None):
        rect = FancyBboxPatch(
            (x - w / 2, y - h / 2), w, h,
            boxstyle="round,pad=0.8,rounding_size=1.2",
            facecolor=facecolor, edgecolor=edgecolor,
            linewidth=1.2, zorder=3
        )
        ax.add_patch(rect)
        
        if bullet_items:
            title_lines = text.strip().split("\n")
            num_t_lines = len(title_lines)
            ax.text(x, y + h / 2 - 1.8, text, ha="center", va="top", fontsize=fontsize, weight="bold", color=TEXT_COLOR, zorder=4, multialignment="center")
            bullet_y = (y + h / 2) - (num_t_lines * 2.2 + 2.0)
            for item in bullet_items:
                ax.text(x - w / 2 + 2.0, bullet_y, f"• {item}", ha="left", va="center", fontsize=fontsize - 0.7, color=TEXT_MUTED, zorder=4)
                bullet_y -= 2.1
        else:
            weight = "bold" if bold else "normal"
            ax.text(x, y, text, ha="center", va="center", fontsize=fontsize, weight=weight, color=TEXT_COLOR, zorder=4, multialignment="center")

    def draw_arrow(x1, y1, x2, y2, color=ARROW_COLOR):
        ax.annotate(
            "", xy=(x2, y2), xytext=(x1, y1),
            arrowprops=dict(
                arrowstyle="-|>", color=color, lw=1.3,
                mutation_scale=12, shrinkA=2, shrinkB=2
            ),
            zorder=2
        )

    # ==========================================
    # 1. TOP HEADER & ROOT VERTICAL SEQUENCE
    # ==========================================
    # Title Banner
    ax.text(50, 134.2, "TECHNICAL ARCHITECTURE & USER JOURNEY FLOWCHART", ha="center", va="center", fontsize=11, weight="bold", color="#1E293B")
    ax.text(50, 132.3, f"Target: {clean_domain} | Architecture: {archetype_label}", ha="center", va="center", fontsize=8.5, color="#64748B")

    # Render Root Nodes
    root_y_starts = [127.5, 119.5, 111.5, 103.5]
    prev_bottom = None

    for idx, rnode in enumerate(root_nodes):
        rw = rnode.get("w", 38 if idx > 0 else 48)
        rh = rnode.get("h", 4.5)
        ry = root_y_starts[idx] if idx < len(root_y_starts) else (prev_bottom - 4.0 - rh / 2)
        rtext = rnode.get("text", "")
        rbold = rnode.get("bold", False)
        rterm = rnode.get("terminal", False)
        edge = BOX_EDGE_ACCENT if rterm else BOX_EDGE

        if prev_bottom is not None:
            draw_arrow(50, prev_bottom, 50, ry + rh / 2)

        draw_box(50, ry, rw, rh, rtext, fontsize=9.2, bold=rbold or rterm, edgecolor=edge)
        prev_bottom = ry - rh / 2

    # Horizontal Branching Bar below root sequence
    branch_y = prev_bottom - 3.5

    # Compute column positions based on number of pillars
    if num_pillars == 1:
        col_xs = [50]
        col_w = 46
    elif num_pillars == 2:
        col_xs = [28, 72]
        col_w = 38
    elif num_pillars == 3:
        col_xs = [19, 50, 81]
        col_w = 26
    elif num_pillars == 4:
        col_xs = [14, 38, 62, 86]
        col_w = 21
    else:
        # Fallback spacing for arbitrary pillar counts
        spacing = 90.0 / num_pillars
        col_xs = [5.0 + spacing * (i + 0.5) for i in range(num_pillars)]
        col_w = min(26, int(spacing * 0.85))

    # Draw branching lines
    if num_pillars > 1:
        ax.plot([col_xs[0], col_xs[-1]], [branch_y, branch_y], color=ARROW_COLOR, lw=1.3, zorder=2)
        ax.plot([50, 50], [prev_bottom, branch_y], color=ARROW_COLOR, lw=1.3, zorder=2)
        for cx in col_xs:
            draw_arrow(cx, branch_y, cx, branch_y - 3.2)
    else:
        draw_arrow(50, prev_bottom, 50, branch_y - 3.2)

    # ==========================================
    # 2. ADAPTIVE PILLARS RENDERING
    # ==========================================
    header_top = branch_y - 3.2

    for p_idx, pillar in enumerate(pillars):
        cx = col_xs[p_idx]
        p_title = pillar.get("title", f"Pillar {p_idx + 1}")
        
        # Pillar Header Box with clean wrapping
        header_text = p_title
        if num_pillars >= 3 and len(p_title) > 22 and "\n" not in p_title:
            import textwrap
            header_text = "\n".join(textwrap.wrap(p_title, width=20))
        elif num_pillars == 2 and len(p_title) > 30 and "\n" not in p_title:
            import textwrap
            header_text = "\n".join(textwrap.wrap(p_title, width=28))

        header_lines = header_text.count("\n") + 1
        header_h = 4.2 + (header_lines - 1) * 1.8
        header_y = header_top - header_h / 2
        draw_box(cx, header_y, col_w, header_h, header_text, fontsize=8.6 if num_pillars >= 3 else 9.0, bold=True, edgecolor=BOX_EDGE_ACCENT)
        col_bottom = header_y - header_h / 2

        # Nodes inside pillar
        nodes = pillar.get("nodes", [])
        
        # First calculate total raw height needed to auto-scale spacing if dense
        raw_heights = []
        for node in nodes:
            bullets = node.get("bullets")
            text = node.get("text", "").strip()
            num_lines = text.count("\n") + 1
            if bullets:
                nh = (num_lines * 2.2 + 2.0) + len(bullets) * 2.1 + 1.8
            elif num_lines >= 3:
                nh = 6.2
            elif num_lines == 2:
                nh = 5.2
            else:
                nh = 4.2
            raw_heights.append(nh)

        total_content_height = sum(raw_heights)
        available_height = max(10, col_bottom - 8.0)
        gap = 4.0
        if total_content_height + len(nodes) * gap > available_height:
            # Slightly compress gap so diagram fits on canvas without clipping
            gap = max(2.4, (available_height - total_content_height) / max(1, len(nodes)))

        for n_idx, node in enumerate(nodes):
            bullets = node.get("bullets")
            text = node.get("text", "")
            bold = node.get("bold", False)
            term = node.get("terminal", False)
            nh = raw_heights[n_idx]

            ny = col_bottom - gap - nh / 2
            draw_arrow(cx, col_bottom, cx, ny + nh / 2)
            edge = BOX_EDGE_ACCENT if term else BOX_EDGE
            draw_box(cx, ny, col_w, nh, text, fontsize=8.4 if num_pillars >= 3 else 8.7, bold=bold or term, edgecolor=edge, bullet_items=bullets)
            col_bottom = ny - nh / 2

    plt.tight_layout()
    plt.savefig(output_path, dpi=300, bbox_inches="tight", facecolor="white")
    plt.close()
    print(f"[SUCCESS] Workflow diagram generated: {output_path}")

    # Generate matching editable Draw.io XML
    drawio_path = os.path.splitext(output_path)[0] + ".drawio"
    try:
        generate_drawio_xml(
            domain=clean_domain,
            archetype_label=archetype_label,
            root_nodes=root_nodes,
            pillars=pillars,
            output_path=drawio_path
        )
    except Exception as e_drawio:
        print(f"[WARNING] Could not export .drawio XML: {e_drawio}")

    return output_path


def generate_drawio_xml(
    domain: str,
    archetype_label: str = "Technical Architecture",
    root_nodes: Optional[List[Dict[str, Any]]] = None,
    pillars: Optional[List[Dict[str, Any]]] = None,
    output_path: str = "outputs/workflow_diagram.drawio",
    # Legacy arguments
    detected_games: Optional[list] = None,
    sports_categories: Optional[list] = None,
    payment_methods: Optional[list] = None,
    deposit_limits: Optional[str] = None
) -> str:
    """
    Exports a native, editable Draw.io XML graph matching the exact generated flowchart architecture.
    Analysts can open this in diagrams.net / VS Code draw.io extension.
    """
    BOX_STYLE = "rounded=1;whiteSpace=wrap;html=1;fillColor=%23F2F9F3;strokeColor=%2348A366;strokeWidth=1.5;fontColor=%231B4332;fontSize=11;"
    HEADER_STYLE = "rounded=1;whiteSpace=wrap;html=1;fillColor=%23E8F5E9;strokeColor=%232D6A4F;strokeWidth=2;fontColor=%231B4332;fontStyle=1;fontSize=12;"
    EDGE_STYLE = "edgeStyle=orthogonalEdgeStyle;rounded=0;orthogonalLoop=1;jettySize=auto;html=1;strokeColor=%23D9534F;strokeWidth=2;"

    def cell_xml(cell_id, val, x, y, w, h, style=BOX_STYLE):
        escaped_val = html.escape(val).replace("\n", "&lt;br&gt;")
        return f'<mxCell id="{cell_id}" value="{escaped_val}" style="{style}" vertex="1" parent="1"><mxGeometry x="{int(x)}" y="{int(y)}" width="{int(w)}" height="{int(h)}" as="geometry"/></mxCell>'

    def edge_xml(edge_id, src_id, tgt_id, style=EDGE_STYLE):
        return f'<mxCell id="{edge_id}" edge="1" parent="1" source="{src_id}" target="{tgt_id}" style="{style}"><mxGeometry relative="1" as="geometry"/></mxCell>'

    if not root_nodes:
        root_nodes = [
            {"text": f"Run URL -\n{domain} to open the Web App", "bold": True, "terminal": True},
            {"text": "User is on Home Page"},
            {"text": "Tap on 'Log In / Registration'"},
            {"text": "Game launch home screen (Lobby)", "bold": True, "terminal": True}
        ]

    cells = []
    # Title Label
    title_text = f"TECHNICAL ARCHITECTURE &amp; USER JOURNEY FLOWCHART&lt;br&gt;&lt;span style=&quot;font-size:10px;color:#64748B;&quot;&gt;Target: {domain} | {archetype_label}&lt;/span&gt;"
    cells.append(f'<mxCell id="title_banner" value="{title_text}" style="text;html=1;align=center;verticalAlign=middle;resizable=0;points=[];autosize=1;strokeColor=none;fillColor=none;fontStyle=1;fontSize=13;fontColor=#1E293B;" vertex="1" parent="1"><mxGeometry x="300" y="10" width="500" height="30" as="geometry"/></mxCell>')

    # 1. Root Vertical Trunk
    center_x = 550
    curr_y = 60
    prev_root_id = None

    for r_idx, rnode in enumerate(root_nodes):
        r_id = f"root_{r_idx + 1}"
        r_text = rnode.get("text", "")
        rw = 260 if r_idx == 0 else 220
        rh = 48
        r_style = HEADER_STYLE if (rnode.get("bold") or rnode.get("terminal")) else BOX_STYLE
        cells.append(cell_xml(r_id, r_text, center_x - rw // 2, curr_y, rw, rh, r_style))
        
        if prev_root_id:
            cells.append(edge_xml(f"e_{prev_root_id}_{r_id}", prev_root_id, r_id))
        prev_root_id = r_id
        curr_y += rh + 30

    last_root_id = prev_root_id

    # 2. Pillars
    if not pillars:
        pillars = [
            {"title": "Vertical 1", "nodes": [{"text": "Action 1"}]},
            {"title": "Vertical 2", "nodes": [{"text": "Action 2"}]}
        ]

    num_pillars = len(pillars)
    pillar_w = 230
    gap_x = 40
    total_w = num_pillars * pillar_w + (num_pillars - 1) * gap_x
    start_x = center_x - total_w // 2

    pillar_head_y = curr_y + 20

    for p_idx, pillar in enumerate(pillars):
        px = start_x + p_idx * (pillar_w + gap_x)
        p_hdr_id = f"p_hdr_{p_idx + 1}"
        p_title = pillar.get("title", f"Pillar {p_idx + 1}")

        # Pillar Header
        cells.append(cell_xml(p_hdr_id, p_title, px, pillar_head_y, pillar_w, 48, HEADER_STYLE))
        if last_root_id:
            cells.append(edge_xml(f"e_root_{p_hdr_id}", last_root_id, p_hdr_id))

        node_y = pillar_head_y + 70
        prev_node_id = p_hdr_id

        for n_idx, node in enumerate(pillar.get("nodes", [])):
            n_id = f"p{p_idx + 1}_n{n_idx + 1}"
            bullets = node.get("bullets")
            text = node.get("text", "")
            
            if bullets:
                bullet_str = "<br>• " + "<br>• ".join([html.escape(b) for b in bullets])
                val = f"<b>{html.escape(text)}</b>{bullet_str}"
                nh = 45 + len(bullets) * 20
            else:
                val = html.escape(text).replace("\n", "<br>")
                nh = 46 if text.count("\n") <= 1 else 60

            n_style = HEADER_STYLE if (node.get("bold") or node.get("terminal")) else BOX_STYLE
            escaped_val = val.replace("\n", "<br>")
            cells.append(f'<mxCell id="{n_id}" value="{escaped_val}" style="{n_style}" vertex="1" parent="1"><mxGeometry x="{int(px)}" y="{int(node_y)}" width="{int(pillar_w)}" height="{int(nh)}" as="geometry"/></mxCell>')

            cells.append(edge_xml(f"e_{prev_node_id}_{n_id}", prev_node_id, n_id))
            prev_node_id = n_id
            node_y += nh + 25

    # Assemble complete mxfile XML
    cells_xml = "\n      ".join(cells)
    drawio_content = f"""<mxfile host="app.diagrams.net" modified="2026-10-30T14:30:00.000Z" agent="Mozilla/5.0" version="22.1.18" type="device">
  <diagram id="workflow_diagram_CDAC" name="Section 5.4 Architecture">
    <mxGraphModel dx="1200" dy="800" grid="1" gridSize="10" guides="1" tooltips="1" connect="1" arrows="1" fold="1" page="1" pageScale="1" pageWidth="1100" pageHeight="1600" math="0" shadow="0">
      <root>
        <mxCell id="0" />
        <mxCell id="1" parent="0" />
      {cells_xml}
      </root>
    </mxGraphModel>
  </diagram>
</mxfile>"""

    with open(output_path, "w", encoding="utf-8") as f:
        f.write(drawio_content)
    print(f"[SUCCESS] Draw.io XML generated: {output_path}")

    return output_path
