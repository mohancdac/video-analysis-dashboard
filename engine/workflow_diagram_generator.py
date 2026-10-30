#!/usr/bin/env python3
"""
engine/workflow_diagram_generator.py

Generates professional technical architecture and user journey workflow diagrams
matching the official MeitY / C-DAC Hyderabad 'Deeper Analysis' standard
(as mandated in Section 5.4 & ANN-07 of Mandatory Requirement for TA - CDAC Hyderabad).

Draws a high-resolution (300 DPI), clean 3-pillar workflow diagram:
  Top Root Flow:
    Run URL -> Home Page -> Login/Registration -> Lobby/Dashboard
  Pillar 1 (Left): Casino / Instant Games (Crash, Table, Slots)
  Pillar 2 (Middle): Sportsbook / In-Play Wagering (Categories, Odds, Betslip)
  Pillar 3 (Right): Wallet / Cashier Deposit Flow (UPI, QR, Bank, UTR Submission)
"""

import os
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patches as patches
from matplotlib.patches import FancyBboxPatch

def generate_workflow_diagram(
    domain: str = "pari-betting.com",
    url: str = "https://pari-betting.com/",
    app_type: str = "Web Gaming Application",
    detected_games: list = None,
    sports_categories: list = None,
    payment_methods: list = None,
    merchant_details: str = None,
    deposit_limits: str = None,
    output_path: str = "outputs/workflow_diagram_sample.png"
) -> str:
    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    
    # Clean domain
    clean_domain = domain.replace("https://", "").replace("http://", "").split("/")[0].strip()
    if not clean_domain:
        clean_domain = domain
    
    # Defaults tailored to gaming targets if not provided
    if not detected_games:
        detected_games = ["Aviator", "JetX", "Andar Bahar / Teen Patti", "Mega Wheel / 777 Slots", "Play Game"]
    if not sports_categories:
        sports_categories = ["Cricket", "Football", "Tennis", "Basketball", "Esports", "Others"]
    if not payment_methods:
        payment_methods = ["UPI", "Bank Transfer", "QR Payment", "Cryptocurrency"]

    # 8.5 x 11 inch canvas (standard vertical document page proportion)
    fig, ax = plt.subplots(figsize=(10, 13.5), dpi=300)
    ax.set_xlim(0, 100)
    ax.set_ylim(0, 135)
    ax.axis("off")

    # Color Palette matching C-DAC / MeitY Deeper Analysis standard:
    # Soft mint green box fill with darker green border, dark green/black text
    BOX_FACE = "#F2F9F3"       # Soft mint / cream green
    BOX_EDGE = "#48A366"       # Forest green border
    BOX_EDGE_ACCENT = "#2D6A4F"# Darker green for root
    ARROW_COLOR = "#D9534F"    # Red / Coral arrows matching sample
    TEXT_COLOR = "#1B4332"     # Deep forest green text
    TEXT_MUTED = "#333333"

    def draw_box(x, y, w, h, text, fontsize=9, bold=False, facecolor=BOX_FACE, edgecolor=BOX_EDGE, bullet_items=None):
        """Draws a rounded rectangle box with centered or left-aligned bullet text."""
        rect = FancyBboxPatch(
            (x - w / 2, y - h / 2), w, h,
            boxstyle="round,pad=0.8,rounding_size=1.2",
            facecolor=facecolor, edgecolor=edgecolor,
            linewidth=1.2, zorder=3
        )
        ax.add_patch(rect)
        
        if bullet_items:
            # Title inside box
            ax.text(x, y + h/2 - 2.0, text, ha="center", va="top", fontsize=fontsize, weight="bold", color=TEXT_COLOR, zorder=4)
            # Bullet list
            bullet_y = y + h/2 - 4.5
            for item in bullet_items:
                ax.text(x - w/2 + 2.5, bullet_y, f"• {item}", ha="left", va="center", fontsize=fontsize - 1, color=TEXT_MUTED, zorder=4)
                bullet_y -= 2.2
        else:
            weight = "bold" if bold else "normal"
            ax.text(x, y, text, ha="center", va="center", fontsize=fontsize, weight=weight, color=TEXT_COLOR, zorder=4, multialignment="center")

    def draw_arrow(x1, y1, x2, y2, color=ARROW_COLOR):
        """Draws a downward or directional arrow connecting nodes."""
        ax.annotate(
            "", xy=(x2, y2), xytext=(x1, y1),
            arrowprops=dict(
                arrowstyle="-|>", color=color, lw=1.3,
                mutation_scale=12, shrinkA=2, shrinkB=2
            ),
            zorder=2
        )

    # ==========================================
    # 1. TOP ROOT SEQUENCE (Vertical Trunk)
    # ==========================================
    # Node 1: Run URL
    draw_box(50, 128, 48, 5.0, f"Run URL -\n{clean_domain} to open the Web App", fontsize=9.5, bold=True, edgecolor=BOX_EDGE_ACCENT)
    draw_arrow(50, 125.5, 50, 121.5)

    # Node 2: Home Page
    draw_box(50, 119, 28, 4.5, "User is on Home\nPage", fontsize=9)
    draw_arrow(50, 116.7, 50, 112.7)

    # Node 3: Login / Registration
    draw_box(50, 110.5, 28, 4.5, "Tap on 'Log In /\nRegistration'", fontsize=9)
    draw_arrow(50, 108.2, 50, 104.2)

    # Node 4: Main Lobby
    draw_box(50, 102, 30, 4.5, "Game launch home\nscreen (Lobby)", fontsize=9.5, bold=True, edgecolor=BOX_EDGE_ACCENT)

    # Branching arrows from Node 4 to the 3 columns:
    # Left branch (x=19), Center branch (x=50), Right branch (x=81)
    # Horizontal distribution line:
    ax.plot([19, 81], [96.5, 96.5], color=ARROW_COLOR, lw=1.3, zorder=2)
    # Vertical drop from Node 4 to horizontal bar:
    ax.plot([50, 50], [99.7, 96.5], color=ARROW_COLOR, lw=1.3, zorder=2)
    # 3 downward arrows to the pillar heads:
    draw_arrow(19, 96.5, 19, 93.5)
    draw_arrow(50, 96.5, 50, 93.5)
    draw_arrow(81, 96.5, 81, 93.5)

    # ==========================================
    # 2. PILLAR 1: CASINO / INSTANT GAMES (Left, x=19)
    # ==========================================
    col1_x = 19
    col1_w = 26

    # Node C1: Header
    draw_box(col1_x, 91, col1_w, 4.5, "Casino / Instant Games", fontsize=9.5, bold=True, edgecolor=BOX_EDGE_ACCENT)
    draw_arrow(col1_x, 88.7, col1_x, 84.7)

    # Node C2: Select Instant Game
    draw_box(col1_x, 82.5, col1_w, 4.2, "Select Instant Game", fontsize=9)
    draw_arrow(col1_x, 80.4, col1_x, 76.4)

    # Node C3: Aviator / Crash
    g1 = detected_games[0] if len(detected_games) > 0 else "Aviator"
    draw_box(col1_x, 74.2, col1_w, 4.2, g1, fontsize=9, bold=True)
    draw_arrow(col1_x, 72.1, col1_x, 68.1)

    # Node C4: JetX / Secondary game
    g2 = detected_games[1] if len(detected_games) > 1 else "JetX"
    draw_box(col1_x, 66.0, col1_w, 4.2, g2, fontsize=9)
    draw_arrow(col1_x, 63.9, col1_x, 59.9)

    # Node C5: Table games
    g3 = detected_games[2] if len(detected_games) > 2 else "Andar Bahar / Teen Patti / Coin"
    draw_box(col1_x, 57.5, col1_w, 5.0, g3, fontsize=8.5)
    draw_arrow(col1_x, 55.0, col1_x, 51.0)

    # Node C6: Slots / Live Casino
    g4 = detected_games[3] if len(detected_games) > 3 else "Mega Wheel / 777 Slots / Ultimate"
    draw_box(col1_x, 48.2, col1_w, 5.2, g4, fontsize=8.5)
    draw_arrow(col1_x, 45.6, col1_x, 41.6)

    # Node C7: Play Game (Terminal)
    draw_box(col1_x, 39.2, col1_w, 4.5, "Play Game\n(Real Money Wager)", fontsize=9, bold=True, edgecolor=BOX_EDGE_ACCENT)

    # ==========================================
    # 3. PILLAR 2: SPORTSBOOK / BETTING (Middle, x=50)
    # ==========================================
    col2_x = 50
    col2_w = 28

    # Node S1: Header
    draw_box(col2_x, 91, col2_w, 4.5, "Sports", fontsize=9.5, bold=True, edgecolor=BOX_EDGE_ACCENT)
    draw_arrow(col2_x, 88.7, col2_x, 85.0)

    # Node S2: Select Category with bullets
    sports_display = sports_categories[:6]
    draw_box(col2_x, 74.0, col2_w, 20.0, "Select Category", fontsize=9, bold=True, bullet_items=sports_display)
    draw_arrow(col2_x, 64.0, col2_x, 59.0)

    # Node S3: Select Tournament & Match
    draw_box(col2_x, 56.5, col2_w, 4.5, "Select Tournament &\nMatch Event", fontsize=8.8)
    draw_arrow(col2_x, 54.2, col2_x, 50.2)

    # Node S4: Choose Betting Market
    draw_box(col2_x, 48.0, col2_w, 4.5, "Choose Betting Market\n(Match Odds / Fancy / Session)", fontsize=8.5)
    draw_arrow(col2_x, 45.7, col2_x, 41.7)

    # Node S5: Odds Displayed / Stake
    draw_box(col2_x, 38.5, col2_w, 6.0, "Odds Displayed\nEnter Stake Amount\nClick 'Bet'", fontsize=8.5)
    draw_arrow(col2_x, 35.5, col2_x, 31.5)

    # Node S6: Place Bet
    draw_box(col2_x, 29.2, col2_w, 4.2, "Place Bet", fontsize=9, bold=True)
    draw_arrow(col2_x, 27.1, col2_x, 23.1)

    # Node S7: Bet Added (Terminal)
    draw_box(col2_x, 20.8, col2_w, 4.5, "Bet Added to\n'My Bets'", fontsize=9, bold=True, edgecolor=BOX_EDGE_ACCENT)

    # ==========================================
    # 4. PILLAR 3: WALLET / CASHIER DEPOSIT (Right, x=81)
    # ==========================================
    col3_x = 81
    col3_w = 26

    # Node W1: Header
    draw_box(col3_x, 91, col3_w, 4.5, "Wallet / Deposit", fontsize=9.5, bold=True, edgecolor=BOX_EDGE_ACCENT)
    draw_arrow(col3_x, 88.7, col3_x, 84.7)

    # Node W2: Tap Wallet Balance
    draw_box(col3_x, 82.5, col3_w, 4.5, "Tap Wallet Balance (₹0.00)\nTap Deposit", fontsize=8.8)
    draw_arrow(col3_x, 80.2, col3_x, 76.2)

    # Node W3: Select Deposit Amount
    dep_text = f"Select Deposit Amount\n({deposit_limits})" if deposit_limits else "Select Deposit Amount\n(e.g. ₹300 - ₹50,000)"
    draw_box(col3_x, 74.0, col3_w, 4.2, dep_text, fontsize=8.5)
    draw_arrow(col3_x, 71.9, col3_x, 67.9)

    # Node W4: Choose Payment Method with bullets
    pay_display = payment_methods[:4]
    draw_box(col3_x, 57.5, col3_w, 19.0, "Choose Payment Method", fontsize=9, bold=True, bullet_items=pay_display)
    draw_arrow(col3_x, 48.0, col3_x, 43.5)

    # Node W5: Merchant UPI ID / QR Generated
    draw_box(col3_x, 40.5, col3_w, 5.5, "Merchant UPI ID /\nQR Code Generated", fontsize=8.8, bold=True)
    draw_arrow(col3_x, 37.7, col3_x, 33.7)

    # Node W6: Complete Payment
    draw_box(col3_x, 31.5, col3_w, 4.2, "Complete Payment\nvia Banking App", fontsize=8.5)
    draw_arrow(col3_x, 29.4, col3_x, 25.4)

    # Node W7: Submit UTR
    draw_box(col3_x, 23.2, col3_w, 4.2, "Submit 12-Digit UTR /\nRef Number", fontsize=8.5)
    draw_arrow(col3_x, 21.1, col3_x, 17.1)

    # Node W8: Wallet Updated (Terminal)
    draw_box(col3_x, 14.8, col3_w, 4.5, "Wallet Balance Updated\n(Funds Available for Bets)", fontsize=8.8, bold=True, edgecolor=BOX_EDGE_ACCENT)

    # Title & Subtitle banner at top
    ax.text(50, 134, "TECHNICAL ARCHITECTURE & USER JOURNEY FLOWCHART", ha="center", va="center", fontsize=11, weight="bold", color="#1E293B")
    ax.text(50, 132.2, f"Target Platform: {domain} | Classification: Online Money Game / Wagering Service", ha="center", va="center", fontsize=8.5, color="#64748B")

    plt.tight_layout()
    plt.savefig(output_path, dpi=300, bbox_inches="tight", facecolor="white")
    plt.close()
    print(f"[SUCCESS] Workflow diagram generated: {output_path}")

    # Also generate editable draw.io XML file (.drawio)
    drawio_path = os.path.splitext(output_path)[0] + ".drawio"
    try:
        generate_drawio_xml(
            domain=clean_domain,
            detected_games=detected_games,
            sports_categories=sports_categories,
            payment_methods=payment_methods,
            deposit_limits=deposit_limits,
            output_path=drawio_path
        )
    except Exception as e_drawio:
        print(f"[WARNING] Could not export .drawio XML: {e_drawio}")

    return output_path


def generate_drawio_xml(
    domain: str,
    detected_games: list,
    sports_categories: list,
    payment_methods: list,
    deposit_limits: str = None,
    output_path: str = "outputs/workflow_diagram.drawio"
) -> str:
    """
    Generates a standard editable draw.io / diagrams.net XML file (.drawio)
    allowing analysts to open, inspect, reposition, and customize the flowchart
    in app.diagrams.net or the VS Code Draw.io extension.
    """
    import html

    BOX_STYLE = "rounded=1;whiteSpace=wrap;html=1;fillColor=%23F2F9F3;strokeColor=%2348A366;strokeWidth=1.5;fontColor=%231B4332;fontSize=11;"
    HEADER_STYLE = "rounded=1;whiteSpace=wrap;html=1;fillColor=%23E8F5E9;strokeColor=%232D6A4F;strokeWidth=2;fontColor=%231B4332;fontStyle=1;fontSize=12;"
    EDGE_STYLE = "edgeStyle=orthogonalEdgeStyle;rounded=0;orthogonalLoop=1;jettySize=auto;html=1;strokeColor=%23D9534F;strokeWidth=2;"

    def cell_xml(cell_id, val, x, y, w, h, style=BOX_STYLE):
        escaped_val = html.escape(val).replace("\n", "&lt;br&gt;")
        return f'<mxCell id="{cell_id}" value="{escaped_val}" style="{style}" vertex="1" parent="1"><mxGeometry x="{x}" y="{y}" width="{w}" height="{h}" as="geometry"/></mxCell>'

    def edge_xml(edge_id, src_id, tgt_id, style=EDGE_STYLE):
        return f'<mxCell id="{edge_id}" edge="1" parent="1" source="{src_id}" target="{tgt_id}" style="{style}"><mxGeometry relative="1" as="geometry"/></mxCell>'

    cells = []
    # 1. Root Vertical Trunk
    cells.append(cell_xml("root_1", f"Run URL -\n{domain} to open the Web App", 450, 40, 260, 50, HEADER_STYLE))
    cells.append(cell_xml("root_2", "User is on Home Page", 480, 120, 200, 45))
    cells.append(cell_xml("root_3", "Tap on 'Log In / Registration'", 480, 195, 200, 45))
    cells.append(cell_xml("root_4", "Game launch home screen (Lobby)", 460, 270, 240, 50, HEADER_STYLE))

    cells.append(edge_xml("e_r1_r2", "root_1", "root_2"))
    cells.append(edge_xml("e_r2_r3", "root_2", "root_3"))
    cells.append(edge_xml("e_r3_r4", "root_3", "root_4"))

    # 2. Pillar 1: Casino / Instant Games (x=160)
    col1_x = 160
    cells.append(cell_xml("c_hdr", "Casino / Instant Games", col1_x, 370, 220, 45, HEADER_STYLE))
    cells.append(cell_xml("c_sel", "Select Instant Game", col1_x, 445, 220, 40))
    
    g1 = detected_games[0] if len(detected_games) > 0 else "Aviator"
    g2 = detected_games[1] if len(detected_games) > 1 else "JetX"
    g3 = detected_games[2] if len(detected_games) > 2 else "Andar Bahar / Teen Patti"
    g4 = detected_games[3] if len(detected_games) > 3 else "Mega Wheel / 777 Slots"

    cells.append(cell_xml("c_g1", g1, col1_x, 515, 220, 40))
    cells.append(cell_xml("c_g2", g2, col1_x, 585, 220, 40))
    cells.append(cell_xml("c_g3", g3, col1_x, 655, 220, 45))
    cells.append(cell_xml("c_g4", g4, col1_x, 730, 220, 45))
    cells.append(cell_xml("c_term", "Play Game\n(Real Money Wager)", col1_x, 805, 220, 45, HEADER_STYLE))

    cells.append(edge_xml("e_r4_c_hdr", "root_4", "c_hdr"))
    cells.append(edge_xml("e_c_hdr_sel", "c_hdr", "c_sel"))
    cells.append(edge_xml("e_c_sel_g1", "c_sel", "c_g1"))
    cells.append(edge_xml("e_c_g1_g2", "c_g1", "c_g2"))
    cells.append(edge_xml("e_c_g2_g3", "c_g2", "c_g3"))
    cells.append(edge_xml("e_c_g3_g4", "c_g3", "c_g4"))
    cells.append(edge_xml("e_c_g4_term", "c_g4", "c_term"))

    # 3. Pillar 2: Sportsbook (x=470)
    col2_x = 470
    cells.append(cell_xml("s_hdr", "Sports", col2_x, 370, 220, 45, HEADER_STYLE))
    sports_str = "• " + "\n• ".join(sports_categories[:6])
    cells.append(cell_xml("s_cat", f"Select Category\n{sports_str}", col2_x, 445, 220, 130))
    cells.append(cell_xml("s_match", "Select Tournament &\nMatch Event", col2_x, 605, 220, 45))
    cells.append(cell_xml("s_mkt", "Choose Betting Market\n(Match Odds / Fancy / Session)", col2_x, 680, 220, 45))
    cells.append(cell_xml("s_odds", "Odds Displayed\nEnter Stake Amount\nClick 'Bet'", col2_x, 755, 220, 55))
    cells.append(cell_xml("s_place", "Place Bet", col2_x, 840, 220, 40))
    cells.append(cell_xml("s_term", "Bet Added to 'My Bets'", col2_x, 910, 220, 45, HEADER_STYLE))

    cells.append(edge_xml("e_r4_s_hdr", "root_4", "s_hdr"))
    cells.append(edge_xml("e_s_hdr_cat", "s_hdr", "s_cat"))
    cells.append(edge_xml("e_s_cat_match", "s_cat", "s_match"))
    cells.append(edge_xml("e_s_match_mkt", "s_match", "s_mkt"))
    cells.append(edge_xml("e_s_mkt_odds", "s_mkt", "s_odds"))
    cells.append(edge_xml("e_s_odds_place", "s_odds", "s_place"))
    cells.append(edge_xml("e_s_place_term", "s_place", "s_term"))

    # 4. Pillar 3: Cashier / Wallet Deposit (x=780)
    col3_x = 780
    cells.append(cell_xml("w_hdr", "Wallet / Deposit", col3_x, 370, 220, 45, HEADER_STYLE))
    cells.append(cell_xml("w_bal", "Tap Wallet Balance (₹0.00)\nTap Deposit", col3_x, 445, 220, 45))
    dep_text = f"Select Deposit Amount\n({deposit_limits})" if deposit_limits else "Select Deposit Amount\n(e.g. ₹300 - ₹50,000)"
    cells.append(cell_xml("w_amt", dep_text, col3_x, 520, 220, 40))
    
    pay_str = "• " + "\n• ".join(payment_methods[:4])
    cells.append(cell_xml("w_meth", f"Choose Payment Method\n{pay_str}", col3_x, 590, 220, 110))
    cells.append(cell_xml("w_qr", "Merchant UPI ID /\nQR Code Generated", col3_x, 730, 220, 50, HEADER_STYLE))
    cells.append(cell_xml("w_pay", "Complete Payment\nvia Banking App", col3_x, 810, 220, 40))
    cells.append(cell_xml("w_utr", "Submit 12-Digit UTR /\nRef Number", col3_x, 880, 220, 40))
    cells.append(cell_xml("w_term", "Wallet Balance Updated\n(Funds Available for Bets)", col3_x, 950, 220, 45, HEADER_STYLE))

    cells.append(edge_xml("e_r4_w_hdr", "root_4", "w_hdr"))
    cells.append(edge_xml("e_w_hdr_bal", "w_hdr", "w_bal"))
    cells.append(edge_xml("e_w_bal_amt", "w_bal", "w_amt"))
    cells.append(edge_xml("e_w_amt_meth", "w_amt", "w_meth"))
    cells.append(edge_xml("e_w_meth_qr", "w_meth", "w_qr"))
    cells.append(edge_xml("e_w_qr_pay", "w_qr", "w_pay"))
    cells.append(edge_xml("e_w_pay_utr", "w_pay", "w_utr"))
    cells.append(edge_xml("e_w_utr_term", "w_utr", "w_term"))

    joined_cells = "\n        ".join(cells)
    xml_content = f"""<mxfile host="app.diagrams.net" modified="2026-10-30T12:00:00.000Z" agent="VideoAnalysisDashboard/2.0" version="24.0.0">
  <diagram id="workflow_diagram" name="Technical Architecture">
    <mxGraphModel dx="1200" dy="800" grid="1" gridSize="10" guides="1" tooltips="1" connect="1" arrows="1" fold="1" page="1" pageScale="1" pageWidth="1169" pageHeight="1100" math="0" shadow="0">
      <root>
        <mxCell id="0"/>
        <mxCell id="1" parent="0"/>
        {joined_cells}
      </root>
    </mxGraphModel>
  </diagram>
</mxfile>"""

    with open(output_path, "w", encoding="utf-8") as f:
        f.write(xml_content)
    print(f"[SUCCESS] draw.io XML exported: {output_path}")
    return output_path


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Generate Section 5.4 / ANN-07 Workflow Diagram for any website")
    parser.add_argument("--domain", default="pari-betting.com", help="Target domain (e.g. pari-betting.com, 1xbet.com)")
    parser.add_argument("--url", default="", help="Target entry URL")
    parser.add_argument("--out", default="outputs/workflow_diagram_sample.png", help="Output PNG path")
    args = parser.parse_args()

    entry_url = args.url or f"https://{args.domain}/"
    out = generate_workflow_diagram(
        domain=args.domain,
        url=entry_url,
        output_path=args.out
    )
