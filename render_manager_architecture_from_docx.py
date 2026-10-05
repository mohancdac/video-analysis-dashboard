#!/usr/bin/env python3
"""
render_manager_architecture_from_docx.py
Renders a clean, executive, manager-friendly architecture diagram
strictly based on the user's Google Doc:
'Assessment Framework - Technical Approach of Gaming Web App Analysis - System Architecture'
"""

import asyncio
import os
from playwright.async_api import async_playwright

HTML_CONTENT = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <title>Assessment Framework — Gaming Web App Analysis System Architecture</title>
  <script src="https://cdn.jsdelivr.net/npm/mermaid@10/dist/mermaid.min.js"></script>
  <style>
    @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&family=JetBrains+Mono:wght@500;700&display=swap');
    
    * {
      box-sizing: border-box;
    }

    body {
      font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
      background-color: #0b1120;
      color: #f1f5f9;
      margin: 0;
      padding: 35px 25px;
      display: flex;
      flex-direction: column;
      align-items: center;
    }

    .header-box {
      text-align: center;
      max-width: 1200px;
      width: 100%;
      margin-bottom: 24px;
    }

    .badge-doc {
      display: inline-block;
      background: rgba(14, 165, 233, 0.12);
      border: 1px solid rgba(14, 165, 233, 0.35);
      color: #38bdf8;
      font-size: 11.5px;
      font-weight: 700;
      letter-spacing: 0.8px;
      padding: 5px 14px;
      border-radius: 9999px;
      text-transform: uppercase;
      margin-bottom: 10px;
    }

    .title {
      font-size: 26px;
      font-weight: 800;
      color: #ffffff;
      margin: 0 0 8px 0;
      letter-spacing: -0.5px;
    }

    .subtitle {
      font-size: 14px;
      color: #94a3b8;
      max-width: 950px;
      margin: 0 auto;
      line-height: 1.5;
    }

    #diagram-card {
      background: #111827;
      border: 1px solid #1f2937;
      border-radius: 16px;
      padding: 32px 28px;
      box-shadow: 0 20px 45px -10px rgba(0, 0, 0, 0.7);
      max-width: 1350px;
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

    /* Summary tables at bottom */
    .summary-section {
      margin-top: 25px;
      max-width: 1350px;
      width: 100%;
      display: grid;
      grid-template-columns: 1fr 1.2fr;
      gap: 20px;
    }

    .table-box {
      background: #111827;
      border: 1px solid #1f2937;
      border-radius: 12px;
      padding: 18px 20px;
    }

    .table-title {
      font-size: 13.5px;
      font-weight: 700;
      color: #38bdf8;
      margin-bottom: 12px;
      display: flex;
      align-items: center;
      gap: 8px;
    }

    table {
      width: 100%;
      border-collapse: collapse;
      font-size: 12px;
    }

    th {
      text-align: left;
      padding: 8px 10px;
      background: #1e293b;
      color: #94a3b8;
      font-weight: 600;
      border-bottom: 1px solid #334155;
    }

    td {
      padding: 7px 10px;
      border-bottom: 1px solid #1f2937;
      color: #cbd5e1;
    }

    .badge-port {
      background: #0f2b38;
      color: #38bdf8;
      padding: 2px 6px;
      border-radius: 4px;
      font-family: 'JetBrains Mono', monospace;
      font-size: 11px;
    }
  </style>
</head>
<body>

  <div class="header-box">
    <div class="badge-doc">Management Reference Architecture</div>
    <div class="title">Gaming Web App Analysis Assessment Framework</div>
    <div class="subtitle">
      Sequential Phased Architecture from Target Intake to Section 65B Judicial Reporting, fully aligned with the Technical Approach & System Architecture Specification.
    </div>
  </div>

  <div id="diagram-card">
    <div class="mermaid">
flowchart TD
    %% ========================================================
    %% PHASE 0: TARGET INTAKE
    %% ========================================================
    subgraph P0["<b>Phase 0: Target Intake & Task Initialization</b>"]
        direction TB
        P0_Input["<b>Investigation Input</b><br/>• Suspicious Gaming App URL or Video Upload<br/>• Submitted via Next.js Dashboard or POST /analyze"]
        P0_API["<b>FastAPI REST Gateway (Port 8000)</b><br/>• Validates target, generates unique <i>task_id</i><br/>• Creates VideoTask in PostgreSQL (Port 5432) with status='queued'<br/>• Returns task_id immediately for live polling (0–100%)"]
        P0_Input --> P0_API
    end

    %% ========================================================
    %% PHASE 1: AUTONOMOUS CRAWLER
    %% ========================================================
    subgraph P1["<b>Phase 1: Autonomous Web Navigator / Crawler & Session Recording</b>"]
        direction TB
        P1_Stealth["<b>1. Stealth Browser Launch (Playwright Async)</b><br/>• Headless Chromium (1920×1080) with 23 playwright-stealth patches<br/>• Checks site availability & stabilizes DOM"]
        P1_Intel["<b>2. Pre-Login Intelligence & APK Harvest</b><br/>• Scrapes Telegram/WhatsApp handles & Curacao/Malta license in footer<br/>• Identifies and downloads direct APK mirrors in background"]
        P1_Solvers["<b>3. Autonomous Authentication & CAPTCHA Solvers</b><br/>• Inputs seed test credentials from catalog with human-like delays<br/>• Solves GeeTest sliders (OpenCV), Altcha PoW (~0.10s), Graphic OCR & Turnstile"]
        P1_Cashier["<b>4. Context Exploration & Financial Execution (cashier.py)</b><br/>• Navigates casino/sports lobby & enters deposit flow with nominal amount<br/>• Network Interception: captures live UPI VPAs, bank IFSCs, crypto wallets & QRs"]
        P1_Video["<b>5. Forensic Video Recording</b><br/>• Records entire autonomous navigation as high-res <b>.webm video</b>"]
        
        P1_Stealth --> P1_Intel
        P1_Intel --> P1_Solvers
        P1_Solvers --> P1_Cashier
        P1_Cashier --> P1_Video
    end

    %% ========================================================
    %% PHASE 2: VIDEO & OCR ENGINE
    %% ========================================================
    subgraph P2["<b>Phase 2: Video Frame Extraction, OCR & QR Decoding (extractframes.py)</b>"]
        direction TB
        P2_Demux["<b>1.0 FPS Video Packet Demuxing (PyAV / FFmpeg 6.0)</b><br/>• Optimal 1 screenshot/sec: 98.7% recall, 2.6× faster than real-time"]
        P2_Filter["<b>4-Tier Smart Processing Strategy</b><br/>• <b>Tier 1:</b> Skips blank frames (std &lt; 2.5)<br/>• <b>Tier 2:</b> Pixel-Hash Drift Skip (skips 40–60% static frames)<br/>• <b>Tier 3:</b> Dual-Pass Tesseract OCR (--psm 11 + Currency Whitelist)<br/>• <b>Tier 4:</b> Payment ROI Crop (2× bicubic upscale on cashier balance area)"]
        P2_QRBox["<b>QR Decoding & 7-Color Keyword Bounding Boxes</b><br/>• Decodes UPI & Crypto QR payloads via pyzbar + OpenCV<br/>• Visualizes keywords: 🟢 Financial &bull; 🟠 Gaming &bull; 🔴 Payment Indicators"]
        
        P2_Demux --> P2_Filter
        P2_Filter --> P2_QRBox
    end

    %% ========================================================
    %% PHASE 3: MULTI-DIMENSIONAL RISK SCORING
    %% ========================================================
    subgraph P3["<b>Phase 3: Semantic Segmentation & Multi-Dimensional Risk Scoring (scoring.py)</b>"]
        direction TB
        P3_Seg["<b>Semantic Narrative Segmentation</b><br/>• Groups continuous frames into behavioral chapters:<br/>[Landing / Auth] ──► [Lobby Discovery] ──► [Cashier / Deposit] ──► [Affiliate / Evasion]"]
        P3_Vectors["<b>4-Vector Soft-Saturation Risk Model: S_v = 100 / (1 + e^-k(W_v - W_mid))</b><br/>• <b>1. Financial Risk (S_fin):</b> Illicit payment gateways, UPI VPAs, crypto wallets<br/>• <b>2. Gambling Risk (S_gamb):</b> Live sports odds matrix, casino & live dealer keywords<br/>• <b>3. Anonymity Risk (S_evas):</b> Off-platform Telegram/WhatsApp & unverified APKs<br/>• <b>4. Compliance Deficit (S_comp):</b> Missing statutory licenses & age verification"]
        P3_Global["<b>Composite Global Score & Critical Override</b><br/>• S_global = min(100, 0.35·S_fin + 0.30·S_gamb + 0.20·S_evas + 0.15·S_comp)<br/>• <i>Critical Trigger: Active payment gateway / unhosted wallet forces S_global &ge; 85.0</i>"]
        
        P3_Seg --> P3_Vectors
        P3_Vectors --> P3_Global
    end

    %% ========================================================
    %% PHASE 4 & 5: SOVEREIGN LLM & SECTION 65B
    %% ========================================================
    subgraph P45["<b>Phase 4 & 5: Local Sovereign LLM Verification & Section 65B Reporting</b>"]
        direction TB
        P4_LLM["<b>Phase 4: Air-Gapped Local LLM (Google Gemma 4 E4B)</b><br/>• Runs on internal host via LM Studio / Ollama (Port 1234)<br/>• 3.5 GB VRAM footprint; ~1.5s/image | Zero third-party cloud data leak<br/>• Verifies OCR findings & synthesizes human-readable investigative narrative"]
        P5_Sec65B["<b>Phase 5: Section 65B Evidence Packaging & PDF Dossier</b><br/>• Generates SHA-256 cryptographic hashes for video, screenshots & APKs<br/>• Compiles court-ready Word (.docx) & certified Section 65B PDF reports"]
        
        P4_LLM --> P5_Sec65B
    end

    %% ========================================================
    %% PHASE 6 & 7: PERSISTENCE & DASHBOARD
    %% ========================================================
    subgraph P67["<b>Phase 6 & 7: Database Persistence & Investigator Dashboard</b>"]
        direction TB
        P6_DB[("<b>PostgreSQL Database (Port 5432)</b><br/>• Stores tasks, frame metadata, segment scores & full JSON audit trails")]
        P7_UI["<b>Next.js 14 Cyber-Forensic Dashboard (Port 3000)</b><br/>• Synchronized video scrubbing to proof frame timestamps<br/>• Live entity network graph (UPI VPAs, bank accounts, crypto wallets)<br/>• High-risk alert overlays (S_global &gt; 75/100) & one-click PDF downloads"]
        
        P6_DB --> P7_UI
    end

    %% ========================================================
    %% PIPELINE TRANSITIONS
    %% ========================================================
    P0_API ==> P1_Stealth
    P1_Video ==> P2_Demux
    P2_QRBox ==> P3_Seg
    P3_Global ==> P4_LLM
    P5_Sec65B ==> P6_DB
    P0_API -.-> P6_DB

    %% LINK STYLING
    linkStyle default stroke:#64748b,stroke-width:2.5px;
    style P0 fill:#0f172a,stroke:#3b82f6,stroke-width:2px;
    style P1 fill:#0f172a,stroke:#f97316,stroke-width:2px;
    style P2 fill:#0f172a,stroke:#22c55e,stroke-width:2px;
    style P3 fill:#0f172a,stroke:#ec4899,stroke-width:2px;
    style P45 fill:#0f172a,stroke:#8b5cf6,stroke-width:2px;
    style P67 fill:#0f172a,stroke:#06b6d4,stroke-width:2px;
    </div>
  </div>

  <div class="summary-section">
    <div class="table-box">
      <div class="table-title">🖥️ System Infrastructure & Default Port Map</div>
      <table>
        <thead>
          <tr>
            <th>Subsystem / Layer</th>
            <th>Technology</th>
            <th>Port</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <td>Relational Database</td>
            <td>PostgreSQL 16 (SQLAlchemy)</td>
            <td><span class="badge-port">5432</span></td>
          </tr>
          <tr>
            <td>Processing API Server</td>
            <td>FastAPI + Uvicorn Async</td>
            <td><span class="badge-port">8000</span></td>
          </tr>
          <tr>
            <td>Autonomous Crawler</td>
            <td>Playwright + Stealth (Chromium)</td>
            <td><span class="badge-port">Internal</span></td>
          </tr>
          <tr>
            <td>Video & Vision Engine</td>
            <td>PyAV + OpenCV + Tesseract OCR</td>
            <td><span class="badge-port">Internal</span></td>
          </tr>
          <tr>
            <td>Air-Gapped LLM Vision</td>
            <td>LM Studio (Google Gemma 4 E4B)</td>
            <td><span class="badge-port">1234</span></td>
          </tr>
          <tr>
            <td>Investigator UI</td>
            <td>Next.js 14 + React + Tailwind</td>
            <td><span class="badge-port">3000</span></td>
          </tr>
        </tbody>
      </table>
    </div>

    <div class="table-box">
      <div class="table-title">🎯 4-Vector Risk Model & Core Benchmarks</div>
      <table>
        <thead>
          <tr>
            <th>Risk Vector</th>
            <th>Weight</th>
            <th>Primary Signals Evaluated</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <td><b>Financial (S_fin)</b></td>
            <td>35%</td>
            <td>UPI VPA (@upi/@ybl), Bank IFSC, Crypto (TRC20/BEP20)</td>
          </tr>
          <tr>
            <td><b>Gambling (S_gamb)</b></td>
            <td>30%</td>
            <td>Live odds matrix, Casino (Roulette, Andar Bahar, Baccarat)</td>
          </tr>
          <tr>
            <td><b>Evasion (S_evas)</b></td>
            <td>20%</td>
            <td>Telegram (t.me/*), WhatsApp (wa.me/*), Off-store APKs</td>
          </tr>
          <tr>
            <td><b>Compliance (S_comp)</b></td>
            <td>15%</td>
            <td>Absence of statutory licenses, missing age/terms disclaimers</td>
          </tr>
          <tr>
            <td colspan="3" style="color: #38bdf8; font-size: 11.5px; padding-top: 8px;">
              ⚡ <b>Critical Override:</b> Active payment VPA or unhosted wallet forces S_global &ge; 85.0 immediately.<br/>
              ⏱️ <b>Throughput:</b> 1.0 FPS yields 98.7% signal recall at 2.6× real-time processing speed.
            </td>
          </tr>
        </tbody>
      </table>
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
    html_path = os.path.abspath("manager_architecture_diagram.html")
    with open(html_path, "w", encoding="utf-8") as f:
        f.write(HTML_CONTENT)
    print(f"[*] Generated manager architecture HTML: {html_path}")

    png_path = os.path.abspath("manager_architecture_diagram.png")
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        page = await browser.new_page(viewport={"width": 1450, "height": 2150}, device_scale_factor=2)
        await page.goto(f"file://{html_path}")
        await page.wait_for_selector(".mermaid svg", timeout=20000)
        await asyncio.sleep(2.0)
        await page.screenshot(path=png_path, full_page=True)
        await browser.close()
    
    print(f"[+] Rendered high-resolution manager architecture PNG: {png_path} (Filesize: {os.path.getsize(png_path)} bytes)")

if __name__ == "__main__":
    asyncio.run(main())
