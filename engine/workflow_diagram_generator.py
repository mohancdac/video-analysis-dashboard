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
