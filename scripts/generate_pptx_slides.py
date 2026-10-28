#!/usr/bin/env python3
"""
Professional Presentation Generator for MeitY Officials Meeting (04 Nov 2026)
Topic: Manual Investigation vs. Autonomous UX Profiling & Behavioral Analysis Framework
Generates a widescreen 16:9 executive presentation deck using python-pptx.
"""

import os
from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.enum.shapes import MSO_SHAPE

# --- Color Palette (Executive Dark Theme) ---
COLOR_BG = RGBColor(15, 23, 42)          # Slate 900
COLOR_CARD = RGBColor(30, 41, 59)        # Slate 800
COLOR_CARD_BORDER = RGBColor(51, 65, 85) # Slate 700
COLOR_PRIMARY = RGBColor(59, 130, 246)   # Blue 500
COLOR_CYAN = RGBColor(6, 182, 212)       # Cyan 500
COLOR_EMERALD = RGBColor(16, 185, 129)   # Emerald 500
COLOR_AMBER = RGBColor(245, 158, 11)     # Amber 500
COLOR_ROSE = RGBColor(239, 68, 68)       # Rose 500
COLOR_TEXT_WHITE = RGBColor(248, 250, 252) # Slate 50
COLOR_TEXT_MUTED = RGBColor(148, 163, 184) # Slate 400
COLOR_TEXT_SUB = RGBColor(203, 213, 225)   # Slate 300

FONT_MAIN = "Calibri"

def set_slide_background(slide, prs):
    bg_shape = slide.shapes.add_shape(
        MSO_SHAPE.RECTANGLE, 0, 0, prs.slide_width, prs.slide_height
    )
    bg_shape.fill.solid()
    bg_shape.fill.fore_color.rgb = COLOR_BG
    bg_shape.line.fill.background()
    return bg_shape

def add_header(slide, tag_text: str, title_text: str, prs):
    # Tag / Category
    tag_box = slide.shapes.add_textbox(Inches(0.8), Inches(0.5), Inches(11.7), Inches(0.4))
    tf_tag = tag_box.text_frame
    tf_tag.word_wrap = True
    p_tag = tf_tag.paragraphs[0]
    p_tag.text = tag_text.upper()
    p_tag.font.name = FONT_MAIN
    p_tag.font.size = Pt(11)
    p_tag.font.bold = True
    p_tag.font.color.rgb = COLOR_CYAN

    # Main Slide Title
    title_box = slide.shapes.add_textbox(Inches(0.8), Inches(0.85), Inches(11.7), Inches(0.7))
    tf_title = title_box.text_frame
    tf_title.word_wrap = True
    p_title = tf_title.paragraphs[0]
    p_title.text = title_text
    p_title.font.name = FONT_MAIN
    p_title.font.size = Pt(24)
    p_title.font.bold = True
    p_title.font.color.rgb = COLOR_TEXT_WHITE

    # Horizontal Divider Line
    line = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0.8), Inches(1.55), Inches(11.7), Inches(0.02))
    line.fill.solid()
    line.fill.fore_color.rgb = COLOR_CARD_BORDER
    line.line.fill.background()

def add_card(slide, left, top, width, height, title, items, border_color=COLOR_CARD_BORDER, title_color=COLOR_CYAN):
    card = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, left, top, width, height)
    card.fill.solid()
    card.fill.fore_color.rgb = COLOR_CARD
    card.line.color.rgb = border_color
    card.line.width = Pt(1.5)

    tf = card.text_frame
    tf.word_wrap = True
    tf.margin_left = Inches(0.25)
    tf.margin_right = Inches(0.25)
    tf.margin_top = Inches(0.2)
    tf.margin_bottom = Inches(0.2)

    p0 = tf.paragraphs[0]
    p0.text = title
    p0.font.name = FONT_MAIN
    p0.font.size = Pt(16)
    p0.font.bold = True
    p0.font.color.rgb = title_color
    p0.space_after = Pt(8)

    for item in items:
        p = tf.add_paragraph()
        p.text = "• " + item
        p.font.name = FONT_MAIN
        p.font.size = Pt(12)
        p.font.color.rgb = COLOR_TEXT_SUB
        p.space_after = Pt(6)
    return card

def build_presentation(output_path: str):
    prs = Presentation()
    # 16:9 Widescreen
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    blank_layout = prs.slide_layouts[6]

    # ==========================================
    # SLIDE 1: Title Slide
    # ==========================================
    s1 = prs.slides.add_slide(blank_layout)
    set_slide_background(s1, prs)

    # Decorative top glow bar
    bar = s1.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, prs.slide_width, Inches(0.1))
    bar.fill.solid()
    bar.fill.fore_color.rgb = COLOR_PRIMARY
    bar.line.fill.background()

    # Main Title Container
    tbox = s1.shapes.add_textbox(Inches(1.2), Inches(1.8), Inches(10.9), Inches(3.2))
    tf1 = tbox.text_frame
    tf1.word_wrap = True

    p_badge = tf1.paragraphs[0]
    p_badge.text = "TECHNICAL ASSESSMENT & DEMONSTRATION"
    p_badge.font.name = FONT_MAIN
    p_badge.font.size = Pt(13)
    p_badge.font.bold = True
    p_badge.font.color.rgb = COLOR_CYAN
    p_badge.space_after = Pt(12)

    p_main = tf1.add_paragraph()
    p_main.text = "Autonomous UX Profiling & Behavioral Analysis Framework"
    p_main.font.name = FONT_MAIN
    p_main.font.size = Pt(36)
    p_main.font.bold = True
    p_main.font.color.rgb = COLOR_TEXT_WHITE
    p_main.space_after = Pt(12)

    p_sub = tf1.add_paragraph()
    p_sub.text = "Automated Evidence Extraction, Financial Rail Interception & Mirror Fleet Intelligence for Gaming & Wagering Platforms"
    p_sub.font.name = FONT_MAIN
    p_sub.font.size = Pt(16)
    p_sub.font.color.rgb = COLOR_TEXT_SUB

    # Presenter Details Card
    p_card = s1.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(1.2), Inches(5.2), Inches(10.9), Inches(1.3))
    p_card.fill.solid()
    p_card.fill.fore_color.rgb = COLOR_CARD
    p_card.line.color.rgb = COLOR_CARD_BORDER
    p_card.line.width = Pt(1)

    tf_p = p_card.text_frame
    tf_p.word_wrap = True
    tf_p.margin_left = Inches(0.3)
    tf_p.margin_top = Inches(0.2)

    p_dt = tf_p.paragraphs[0]
    p_dt.text = "Presenter: Satyam (Core Framework Engineer)   |   Date: 04 November 2026   |   Version: 1.0 (Enterprise)"
    p_dt.font.name = FONT_MAIN
    p_dt.font.size = Pt(13)
    p_dt.font.bold = True
    p_dt.font.color.rgb = COLOR_TEXT_WHITE
    p_dt.space_after = Pt(4)

    p_obj = tf_p.add_paragraph()
    p_obj.text = "Objective: Demonstrating the transition from slow, error-prone manual investigation to high-speed, scalable autonomous intelligence."
    p_obj.font.name = FONT_MAIN
    p_obj.font.size = Pt(12)
    p_obj.font.color.rgb = COLOR_TEXT_MUTED

    # ==========================================
    # SLIDE 2: The National Challenge & Threat Landscape
    # ==========================================
    s2 = prs.slides.add_slide(blank_layout)
    set_slide_background(s2, prs)
    add_header(s2, "Context & Problem Statement", "The National Challenge: Illegal Online Wagering Networks", prs)

    add_card(s2, Inches(0.8), Inches(1.9), Inches(3.6), Inches(5.0),
             "Exploitation of Financial Rails", [
                 "Pervasive abuse of domestic UPI handles and corporate current bank accounts.",
                 "Dynamic QR codes rendered on short-lived 5 to 10-minute timers to evade detection.",
                 "Rapid cycling through temporary mule bank accounts across private and PSU banks.",
                 "Emergence of high-volume cryptocurrency gateways (USDT-TRC20, BTC, ETH)."
             ], border_color=COLOR_ROSE, title_color=COLOR_ROSE)

    add_card(s2, Inches(4.8), Inches(1.9), Inches(3.6), Inches(5.0),
             "The 'Whack-a-Mole' Evasion", [
                 "Operators deploy 10 to 20 clone mirror domains per wagering brand.",
                 "When domain-A is blocked, domain-B is activated within minutes via Telegram.",
                 "Automated bot-defense systems (Cloudflare, CAPTCHAs, FingerprintJS) block crawlers.",
                 "Device-level cloaking: payment cashiers are hidden from standard desktop browsers."
             ], border_color=COLOR_AMBER, title_color=COLOR_AMBER)

    add_card(s2, Inches(8.8), Inches(1.9), Inches(3.6), Inches(5.0),
             "Regulatory & Evidentiary Need", [
                 "Enforcement requires court-ready, cryptographically verifiable proof.",
                 "Immediate requirement: freeze illicit beneficiary VPAs before funds are siphoned.",
                 "Proactive requirement: discover and block entire mirror fleets in a single order.",
                 "Scale imperative: handling hundreds of new suspicious domains reported daily."
             ], border_color=COLOR_EMERALD, title_color=COLOR_EMERALD)

    # ==========================================
    # SLIDE 3: The Manual Investigation Workflow (Current State)
    # ==========================================
    s3 = prs.slides.add_slide(blank_layout)
    set_slide_background(s3, prs)
    add_header(s3, "Current Operational Reality", "Manual Investigation: A 5-Step Bottleneck Workflow", prs)

    steps = [
        ("Step 1: Access", ["Officer opens URL on PC.", "Often blocked by bot shields or mobile cloaking.", "Time: 15–30 mins"]),
        ("Step 2: Sign-Up", ["Manually enters phone & OTP.", "Burns personal/test SIM cards.", "Manual captcha solving.", "Time: 20–30 mins"]),
        ("Step 3: Play & Browse", ["Navigates casino lobbies.", "Manually screen records video.", "Clicks games to verify bets.", "Time: 30–45 mins"]),
        ("Step 4: Cashier Capture", ["Finds deposit section.", "Takes screenshots of QR/UPI.", "Transcribes beneficiary VPAs.", "Time: 30–45 mins"]),
        ("Step 5: Report Writing", ["Crops images into MS Word.", "Calculates SHA-256 hashes.", "Formats 15-page dossier.", "Time: 60–90 mins"]),
    ]

    for i, (title, items) in enumerate(steps):
        left = Inches(0.8 + i * 2.4)
        add_card(s3, left, Inches(1.9), Inches(2.2), Inches(4.0), title, items, border_color=COLOR_CARD_BORDER, title_color=COLOR_PRIMARY)

    # Bottom Callout Bar
    callout = s3.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(0.8), Inches(6.1), Inches(11.7), Inches(0.9))
    callout.fill.solid()
    callout.fill.fore_color.rgb = COLOR_CARD
    callout.line.color.rgb = COLOR_ROSE
    callout.line.width = Pt(1.5)
    tf_c = callout.text_frame
    p_c = tf_c.paragraphs[0]
    p_c.text = "CRITICAL BOTTLENECK: Total Investigation Time = 3 to 5 Hours per Website (Maximum 2–3 sites per officer daily)."
    p_c.font.name = FONT_MAIN
    p_c.font.size = Pt(14)
    p_c.font.bold = True
    p_c.font.color.rgb = COLOR_ROSE

    # ==========================================
    # SLIDE 4: Critical Bottlenecks of the Manual Approach
    # ==========================================
    s4 = prs.slides.add_slide(blank_layout)
    set_slide_background(s4, prs)
    add_header(s4, "Operational Vulnerabilities", "Why the Manual Approach Cannot Keep Pace", prs)

    add_card(s4, Inches(0.8), Inches(1.9), Inches(5.6), Inches(2.4),
             "1. Severe Velocity Deficit", [
                 "Manual investigations take 180 to 300 minutes per target.",
                 "Mule bank accounts and QR codes rotate every 15 to 30 minutes.",
                 "By the time a report is completed, the payment rail has already expired."
             ], border_color=COLOR_ROSE, title_color=COLOR_ROSE)

    add_card(s4, Inches(6.8), Inches(1.9), Inches(5.6), Inches(2.4),
             "2. Mobile Device Cloaking Evasion", [
                 "Operators serve benign text or 404 errors to desktop office browsers.",
                 "Real gambling lobbies and deposit buttons only trigger on authentic touch gestures.",
                 "Manual analysts without specialized mobile emulation miss the true evidence."
             ], border_color=COLOR_AMBER, title_color=COLOR_AMBER)

    add_card(s4, Inches(0.8), Inches(4.6), Inches(5.6), Inches(2.4),
             "3. Single-Domain Myopia ('Whack-a-Mole')", [
                 "Manual analysts only investigate the single reported URL.",
                 "Operators maintain 10+ backup mirror domains ready to redirect instantly.",
                 "Blocking one domain produces zero friction for the illegal operator."
             ], border_color=COLOR_AMBER, title_color=COLOR_AMBER)

    add_card(s4, Inches(6.8), Inches(4.6), Inches(5.6), Inches(2.4),
             "4. Evidentiary Inconsistency", [
                 "Reports vary widely in quality and format across different analysts.",
                 "Screenshots frequently miss underlying payment gateway webhook URLs.",
                 "Lack of standardized continuous video recording weakens legal defensibility."
             ], border_color=COLOR_ROSE, title_color=COLOR_ROSE)

    # ==========================================
    # SLIDE 5: The Autonomous Solution Architecture
    # ==========================================
    s5 = prs.slides.add_slide(blank_layout)
    set_slide_background(s5, prs)
    add_header(s5, "System Architecture", "The Autonomous UX Profiling & Behavioral Analysis Engine", prs)

    add_card(s5, Inches(0.8), Inches(1.9), Inches(3.6), Inches(5.0),
             "1. Autonomous Interaction", [
                 "Stealth Playwright Crawler with mobile emulation and touch gesture synthesis.",
                 "DOM-First Automation: Instant clicks on HTML buttons, forms & navigation bars.",
                 "OmniParser Visual AI Fallback: Screen-parsing vision model for Canvas & obfuscated WebViews.",
                 "Automated Seed Account Pool: Programmatic login & OTP verification workflows."
             ], border_color=COLOR_PRIMARY, title_color=COLOR_CYAN)

    add_card(s5, Inches(4.8), Inches(1.9), Inches(3.6), Inches(5.0),
             "2. Real-Time Telemetry & Interception", [
                 "Live Network Interceptor: Captures background XHR/Fetch webhooks and payment APIs.",
                 "Continuous HD Screencast: Records complete user journey without interruption.",
                 "FFmpeg Interaction Segmenter: Automatic scene cuts for Registration, Gameplay & Cashier.",
                 "APK Hunter: Extracts Android APK packages and unmasks hidden API endpoints."
             ], border_color=COLOR_PRIMARY, title_color=COLOR_CYAN)

    add_card(s5, Inches(8.8), Inches(1.9), Inches(3.6), Inches(5.0),
             "3. Intelligence & Reporting", [
                 "Computer Vision QR Decoder: Decodes UPI QR codes to standard NPCI URIs.",
                 "Entity Extraction: Automated classification of UPI IDs, bank accounts & IFSC.",
                 "Mirror Fleet Radar: Certificate Transparency scanning (crt.sh) & JARM TLS fingerprinting.",
                 "1-Click Standardized Reports: Automated 15-page court dossiers with SHA-256 hashes."
             ], border_color=COLOR_EMERALD, title_color=COLOR_EMERALD)

    # ==========================================
    # SLIDE 6: Financial Rail Interception & QR Decoding
    # ==========================================
    s6 = prs.slides.add_slide(blank_layout)
    set_slide_background(s6, prs)
    add_header(s6, "Core Technological Capability", "Ground-Truth Financial Rail Interception", prs)

    add_card(s6, Inches(0.8), Inches(1.9), Inches(5.6), Inches(5.0),
             "Automated UPI & QR Code Decoder", [
                 "Industrial-Grade Multi-Engine Scanner (pyzbar + zxingcpp + OpenCV).",
                 "Eliminates false positives: Requires rigorous Reed-Solomon checksum verification.",
                 "Instant NPCI Schema Extraction:",
                 "  • Beneficiary Virtual Payment Address (VPA / UPI ID)",
                 "  • Payee Merchant Name (pn=...)",
                 "  • Transaction Reference & Order Number (tr=...)",
                 "  • Requested Deposit Amount & Currency (am=..., cu=INR)",
                 "Captures proof keyframes and crops scannable QR images directly into evidence tables."
             ], border_color=COLOR_EMERALD, title_color=COLOR_EMERALD)

    add_card(s6, Inches(6.8), Inches(1.9), Inches(5.6), Inches(5.0),
             "Purpose Attribution Nexus", [
                 "The Legal Challenge: Operators falsely claim to be benign gaming or e-commerce blogs.",
                 "Our Solution: A mathematical temporal correlation algorithm.",
                 "Continuous Correlation:",
                 "  • Logs active game rounds (Roulette, Teen Patti, Satta charts, Sportsbook).",
                 "  • Records exact millisecond timestamp when cashier deposit button is clicked.",
                 "  • Proves the payment request was generated solely to fund illegal betting rounds.",
                 "Generates legally indisputable evidence linking gameplay directly to financial rails."
             ], border_color=COLOR_CYAN, title_color=COLOR_CYAN)

    # ==========================================
    # SLIDE 7: Solving Whack-a-Mole (Mirror Fleet & Affiliate Radar)
    # ==========================================
    s7 = prs.slides.add_slide(blank_layout)
    set_slide_background(s7, prs)
    add_header(s7, "Proactive Threat Intelligence", "Neutralizing the 'Whack-a-Mole' Evasion Strategy", prs)

    add_card(s7, Inches(0.8), Inches(1.9), Inches(5.6), Inches(5.0),
             "Mirror Fleet & DGA Radar", [
                 "Real-Time Certificate Transparency (crt.sh):",
                 "  • Monitors global SSL certificate issuance for brand permutations.",
                 "  • Unmasks newly registered sister domains days before public promotion.",
                 "Hardware & Server Fingerprinting:",
                 "  • Calculates 62-character JARM TLS signatures.",
                 "  • Hashes website favicons using MurmurHash3 to locate identical servers on Shodan.",
                 "Domain Generation Algorithm (DGA) Engine:",
                 "  • Predicts the operator's next 10–20 domain hopping names.",
                 "Impact: Regulators can block the entire syndicate network in a single action."
             ], border_color=COLOR_PRIMARY, title_color=COLOR_CYAN)

    add_card(s7, Inches(6.8), Inches(1.9), Inches(5.6), Inches(5.0),
             "Affiliate & Promoter Ingress Radar", [
                 "Promoter Funnel De-Anonymization:",
                 "  • Intercepts URL marketing tokens: btag, affid, ref, promo.",
                 "  • Unmasks Telegram channels, YouTube influencers & prediction tipsters.",
                 "Audience Traffic Scale Intelligence:",
                 "  • Models monthly traffic volume (SimilarWeb-style empirical estimates).",
                 "  • Ingress channel split: Direct, Social, Organic & Referral.",
                 "  • Geographic distribution: Proves primary targeting of Indian domestic users.",
                 "Enables law enforcement to target the promoter syndicates feeding the platforms."
             ], border_color=COLOR_AMBER, title_color=COLOR_AMBER)

    # ==========================================
    # SLIDE 8: Platform Relationship & Similarity Engine
    # ==========================================
    s8 = prs.slides.add_slide(blank_layout)
    set_slide_background(s8, prs)
    add_header(s8, "Syndicate Disambiguation", "Platform Similarity & Network Intelligence", prs)

    add_card(s8, Inches(0.8), Inches(1.9), Inches(5.6), Inches(2.4),
             "Score A: Same Operator / Entity", [
                 "Correlates infrastructure ownership across 50+ technical parameters.",
                 "Matches shared payment merchant IDs, common mule bank accounts, and identical SSL certificates.",
                 "Proves that multiple seemingly independent websites belong to the same syndicate."
             ], border_color=COLOR_ROSE, title_color=COLOR_ROSE)

    add_card(s8, Inches(6.8), Inches(1.9), Inches(5.6), Inches(2.4),
             "Score B: Same White-Label Software", [
                 "Differentiates between the platform owner and commercial casino software providers.",
                 "Identifies shared third-party game vendor integrations (Evolution, Pragmatic, Ezugi).",
                 "Prevents misattribution between software vendors and financial beneficiaries."
             ], border_color=COLOR_CYAN, title_color=COLOR_CYAN)

    add_card(s8, Inches(0.8), Inches(4.6), Inches(5.6), Inches(2.4),
             "Visual dHash Fingerprinting", [
                 "Applies perceptual image hashing (difference hash) to homepage keyframes.",
                 "Detects identical cloned visual layouts even if colors or logos are modified.",
                 "Instantly matches newly launched scam clones to existing case profiles."
             ], border_color=COLOR_AMBER, title_color=COLOR_AMBER)

    add_card(s8, Inches(6.8), Inches(4.6), Inches(5.6), Inches(2.4),
             "Interactive Relationship Graph", [
                 "Visualizes the web of interconnected domains, cashiers, and promoters.",
                 "Reveals central financial nodes shared across dozens of wagering websites.",
                 "Provides senior officials with high-level visual evidence of syndicate hierarchy."
             ], border_color=COLOR_EMERALD, title_color=COLOR_EMERALD)

    # ==========================================
    # SLIDE 9: Automated Standardized Evidence Reporting
    # ==========================================
    s9 = prs.slides.add_slide(blank_layout)
    set_slide_background(s9, prs)
    add_header(s9, "Evidentiary Standard", "1-Click Standardized 15-Page Technical Assessment Dossier", prs)

    add_card(s9, Inches(0.8), Inches(1.9), Inches(5.6), Inches(5.0),
             "Report Contents & Structure", [
                 "Section 1: Executive Summary & Legal Platform Verdict.",
                 "Section 2: Technical Platform Profile (Domain, IP, ASN, Hosting, Registrar).",
                 "Section 3: Comprehensive Banking & Financial Rail Findings.",
                 "Section 4: Keyframe-by-Keyframe Annotated Evidence Log.",
                 "Section 5: Purpose Attribution Matrix (Game ➔ Payment Proof).",
                 "Section 6: Mirror Fleet & Threat Association Summary.",
                 "Section 7: Cryptographic Chain of Custody (SHA-256 Hashes for every file).",
                 "Formats: 1-Click DOCX, High-Res PDF with Page Viewer & Standalone HTML."
             ], border_color=COLOR_PRIMARY, title_color=COLOR_CYAN)

    add_card(s9, Inches(6.8), Inches(1.9), Inches(5.6), Inches(5.0),
             "Legal & Regulatory Defensibility", [
                 "Zero Human Subjectivity: All data is extracted directly from live runtime telemetry.",
                 "Cryptographic Integrity: Every video recording, frame, and text transcript is SHA-256 hashed.",
                 "NPCI Standard Compliance: Banking evidence follows official UPI payment specifications.",
                 "Automated Page Manifest: In-console document viewer allows instant verification before submission.",
                 "Standardized Naming Convention:",
                 "  e.g., Web-OGAI_2026_90-25062026-Khelo24match-28Oct2026",
                 "Ensures flawless case tracking across law enforcement and regulatory databases."
             ], border_color=COLOR_EMERALD, title_color=COLOR_EMERALD)

    # ==========================================
    # SLIDE 10: Head-to-Head Comparison Table (The Killer Slide)
    # ==========================================
    s10 = prs.slides.add_slide(blank_layout)
    set_slide_background(s10, prs)
    add_header(s10, "Performance Comparison", "Manual Investigation vs. Autonomous Framework", prs)

    # Add Table
    rows = 8
    cols = 4
    left = Inches(0.8)
    top = Inches(1.8)
    width = Inches(11.7)
    height = Inches(5.0)

    table_shape = s10.shapes.add_table(rows, cols, left, top, width, height)
    table = table_shape.table
    table.columns[0].width = Inches(2.6)
    table.columns[1].width = Inches(3.4)
    table.columns[2].width = Inches(3.7)
    table.columns[3].width = Inches(2.0)

    headers = ["Investigation Dimension", "Manual Investigation", "Autonomous Framework", "Advantage"]
    for j, h in enumerate(headers):
        cell = table.cell(0, j)
        cell.text = h
        cell.fill.solid()
        cell.fill.fore_color.rgb = COLOR_CARD
        for p in cell.text_frame.paragraphs:
            p.font.name = FONT_MAIN
            p.font.size = Pt(13)
            p.font.bold = True
            p.font.color.rgb = COLOR_CYAN

    data = [
        ("Investigation Velocity", "3 to 5 hours per website", "3 to 5 minutes per website", "50x Faster"),
        ("Operational Scale", "2–3 targets / analyst / day", "100+ targets / day per server", "30x–50x Scale"),
        ("Payment Rail Interception", "Manual screenshots; misses APIs", "Captures live webhooks, VPAs & QRs", ">95% Capture Rate"),
        ("Anti-Bot & Cloaking Evasion", "Easily blocked by Cloudflare/IP bans", "Stealth mobile gestures & seed pool", "Zero Blockers"),
        ("Whack-a-Mole Neutralization", "Single-domain reactive blocking", "Discovers 10+ sister mirrors via crt.sh", "Whole-Fleet Blocking"),
        ("Report Compilation", "60–90 mins manual Word typing", "Instant 1-click DOCX/PDF generation", "Immediate Availability"),
        ("Software Licensing Cost", "High recurring commercial API fees", "100% Free Open Telemetry & Local AI", "Zero Recurring Cost"),
    ]

    for i, row in enumerate(data):
        for j, val in enumerate(row):
            cell = table.cell(i + 1, j)
            cell.text = val
            cell.fill.solid()
            cell.fill.fore_color.rgb = COLOR_CARD if i % 2 == 0 else COLOR_BG
            for p in cell.text_frame.paragraphs:
                p.font.name = FONT_MAIN
                p.font.size = Pt(11)
                if j == 0:
                    p.font.bold = True
                    p.font.color.rgb = COLOR_TEXT_WHITE
                elif j == 1:
                    p.font.color.rgb = COLOR_ROSE
                elif j == 2:
                    p.font.color.rgb = COLOR_EMERALD
                elif j == 3:
                    p.font.bold = True
                    p.font.color.rgb = COLOR_CYAN

    # ==========================================
    # SLIDE 11: Operational Impact & Real Case Statistics
    # ==========================================
    s11 = prs.slides.add_slide(blank_layout)
    set_slide_background(s11, prs)
    add_header(s11, "Proven Track Record", "Operational Track Record & Live System Metrics", prs)

    stat_cards = [
        ("480+", "Investigated Targets", "Over 480 suspicious gaming & wagering domains fully analyzed and cataloged."),
        ("98%+", "Attribution Accuracy", "Accurate differentiation between active wagering platforms and benign blogs."),
        ("3,200+", "Financial Rails Unmasked", "Direct extraction of beneficiary VPAs, bank accounts, and crypto wallets."),
        ("50x", "Velocity Acceleration", "Reduced investigation lifecycle from 4 hours down to under 5 minutes."),
    ]

    for i, (metric, label, desc) in enumerate(stat_cards):
        left = Inches(0.8 + i * 3.0)
        card = s11.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, left, Inches(1.9), Inches(2.7), Inches(2.5))
        card.fill.solid()
        card.fill.fore_color.rgb = COLOR_CARD
        card.line.color.rgb = COLOR_PRIMARY
        card.line.width = Pt(1.5)

        tf = card.text_frame
        tf.word_wrap = True
        tf.margin_left = Inches(0.2)
        tf.margin_top = Inches(0.2)

        p_m = tf.paragraphs[0]
        p_m.text = metric
        p_m.font.name = FONT_MAIN
        p_m.font.size = Pt(36)
        p_m.font.bold = True
        p_m.font.color.rgb = COLOR_CYAN
        p_m.space_after = Pt(4)

        p_l = tf.add_paragraph()
        p_l.text = label
        p_l.font.name = FONT_MAIN
        p_l.font.size = Pt(14)
        p_l.font.bold = True
        p_l.font.color.rgb = COLOR_TEXT_WHITE
        p_l.space_after = Pt(8)

        p_d = tf.add_paragraph()
        p_d.text = desc
        p_d.font.name = FONT_MAIN
        p_d.font.size = Pt(11)
        p_d.font.color.rgb = COLOR_TEXT_MUTED

    # Bottom Implementation Box
    bot_card = s11.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(0.8), Inches(4.7), Inches(11.7), Inches(2.2))
    bot_card.fill.solid()
    bot_card.fill.fore_color.rgb = COLOR_CARD
    bot_card.line.color.rgb = COLOR_CARD_BORDER

    tf_b = bot_card.text_frame
    tf_b.word_wrap = True
    tf_b.margin_left = Inches(0.3)
    tf_b.margin_top = Inches(0.2)

    p_bt = tf_b.paragraphs[0]
    p_bt.text = "Enterprise-Grade Deployment Readiness:"
    p_bt.font.name = FONT_MAIN
    p_bt.font.size = Pt(15)
    p_bt.font.bold = True
    p_bt.font.color.rgb = COLOR_EMERALD
    p_bt.space_after = Pt(6)

    bullets = [
        "Backend Architecture: High-performance Python FastAPI engine with asynchronous subprocess workers.",
        "Database Architecture: Robust PostgreSQL 16 relational store with structured disk file evidence repository.",
        "Analyst Command Center: Next.js 16 + React 19 web console with real-time telemetry, video streaming & interactive ECharts.",
        "Independent & Self-Contained: Zero external proprietary dependencies; runs fully on sovereign, self-hosted infrastructure."
    ]
    for b in bullets:
        p = tf_b.add_paragraph()
        p.text = "• " + b
        p.font.name = FONT_MAIN
        p.font.size = Pt(11)
        p.font.color.rgb = COLOR_TEXT_SUB
        p.space_after = Pt(3)

    # ==========================================
    # SLIDE 12: Live Demonstration & Summary
    # ==========================================
    s12 = prs.slides.add_slide(blank_layout)
    set_slide_background(s12, prs)
    add_header(s12, "Interactive Demonstration", "Live System Demonstration & Strategic Conclusion", prs)

    add_card(s12, Inches(0.8), Inches(1.9), Inches(5.6), Inches(4.2),
             "Demonstration Walkthrough (3 Minutes)", [
                 "1. Target Submission & Crawl Initiation: Observe autonomous stealth mobile navigation.",
                 "2. Ground-Truth Financial Interception: Live capture of UPI VPAs & decoded QR payment code.",
                 "3. Purpose Attribution: Video segment correlation showing direct betting ➔ deposit trigger.",
                 "4. Mirror Fleet Radar: Discovery of 10+ live sister clone mirrors via crt.sh logs.",
                 "5. Instant Evidence Export: Download of the standardized 15-page court assessment dossier."
             ], border_color=COLOR_CYAN, title_color=COLOR_CYAN)

    add_card(s12, Inches(6.8), Inches(1.9), Inches(5.6), Inches(4.2),
             "Strategic Takeaway for the Ministry", [
                 "Transforms Enforcement: Shifts cyber-investigation from a slow, reactive chore to a proactive, automated intelligence operation.",
                 "Scalable Defense: Provides the national infrastructure required to neutralize thousands of illegal wagering mirrors every month.",
                 "Actionable Financial Freezing: Delivers immediate, verified beneficiary VPAs to banking regulators for rapid fund freezing.",
                 "Sovereign & Cost-Effective: Built entirely on open telemetry and self-hosted AI with zero recurring software licensing costs."
             ], border_color=COLOR_EMERALD, title_color=COLOR_EMERALD)

    # Bottom Thank You Banner
    ty_card = s12.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(0.8), Inches(6.3), Inches(11.7), Inches(0.7))
    ty_card.fill.solid()
    ty_card.fill.fore_color.rgb = COLOR_PRIMARY
    ty_card.line.fill.background()
    tf_ty = ty_card.text_frame
    p_ty = tf_ty.paragraphs[0]
    p_ty.text = "Thank You. Open for Questions & Technical Discussion."
    p_ty.alignment = PP_ALIGN.CENTER
    p_ty.font.name = FONT_MAIN
    p_ty.font.size = Pt(16)
    p_ty.font.bold = True
    p_ty.font.color.rgb = COLOR_TEXT_WHITE

    # Save presentation
    prs.save(output_path)
    print(f"[SUCCESS] PowerPoint presentation generated: {output_path}")

if __name__ == "__main__":
    out_file = "/home/satyam/gaming-app-analysis/video-analysis-dashboard/Autonomous_UX_Profiling_Framework_Presentation.pptx"
    build_presentation(out_file)
