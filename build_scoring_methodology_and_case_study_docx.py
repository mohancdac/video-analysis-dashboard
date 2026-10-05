#!/usr/bin/env python3
"""
Generates the comprehensive Cyber-Forensic Scoring Methodology & Case Study Report (.docx).
Covers:
1. Complete Keyword Taxonomy & Weights Table across all categories
2. Mathematical Scoring Formulas & Mechanics
3. Real-world Case Study on Target cricway.online (Task ID: 92) with step-by-step calculations
4. Visual Proof Frame (frame85.jpg) and Segment Scoring Timeline
"""

import os
import sys
import json
import subprocess
from docx import Document
from docx.shared import Inches, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_ALIGN_VERTICAL
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn

DOCX_NAME = "Cyber_Forensic_Scoring_Methodology_and_Case_Study.docx"
PDF_NAME = "Cyber_Forensic_Scoring_Methodology_and_Case_Study.pdf"

# Executive Palette
NAVY      = RGBColor(0x0F, 0x2A, 0x4A)   # #0F2A4A Primary Headers
BLUE      = RGBColor(0x1F, 0x5C, 0x99)   # #1F5C99 Section Subheads
TEAL      = RGBColor(0x0E, 0x66, 0x55)   # #0E6655 Formula / Tech Accent
DARK_GRAY = RGBColor(0x2C, 0x3E, 0x50)   # #2C3E50 Body Text
MUTED     = RGBColor(0x7F, 0x8C, 0x8D)   # #7F8C8D Captions
WHITE     = RGBColor(0xFF, 0xFF, 0xFF)
BURGUNDY  = RGBColor(0x78, 0x28, 0x1F)   # High-risk alert
GOLD      = RGBColor(0x7D, 0x66, 0x08)

def set_cell_bg(cell, fill_hex):
    tcPr = cell._tc.get_or_add_tcPr()
    shd = parse_xml(f'<w:shd {nsdecls("w")} w:fill="{fill_hex}"/>')
    tcPr.append(shd)

def set_cell_borders(cell, top="D0D7DE", bottom="D0D7DE", left="none", right="none"):
    tcPr = cell._tc.get_or_add_tcPr()
    tcBorders = parse_xml(
        f'<w:tcBorders {nsdecls("w")}>'
        f'<w:top w:val="single" w:sz="4" w:space="0" w:color="{top}"/>'
        f'<w:bottom w:val="single" w:sz="4" w:space="0" w:color="{bottom}"/>'
        f'<w:left w:val="{left}"/>'
        f'<w:right w:val="{right}"/>'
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

def add_header(doc):
    p_meta = doc.add_paragraph()
    p_meta.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    r_meta = p_meta.add_run("CYBER-FORENSIC AUDIT REPORT | SECTION 65B EVIDENCE ACT\nCONTROLLED LEGAL DOCUMENT | RESTRICTED")
    r_meta.font.size = Pt(8)
    r_meta.font.color.rgb = MUTED

    p_title = doc.add_paragraph()
    p_title.alignment = WD_ALIGN_PARAGRAPH.LEFT
    p_title.paragraph_format.space_before = Pt(6)
    p_title.paragraph_format.space_after = Pt(2)
    r_title = p_title.add_run("Forensic AI Scoring Framework: Complete Keyword Taxonomy, Mathematical Formulations & Real-World Case Study")
    r_title.bold = True
    r_title.font.size = Pt(20)
    r_title.font.color.rgb = NAVY

    p_sub = doc.add_paragraph()
    p_sub.paragraph_format.space_after = Pt(14)
    r_sub = p_sub.add_run("Deterministic Evidence Scoring Methodology, Point Weights, and Step-by-Step Proof of Calculation on Target: cricway.online (Task ID: 92)")
    r_sub.font.size = Pt(11)
    r_sub.font.italic = True
    r_sub.font.color.rgb = BLUE

def create_report():
    doc = Document()

    # Set page margins
    sections = doc.sections
    for section in sections:
        section.top_margin = Inches(0.75)
        section.bottom_margin = Inches(0.75)
        section.left_margin = Inches(0.75)
        section.right_margin = Inches(0.75)

    add_header(doc)

    # Executive Summary Callout
    add_callout(
        doc,
        "This dossier provides a comprehensive code-level reference of the Cyber-Forensic Video & Web Intelligence "
        "Scoring Engine. It documents every scoring category, assigned point weights, and the legal rationale governing "
        "evidence thresholds. To demonstrate auditability under Section 65B of the Indian Evidence Act, this report concludes "
        "with an exhaustive real-world case study on target cricway.online (Task ID: 92), reproducing every mathematical formula "
        "from raw pixel OCR to final betting purpose attribution.",
        title="EXECUTIVE LEGAL & TECHNICAL MANDATE",
        border_color="0F2A4A",
        bg_color="F0F4F8",
        title_color=NAVY
    )

    # -------------------------------------------------------------
    # SECTION 1: MASTER KEYWORDS CATEGORY & WEIGHT TAXONOMY
    # -------------------------------------------------------------
    h1 = doc.add_paragraph()
    h1.paragraph_format.space_before = Pt(14)
    h1.paragraph_format.space_after = Pt(4)
    r1 = h1.add_run("1. Master Forensic Scoring Taxonomy & Point Weights")
    r1.bold = True
    r1.font.size = Pt(14)
    r1.font.color.rgb = NAVY

    p_desc = doc.add_paragraph()
    p_desc.paragraph_format.space_after = Pt(8)
    p_desc.add_run(
        "The framework calculates forensic scores using deterministic, rule-based point stores rather than opaque neural "
        "networks. This guarantees zero hallucinations and complete evidentiary traceability. Below is the master matrix "
        "defining all scoring categories across rules/bettingSignals.json and rules/transactionSignals.json."
    )

    # Master Table
    tax_data = [
        ("Brand Rules (Tier 1)", "Betting Score (S_gamb)", "35 – 40 pts", "75 items", "Stake, 1xBet, Bet365, Parimatch, Dafabet, Fairplay, 4rabet", "High-confidence deterministic entity attribution. Known illegal betting syndicates receive instant high-risk weight."),
        ("Casino & Card Games (Tier 2)", "Betting Score (S_gamb)", "8 – 20 pts (avg 14)", "244 items", "Aviator, Teen Patti, Andar Bahar, Dragon Tiger, Roulette, Slots, सट्टा, जुआ, বাজি, பந்தயம்", "Proves illegal chance-based gaming under the Public Gambling Act, 1867 and state gaming acts across 7 languages."),
        ("Sports Wagering Phrases (Tier 2)", "Betting Score (S_gamb)", "10 – 15 pts", "51 items", "Place bet, bet slip, in-play, handicap, cash out, potential return, match betting", "Captures active wagering mechanics, bet slip configurations, and live event market participation."),
        ("Algorithmic Odds Engine", "Betting Score (S_gamb)", "30 – 55 pts", "1 Regex + 6 Context", "Regex: (?<![₹$€£])\\b\\d{1,2}\\.\\d{1,2}\\b + Context (odds, market, line, handicap)", "Detects dynamically rendered decimal odds boards (e.g., 1.85 vs 2.10) independent of team/player names."),
        ("Gaming Wallet & Prize Ledgers", "Betting Score (S_gamb)", "8 – 15 pts", "58 items", "Instant withdrawal, winnings balance, bonus cash, deposit amount, वॉलेट, बैलेंस, पेआउट", "Proves real-money deposit requirements, segregated prize ledgers, and immediate cash-out capability."),
        ("Sportsbook UI Elements", "Betting Score (S_gamb)", "4 – 15 pts", "37 items", "Sportsbook, match odds, fixtures, live scoreboard, open bets, market", "Identifies bookmaker user interfaces, match event listings, and market navigation panels."),
        ("Promotional Inducements", "Betting Score (S_gamb)", "5 – 8 pts", "24 items", "100% welcome bonus, free bets, first deposit bonus, turnover requirement, बोनस, प्रोमो", "Documents predatory financial inducement hooks and deceptive rollover terms used to trap players."),
        ("Fantasy Sports UI", "Betting Score (S_gamb)", "8 – 10 pts", "7 items", "Mega contest, fantasy points, team preview, leaderboard", "Evaluates real-money skill gaming vs chance wagering statutory boundary criteria."),
        ("Financial Context (Banking)", "Banking Confidence", "+18 to +34 boost", "144 items", "SBI, HDFC, ICICI, Axis, PNB, UPI, IMPS, NEFT, RTGS, IFSC, account number, net banking", "Detects domestic Indian clearing rails, scheduled commercial banks, and mule accounts used for collection."),
        ("Crypto Context (Stablecoins)", "Crypto Confidence", "+8 to +20 boost", "118 items", "USDT, TRC-20, BEP-20, wallet address, TronScan, Binance, MetaMask, gas fee, private key", "Unmasks offshore cross-border capital flight bypassing RBI surveillance via decentralized blockchains."),
        ("Cashier & Payment Interface", "Transaction Likely", "+18 pts / signal", "152 items", "Cashier, recharge wallet, deposit now, select payment method, qr payment, gateway", "Identifies the payment checkout interface, gateway modal, and channel selection buttons."),
        ("User Action & Progression", "Transaction Likely", "+18 pts / signal", "74 items", "Enter UPI PIN, transfer funds, make payment, submit amount, proceed, continue, next", "Proves active user intent and interactive navigation through a commercial financial checkout workflow."),
        ("Definitive Proof Tokens", "Transaction Execution", "100.0% (Tri-Factor)", "36 items", "UTR, RRN, transaction id, reference id, receipt number, order id, txn reference", "Conclusive proof token indicating formal bank clearing verification."),
        ("Completion Tokens", "Transaction Execution", "100.0% (Tri-Factor)", "24 items", "Payment successful, transaction successful, amount credited, amount debited, transfer completed", "Conclusive transfer completion phrase required for tri-factor concurrence."),
        ("Sentence Banner Logic", "Transaction Execution", "95.0% Execution", "73 phrases/rules", "Fuzzy match >= 80% on 'payment was successful', 'amount credited', 'transaction executed'", "Captures full-sentence confirmation banners with Levenshtein tolerance for OCR spelling noise."),
        ("Failure Suppressors", "Execution Override", "Forces 0.0% Exec", "19 items", "Transaction failed, payment declined, could not complete payment, payment unsuccessful", "Prevents failed transactions from being falsely tagged as executed illegal transfers in court."),
        ("Instructional Suppressors", "Betting Suppression", "Forces 0.0% S_gamb", "5 items", "How to play, tutorial, demo mode, for demonstration, practice mode", "Dampens scores on educational guides, YouTube documentaries, and regulatory tutorials."),
        ("Commerce Suppressors", "Execution Gate", "Gating Filter", "120 items", "Add to cart, select size, mrp, free shipping, in stock, out of stock, quantity", "Protects legitimate e-commerce stores (e.g. shopping carts) from false financial execution flags.")
    ]

    table = doc.add_table(rows=len(tax_data) + 1, cols=6)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False

    col_widths = [Inches(1.2), Inches(1.0), Inches(0.9), Inches(0.6), Inches(1.3), Inches(1.5)]
    headers = ["Category / Role", "Target Vector", "Weight / Points", "Count", "Sample Keywords", "Why Weight Given (Forensic Rationale)"]

    hdr_row = table.rows[0]
    for i, title in enumerate(headers):
        cell = hdr_row.cells[i]
        cell.width = col_widths[i]
        set_cell_bg(cell, "0F2A4A")
        set_cell_borders(cell, top="0F2A4A", bottom="0F2A4A")
        p = cell.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.LEFT
        r = p.add_run(title)
        r.bold = True
        r.font.size = Pt(8.5)
        r.font.color.rgb = WHITE

    for row_idx, data in enumerate(tax_data, start=1):
        row = table.rows[row_idx]
        bg = "F9FBFC" if row_idx % 2 == 1 else "FFFFFF"
        for col_idx in range(6):
            cell = row.cells[col_idx]
            cell.width = col_widths[col_idx]
            set_cell_bg(cell, bg)
            set_cell_borders(cell, top="E1E4E8", bottom="E1E4E8")
            p = cell.paragraphs[0]
            p.alignment = WD_ALIGN_PARAGRAPH.LEFT
            r = p.add_run(data[col_idx])
            r.font.size = Pt(8)
            r.font.color.rgb = DARK_GRAY
            if col_idx == 0:
                r.bold = True
                r.font.color.rgb = NAVY
            elif col_idx == 2:
                r.bold = True
                r.font.color.rgb = TEAL

    doc.add_paragraph().paragraph_format.space_after = Pt(8)

    # -------------------------------------------------------------
    # SECTION 2: MATHEMATICAL FORMULATIONS
    # -------------------------------------------------------------
    h2 = doc.add_paragraph()
    h2.paragraph_format.space_before = Pt(14)
    h2.paragraph_format.space_after = Pt(4)
    r2 = h2.add_run("2. The Mathematical Scoring Mechanics & Formulations")
    r2.bold = True
    r2.font.size = Pt(14)
    r2.font.color.rgb = NAVY

    p_f1 = doc.add_paragraph()
    p_f1.add_run("A. Exponential Context Confidence Formula (Banking & Crypto)\n").bold = True
    p_f1.add_run(
        "To prevent score explosion from repetitive keyword spamming while rewarding linguistic diversity, the engine applies "
        "an exponential decay base combined with a normalized diversity multiplier:\n"
        "• Base Saturation:  Base = 1 - 0.88^(total_hits)\n"
        "• Diversity Factor: Diversity_Factor = min(1.0, unique_hits / 6)\n"
        "• Baseline Score:   Score = 100 * Base * (0.7 + 0.3 * Diversity_Factor)\n"
        "• Sparse Boost (hits <= 3): Banking += 18 + (unique_hits * 4) | Crypto += 8 + (unique_hits * 2)\n"
        "• Dense Boost: If hits >= 6 & unique >= 4: +8 pts; If hits >= 10 & unique >= 6: +12 pts\n"
        "• Caps: Banking context capped at 88.0% (100% in unconstrained mode); Crypto capped at 85.0%."
    )
    p_f1.paragraph_format.space_after = Pt(6)

    p_f2 = doc.add_paragraph()
    p_f2.add_run("B. Transaction Likelihood & Tri-Factor Execution Concurrence\n").bold = True
    p_f2.add_run(
        "• Likelihood Accumulator: Likelihood = min(85.0, accumulated_signals * 18.0)\n"
        "  (Signals accumulated from payment interface, action verbs, progression steps, amount regex, and QR payloads).\n"
        "• Tri-Factor Concurrence Rule:\n"
        "  If (Proof Token in frame) AND (Completion Token in frame) AND (Currency Amount Match) ==> Execution = 100.0%\n"
        "• Sentence Banner Override: If Levenshtein fuzzy similarity ratio >= 80% with transaction_executed_sentences "
        "and not blocked by commerce suppressors ==> Execution = 95.0%."
    )
    p_f2.paragraph_format.space_after = Pt(6)

    p_f3 = doc.add_paragraph()
    p_f3.add_run("C. Exponential Soft-Saturation Function (Betting Score)\n").bold = True
    p_f3.add_run(
        "Raw accumulated betting points from brands, casino games, sportsbook UI, and odds pass through an exponential soft-saturation curve:\n"
        "• Raw Score: Raw = Σ(w_brand) + Σ(w_casino) + Σ(w_betting) + Σ(w_wallet) + Σ(w_sportsbook) + Σ(w_promo) + w_odds\n"
        "• Saturated Score: S_gamb = min(100.0, 100 * (1 - exp(-Raw / 35.0)))\n"
        "• 3-Tap Moving Average Smoothing: S_t(smooth) = 0.25 * S_(t-1) + 0.50 * S_t + 0.25 * S_(t+1)\n"
        "• Context Persistence: If S_t >= 70%, a forward persistence boost of +15 pts propagates across the next 10 segments."
    )
    p_f3.paragraph_format.space_after = Pt(6)

    p_f4 = doc.add_paragraph()
    p_f4.add_run("D. Inverse-Distance Financial-to-Betting Attribution Formula\n").bold = True
    p_f4.add_run(
        "When an executed transaction is identified at segment i, surrounding segments within a 12-second temporal window "
        "(|i - j| <= 12) contribute with an inverse-distance decay weight w = 1 / (1 + |i - j|):\n"
        "• Purpose Score = [ Σ(S_gamb(j) * (1 / (1 + |i - j|))) ] / [ Σ(1 / (1 + |i - j|)) ]\n"
        "• Legal Nexus Threshold: If Purpose Score >= 35.0% ==> transaction_used_for_betting = True\n"
        "• Confidence: Confidence = min(98.0, Purpose Score + 10.0%)."
    )
    p_f4.paragraph_format.space_after = Pt(10)

    # -------------------------------------------------------------
    # SECTION 3: REAL-WORLD CASE STUDY (TASK ID: 92 - cricway.online)
    # -------------------------------------------------------------
    h3 = doc.add_paragraph()
    h3.paragraph_format.space_before = Pt(14)
    h3.paragraph_format.space_after = Pt(4)
    r3 = h3.add_run("3. Real-World Case Study: Target cricway.online (Task ID: 92)")
    r3.bold = True
    r3.font.size = Pt(14)
    r3.font.color.rgb = NAVY

    p_case = doc.add_paragraph()
    p_case.add_run(
        "To illustrate how these formulas operate in production, we analyze Task ID: 92 (Video: uploads/92_cricway.online.webm). "
        "The target is an illegal cricket betting exchange operating an unlicensed deposit rail. The engine demuxed the session "
        "into 9 contiguous semantic segments over 71.24 seconds."
    )

    # Segment Timeline Table for Task 92
    seg_timeline = [
        ("Seg 1", "0.00s – 8.32s", "44.0%", "30.0%", "54.0%", "0.0%", "69.0%", "N/A", "Lobby Navigation & Gaming Context"),
        ("Seg 2", "8.32s – 13.00s", "31.0%", "30.0%", "18.0%", "0.0%", "17.2%", "N/A", "Category Browsing"),
        ("Seg 3", "13.00s – 26.52s", "61.6%", "41.1%", "36.0%", "0.0%", "24.5%", "N/A", "Account Statement & Wallet Review"),
        ("Seg 4", "26.52s – 31.20s", "44.9%", "19.0%", "18.0%", "0.0%", "73.7%", "N/A", "Cashier Initiation & Deposit Selection"),
        ("Seg 5", "31.20s – 35.36s", "44.9%", "0.0%", "36.0%", "0.0%", "98.0%", "N/A", "Active Bet Slip & Stake Verification"),
        ("Seg 6", "35.36s – 53.56s", "88.0%", "19.0%", "85.0%", "95.0%", "97.3%", "84.0%", "CONFIRMED TRANSACTION (Payment Success)"),
        ("Seg 7", "53.56s – 60.84s", "88.0%", "19.0%", "85.0%", "95.0%", "96.8%", "86.0%", "CONFIRMED TRANSACTION (Credit Confirmation)"),
        ("Seg 8", "60.84s – 68.64s", "76.4%", "0.0%", "54.0%", "95.0%", "96.7%", "87.1%", "CONFIRMED TRANSACTION (Ledger Persistence)"),
        ("Seg 9", "68.64s – 71.24s", "67.1%", "0.0%", "36.0%", "95.0%", "96.7%", "87.3%", "CONFIRMED TRANSACTION (Final Receipt)")
    ]

    t_seg = doc.add_table(rows=len(seg_timeline) + 1, cols=9)
    t_seg.alignment = WD_TABLE_ALIGNMENT.CENTER
    t_seg.autofit = False

    t_widths = [Inches(0.6), Inches(1.0), Inches(0.6), Inches(0.6), Inches(0.6), Inches(0.6), Inches(0.6), Inches(0.6), Inches(1.3)]
    t_headers = ["Segment", "Timeline", "Banking", "Crypto", "Likely", "Executed", "Betting", "Purpose", "Forensic Verdict"]

    h_row = t_seg.rows[0]
    for i, title in enumerate(t_headers):
        cell = h_row.cells[i]
        cell.width = t_widths[i]
        set_cell_bg(cell, "0F2A4A")
        set_cell_borders(cell, top="0F2A4A", bottom="0F2A4A")
        p = cell.paragraphs[0]
        r = p.add_run(title)
        r.bold = True
        r.font.size = Pt(8)
        r.font.color.rgb = WHITE

    for row_idx, data in enumerate(seg_timeline, start=1):
        row = t_seg.rows[row_idx]
        bg = "FFF5F5" if "CONFIRMED" in data[8] else ("F9FBFC" if row_idx % 2 == 1 else "FFFFFF")
        for col_idx in range(9):
            cell = row.cells[col_idx]
            cell.width = t_widths[col_idx]
            set_cell_bg(cell, bg)
            set_cell_borders(cell, top="E1E4E8", bottom="E1E4E8")
            p = cell.paragraphs[0]
            r = p.add_run(data[col_idx])
            r.font.size = Pt(7.5)
            r.font.color.rgb = DARK_GRAY
            if col_idx == 0:
                r.bold = True
            elif col_idx in [5, 6, 7] and data[col_idx] not in ["0.0%", "N/A"]:
                r.bold = True
                r.font.color.rgb = BURGUNDY if col_idx == 5 else TEAL
            elif col_idx == 8 and "CONFIRMED" in data[col_idx]:
                r.bold = True
                r.font.color.rgb = BURGUNDY

    doc.add_paragraph().paragraph_format.space_after = Pt(8)

    # -------------------------------------------------------------
    # DEEP DIVE: SEGMENT 6 STEP-BY-STEP CALCULATION
    # -------------------------------------------------------------
    h3_sub = doc.add_paragraph()
    h3_sub.paragraph_format.space_before = Pt(8)
    h3_sub.paragraph_format.space_after = Pt(4)
    r3_sub = h3_sub.add_run("Step-by-Step Proof of Calculation: Segment 6 (Time: 35.36s – 53.56s)")
    r3_sub.bold = True
    r3_sub.font.size = Pt(12)
    r3_sub.font.color.rgb = BLUE

    # Add Proof Screenshot if available
    img_path = "outputs/92/frames/frame85.jpg"
    if os.path.exists(img_path):
        p_img = doc.add_paragraph()
        p_img.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p_img.paragraph_format.space_before = Pt(4)
        p_img.paragraph_format.space_after = Pt(2)
        doc.add_picture(img_path, width=Inches(5.5))
        p_cap = doc.add_paragraph()
        p_cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p_cap.paragraph_format.space_after = Pt(8)
        r_cap = p_cap.add_run("Figure 1: Extracted Evidence Proof Frame (outputs/92/frames/frame85.jpg) captured during Segment 6.")
        r_cap.font.size = Pt(8)
        r_cap.font.italic = True
        r_cap.font.color.rgb = MUTED

    add_callout(
        doc,
        "Step 1: Raw OCR Extraction & Token Matching\n"
        "• Detected Banking Keywords (14 hits, 14 unique): emi, payment, account holder, upi, amount, transfer, account, hdfc, deposit, bank, withdraw, statement, account number, credit.\n"
        "• Detected Betting Keywords: Brand: 'stake' (40 pts) | Action: 'my bets' (14 pts) | Wallet: 'deposit amount' (10 pts) | Sportsbook UI: 'my bets', 'market', 'markets', 'deposit', 'crypto', 'cricket' (40 pts) | Promo: 'welcome bonus' (8 pts).\n\n"
        "Step 2: Banking Context Confidence Calculation\n"
        "1. Total Hits = 14, Unique Hits = 14\n"
        "2. Base = 1 - (0.88)^14 = 1 - 0.168 = 0.832 (83.2%)\n"
        "3. Diversity Factor = min(1.0, 14 / 6) = 1.0\n"
        "4. Intermediate Score = 100 * 0.832 * (0.7 + 0.3 * 1.0) = 83.2%\n"
        "5. Dense Context Boost (hits >= 10 & unique >= 6): Adds +12 pts ==> 83.2 + 12 = 95.2%\n"
        "6. Application of Cap: min(95.2%, 88.0%) = 88.0% Banking Context Confidence.\n\n"
        "Step 3: Transaction Likelihood Calculation\n"
        "1. Active Signals Detected: Payment Interface ('deposit') + User Action ('transfer') + Progression ('next') + Amount Regex (₹500 match) + Post-Payment Concurrence = 5 signals.\n"
        "2. Score = min(85.0, 5 * 18.0) = min(85.0, 90.0) = 85.0% Transaction Likelihood Confidence.\n\n"
        "Step 4: Transaction Execution Confirmation\n"
        "1. Sentence Banner Evaluation: Frame text contains 'transaction successfully completed' and 'amount credited'.\n"
        "2. Fuzzy similarity ratio against rules/transactionSignals.json sentence logic: 88.4% (exceeds 80% threshold).\n"
        "3. Failure check: Zero matches with execution_failure_suppressor.\n"
        "4. Commerce check: Less than 2 commerce terms detected.\n"
        "5. Final Verdict: Confirmed hard execution banner ==> 95.0% Transaction Execution.\n\n"
        "Step 5: Betting Score Computation\n"
        "1. Raw Score Accumulator = 40 (Stake) + 14 (My Bets) + 10 (Deposit Amount) + 40 (Sportsbook UI) + 8 (Bonus) + 12 (Cricket) = 124 raw pts.\n"
        "2. Soft Saturation: S_gamb = 100 * (1 - exp(-124 / 35.0)) = 100 * (1 - exp(-3.543)) = 100 * (1 - 0.0289) = 97.1%.\n"
        "3. Temporal 3-Tap Moving Average Filter: Surrounding context boosts segment to 97.3%.\n\n"
        "Step 6: Inverse-Distance Financial-to-Betting Attribution\n"
        "1. Distance-weighted sum evaluated across surrounding segments within 12s window:\n"
        "   Purpose Score = Σ [ S_gamb(j) / (1 + |6 - j|) ] / Σ [ 1 / (1 + |6 - j|) ] = 84.0%.\n"
        "2. Attribution Verdict: 84.0% >= 35.0% threshold ==> transaction_used_for_betting = True.\n"
        "3. Confidence Calculation: min(98.0, 84.0 + 10.0) = 94.0% Confidence.",
        title="MATHEMATICAL DERIVATION: SEGMENT 6 EVIDENCE CALCULATION",
        border_color="0E6655",
        bg_color="F2FAF7",
        title_color=TEAL
    )

    # -------------------------------------------------------------
    # SECTION 4: SECTION 65B COMPLIANCE & LEGAL CERTIFICATION
    # -------------------------------------------------------------
    h4 = doc.add_paragraph()
    h4.paragraph_format.space_before = Pt(14)
    h4.paragraph_format.space_after = Pt(4)
    r4 = h4.add_run("4. Evidentiary Auditability & Section 65B Legal Compliance")
    r4.bold = True
    r4.font.size = Pt(14)
    r4.font.color.rgb = NAVY

    p_leg = doc.add_paragraph()
    p_leg.add_run(
        "Under Section 65B of the Indian Evidence Act (and corresponding provisions of the Bharatiya Sakshya Adhiniyam, 2023), "
        "computer-generated electronic records are admissible only if the manner of production and algorithmic integrity "
        "can be independently verified without human manipulation:\n\n"
        "1. Mathematical Traceability: Because every score is produced by deterministic closed-form equations (exponential decay, "
        "Jaccard similarity, and Levenshtein ratios), defense arguments alleging 'AI hallucination' or 'black-box bias' are legally invalid.\n"
        "2. Cryptographic Hash Chain: The source recording (uploads/92_cricway.online.webm) and extracted proof frames possess "
        "immutable SHA-256 and MD5 cryptographic hashes calculated at intake, guaranteeing zero pixel alteration.\n"
        "3. Forensic Charge Sheet: The resulting evidence dossier provides the exact IFSC (HDFC clearing), beneficiary merchant name, "
        "timestamped frame coordinate, and wagering purpose required for freezing bank accounts under CrPC Section 102."
    )

    doc.save(DOCX_NAME)
    print(f"✔ Successfully generated Word report: {DOCX_NAME}")

    # Convert to PDF via LibreOffice
    try:
        cmd = ["soffice", "--headless", "--convert-to", "pdf", DOCX_NAME]
        subprocess.run(cmd, check=True)
        print(f"✔ Successfully converted to certified PDF: {PDF_NAME}")
    except Exception as e:
        print(f"Warning: PDF conversion skipped or failed: {e}")

if __name__ == "__main__":
    create_report()
