#!/usr/bin/env python3
"""
engine/workflow_diagram_generator.py

Generates professional technical architecture and user journey workflow diagrams
matching the official MeitY / C-DAC Hyderabad 'Deeper Analysis' standard
(as mandated in Section 5.4 & ANN-07 of Mandatory Requirement for TA - CDAC Hyderabad).

Features:
  - Truly adaptive multi-pillar canvas rendering (supports 1, 2, 3, 4, 5, or more columns).
  - Dynamic box sizing: Text and bullets auto-wrap and box heights/widths scale automatically,
    preventing any text from ever overflowing outside the box boundaries.
  - Dynamically renders target-specific architectures:
      * Betting Exchanges (In-play Back/Lay markets, Indian live casino, Master Agent credit).
      * Satta / Matka Bazaar portals (2-pillar Satta charts + Online Khaiwal WhatsApp desk).
      * Mobile APK platforms (APK download & installation root + Fantasy squad + Real-money casual).
      * Multi-vertical Casino & Sportsbook portals.
  - Generates 300 DPI high-definition PNG and native editable Draw.io (.drawio) XML.
"""

import os
import html
import textwrap
from typing import List, Dict, Any, Optional
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch


def wrap_text(text: str, max_chars: int) -> List[str]:
    """
    Wraps text while respecting existing user-specified line breaks,
    and wrapping any line that exceeds max_chars.
    """
    if not text:
        return [""]
    lines = []
    for paragraph in str(text).split("\n"):
        paragraph = paragraph.strip()
        if not paragraph:
            continue
        wrapped = textwrap.wrap(
            paragraph,
            width=max_chars,
            break_long_words=False,
            break_on_hyphens=True
        )
        if not wrapped:
            lines.append(paragraph)
        else:
            lines.extend(wrapped)
    return lines or [""]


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
    Boxes and canvas dimensions scale dynamically to fit all text and columns.
    """
    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    
    clean_domain = domain.replace("https://", "").replace("http://", "").split("/")[0].strip()
    if not clean_domain:
        clean_domain = domain

    is_yt = (
        "youtube" in clean_domain.lower()
        or "youtu.be" in clean_domain.lower()
        or "youtube" in str(url).lower()
        or "youtu.be" in str(url).lower()
        or "social media" in str(app_type).lower()
        or "influencer" in str(app_type).lower()
        or "influencer" in str(archetype_label).lower()
    )

    # Build default root nodes if not provided
    if not root_nodes:
        if is_yt:
            root_nodes = [
                {"text": f"Access YouTube Video / Short -\n{clean_domain}", "bold": True, "terminal": True},
                {"text": "Stream Promotional Video Content\n(Commercial Deal / Sponsorship Narrative)"},
                {"text": "Viewer Call-to-Action (CTA)\n(Pinned Comments, Bio & On-Screen Overlay)"},
                {"text": "Affiliate Traffic Infiltration\n& Audience Redirection Hub", "bold": True, "terminal": True}
            ]
        else:
            root_nodes = [
                {"text": f"Run URL -\n{clean_domain} to open the Web App", "bold": True, "terminal": True},
                {"text": "User is on Home\nPage"},
                {"text": "Tap on 'Log In /\nRegistration'"},
                {"text": "Game launch home\nscreen (Lobby)", "bold": True, "terminal": True}
            ]

    # Build default pillars if not provided
    if not pillars:
        if is_yt:
            pillars = [
                {
                    "title": "Pillar 1: Video Content & Telemetry",
                    "nodes": [
                        {"text": "Analyze Video Metadata & Reach", "bold": True, "bullets": ["Platform: YouTube Shorts / Video", f"Channel: {clean_domain}", "High Public Circulation", "Full Timeline Forensic Review"]},
                        {"text": "Frame-by-Frame OCR Forensics\n(Commercial Deals & Brand Attribution)", "bold": False},
                        {"text": "Audience Retention & Visual Hook\n(Celebrity Endorsement / Deal Narrative)", "bold": False},
                        {"text": "Visual Branding & Media Assets\n(3D Visuals, Captions & Overlays)", "bold": False},
                        {"text": "Community Engagement Monitoring\n(Viewer Reactions & Comment Feed)", "bold": True, "terminal": True}
                    ]
                },
                {
                    "title": "Pillar 2: Referral Funnel & Gateway",
                    "nodes": [
                        {"text": "Inspect Call-to-Action Channels", "bold": True, "bullets": ["Channel Bio & Pinned Comment Scan", "Bio-Linked Gateway / Linktree", "Private Telegram / WhatsApp Desk", "Promoter Tracking Code / UTM"]},
                        {"text": "URL Redirection & Cloak Detection\n(Unmasking Shorteners & Tracking Links)", "bold": False},
                        {"text": "Affiliate Referral Attribution\n(Promoter Unique Identifier / Promo Code)", "bold": True},
                        {"text": "Redirection to Private Enclave\n(Telegram Channel / VIP Group / APK)", "bold": False},
                        {"text": "Audience Conversion & Handoff\n(Routing Traffic to Target Operations)", "bold": True, "terminal": True}
                    ]
                },
                {
                    "title": "Pillar 3: Destination Platform & Cashier",
                    "nodes": [
                        {"text": "Target Landing / App Onboarding\n(Web Exchange / APK Download / Partner)", "bold": False},
                        {"text": "Account Creation & KYC Handoff\n(Mobile Number OTP / Direct ID Creation)", "bold": False},
                        {"text": "Financial Cashier & In-App Rails", "bold": True, "bullets": ["Instant UPI Rail (GPay / PhonePe)", "Merchant QR Code Generation", "P2P Intermediary Bank Mule Account", "Deposit Range: ₹300 - ₹50,000"]},
                        {"text": "Transaction Ledger & UTR Verification\n(Confirmation of Deposited Funds)", "bold": False},
                        {"text": "Promoter Commission Settlement\n(CPA Bounty / Revenue-Share Payout)", "bold": True, "terminal": True}
                    ]
                }
            ]
        elif detected_games or sports_categories or payment_methods:
            pillars = []
            if detected_games:
                pillars.append({
                    "title": "Casino / Instant Games",
                    "nodes": [
                        {"text": "Select Instant Game", "bold": False},
                        {"text": detected_games[0], "bold": True},
                        {"text": "Play Game\n(Real Money Wager)", "bold": True, "terminal": True}
                    ]
                })
            if sports_categories:
                pillars.append({
                    "title": "Sportsbook",
                    "nodes": [
                        {"text": "Select Category", "bold": True, "bullets": sports_categories[:4]},
                        {"text": "Odds Displayed & Stake Placed", "bold": False},
                        {"text": "Bet Added to 'My Bets'", "bold": True, "terminal": True}
                    ]
                })
            if payment_methods:
                pillars.append({
                    "title": "Cashier & Financial Rails",
                    "nodes": [
                        {"text": "Tap Wallet & Deposit", "bold": False},
                        {"text": f"Payment Rail: {payment_methods[0]}", "bold": True},
                        {"text": "Submit Reference / UTR Number", "bold": False},
                        {"text": "Wallet Balance Credited", "bold": True, "terminal": True}
                    ]
                })
        else:
            # ELIMINATE REPETITIVE COOKIE-CUTTER FALLBACK CHART:
            # When nothing is detected, do NOT invent fake Aviator/Cricket/UPI pillars!
            pillars = []

    num_pillars = len(pillars) if pillars else 0

    # Official C-DAC / MeitY Evidentiary Mint Palette
    BOX_FACE = "#F2F9F3"
    BOX_EDGE = "#48A366"
    BOX_EDGE_ACCENT = "#2D6A4F"
    ARROW_COLOR = "#D9534F"
    TEXT_COLOR = "#1B4332"
    TEXT_MUTED = "#333333"

    # ==========================================
    # 1. DYNAMIC HORIZONTAL GRID LAYOUT
    # ==========================================
    if num_pillars == 0:
        canvas_w = 90.0
        col_w = 40.0
        col_xs = []
    elif num_pillars == 1:
        canvas_w = 100.0
        col_w = 46.0
        col_xs = [50.0]
    elif num_pillars == 2:
        canvas_w = 100.0
        col_w = 38.0
        col_xs = [28.0, 72.0]
    elif num_pillars == 3:
        canvas_w = 100.0
        col_w = 26.0
        col_xs = [19.0, 50.0, 81.0]
    else:
        # 4 or more pillars: dynamically widen canvas so each column maintains ample width
        col_w = 24.0
        gap_x = 4.0
        side_margin = 6.0
        canvas_w = side_margin * 2.0 + num_pillars * col_w + (num_pillars - 1) * gap_x
        start_x = side_margin + col_w / 2.0
        col_xs = [start_x + i * (col_w + gap_x) for i in range(num_pillars)]

    center_x = canvas_w / 2.0

    # Dynamic typography sizing
    if col_w >= 36:
        f_node = 9.2
        f_hdr = 9.5
    elif col_w >= 25:
        f_node = 8.8
        f_hdr = 9.1
    elif col_w >= 20:
        f_node = 8.2
        f_hdr = 8.5
    else:
        f_node = 7.8
        f_hdr = 8.0

    f_bullets = max(6.8, f_node - 0.7)
    f_root = 9.0

    # Precise character capacity calculations
    chars_per_line = max(14, int((col_w - 2.4) / (f_node * 0.076)))
    chars_per_bullet = max(12, int((col_w - 4.2) / (f_bullets * 0.076)))
    chars_per_hdr = max(14, int((col_w - 2.4) / (f_hdr * 0.076)))
    chars_per_root = max(26, min(52, int(canvas_w * 0.42)))

    # Line height steps
    t_line_h = f_node * 0.22
    b_line_h = f_bullets * 0.22

    # ==========================================
    # 2. PRE-COMPUTE HEIGHTS & VERTICAL EXTENTS
    # ==========================================
    # Pre-process Pillars
    pillar_data = []
    max_pillar_h = 0.0

    for p_idx, pillar in enumerate(pillars):
        p_title = pillar.get("title", f"Pillar {p_idx + 1}")
        hdr_lines = wrap_text(p_title, chars_per_hdr)
        hdr_h = max(4.4, len(hdr_lines) * (f_hdr * 0.22) + 2.4)

        nodes_info = []
        p_h = hdr_h + 3.5

        for node in pillar.get("nodes", []):
            text = node.get("text", "")
            bullets = node.get("bullets")
            wrapped_lines = wrap_text(text, chars_per_line)
            wrapped_bullets = None

            if bullets:
                wrapped_bullets = []
                for b in bullets:
                    wrapped_bullets.append(wrap_text(b, chars_per_bullet))
                total_b_lines = sum(len(bl) for bl in wrapped_bullets)
                nh = max(
                    5.2,
                    len(wrapped_lines) * t_line_h + 1.6 +
                    total_b_lines * b_line_h + len(bullets) * 0.4 + 2.2
                )
            else:
                nh = max(4.2, len(wrapped_lines) * t_line_h + 2.4)

            nodes_info.append({
                "node": node,
                "wrapped_lines": wrapped_lines,
                "wrapped_bullets": wrapped_bullets,
                "h": nh
            })
            p_h += nh + 3.5

        pillar_data.append({
            "title": p_title,
            "hdr_lines": hdr_lines,
            "hdr_h": hdr_h,
            "nodes": nodes_info,
            "total_h": p_h
        })
        if p_h > max_pillar_h:
            max_pillar_h = p_h

    # Pre-process Root Nodes
    root_data = []
    total_root_h = 0.0

    for r_idx, rnode in enumerate(root_nodes):
        r_text = rnode.get("text", "")
        r_lines = wrap_text(r_text, chars_per_root)
        rh = max(4.5, len(r_lines) * (f_root * 0.22) + 2.4)
        max_line_len = max(len(l) for l in r_lines)
        rw = max(38.0, min(canvas_w - 20.0, max_line_len * (f_root * 0.075) + 6.5))

        root_data.append({
            "node": rnode,
            "lines": r_lines,
            "w": rw,
            "h": rh
        })
        total_root_h += rh + 3.5

    # Determine dynamic canvas height
    if num_pillars == 0:
        needed_canvas_h = 7.5 + total_root_h + 16.0
        canvas_h = max(55.0, needed_canvas_h)
        fig_w = max(8.5, canvas_w / 9.5)
        fig_h = max(7.0, canvas_h / 9.5)
    else:
        needed_canvas_h = 7.5 + total_root_h + 4.5 + max_pillar_h + 8.5
        canvas_h = max(135.0, needed_canvas_h)
        fig_w = max(10.0, canvas_w / 9.5)
        fig_h = max(13.5, canvas_h / 9.5)

    fig, ax = plt.subplots(figsize=(fig_w, fig_h), dpi=300)
    ax.set_xlim(0, canvas_w)
    ax.set_ylim(0, canvas_h)
    ax.axis("off")

    def draw_box(x, y, w, h, wrapped_lines, fontsize=8.5, bold=False, facecolor=BOX_FACE, edgecolor=BOX_EDGE, wrapped_bullets=None):
        rect = FancyBboxPatch(
            (x - w / 2, y - h / 2), w, h,
            boxstyle="round,pad=0.8,rounding_size=1.2",
            facecolor=facecolor, edgecolor=edgecolor,
            linewidth=1.3, zorder=3
        )
        ax.add_patch(rect)

        if wrapped_bullets:
            # Render title lines at top of box
            title_y = (y + h / 2) - 1.5
            for line in wrapped_lines:
                ax.text(x, title_y, line, ha="center", va="top", fontsize=fontsize, weight="bold", color=TEXT_COLOR, zorder=4)
                title_y -= t_line_h

            # Render bullets with clean indent and wrapped lines
            bullet_y = title_y - 0.6
            b_font = max(6.8, fontsize - 0.7)
            bullet_x = x - w / 2 + 1.8
            for b_lines in wrapped_bullets:
                for idx, b_line in enumerate(b_lines):
                    prefix = "• " if idx == 0 else "   "
                    ax.text(bullet_x, bullet_y, prefix + b_line, ha="left", va="top", fontsize=b_font, color=TEXT_MUTED, zorder=4)
                    bullet_y -= b_line_h
                bullet_y -= 0.35
        else:
            # Vertically center all lines cleanly
            weight = "bold" if bold else "normal"
            total_text_h = len(wrapped_lines) * t_line_h
            start_y = y + (total_text_h / 2.0) - t_line_h * 0.68
            for line in wrapped_lines:
                ax.text(x, start_y, line, ha="center", va="center", fontsize=fontsize, weight=weight, color=TEXT_COLOR, zorder=4)
                start_y -= t_line_h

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
    # 3. TOP BANNER & ROOT VERTICAL SEQUENCE
    # ==========================================
    ax.text(center_x, canvas_h - 1.8, "TECHNICAL ARCHITECTURE & USER JOURNEY FLOWCHART", ha="center", va="center", fontsize=11, weight="bold", color="#1E293B")
    ax.text(center_x, canvas_h - 3.7, f"Target: {clean_domain} | Architecture: {archetype_label}", ha="center", va="center", fontsize=8.5, color="#64748B")

    curr_y = canvas_h - 7.5
    prev_bottom = None

    for r_info in root_data:
        rnode = r_info["node"]
        rw = r_info["w"]
        rh = r_info["h"]
        ry = curr_y - rh / 2.0
        rbold = rnode.get("bold", False)
        rterm = rnode.get("terminal", False)
        edge = BOX_EDGE_ACCENT if rterm else BOX_EDGE

        if prev_bottom is not None:
            draw_arrow(center_x, prev_bottom, center_x, ry + rh / 2.0)

        draw_box(center_x, ry, rw, rh, r_info["lines"], fontsize=f_root, bold=rbold or rterm, edgecolor=edge)
        prev_bottom = ry - rh / 2.0
        curr_y = prev_bottom - 3.5

    if num_pillars > 0 and len(pillar_data) > 0:
        # Horizontal Branching Trunk
        branch_y = prev_bottom - 3.2
        if num_pillars > 1:
            ax.plot([col_xs[0], col_xs[-1]], [branch_y, branch_y], color=ARROW_COLOR, lw=1.3, zorder=2)
            ax.plot([center_x, center_x], [prev_bottom, branch_y], color=ARROW_COLOR, lw=1.3, zorder=2)
            for cx in col_xs:
                draw_arrow(cx, branch_y, cx, branch_y - 3.0)
        else:
            draw_arrow(center_x, prev_bottom, center_x, branch_y - 3.0)

        # 4. Parallel Adaptive Pillars
        header_top = branch_y - 3.0

        for p_idx, p_data in enumerate(pillar_data):
            cx = col_xs[p_idx]
            hdr_h = p_data["hdr_h"]
            hdr_y = header_top - hdr_h / 2.0
            draw_box(cx, hdr_y, col_w, hdr_h, p_data["hdr_lines"], fontsize=f_hdr, bold=True, edgecolor=BOX_EDGE_ACCENT)
            col_bottom = hdr_y - hdr_h / 2.0

            for n_info in p_data["nodes"]:
                node = n_info["node"]
                nh = n_info["h"]
                ny = col_bottom - 3.5 - nh / 2.0
                draw_arrow(cx, col_bottom, cx, ny + nh / 2.0)
                bold = node.get("bold", False)
                term = node.get("terminal", False)
                edge = BOX_EDGE_ACCENT if term else BOX_EDGE
                draw_box(
                    cx, ny, col_w, nh,
                    n_info["wrapped_lines"],
                    fontsize=f_node,
                    bold=bold or term,
                    edgecolor=edge,
                    wrapped_bullets=n_info["wrapped_bullets"]
                )
                col_bottom = ny - nh / 2.0
    else:
        # NO FALLBACK PILLARS - TRUTHFUL STATE AWAITING ANALYST CURATION
        notice_w = min(canvas_w - 20.0, 68.0)
        notice_h = 6.2
        notice_y = prev_bottom - 5.0
        draw_arrow(center_x, prev_bottom, center_x, notice_y + notice_h / 2.0)
        draw_box(
            center_x, notice_y, notice_w, notice_h,
            ["[!] Awaiting Analyst Evidence Curation", "Automated sweep found no explicit wagering modules on landing page.", "Select an architecture model or add custom steps in Analyst Studio."],
            fontsize=8.0, bold=True, facecolor="#FEF3C7", edgecolor="#D97706"
        )

    plt.tight_layout()
    plt.savefig(output_path, dpi=300, bbox_inches="tight", facecolor="white")
    plt.close()
    print(f"[SUCCESS] Dynamic workflow diagram generated: {output_path}")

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
    Nodes dynamically auto-wrap text and scale dimensions to prevent clipping.
    """
    BOX_STYLE = "rounded=1;whiteSpace=wrap;html=1;fillColor=%23F2F9F3;strokeColor=%2348A366;strokeWidth=1.5;fontColor=%231B4332;fontSize=11;align=center;verticalAlign=middle;"
    HEADER_STYLE = "rounded=1;whiteSpace=wrap;html=1;fillColor=%23E8F5E9;strokeColor=%232D6A4F;strokeWidth=2;fontColor=%231B4332;fontStyle=1;fontSize=12;align=center;verticalAlign=middle;"
    TERMINAL_STYLE = "rounded=1;whiteSpace=wrap;html=1;fillColor=%23D1E7DD;strokeColor=%230F5132;strokeWidth=2;fontColor=%230F5132;fontStyle=1;fontSize=11;align=center;verticalAlign=middle;"
    EDGE_STYLE = "edgeStyle=orthogonalEdgeStyle;rounded=0;orthogonalLoop=1;jettySize=auto;html=1;strokeColor=%23D9534F;strokeWidth=2;"

    def cell_xml(cell_id, val, x, y, w, h, style=BOX_STYLE):
        return f'<mxCell id="{cell_id}" value="{val}" style="{style}" vertex="1" parent="1"><mxGeometry x="{int(x)}" y="{int(y)}" width="{int(w)}" height="{int(h)}" as="geometry"/></mxCell>'

    def edge_xml(edge_id, src_id, tgt_id, style=EDGE_STYLE):
        return f'<mxCell id="{edge_id}" edge="1" parent="1" source="{src_id}" target="{tgt_id}" style="{style}"><mxGeometry relative="1" as="geometry"/></mxCell>'

    is_yt = (
        "youtube" in str(domain).lower()
        or "youtu.be" in str(domain).lower()
        or "social media" in str(archetype_label).lower()
        or "influencer" in str(archetype_label).lower()
    )

    if not root_nodes:
        if is_yt:
            root_nodes = [
                {"text": f"Access YouTube Video / Short -\n{domain}", "bold": True, "terminal": True},
                {"text": "Stream Promotional Video Content\n(Commercial Deal / Sponsorship Narrative)"},
                {"text": "Viewer Call-to-Action (CTA)\n(Pinned Comments, Bio & On-Screen Overlay)"},
                {"text": "Affiliate Traffic Infiltration\n& Audience Redirection Hub", "bold": True, "terminal": True}
            ]
        else:
            root_nodes = [
                {"text": f"Run URL -\n{domain} to open the Web App", "bold": True, "terminal": True},
                {"text": "User is on Home Page"},
                {"text": "Tap on 'Log In / Registration'"},
                {"text": "Game launch home screen (Lobby)", "bold": True, "terminal": True}
            ]

    if not pillars:
        if is_yt:
            pillars = [
                {
                    "title": "Pillar 1: Video Content & Telemetry",
                    "nodes": [
                        {"text": "Analyze Video Metadata & Reach", "bold": True, "bullets": ["Platform: YouTube Shorts / Video", f"Channel: {domain}", "High Public Circulation", "Full Timeline Forensic Review"]},
                        {"text": "Frame-by-Frame OCR Forensics\n(Commercial Deals & Brand Attribution)", "bold": False},
                        {"text": "Audience Retention & Visual Hook\n(Celebrity Endorsement / Deal Narrative)", "bold": False},
                        {"text": "Visual Branding & Media Assets\n(3D Visuals, Captions & Overlays)", "bold": False},
                        {"text": "Community Engagement Monitoring\n(Viewer Reactions & Comment Feed)", "bold": True, "terminal": True}
                    ]
                },
                {
                    "title": "Pillar 2: Referral Funnel & Gateway",
                    "nodes": [
                        {"text": "Inspect Call-to-Action Channels", "bold": True, "bullets": ["Channel Bio & Pinned Comment Scan", "Bio-Linked Gateway / Linktree", "Private Telegram / WhatsApp Desk", "Promoter Tracking Code / UTM"]},
                        {"text": "URL Redirection & Cloak Detection\n(Unmasking Shorteners & Tracking Links)", "bold": False},
                        {"text": "Affiliate Referral Attribution\n(Promoter Unique Identifier / Promo Code)", "bold": True},
                        {"text": "Redirection to Private Enclave\n(Telegram Channel / VIP Group / APK)", "bold": False},
                        {"text": "Audience Conversion & Handoff\n(Routing Traffic to Target Operations)", "bold": True, "terminal": True}
                    ]
                },
                {
                    "title": "Pillar 3: Destination Platform & Cashier",
                    "nodes": [
                        {"text": "Target Landing / App Onboarding\n(Web Exchange / APK Download / Partner)", "bold": False},
                        {"text": "Account Creation & KYC Handoff\n(Mobile Number OTP / Direct ID Creation)", "bold": False},
                        {"text": "Financial Cashier & In-App Rails", "bold": True, "bullets": ["Instant UPI Rail (GPay / PhonePe)", "Merchant QR Code Generation", "P2P Intermediary Bank Mule Account", "Deposit Range: ₹300 - ₹50,000"]},
                        {"text": "Transaction Ledger & UTR Verification\n(Confirmation of Deposited Funds)", "bold": False},
                        {"text": "Promoter Commission Settlement\n(CPA Bounty / Revenue-Share Payout)", "bold": True, "terminal": True}
                    ]
                }
            ]
        else:
            pillars = []

    num_pillars = len(pillars) if pillars else 0
    pillar_w = 240
    gap_x = 40
    total_w = max(480, num_pillars * pillar_w + max(0, num_pillars - 1) * gap_x)
    center_x = max(600, total_w // 2 + 100)
    start_x = center_x - (num_pillars * pillar_w + max(0, num_pillars - 1) * gap_x) // 2 if num_pillars > 0 else center_x

    cells = []
    # Title Label
    title_text = f"TECHNICAL ARCHITECTURE &amp; USER JOURNEY FLOWCHART&lt;br&gt;&lt;span style=&quot;font-size:10px;color:#64748B;&quot;&gt;Target: {domain} | {archetype_label}&lt;/span&gt;"
    cells.append(f'<mxCell id="title_banner" value="{title_text}" style="text;html=1;align=center;verticalAlign=middle;resizable=0;points=[];autosize=1;strokeColor=none;fillColor=none;fontStyle=1;fontSize=13;fontColor=#1E293B;" vertex="1" parent="1"><mxGeometry x="{center_x - 250}" y="10" width="500" height="30" as="geometry"/></mxCell>')

    # 1. Root Vertical Trunk
    curr_y = 60
    prev_root_id = None

    for r_idx, rnode in enumerate(root_nodes):
        r_id = f"root_{r_idx + 1}"
        r_text = rnode.get("text", "")
        r_lines = wrap_text(r_text, 36)
        rw = max(240, min(480, max(len(l) for l in r_lines) * 9 + 40))
        rh = max(48, len(r_lines) * 20 + 20)
        val = "&lt;br&gt;".join([html.escape(l) for l in r_lines])
        r_style = HEADER_STYLE if (rnode.get("bold") or rnode.get("terminal")) else BOX_STYLE
        cells.append(cell_xml(r_id, val, center_x - rw // 2, curr_y, rw, rh, r_style))

        if prev_root_id:
            cells.append(edge_xml(f"e_{prev_root_id}_{r_id}", prev_root_id, r_id))
        prev_root_id = r_id
        curr_y += rh + 30

    last_root_id = prev_root_id

    # 2. Pillars (or Notice if 0 pillars)
    if num_pillars > 0:
        pillar_head_y = curr_y + 20

        for p_idx, pillar in enumerate(pillars):
            px = start_x + p_idx * (pillar_w + gap_x)
            p_hdr_id = f"p_hdr_{p_idx + 1}"
            p_title = pillar.get("title", f"Pillar {p_idx + 1}")
            hdr_lines = wrap_text(p_title, 28)
            hdr_h = max(48, len(hdr_lines) * 20 + 20)
            hdr_val = "&lt;br&gt;".join([html.escape(l) for l in hdr_lines])

            cells.append(cell_xml(p_hdr_id, hdr_val, px, pillar_head_y, pillar_w, hdr_h, HEADER_STYLE))
            if last_root_id:
                cells.append(edge_xml(f"e_root_{p_hdr_id}", last_root_id, p_hdr_id))

            node_y = pillar_head_y + hdr_h + 25
            prev_node_id = p_hdr_id

            for n_idx, node in enumerate(pillar.get("nodes", [])):
                n_id = f"p{p_idx + 1}_n{n_idx + 1}"
                n_text = node.get("text", "")
                bullets = node.get("bullets")
                lines = wrap_text(n_text, 28)
                n_bold = node.get("bold", False) or node.get("terminal", False)
                style = TERMINAL_STYLE if node.get("terminal") else (HEADER_STYLE if n_bold else BOX_STYLE)

                if bullets:
                    b_lines = []
                    for b in bullets:
                        for bl in wrap_text(f"• {b}", 26):
                            b_lines.append(bl)
                    combined_lines = lines + [""] + b_lines
                    nh = max(56, len(combined_lines) * 18 + 24)
                    val = "&lt;br&gt;".join([html.escape(l) for l in combined_lines])
                else:
                    nh = max(48, len(lines) * 19 + 20)
                    val = "&lt;br&gt;".join([html.escape(l) for l in lines])

                cells.append(cell_xml(n_id, val, px, node_y, pillar_w, nh, style))
                cells.append(edge_xml(f"e_{prev_node_id}_{n_id}", prev_node_id, n_id))
                prev_node_id = n_id
                node_y += nh + 25
    else:
        # Notice box
        notice_id = "notice_awaiting_curation"
        notice_val = "&lt;b&gt;[!] Awaiting Analyst Evidence Curation&lt;/b&gt;&lt;br&gt;No automated wagering verticals discovered.&lt;br&gt;Select an archetype or add custom steps in Analyst Studio."
        notice_style = "rounded=1;whiteSpace=wrap;html=1;arcSize=10;fillColor=#FEF3C7;strokeColor=#D97706;fontColor=#92400E;fontSize=11;align=center;"
        cells.append(cell_xml(notice_id, notice_val, center_x - 180, curr_y + 20, 360, 60, notice_style))
        if last_root_id:
            cells.append(edge_xml("e_root_notice", last_root_id, notice_id))

    # Assemble complete mxfile XML
    cells_xml = "\n      ".join(cells)
    drawio_content = f"""<mxfile host="app.diagrams.net" modified="2026-11-10T11:00:00.000Z" agent="Mozilla/5.0" version="22.1.18" type="device">
  <diagram id="workflow_diagram_CDAC" name="Section 5.4 Architecture">
    <mxGraphModel dx="1400" dy="900" grid="1" gridSize="10" guides="1" tooltips="1" connect="1" arrows="1" fold="1" page="1" pageScale="1" pageWidth="{int(total_w + 300)}" pageHeight="2000" math="0" shadow="0">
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
