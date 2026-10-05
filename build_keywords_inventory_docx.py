#!/usr/bin/env python3
"""
Generates the comprehensive Cyber Forensic Keywords & Scoring Weights Catalog (.docx and .pdf):
- Exact breakdown: 497 Betting Rules + 1,032 Transaction Rules = 1,529 Total Detection Rules.
- Columns: Keywords, Count of Keywords, Weight / Points Given to Score.
"""

import os
import subprocess
import docx
from docx import Document
from docx.shared import Inches, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls

DOCX_PATH = "/home/satyam/gaming-app-analysis/video-analysis-dashboard/Cyber_Forensic_Keywords_and_Scoring_Weights_Catalog.docx"
PDF_PATH = "/home/satyam/gaming-app-analysis/video-analysis-dashboard/Cyber_Forensic_Keywords_and_Scoring_Weights_Catalog.pdf"

# Color Palette
C_NAVY = RGBColor(15, 42, 74)       # Primary Title
C_STEEL = RGBColor(30, 80, 140)     # Section Headings
C_CHARCOAL = RGBColor(33, 37, 41)   # Body Text
C_MUTED = RGBColor(100, 110, 120)   # Subtitles

print("Compiling Cyber Forensic Keywords & Scoring Weights Catalog Document...")

doc = Document()

# Set standard 0.8 inch margins for clean data-dense tables
for s in doc.sections:
    s.top_margin = Inches(0.8)
    s.bottom_margin = Inches(0.8)
    s.left_margin = Inches(0.8)
    s.right_margin = Inches(0.8)

# Normal text formatting
normal_style = doc.styles['Normal']
normal_style.font.name = 'Arial'
normal_style.font.size = Pt(10)
normal_style.font.color.rgb = C_CHARCOAL

def add_header(title, subtitle):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(4)
    run = p.add_run(title)
    run.font.name = 'Arial'
    run.font.size = Pt(18)
    run.font.bold = True
    run.font.color.rgb = C_NAVY
    
    p_sub = doc.add_paragraph()
    p_sub.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_sub.paragraph_format.space_after = Pt(14)
    run_sub = p_sub.add_run(subtitle)
    run_sub.font.name = 'Arial'
    run_sub.font.size = Pt(10.5)
    run_sub.font.bold = True
    run_sub.font.color.rgb = C_STEEL

def add_heading_1(text):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(14)
    p.paragraph_format.space_after = Pt(4)
    run = p.add_run(text)
    run.font.name = 'Arial'
    run.font.size = Pt(13)
    run.font.bold = True
    run.font.color.rgb = C_NAVY

def add_body(text, bold_prefix="", italic=False):
    p = doc.add_paragraph()
    p.paragraph_format.line_spacing = 1.15
    p.paragraph_format.space_after = Pt(5)
    if bold_prefix:
        r_pre = p.add_run(bold_prefix)
        r_pre.font.name = 'Arial'
        r_pre.font.size = Pt(10)
        r_pre.font.bold = True
        r_pre.font.color.rgb = C_NAVY
    r = p.add_run(text)
    r.font.name = 'Arial'
    r.font.size = Pt(10)
    r.font.italic = italic

def add_callout(text, title=""):
    tbl = doc.add_table(rows=1, cols=1)
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    cell = tbl.cell(0, 0)
    cell.width = Inches(6.9)
    tcPr = cell._element.get_or_add_tcPr()
    tcBorders = parse_xml(
        f'<w:tcBorders {nsdecls("w")}>\n'
        f'  <w:top w:val="none"/>\n'
        f'  <w:left w:val="single" w:sz="24" w:space="0" w:color="0F2A4A"/>\n'
        f'  <w:bottom w:val="none"/>\n'
        f'  <w:right w:val="none"/>\n'
        f'</w:tcBorders>'
    )
    tcPr.append(tcBorders)
    shd = parse_xml(f'<w:shd {nsdecls("w")} w:fill="F4F6F9"/>')
    tcPr.append(shd)
    
    cp = cell.paragraphs[0]
    cp.paragraph_format.space_before = Pt(4)
    cp.paragraph_format.space_after = Pt(4)
    if title:
        rt = cp.add_run(f"{title}: ")
        rt.font.name = 'Arial'
        rt.font.size = Pt(9.5)
        rt.font.bold = True
        rt.font.color.rgb = C_NAVY
    rb = cp.add_run(text)
    rb.font.name = 'Arial'
    rb.font.size = Pt(9.5)
    rb.font.italic = True

def add_inventory_table(headers, rows, widths=None):
    tbl = doc.add_table(rows=len(rows)+1, cols=len(headers))
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    
    # Header Row
    hdr_cells = tbl.rows[0].cells
    for i, h in enumerate(headers):
        hdr_cells[i].text = h
        tcPr = hdr_cells[i]._element.get_or_add_tcPr()
        shd = parse_xml(f'<w:shd {nsdecls("w")} w:fill="0F2A4A"/>')
        tcPr.append(shd)
        p = hdr_cells[i].paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        for r in p.runs:
            r.font.name = 'Arial'
            r.font.size = Pt(9.5)
            r.font.bold = True
            r.font.color.rgb = RGBColor(255, 255, 255)
            
    # Data Rows
    for r_idx, row in enumerate(rows):
        row_cells = tbl.rows[r_idx+1].cells
        bg_fill = "FFFFFF" if r_idx % 2 == 0 else "F8FAFC"
        for c_idx, val in enumerate(row):
            row_cells[c_idx].text = str(val)
            tcPr = row_cells[c_idx]._element.get_or_add_tcPr()
            shd = parse_xml(f'<w:shd {nsdecls("w")} w:fill="{bg_fill}"/>')
            tcPr.append(shd)
            p = row_cells[c_idx].paragraphs[0]
            if c_idx == 1:
                p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            else:
                p.alignment = WD_ALIGN_PARAGRAPH.LEFT
            for r in p.runs:
                r.font.name = 'Arial'
                r.font.size = Pt(8.5)
                r.font.color.rgb = C_CHARCOAL
                
    if widths:
        for row in tbl.rows:
            for idx, width in enumerate(widths):
                row.cells[idx].width = Inches(width)

# ----------------- DOCUMENT BODY -----------------
add_header(
    "Cyber-Forensic Keyword Inventory & Scoring Weights Specification",
    "Master Detection Catalog: 497 Betting Rules + 1,032 Transaction Rules = 1,529 Detection Rules"
)

add_callout(
    "This technical specification details the complete detection taxonomy powering the Automated Cyber-Forensic Video & Web Intelligence Platform. "
    "To guarantee 100% legal admissibility under Section 65B of the Indian Evidence Act, scoring is entirely deterministic and rule-bound: "
    "quantitative scores are derived from mathematical equations and explicit keyword weights, eliminating generative AI hallucinations.",
    title="EXECUTIVE ARCHITECTURAL MANDATE"
)

# SECTION 1
add_heading_1("1. Master Betting & Wagering Signal Keywords Table (497 Rules)")
add_body(
    "In the betting classification engine (rules/bettingSignals.json · engine/betting_classifier.py), keywords carry explicit integer weights. "
    "When detected in OCR streams or UI text, weights accumulate into a raw score that maps onto an exponential saturation curve: "
    "S_gamb = 100 × (1 - exp(-Raw / 35.0)). Below is the complete catalog across all 14 weight tiers plus the sportsbook decimal odds regex engine:"
)

betting_rows = [
    [
        "Tier-1 Prohibited Syndicates & Primary Target Brands:\n"
        "bet365, stake, 1xbet, parimatch, betway, betfair, dafabet, 10cric, melbet, mostbet, 1win, betwinner, megaparimatch, fairplay, lotus365, skyexchange, diamondexch, reddyanna, mahadev book",
        "19 keywords",
        "40 points\n(Instant primary trigger; proves illegal syndicate brand presence)"
    ],
    [
        "Tier-2 Major Bookmakers, Exchange Hubs & Mirror Platforms:\n"
        "draftkings, fanduel, betmgm, rajabets, linebet, pin-up, pinup casino, pinup lottery, lasers247, 22bet, 888sport, unibet, bwin, pinnacle, sbobet, betvictor, fun88, batery, khelraja, indibet, purewin, vave, rollbit, sportsbet.io",
        "24 keywords",
        "38 points\n(High-priority illegal bookmaker / exchange gateway)"
    ],
    [
        "Crypto Wagering Casinos, Fast Crash Games & High-Volume Mobile Apps:\n"
        "bc.game, cloudbet, roobet, duelbits, gamdom, aviator, bcgame, betfury, jetx, spribe, wingo, tiranga, daman game, jalwa, plinko, lucky jet, mines game, dream11, my11circle, crash game, fortunejack, thunderpick",
        "22 keywords",
        "35 points\n(Identifies unhosted crypto wagering & viral real-money crash games)"
    ],
    [
        "Sportsbook Decimal Odds Regex Engine:\n"
        "Pattern: (?<!₹|$|€|£)\\b\\d{1,2}(?:\\.\\d{1,2})\\b in proximity to sports/betting terms (Matches decimal betting odds such as 1.85, 2.10, 3.45)",
        "1 regex engine",
        "30 points\n(Mathematical exchange mechanics; captures active wagering markets)"
    ],
    [
        "Secondary Fantasy Contest Platforms:\n"
        "mpl, mobile premier league, myteam11, playerzpot, ballebaazi, 11wickets",
        "6 keywords",
        "30 points\n(Commercial real-money fantasy contest triggers)"
    ],
    [
        "Casual Real-Money Game Operators:\n"
        "gamezy, real11, winzo, vision11",
        "4 keywords",
        "28 points\n(Multi-game real-money cash tournament platforms)"
    ],
    [
        "Crash Game State & Provably Fair Mechanics:\n"
        "spribe, flew away, provably fair",
        "3 keywords",
        "20 points\n(Specific to Aviator/Crash game multipliers and algorithmic loops)"
    ],
    [
        "High-Confidence Betting History & Bet Slip Controls:\n"
        "my bet history, all bets, cashed out, aviator, my bets, open bets, single bet, settled bets",
        "8 keywords",
        "15 points\n(Direct confirmation of user wagering session & active bet slips)"
    ],
    [
        "Core Wagering Mechanics, Casino Games & Regional Indian Vernacular:\n"
        "• Wagering Actions: place bet, place a bet, bet slip, total stake, potential return, cash betting, sports betting, in-play betting, ipl betting, cricket betting, fixed match, sure shot, live dealer\n"
        "• Prohibited Casino Games: teen patti, andar bahar, roulette, baccarat, blackjack, dragon tiger, jhandi munda, sic bo, craps, lightning dice, hi-lo, crazy time, monopoly live, mega ball\n"
        "• Vernacular Slang (8 Indian Languages):\n"
        "  - Hindi: सट्टा, जुआ, दांव, बाज़ी\n"
        "  - Punjabi: ਸ਼ਰਤ, ਜੂਆ, ਸੱਟਾ\n"
        "  - Telugu: పందెం, బెట్టింగ్, జూదం\n"
        "  - Tamil: சூதாட்டம், பந்தயம்\n"
        "  - Bengali: জুয়া, বাজি\n"
        "  - Malayalam: ചൂതാട്ടം, പന്തയം\n"
        "  - Kannada: ಜೂಜು, ಬೆಟ್ಟಿಂಗ್\n"
        "  - Gujarati: જુગાર, શરત",
        "270 keywords",
        "14 points\n(Core operational gambling vocabulary; defeats multilingual evasion)"
    ],
    [
        "Wagering Controls, Pools & Fantasy Contest Actions:\n"
        "cashout, cash out, create team, select captain, vice captain, prize pool, potential winnings, withdraw winnings, wager, wagering requirement, jackpot, slot game, spin wheel, sportsbook, mega contest, head to head, grand league, small league, multiplier, max payout, entry fee, free entry, bonus cash, winning zone",
        "29 keywords",
        "12 points\n(Commercial mechanics of wagering and paid contest participation)"
    ],
    [
        "Wallet, Cashier & Financial Wagering Actions:\n"
        "rollover requirement, add funds, wallet balance, deposit now, withdraw funds, deposit money, make a deposit, minimum deposit, add money, add cash, withdraw money, make a withdrawal, withdrawal amount, minimum withdrawal, withdrawal time, withdrawal limit, main wallet, bonus wallet, deposit history, withdrawal history, instant payout, instant withdrawal, fast withdrawal, payin, payout, top up, recharge wallet",
        "64 keywords",
        "10 points\n(Identifies financial cashier engagement and wallet funding calls)"
    ],
    [
        "Balances, Reward Points & Crypto Assets:\n"
        "available balance, bonus balance, deposit amount, real money balance, bonus money, points earned, team preview, match contest, leaderboard, free spins, promotional offer, turnover requirement, usdt, usdc, choose currency, crypto deposit, trc20, bep20",
        "33 keywords",
        "8 points\n(Secondary balance indicators and cryptocurrency funding rails)"
    ],
    [
        "Primary Deposit Inducement Lures:\n"
        "first deposit bonus, bet and win",
        "2 keywords",
        "6 points\n(Predatory marketing incentives to deposit real capital)"
    ],
    [
        "General User Acquisition Hooks:\n"
        "sports, refer and earn, welcome bonus, sign up bonus, invitationcode, invitation code, register",
        "7 keywords",
        "5 points\n(Top-of-funnel customer onboarding and referral loop signals)"
    ],
    [
        "Generic Sports Disciplines:\n"
        "football, cricket, tennis, basketball, esports",
        "5 keywords",
        "4 points\n(Contextual athletic disciplines hosting active betting markets)"
    ],
    [
        "SUBTOTAL (Betting Signals Engine)",
        "497 Rules",
        "Weights: 4 to 40 Points (Accumulates into S_gamb saturation curve)"
    ]
]

add_inventory_table(
    ["Keywords (Exact Terms & Representative Phrases)", "Count of Keywords", "Weight / Points Given to Score"],
    betting_rows,
    widths=[3.8, 1.2, 1.9]
)

# SECTION 2
add_heading_1("2. Banking, Payment & Mule Transaction Keywords Table (1,032 Rules)")
add_body(
    "In the transaction intelligence engine (rules/transactionSignals.json · engine/scoring.py), keywords are partitioned into 16 functional roles "
    "and sentence gating engines. Rather than simple addition, these rules govern Context Confidence (1 - 0.88^N), Transaction Likelihood (18.0 × signals), "
    "and strict Tri-Factor Execution Gating (100% proof):"
)

txn_rows = [
    [
        "Direct Mule Identifier Regex Engines:\n"
        "• UPI Virtual Payment Address (VPA) Regex: [a-zA-Z0-9.\\-_]{2,256}@[a-zA-Z]{2,64} (@upi, @ybl, @okhdfcbank, @paytm)\n"
        "• Indian Bank Account + IFSC Regex: ^[A-Z]{4}0[A-Z0-9]{6}$ + 9-18 digit account number\n"
        "• TRC-20 Crypto Address: ^T[A-Za-z1-9]{33}$\n"
        "• Decoded QR Payment URI: upi://pay?pa=...",
        "4 regex engines",
        "35 – 40 points\n(Direct Critical Risk Override: forces S_global ≥ 85.0%; generates Section 102 CrPC freeze exhibits)"
    ],
    [
        "Tri-Factor Execution Concurrence Rule:\n"
        "Concurrence of Proof Reference (utr, rrn, txn id) AND Completion Keyword (successful, completed, confirmed) AND Amount (₹[0-9]+, inr)",
        "Logical Concurrence",
        "100 points\n(Highest evidentiary certainty; confirms transaction status: EXECUTED)"
    ],
    [
        "Sentence-Level Execution Matchers:\n"
        "payment successful, transaction successful, transfer completed, amount credited, order placed successfully, payment confirmed, deposit successful (Fuzzy Levenshtein ratio ≥ 80%)",
        "19 full sentences",
        "95 points\n(Immediate execution status trigger: EXECUTED)"
    ],
    [
        "Transaction Flow Signals (Likelihood Engine):\n"
        "• payment_interface (152): payment, pay, deposit, upi, gpay, phonepe, paytm, netbanking, bank transfer, gateway, cashier, checkout\n"
        "• user_action (54): send, transfer, submit, pay now, click here to pay, confirm\n"
        "• progression (20): proceed, continue, next, verify, authorise",
        "226 keywords",
        "18 points per hit\n(Capped at 85.0 points maximum likelihood; identifies active checkout flow)"
    ],
    [
        "Proof of Payment & Audit Tokens (proof):\n"
        "utr, rrn, reference number, transaction id, txn id, payment ref, bank ref, receipt, acknowledgement, deposit slip, confirmation number",
        "36 keywords",
        "Mandatory Gating Token\n(Required to satisfy the Tri-Factor rule for 100% execution confidence)"
    ],
    [
        "Banking Context Confidence (financial_context):\n"
        "bank, banking, savings account, current account, ifsc, branch, account holder, beneficiary, imps, rtgs, neft, virtual payment address, bank statement, beneficiary name, routing number",
        "144 keywords",
        "Exponential Formula: Base = 1 - 0.88^N\n"
        "• 1 hit: 34 points\n"
        "• 3 hits: 62 points\n"
        "• 6+ hits: 88 points (Absolute Cap)"
    ],
    [
        "Cryptocurrency Context Confidence (crypto_context):\n"
        "crypto wallet, wallet address, public address, usdt, tether, tron, trc20, erc20, binance, polygon, blockchain, txhash, memo, destination tag, deposit crypto",
        "118 keywords",
        "Exponential Formula:\n"
        "• 1 hit: 27 points\n"
        "• 3 hits: 52 points\n"
        "• 6+ hits: 85 points (Absolute Cap)"
    ],
    [
        "Payment Instruction Phrases:\n"
        "scan the qr code, scan and pay, copy upi id, enter utr number, submit screenshot, upload payment proof, enter transaction id, do not close window, click after payment",
        "15 phrases",
        "+20 points boost\n(Proves explicit user direction to transfer funds to mule accounts)"
    ],
    [
        "Soft Execution Verbs & Entities:\n"
        "• Verbs (8): paid, sent, transferred, credited, deposited\n"
        "• Entities (7): payment, transaction, funds, receipt",
        "15 keywords",
        "45 points\n(Triggers INITIATED status if final proof reference is pending)"
    ],
    [
        "Identity & Authentication Tokens (account_kyc):\n"
        "login, register, sign up, otp, verify mobile, pan card, aadhaar, kyc verification, enter password, forgot password",
        "17 keywords",
        "10 points\n(Establishes authenticated session state and user identity flow)"
    ],
    [
        "Legal, Compliance & Licensing Tokens (legal_and_compliance):\n"
        "curacao egaming, malta gaming authority, mga/b2c, terms and conditions, responsible gaming, 18+ only, privacy policy, gambling commission, licensing details",
        "75 keywords",
        "15 points\n(Assesses regulatory deficit and fraudulent offshore licensing claims)"
    ],
    [
        "Off-Platform Redirection & Evasion Links (platform_and_mirrors + noise_domains):\n"
        "t.me, telegram.me, wa.me, whatsapp.com, download app, download apk, direct apk, android package, mirror link, alternate url",
        "74 keywords",
        "25 – 30 points\n(Quantifies Anonymity & Evasion Score S_evas; identifies off-channel evasion)"
    ],
    [
        "Commercial & Informational Suppressors:\n"
        "add to cart, shopping cart, buy now, product details, free shipping, how to, tutorial, guide, wikipedia, news, documentation",
        "140 keywords",
        "Negative / Zero Points\n(Suppresses false positives on legitimate e-commerce and media websites)"
    ],
    [
        "Future Execution Suppressors & Failure Filters:\n"
        "will be executed, can be executed, transaction failed, payment declined, server error, expired, cancelled, rejected",
        "36 sentences",
        "Execution Invalidator\n(Cancels EXECUTED status if failure or future intent is detected)"
    ],
    [
        "Security, Reputation & Support Tokens:\n"
        "scam report, threat report, customer support, live chat, 24/7 help, contact us, ticket",
        "58 keywords",
        "Contextual Intelligence\n(Extracts live support contacts and reputation markers)"
    ],
    [
        "SUBTOTAL (Transaction Signals Engine)",
        "1,032 Rules",
        "Governs: Context (0-88%), Likelihood (0-85%), and Execution (0-100%)"
    ]
]

add_inventory_table(
    ["Keywords (Exact Terms & Representative Phrases)", "Count of Keywords", "Weight / Points Given to Score"],
    txn_rows,
    widths=[3.8, 1.2, 1.9]
)

# SECTION 3
add_heading_1("3. Grand Summary: Rule Count & Scoring Distribution")

summary_rows = [
    ["1. Betting Signals Engine (rules/bettingSignals.json)", "497 Rules", "4 to 40 Points", "S_gamb = 100 × (1 - exp(-Raw / 35.0))"],
    ["2. Transaction Signals Engine (rules/transactionSignals.json)", "1,032 Rules", "Context (34-88 pts), Likelihood (18 pts/sig), Execution (100 pts)", "S_bank = 100·(1 - 0.88^N)·Div + Boost; Tri-Factor Gating"],
    ["TOTAL COMBINED DETECTION RULES", "1,529 Rules", "Orthogonal Risk Vector Architecture", "Section 65B Indian Evidence Act Deterministic Admissibility"]
]

add_inventory_table(
    ["Detection Engine / Signal Source", "Exact Rule Count", "Scoring Weight Impact", "Mathematical Normalization Method"],
    summary_rows,
    widths=[2.4, 1.1, 1.7, 1.7]
)

add_body(
    "\nKey Takeaway: The combination of 497 betting rules and 1,032 transaction rules guarantees that every platform state—from sports lobby browsing "
    "to dynamic UPI mule cashier execution—is evaluated using verifiable mathematical models, ensuring absolute repeatability and forensic certitude in court.",
    bold_prefix="Judicial Admissibility Conclusion: ", italic=True
)

doc.save(DOCX_PATH)
print(f"[OK] Word Document successfully generated: {DOCX_PATH}")

# Convert to PDF via LibreOffice
try:
    cmd = [
        "libreoffice", "--headless", "--convert-to", "pdf", DOCX_PATH,
        "--outdir", "/home/satyam/gaming-app-analysis/video-analysis-dashboard"
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    if res.returncode == 0:
        print(f"[OK] Camera-Ready PDF successfully generated: {PDF_PATH}")
    else:
        print(f"[WARNING] LibreOffice conversion warning: {res.stderr}")
except Exception as e:
    print(f"[WARNING] LibreOffice conversion failed: {e}")

print("Keywords Catalog generation process completed!")
