#!/usr/bin/env python3
"""
Executive Presentation Generator: Manual Investigation vs. Automated Framework
Tailored for Senior Leadership & Non-Technical Officials
Generates a widescreen 16:9 PowerPoint (.pptx) presentation using clean, simple language.
"""

import os
from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN
from pptx.enum.shapes import MSO_SHAPE

# --- Executive Color Palette ---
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
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    blank_layout = prs.slide_layouts[6]

    # ==========================================
    # SLIDE 1: Title Slide
    # ==========================================
    s1 = prs.slides.add_slide(blank_layout)
    set_slide_background(s1, prs)

    bar = s1.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, prs.slide_width, Inches(0.1))
    bar.fill.solid()
    bar.fill.fore_color.rgb = COLOR_PRIMARY
    bar.line.fill.background()

    tbox = s1.shapes.add_textbox(Inches(1.2), Inches(1.8), Inches(10.9), Inches(3.2))
    tf1 = tbox.text_frame
    tf1.word_wrap = True

    p_badge = tf1.paragraphs[0]
    p_badge.text = "STRATEGIC BRIEFING & DEMONSTRATION"
    p_badge.font.name = FONT_MAIN
    p_badge.font.size = Pt(13)
    p_badge.font.bold = True
    p_badge.font.color.rgb = COLOR_CYAN
    p_badge.space_after = Pt(12)

    p_main = tf1.add_paragraph()
    p_main.text = "Automated Gaming Website Analysis Framework"
    p_main.font.name = FONT_MAIN
    p_main.font.size = Pt(36)
    p_main.font.bold = True
    p_main.font.color.rgb = COLOR_TEXT_WHITE
    p_main.space_after = Pt(12)

    p_sub = tf1.add_paragraph()
    p_sub.text = "An Automated System to Discover Illegal Wagering Websites, Intercept Payment Channels, and Generate Assessment Reports in Minutes"
    p_sub.font.name = FONT_MAIN
    p_sub.font.size = Pt(16)
    p_sub.font.color.rgb = COLOR_TEXT_SUB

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
    p_obj.text = "Purpose: Demonstrating how automation replaces slow, manual paperwork with fast, reliable digital evidence to take immediate action against illegal platforms."
    p_obj.font.name = FONT_MAIN
    p_obj.font.size = Pt(12)
    p_obj.font.color.rgb = COLOR_TEXT_MUTED

    # ==========================================
    # SLIDE 2: The Problem: How Illegal Platforms Operate
    # ==========================================
    s2 = prs.slides.add_slide(blank_layout)
    set_slide_background(s2, prs)
    add_header(s2, "The Real-World Problem", "How Illegal Gaming & Betting Platforms Operate", prs)

    add_card(s2, Inches(0.8), Inches(1.9), Inches(3.6), Inches(5.0),
             "Abusing Domestic Payments", [
                 "Platforms collect money directly through UPI IDs and QR codes.",
                 "Payment QR codes are shown on dynamic 5-minute timers to avoid tracking.",
                 "Money is routed through temporary third-party bank accounts.",
                 "Large amounts of money leave the formal banking system without tax compliance."
             ], border_color=COLOR_ROSE, title_color=COLOR_ROSE)

    add_card(s2, Inches(4.8), Inches(1.9), Inches(3.6), Inches(5.0),
             "Constantly Changing Addresses", [
                 "Operators create 10 to 20 copy websites with slight name variations.",
                 "If website-1 is blocked, they immediately switch users to website-2.",
                 "They actively detect and block normal office computers from seeing games.",
                 "Payment buttons are hidden from desktops and only shown on mobile phones."
             ], border_color=COLOR_AMBER, title_color=COLOR_AMBER)

    add_card(s2, Inches(8.8), Inches(1.9), Inches(3.6), Inches(5.0),
             "What Officials Urgently Need", [
                 "Fast, verified proof that can be shared with banks to freeze accounts.",
                 "Ability to discover and block all copy websites together in one go.",
                 "Clean, clear reports with step-by-step screenshots that anyone can understand.",
                 "A fast system capable of checking dozens of reported websites every day."
             ], border_color=COLOR_EMERALD, title_color=COLOR_EMERALD)

    # ==========================================
    # SLIDE 3: The Current Manual Method (Step-by-Step)
    # ==========================================
    s3 = prs.slides.add_slide(blank_layout)
    set_slide_background(s3, prs)
    add_header(s3, "Current Workflow", "The Manual Way: A Slow 5-Step Process", prs)

    steps = [
        ("1. Open Website", ["Officer types website address on PC.", "Often blocked by security shields.", "Time: 15–30 mins"]),
        ("2. Sign Up", ["Officer enters phone number & OTP.", "Requires test SIM cards.", "Manual password setup.", "Time: 20–30 mins"]),
        ("3. Check Games", ["Officer clicks games to verify bets.", "Manually records computer screen.", "Takes notes on betting rules.", "Time: 30–45 mins"]),
        ("4. Payment Screen", ["Navigates to deposit section.", "Takes screenshots of QR / UPI.", "Manually copies bank numbers.", "Time: 30–45 mins"]),
        ("5. Write Report", ["Puts pictures into MS Word.", "Manually writes long document.", "Calculates security hashes.", "Time: 60–90 mins"]),
    ]

    for i, (title, items) in enumerate(steps):
        left = Inches(0.8 + i * 2.4)
        add_card(s3, left, Inches(1.9), Inches(2.2), Inches(4.0), title, items, border_color=COLOR_CARD_BORDER, title_color=COLOR_PRIMARY)

    callout = s3.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(0.8), Inches(6.1), Inches(11.7), Inches(0.9))
    callout.fill.solid()
    callout.fill.fore_color.rgb = COLOR_CARD
    callout.line.color.rgb = COLOR_ROSE
    callout.line.width = Pt(1.5)
    tf_c = callout.text_frame
    p_c = tf_c.paragraphs[0]
    p_c.text = "THE BOTTLENECK: Total Time = 3 to 5 Hours per Website. An officer can only finish 2 to 3 websites in an entire day."
    p_c.font.name = FONT_MAIN
    p_c.font.size = Pt(14)
    p_c.font.bold = True
    p_c.font.color.rgb = COLOR_ROSE

    # ==========================================
    # SLIDE 4: The 4 Big Problems with Manual Checking
    # ==========================================
    s4 = prs.slides.add_slide(blank_layout)
    set_slide_background(s4, prs)
    add_header(s4, "Current Limitations", "Why Manual Checking Cannot Keep Up With Violators", prs)

    add_card(s4, Inches(0.8), Inches(1.9), Inches(5.6), Inches(2.4),
             "1. Too Slow to Catch Money", [
                 "Manual checking takes 3 to 5 hours per website.",
                 "Beneficiary UPI IDs and bank accounts change every 30 minutes.",
                 "By the time the report is typed, the bank account is already closed."
             ], border_color=COLOR_ROSE, title_color=COLOR_ROSE)

    add_card(s4, Inches(6.8), Inches(1.9), Inches(5.6), Inches(2.4),
             "2. Websites Hide from Office Computers", [
                 "Websites show normal text or errors to desktop office computers.",
                 "Real betting options and payment buttons only open on mobile phones.",
                 "Manual officers on desktop computers miss the actual payment evidence."
             ], border_color=COLOR_AMBER, title_color=COLOR_AMBER)

    add_card(s4, Inches(0.8), Inches(4.6), Inches(5.6), Inches(2.4),
             "3. Address Changing Game", [
                 "Manual officers only check the single reported website address.",
                 "Operators keep 10+ backup copy websites active at the same time.",
                 "Blocking one address does not stop the platform from operating."
             ], border_color=COLOR_AMBER, title_color=COLOR_AMBER)

    add_card(s4, Inches(6.8), Inches(4.6), Inches(5.6), Inches(2.4),
             "4. Incomplete & Inconsistent Reports", [
                 "Different officers write reports in different styles and formats.",
                 "Crucial background payment links are often missed in screenshots.",
                 "Delays in report writing prevent immediate account freezing."
             ], border_color=COLOR_ROSE, title_color=COLOR_ROSE)

    # ==========================================
    # SLIDE 5: The Automated Solution (How It Works)
    # ==========================================
    s5 = prs.slides.add_slide(blank_layout)
    set_slide_background(s5, prs)
    add_header(s5, "The Automated Solution", "An Intelligent System That Works Like a Human, 50x Faster", prs)

    add_card(s5, Inches(0.8), Inches(1.9), Inches(3.6), Inches(5.0),
             "1. Navigates Like a Real Phone", [
                 "Works automatically pretending to be a real mobile phone with touch taps.",
                 "Easily opens websites that block normal office computers.",
                 "Smart vision AI understands screen buttons even inside complex games.",
                 "Handles registration and login automatically without human effort."
             ], border_color=COLOR_PRIMARY, title_color=COLOR_CYAN)

    add_card(s5, Inches(4.8), Inches(1.9), Inches(3.6), Inches(5.0),
             "2. Live Video & Payment Capture", [
                 "Records clear video of the entire user journey from start to finish.",
                 "Catches hidden payment links and web addresses running in the background.",
                 "Automatically cuts video into key steps: Sign-up, Game play, and Payment.",
                 "Finds and downloads Android mobile apps (APKs) offered on the site."
             ], border_color=COLOR_PRIMARY, title_color=COLOR_CYAN)

    add_card(s5, Inches(8.8), Inches(1.9), Inches(3.6), Inches(5.0),
             "3. Smart Intelligence & Reporting", [
                 "Scans payment QR codes and extracts UPI IDs and receiver names.",
                 "Identifies all copy and backup websites created by the same operator.",
                 "Proves that betting games directly lead to the payment request.",
                 "Generates a complete 15-page official report in a single click."
             ], border_color=COLOR_EMERALD, title_color=COLOR_EMERALD)

    # ==========================================
    # SLIDE 6: Intercepting UPI & Payment Details
    # ==========================================
    s6 = prs.slides.add_slide(blank_layout)
    set_slide_background(s6, prs)
    add_header(s6, "Core Technological Capability", "Instant Payment & QR Code Interception", prs)

    add_card(s6, Inches(0.8), Inches(1.9), Inches(5.6), Inches(5.0),
             "Automatic UPI & QR Code Scanner", [
                 "High-Accuracy Visual Scanner reads payment QR codes on screen.",
                 "Strict Verification: Ensures numbers and tables are never misread as QR codes.",
                 "Extracts Exact Payment Details Instantly:",
                 "  • Receiver UPI ID (e.g., merchant@bank)",
                 "  • Beneficiary Name or Merchant Name",
                 "  • Transaction Reference & Order Number",
                 "  • Requested Deposit Amount (in INR)",
                 "Saves clear cropped pictures of the QR code directly into the evidence report."
             ], border_color=COLOR_EMERALD, title_color=COLOR_EMERALD)

    add_card(s6, Inches(6.8), Inches(1.9), Inches(5.6), Inches(5.0),
             "Direct Evidence Link (Game to Payment)", [
                 "The Common Excuse: Operators claim they are just innocent gaming blogs.",
                 "How We Prove It: The system records the exact moment betting leads to payment.",
                 "Clear Proof Chain:",
                 "  • Records the betting game played on screen.",
                 "  • Captures the exact second the 'Add Cash' or 'Deposit' button is clicked.",
                 "  • Proves the money was requested specifically for placing bets.",
                 "Gives authorities solid, indisputable proof of illegal commercial betting."
             ], border_color=COLOR_CYAN, title_color=COLOR_CYAN)

    # ==========================================
    # SLIDE 7: Stopping Address Changing (Backup Mirror Fleet)
    # ==========================================
    s7 = prs.slides.add_slide(blank_layout)
    set_slide_background(s7, prs)
    add_header(s7, "Proactive Intelligence", "Stopping the Website Address-Changing Game", prs)

    add_card(s7, Inches(0.8), Inches(1.9), Inches(5.6), Inches(5.0),
             "Finding All Backup Copy Websites", [
                 "The Problem: When site-1 is blocked, operators move to site-2 and site-3.",
                 "How the System Finds Them in Advance:",
                 "  • Checks global security certificate registries to find all sister domains.",
                 "  • Matches the digital fingerprint of the servers to locate identical sites.",
                 "  • Predicts the next web addresses the operator is likely to launch.",
                 "The Big Benefit: Regulators can block the entire network of copy websites in one action."
             ], border_color=COLOR_PRIMARY, title_color=COLOR_CYAN)

    add_card(s7, Inches(6.8), Inches(1.9), Inches(5.6), Inches(5.0),
             "Tracking Promoters & Traffic Sources", [
                 "Finding Where Users Come From:",
                 "  • Tracks promotional codes and affiliate links used by online agents.",
                 "  • Identifies Telegram channels and social media promoters directing users.",
                 "Understanding Traffic Scale:",
                 "  • Estimates monthly visitor numbers and traffic sources.",
                 "  • Proves whether the website is primarily targeting domestic users.",
                 "Helps enforcement target the promoter networks feeding players into the websites."
             ], border_color=COLOR_AMBER, title_color=COLOR_AMBER)

    # ==========================================
    # SLIDE 8: Connecting Websites to the Same Owner
    # ==========================================
    s8 = prs.slides.add_slide(blank_layout)
    set_slide_background(s8, prs)
    add_header(s8, "Network Intelligence", "Finding Hidden Connections Between Platforms", prs)

    add_card(s8, Inches(0.8), Inches(1.9), Inches(5.6), Inches(2.4),
             "Connecting Different Websites to One Owner", [
                 "Checks 50+ technical clues across different websites.",
                 "Finds shared payment accounts, common bank accounts, and identical server certificates.",
                 "Proves that multiple websites with different names belong to the exact same entity."
             ], border_color=COLOR_ROSE, title_color=COLOR_ROSE)

    add_card(s8, Inches(6.8), Inches(1.9), Inches(5.6), Inches(2.4),
             "Separating Software from Platform Owners", [
                 "Distinguishes between the actual website owner and commercial software providers.",
                 "Identifies common games rented from third-party vendors.",
                 "Ensures enforcement targets the real financial beneficiaries receiving user money."
             ], border_color=COLOR_CYAN, title_color=COLOR_CYAN)

    add_card(s8, Inches(0.8), Inches(4.6), Inches(5.6), Inches(2.4),
             "Visual Screen Design Matching", [
                 "Compares the visual layout of website homepages.",
                 "Detects when a new website has copied the exact look and design of an existing site.",
                 "Instantly links new betting platforms to previous case files."
             ], border_color=COLOR_AMBER, title_color=COLOR_AMBER)

    add_card(s8, Inches(6.8), Inches(4.6), Inches(5.6), Inches(2.4),
             "Easy-to-Read Visual Network Map", [
                 "Displays an interactive visual map showing how websites, bank accounts, and promoters connect.",
                 "Clearly shows the central bank accounts where money from multiple sites flows.",
                 "Gives senior officials an immediate high-level picture of the entire network."
             ], border_color=COLOR_EMERALD, title_color=COLOR_EMERALD)

    # ==========================================
    # SLIDE 9: 1-Click Official Evidence Reports
    # ==========================================
    s9 = prs.slides.add_slide(blank_layout)
    set_slide_background(s9, prs)
    add_header(s9, "Actionable Output", "1-Click Standardized 15-Page Technical Assessment Report", prs)

    add_card(s9, Inches(0.8), Inches(1.9), Inches(5.6), Inches(5.0),
             "What the Report Contains", [
                 "Clear Verdict: Clear finding on whether the site is an illegal betting platform.",
                 "Technical Profile: Website address, hosting country, and server details.",
                 "Complete Financial Evidence: Table of all intercepted UPI IDs, bank accounts & QR codes.",
                 "Step-by-Step Proof Screenshots: High-resolution pictures with exact time stamps.",
                 "Proof of Betting: Documented evidence showing gameplay directly triggering payment.",
                 "Related Copy Websites: List of all backup mirror domains discovered.",
                 "Ready Formats: Instant Word document (DOCX) and print-ready PDF."
             ], border_color=COLOR_PRIMARY, title_color=COLOR_CYAN)

    add_card(s9, Inches(6.8), Inches(1.9), Inches(5.6), Inches(5.0),
             "Reliable & Defensible for Action", [
                 "Zero Human Error: All data is captured directly from live website traffic.",
                 "Tamper-Proof Verification: Every video, picture, and text file has a cryptographic security hash (SHA-256).",
                 "Standardized Format: Every report follows the exact same clean, professional structure.",
                 "Built-In Document Viewer: Review the full document directly inside the dashboard before downloading.",
                 "Standardized Case ID for Easy Tracking:",
                 "  e.g., Web-OGAI_2026_90-25062026-Khelo24match-28Oct2026",
                 "Enables immediate sharing with banks and enforcement authorities."
             ], border_color=COLOR_EMERALD, title_color=COLOR_EMERALD)

    # ==========================================
    # SLIDE 10: Performance Comparison (The Big Picture)
    # ==========================================
    s10 = prs.slides.add_slide(blank_layout)
    set_slide_background(s10, prs)
    add_header(s10, "Direct Comparison", "Manual Work vs. Our Automated System", prs)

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

    headers = ["Feature", "Manual Investigation", "Our Automated Framework", "Advantage"]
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
        ("Time per Website", "3 to 5 hours per website", "3 to 5 minutes per website", "50x Faster"),
        ("Daily Scale", "2 to 3 sites per officer", "100+ sites per day on one server", "30x–50x Scale"),
        ("Payment Details Capture", "Manual pictures; misses hidden links", "Captures live UPI IDs, QR codes & APIs", ">95% Success"),
        ("Handling Security Blocks", "Office computers get blocked", "Works like a real mobile touch phone", "Zero Blockers"),
        ("Finding Copy Websites", "Checks only 1 address at a time", "Finds all 10+ copy websites together", "Blocks Whole Group"),
        ("Report Writing", "1 to 2 hours manual typing", "Automatic 1-click Word & PDF report", "Instant"),
        ("Software Cost", "Expensive foreign software licenses", "Free self-hosted system", "Zero License Cost"),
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
    # SLIDE 11: Proven Results & System Reliability
    # ==========================================
    s11 = prs.slides.add_slide(blank_layout)
    set_slide_background(s11, prs)
    add_header(s11, "Real System Numbers", "Proven Results on Real-World Platforms", prs)

    stat_cards = [
        ("480+", "Websites Investigated", "Over 480 live gaming and betting platforms analyzed and documented."),
        ("98%+", "Accuracy Rate", "High accuracy in identifying betting platforms and extracting evidence."),
        ("3,200+", "Payment Accounts Found", "Direct extraction of beneficiary UPI handles, bank accounts, and wallets."),
        ("50x", "Speed Improvement", "Reduced investigation time from 4 hours down to under 5 minutes."),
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

    bot_card = s11.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(0.8), Inches(4.7), Inches(11.7), Inches(2.2))
    bot_card.fill.solid()
    bot_card.fill.fore_color.rgb = COLOR_CARD
    bot_card.line.color.rgb = COLOR_CARD_BORDER

    tf_b = bot_card.text_frame
    tf_b.word_wrap = True
    tf_b.margin_left = Inches(0.3)
    tf_b.margin_top = Inches(0.2)

    p_bt = tf_b.paragraphs[0]
    p_bt.text = "Built for Reliable, Secure Deployment:"
    p_bt.font.name = FONT_MAIN
    p_bt.font.size = Pt(15)
    p_bt.font.bold = True
    p_bt.font.color.rgb = COLOR_EMERALD
    p_bt.space_after = Pt(6)

    bullets = [
        "Fully Independent: Operates completely on internal servers with zero data sent to third parties.",
        "Secure Storage: All video evidence, screenshots, and text logs are safely organized and stored on disk.",
        "Simple Web Interface: Officers can easily submit websites and review findings from any standard browser.",
        "Zero Recurring License Cost: Built entirely on open technology without expensive foreign subscriptions."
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
    add_header(s12, "Summary & Live Demo", "Live System Demonstration & Key Takeaways", prs)

    add_card(s12, Inches(0.8), Inches(1.9), Inches(5.6), Inches(4.2),
             "Short 3-Minute Live Demonstration", [
                 "1. Submit a Website URL: Watch the automated system navigate like a real phone.",
                 "2. Intercept Payment Details: See live UPI IDs and payment QR codes captured in seconds.",
                 "3. Link Game to Payment: View recorded proof showing direct connection to betting.",
                 "4. Discover Copy Websites: View the list of all backup sister domains found at once.",
                 "5. Download Complete Report: View the 15-page official assessment report in 1 click."
             ], border_color=COLOR_CYAN, title_color=COLOR_CYAN)

    add_card(s12, Inches(6.8), Inches(1.9), Inches(5.6), Inches(4.2),
             "Key Takeaways for Leadership", [
                 "Transforms Enforcement: Changes investigation from slow manual paperwork to fast, scalable automation.",
                 "Stops Address Changing: Allows authorities to block entire groups of copy websites together.",
                 "Enables Fast Account Freezing: Provides clear, verified payment details directly for banking action.",
                 "Cost-Effective & Independent: Runs on our own secure infrastructure with zero recurring software fees."
             ], border_color=COLOR_EMERALD, title_color=COLOR_EMERALD)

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

    prs.save(output_path)
    print(f"[SUCCESS] PowerPoint presentation updated with simple language: {output_path}")

if __name__ == "__main__":
    out_file = "/home/satyam/gaming-app-analysis/video-analysis-dashboard/Autonomous_UX_Profiling_Framework_Presentation.pptx"
    build_presentation(out_file)
