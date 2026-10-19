#!/usr/bin/env python3
"""
render_executive_architecture.py
Generates an executive, manager-friendly architecture diagram of our framework
and renders it to high-resolution PNG using Playwright.
"""

import asyncio
import os
from playwright.async_api import async_playwright

HTML_CONTENT = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <title>Cyber-Forensic Assessment Framework — Executive & Manager Architecture</title>
  <script src="https://cdn.jsdelivr.net/npm/mermaid@10/dist/mermaid.min.js"></script>
  <style>
    @import url('https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700;800&family=JetBrains+Mono:wght@500;700&display=swap');
    
    * {
      box-sizing: border-box;
    }

    body {
      font-family: 'Plus Jakarta Sans', -apple-system, BlinkMacSystemFont, sans-serif;
      background-color: #0b1120;
      color: #f8fafc;
      margin: 0;
      padding: 40px 30px;
      display: flex;
      flex-direction: column;
      align-items: center;
    }

    .header-box {
      text-align: center;
      max-width: 1200px;
      width: 100%;
      margin-bottom: 28px;
    }

    .badge-top {
      display: inline-block;
      background: rgba(56, 189, 248, 0.12);
      border: 1px solid rgba(56, 189, 248, 0.3);
      color: #38bdf8;
      font-size: 12px;
      font-weight: 700;
      letter-spacing: 1px;
      padding: 6px 14px;
      border-radius: 9999px;
      text-transform: uppercase;
      margin-bottom: 12px;
    }

    .framework-title {
      font-size: 30px;
      font-weight: 800;
      color: #ffffff;
      letter-spacing: -0.8px;
      margin: 0 0 10px 0;
    }

    .framework-title span {
      background: linear-gradient(135deg, #38bdf8 0%, #818cf8 100%);
      -webkit-background-clip: text;
      -webkit-text-fill-color: transparent;
    }

    .framework-subtitle {
      font-size: 15px;
      color: #94a3b8;
      margin: 0 auto;
      max-width: 900px;
      line-height: 1.6;
    }

    #diagram-container {
      background: #111827;
      border: 1px solid #1f2937;
      border-radius: 20px;
      padding: 36px 30px;
      box-shadow: 0 25px 50px -12px rgba(0, 0, 0, 0.7);
      max-width: 1400px;
      width: 100%;
    }

    .mermaid {
      display: flex;
      justify-content: center;
    }

    .mermaid svg {
      max-width: 100% !important;
      height: auto !important;
    }

    .metrics-grid {
      margin-top: 30px;
      max-width: 1400px;
      width: 100%;
      display: grid;
      grid-template-columns: repeat(4, 1fr);
      gap: 18px;
    }

    .metric-card {
      background: #1e293b;
      border: 1px solid #334155;
      border-radius: 14px;
      padding: 20px;
      display: flex;
      flex-direction: column;
    }

    .metric-icon {
      font-size: 22px;
      margin-bottom: 8px;
    }

    .metric-title {
      font-size: 14px;
      font-weight: 700;
      color: #e2e8f0;
      margin-bottom: 6px;
    }

    .metric-desc {
      font-size: 12.5px;
      color: #94a3b8;
      line-height: 1.5;
    }

    .highlight-blue { border-top: 3px solid #38bdf8; }
    .highlight-green { border-top: 3px solid #22c55e; }
    .highlight-amber { border-top: 3px solid #f59e0b; }
    .highlight-purple { border-top: 3px solid #a855f7; }
  </style>
</head>
<body>

  <div class="header-box">
    <div class="badge-top">Executive Architecture & Operational Overview</div>
    <div class="framework-title">
      Autonomous Cyber-Forensic <span>Video & App Triage Framework</span>
    </div>
    <div class="framework-subtitle">
      How our automated system investigates suspected illegal betting apps, extracts financial evidence, mathematically proves illegal wagering, and generates court-ready judicial dossiers in under 3 minutes.
    </div>
  </div>

  <div id="diagram-container">
    <div class="mermaid">
flowchart TD
    %% ==========================================
    %% PILLAR 1: INTAKE
    %% ==========================================
    subgraph P1["<b>1. TARGET INTAKE & TRIAGE</b>"]
        direction TB
        Input["<b>Investigation Input</b><br/>• Suspicious URL or Website link<br/>• Recorded video upload (.mp4/.webm)<br/>• Police complaint or regulatory tip-off"]
        Gateway["<b>Central System Gateway (FastAPI)</b><br/>• Validates target and assigns Task ID<br/>• Sets up live officer progress tracking"]
        Input --> Gateway
    end

    %% ==========================================
    %% PILLAR 2: AUTONOMOUS INVESTIGATION
    %% ==========================================
    subgraph P2["<b>2. AUTONOMOUS INVESTIGATION AGENT (AI CRAWLER)</b>"]
        direction TB
        AgentLaunch["<b>Stealth Browser Engine</b><br/>• Browses app anonymously like a human investigator<br/>• Masks automated fingerprints to avoid being blocked"]
        Solvers["<b>Automated Security Solvers</b><br/>• Solves slider puzzles & visual CAPTCHAs<br/>• Bypasses splash screens, pop-ups & login barriers"]
        CashierTrigger["<b>Cashier & Payment Exploration</b><br/>• Navigates to Deposit / Cashier screen<br/>• Triggers payment flow to reveal real UPI QR codes & mule accounts<br/>• Records entire video evidence session"]
        AgentLaunch --> Solvers
        Solvers --> CashierTrigger
    end

    %% ==========================================
    %% PILLAR 3: COMPUTER VISION SCANNER
    %% ==========================================
    subgraph P3["<b>3. COMPUTER VISION & FINANCIAL SCANNER</b>"]
        direction TB
        FrameDemux["<b>1-Second Frame Decomposition</b><br/>• Breaks video into 1-second snapshots<br/>• Smart filter skips static screens (saves 50% time)"]
        OCR_Engine["<b>Intelligent Screen Reader (OCR)</b><br/>• Reads text, game rules & fine print<br/>• Highlights keywords with colored bounding boxes:<br/>🟢 Banking &bull; 🟠 Betting &bull; 🔴 Payment Indicators"]
        QR_Decoder["<b>Instant QR & UPI Identifier</b><br/>• Decodes QR codes to get live bank accounts<br/>• Extracts Payee VPA, IFSC codes & Crypto wallets"]
        FrameDemux --> OCR_Engine
        FrameDemux --> QR_Decoder
    end

    %% ==========================================
    %% PILLAR 4: FORENSIC MATH & PROOF
    %% ==========================================
    subgraph P4["<b>4. FORENSIC RISK ENGINE (MATHEMATICAL PROOF)</b>"]
        direction TB
        RulesCheck["<b>1,500+ Legal & Banking Rules Audit</b><br/>• Scans against catalog of known casino games, betting terms & gateways"]
        MathScoring["<b>Deterministic Guilt Formulas</b><br/>• <b>Betting Score (0–100%):</b> Measures gambling intensity<br/>• <b>Financial Score (0–100%):</b> Verifies real-money transaction<br/>• <b>Nexus Link:</b> Proves money was deposited strictly for illegal bets"]
        VerdictSOP{"<b>Automated Legal Classification</b><br/>🔴 <b>CRITICAL MALICIOUS:</b> Confirmed illegal gambling + live mule account<br/>🟠 <b>HIGH RISK:</b> Gambling lobby or off-store evasion app<br/>🟢 <b>CLEAN:</b> Standard utility or legal skill-based gaming"}
        RulesCheck --> MathScoring
        MathScoring --> VerdictSOP
    end

    %% ==========================================
    %% PILLAR 5: EVIDENCE & REPORTING
    %% ==========================================
    subgraph P5["<b>5. COURT-READY EVIDENCE & OFFICER DASHBOARD</b>"]
        direction TB
        LocalLLM["<b>Private Sovereign AI Summary</b><br/>• 100% local AI on internal hardware (Zero cloud leak)<br/>• Writes human-readable case summary & culpability report"]
        Sec65B["<b>Section 65B Digital Certification</b><br/>• Seals all videos & screenshots with cryptographic SHA-256 hashes<br/>• Legally admissible in Indian Courts (Indian Evidence Act)"]
        Outputs["<b>Final Operational Deliverables</b><br/>• <b>One-Click Court Dossier:</b> Formal Word (.docx) & PDF reports<br/>• <b>Officer Dashboard (Next.js):</b> Interactive timeline, player & bank records"]
        LocalLLM --> Sec65B
        Sec65B --> Outputs
    end

    %% ==========================================
    %% FLOW CONNECTIONS
    %% ==========================================
    Gateway ==> AgentLaunch
    Gateway -.-> FrameDemux
    CashierTrigger ==> FrameDemux
    OCR_Engine --> RulesCheck
    QR_Decoder --> RulesCheck
    VerdictSOP ==> LocalLLM

    %% STYLING
    linkStyle default stroke:#64748b,stroke-width:2.5px;
    style P1 fill:#0f172a,stroke:#3b82f6,stroke-width:2px;
    style P2 fill:#0f172a,stroke:#f97316,stroke-width:2px;
    style P3 fill:#0f172a,stroke:#22c55e,stroke-width:2px;
    style P4 fill:#0f172a,stroke:#ec4899,stroke-width:2px;
    style P5 fill:#0f172a,stroke:#8b5cf6,stroke-width:2px;
    </div>
  </div>

  <div class="metrics-grid">
    <div class="metric-card highlight-blue">
      <div class="metric-icon">⚡</div>
      <div class="metric-title">10x Speed & Efficiency</div>
      <div class="metric-desc">Replaces 4 hours of tedious manual screen recording and bank-statement matching with an automated 2-minute pipeline.</div>
    </div>
    <div class="metric-card highlight-green">
      <div class="metric-icon">🛡️</div>
      <div class="metric-title">100% Data Sovereignty</div>
      <div class="metric-desc">Zero sensitive citizen or banking data leaves the premises. All OCR, scoring, and AI run air-gapped on internal servers.</div>
    </div>
    <div class="metric-card highlight-amber">
      <div class="metric-icon">⚖️</div>
      <div class="metric-title">Section 65B Admissibility</div>
      <div class="metric-desc">Digital evidence is cryptographically sealed with SHA-256 custody hashes, ready for direct submission before judicial courts.</div>
    </div>
    <div class="metric-card highlight-purple">
      <div class="metric-icon">🎯</div>
      <div class="metric-title">Zero AI Hallucinations</div>
      <div class="metric-desc">Verdicts are driven by hard mathematical laws (Tobler's nexus, asymptotic saturation) and 1,529 verified statutory rules.</div>
    </div>
  </div>

  <script>
    mermaid.initialize({
      startOnLoad: true,
      theme: 'dark',
      securityLevel: 'loose',
      flowchart: {
        useMaxWidth: true,
        htmlLabels: true,
        curve: 'basis'
      }
    });
  </script>
</body>
</html>
"""

async def main():
    html_path = os.path.abspath("executive_framework_architecture.html")
    with open(html_path, "w", encoding="utf-8") as f:
        f.write(HTML_CONTENT)
    print(f"[*] Generated executive architecture HTML: {html_path}")

    png_path = os.path.abspath("executive_framework_architecture.png")
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        page = await browser.new_page(viewport={"width": 1500, "height": 2000}, device_scale_factor=2)
        await page.goto(f"file://{html_path}")
        await page.wait_for_selector(".mermaid svg", timeout=20000)
        await asyncio.sleep(2.0)
        await page.screenshot(path=png_path, full_page=True)
        await browser.close()
    
    print(f"[+] Rendered executive architecture PNG: {png_path} (Filesize: {os.path.getsize(png_path)} bytes)")

if __name__ == "__main__":
    asyncio.run(main())
