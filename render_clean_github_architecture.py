#!/usr/bin/env python3
"""
render_clean_github_architecture.py
Polished, beautiful, executive architecture diagram with ZERO crossing lines.
Layout:
- Top: Investigator / User
- Presentation Layer: Next.js React Frontend (:3000)
- Processing Engine: FastAPI Backend dispatching to linear pipeline:
  Playwright Crawler -> Frame Extraction & OCR -> Forensic Scoring & Sovereign LLM
- Data & Storage: PostgreSQL Database & Evidence Storage (:5432) with parallel, clean vertical drop lines.
"""

import asyncio
import os
from playwright.async_api import async_playwright

HTML_CONTENT = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <title>System Architecture — Gaming Web App Analysis</title>
  <script src="https://cdn.jsdelivr.net/npm/mermaid@10/dist/mermaid.min.js"></script>
  <style>
    @import url('https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700;800&family=JetBrains+Mono:wght@400;500;600&display=swap');
    
    * {
      box-sizing: border-box;
    }

    body {
      font-family: 'Plus Jakarta Sans', -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      background-color: #0b0f19;
      color: #e2e8f0;
      margin: 0;
      padding: 40px 20px;
      display: flex;
      flex-direction: column;
      align-items: center;
    }

    .readme-card {
      max-width: 980px;
      width: 100%;
      background: #0f172a;
      border: 1px solid #1e293b;
      border-radius: 12px;
      padding: 32px 40px;
      box-shadow: 0 20px 45px -10px rgba(0, 0, 0, 0.7);
    }

    .readme-top-pill {
      display: inline-flex;
      align-items: center;
      gap: 8px;
      background: rgba(56, 189, 248, 0.1);
      border: 1px solid rgba(56, 189, 248, 0.25);
      color: #38bdf8;
      font-size: 12px;
      font-weight: 700;
      letter-spacing: 0.5px;
      padding: 4px 12px;
      border-radius: 9999px;
      margin-bottom: 14px;
      text-transform: uppercase;
    }

    h1.project-title {
      font-size: 26px;
      font-weight: 800;
      color: #ffffff;
      margin: 0 0 10px 0;
      letter-spacing: -0.5px;
    }

    h1.project-title span {
      background: linear-gradient(135deg, #38bdf8 0%, #818cf8 100%);
      -webkit-background-clip: text;
      -webkit-text-fill-color: transparent;
    }

    p.lead-text {
      font-size: 14px;
      color: #94a3b8;
      line-height: 1.6;
      margin: 0 0 28px 0;
    }

    /* Diagram Canvas Wrapper */
    .diagram-wrapper {
      background: #090d16;
      border: 1px solid #1e293b;
      border-radius: 10px;
      padding: 32px 20px;
      margin-bottom: 35px;
      display: flex;
      justify-content: center;
    }

    .mermaid {
      width: 100%;
      display: flex;
      justify-content: center;
    }

    .mermaid svg {
      max-width: 900px !important;
      height: auto !important;
    }

    /* Bottom Sections */
    .section-header {
      font-size: 16px;
      font-weight: 700;
      color: #f1f5f9;
      margin: 32px 0 14px 0;
      display: flex;
      align-items: center;
      gap: 8px;
      border-bottom: 1px solid #1e293b;
      padding-bottom: 8px;
    }

    .capabilities-grid {
      display: grid;
      grid-template-columns: repeat(2, 1fr);
      gap: 14px;
      margin-bottom: 25px;
    }

    .cap-item {
      background: #111827;
      border: 1px solid #1e293b;
      border-radius: 8px;
      padding: 16px 18px;
    }

    .cap-item-title {
      font-size: 13px;
      font-weight: 700;
      color: #38bdf8;
      margin-bottom: 5px;
    }

    .cap-item-desc {
      font-size: 12px;
      color: #94a3b8;
      line-height: 1.55;
    }

    /* Spec Table */
    table.spec-table {
      width: 100%;
      border-collapse: collapse;
      font-size: 12px;
      margin-bottom: 20px;
      background: #111827;
      border: 1px solid #1e293b;
      border-radius: 8px;
      overflow: hidden;
    }

    table.spec-table th {
      background: #1e293b;
      color: #f1f5f9;
      font-weight: 600;
      text-align: left;
      padding: 10px 14px;
      border-bottom: 1px solid #334155;
    }

    table.spec-table td {
      padding: 9px 14px;
      border-bottom: 1px solid #1e293b;
      color: #cbd5e1;
    }

    table.spec-table tr:last-child td {
      border-bottom: none;
    }

    .badge-code {
      font-family: 'JetBrains Mono', monospace;
      font-size: 11px;
      background: #090d16;
      border: 1px solid #1e293b;
      padding: 2px 6px;
      border-radius: 4px;
      color: #93c5fd;
    }

    .badge-port {
      font-family: 'JetBrains Mono', monospace;
      font-size: 11px;
      background: rgba(56, 189, 248, 0.12);
      border: 1px solid rgba(56, 189, 248, 0.3);
      padding: 2px 7px;
      border-radius: 4px;
      color: #38bdf8;
      font-weight: 600;
    }
  </style>
</head>
<body>

  <div class="readme-card">
    <div class="readme-top-pill">Architecture Reference</div>
    <h1 class="project-title">Gaming Web App Analysis <span>System Architecture</span></h1>
    <p class="lead-text">
      Decoupled, modular cyber-forensic architecture decomposing autonomous crawling, video computer vision, deterministic risk scoring, and judicial evidence reporting.
    </p>

    <!-- CLEAN, POLISHED, NON-CROSSING MERMAID ARCHITECTURE DIAGRAM -->
    <div class="diagram-wrapper">
      <div class="mermaid">
flowchart TD
    %% Top Level: User
    User(["Investigator / User"])

    %% Presentation Layer
    subgraph Presentation["<b>Presentation Layer</b>"]
        NextJS["Next.js React Frontend<br/>(:3000)"]
    end

    %% Processing Engine
    subgraph Processing["<b>Processing Engine</b>"]
        direction TB
        API["FastAPI Backend (:8000)<br/>(api.py)"]
        
        subgraph Pipeline["Pipeline Modules"]
            direction LR
            Crawler["Playwright Stealth Crawler<br/>(crawler.py)"]
            Vision["Frame Extraction & OCR<br/>(extractframes.py)"]
            Scoring["Forensic Scoring & Sovereign LLM<br/>(engine/)"]
        end
    end

    %% Data & Storage Layer
    subgraph Storage["<b>Data & Storage Layer</b>"]
        DB[("PostgreSQL Database & Evidence Storage<br/>(:5432)")]
    end

    %% Clean Non-Crossing Connections
    User --> NextJS
    NextJS -->|"REST API / Live SSE"| API

    API -->|"1. Dispatch Crawl"| Crawler
    Crawler -->|"Recorded Video .webm"| Vision
    Vision -->|"Extracted OCR & QR Signals"| Scoring

    %% Direct parallel feeds down into Storage
    Crawler -->|"Browser Recordings"| DB
    Vision -->|"Annotated Proof Frames"| DB
    Scoring -->|"Verdicts & Attribution"| DB
    API -.->|"Task State & Progress"| DB

    %% Clean Modern Styling
    linkStyle default stroke:#64748b,stroke-width:1.8px;
    
    style User fill:#0f172a,stroke:#38bdf8,stroke-width:2px,color:#f8fafc;
    style NextJS fill:#1e293b,stroke:#3b82f6,stroke-width:1.5px,color:#f8fafc;
    style API fill:#1e293b,stroke:#818cf8,stroke-width:1.5px,color:#f8fafc;
    style Crawler fill:#111827,stroke:#f97316,stroke-width:1.5px,color:#f8fafc;
    style Vision fill:#111827,stroke:#22c55e,stroke-width:1.5px,color:#f8fafc;
    style Scoring fill:#111827,stroke:#ec4899,stroke-width:1.5px,color:#f8fafc;
    style DB fill:#1e293b,stroke:#10b981,stroke-width:2px,color:#f8fafc;
    
    style Presentation fill:#090d16,stroke:#334155,stroke-width:1px,color:#94a3b8;
    style Processing fill:#090d16,stroke:#334155,stroke-width:1px,color:#94a3b8;
    style Pipeline fill:#0f172a,stroke:#1e293b,stroke-width:1px,color:#64748b;
    style Storage fill:#090d16,stroke:#334155,stroke-width:1px,color:#94a3b8;
      </div>
    </div>

    <!-- BOTTOM DETAILED DOCUMENTATION AREA -->
    <div class="section-header">✨ Key Capabilities</div>
    
    <div class="capabilities-grid">
      <div class="cap-item">
        <div class="cap-item-title">1. Automated Stealth Crawling (crawler.py)</div>
        <div class="cap-item-desc">
          Autonomous Chromium crawler with 23 <code>playwright-stealth</code> evasions. Features 4 CAPTCHA solvers (GeeTest slider, Altcha PoW in ~0.10s, graphic OCR, and Turnstile). Navigates deposit cashiers to capture live merchant UPI VPAs and records high-res <code>.webm</code> video.
        </div>
      </div>

      <div class="cap-item">
        <div class="cap-item-title">2. Video Demux & Dual-Pass OCR (extractframes.py)</div>
        <div class="cap-item-desc">
          PyAV decodes video at an optimal 1.0 FPS (98.7% signal recall at 2.6× real-time speed). A 4-tier processing strategy skips 40–60% of static duplicate screens. Runs dual-pass Tesseract OCR (--psm 11 + currency whitelist) and decodes UPI/crypto QR codes via <code>pyzbar</code> + OpenCV.
        </div>
      </div>

      <div class="cap-item">
        <div class="cap-item-title">3. Multi-Vector Risk Scoring (engine/scoring.py)</div>
        <div class="cap-item-desc">
          Evaluates 1,529 statutory rules across 4 orthogonal vectors: Financial (<code>S_fin</code> 35%), Gambling (<code>S_gamb</code> 30%), Evasion (<code>S_evas</code> 20%), and Compliance (<code>S_comp</code> 15%). Non-linear logistic saturation ensures mathematical defensibility while linking deposits directly to illegal wagers.
        </div>
      </div>

      <div class="cap-item">
        <div class="cap-item-title">4. Air-Gapped Sovereign AI (engine/llm_summary.py)</div>
        <div class="cap-item-desc">
          Google Gemma 4 E4B (3.5 GB VRAM) runs locally on internal hardware via LM Studio (Port 1234) with zero cloud data leaks. Generates SHA-256 digital chain-of-custody hashes for all proof frames and compiles court-admissible Word (.docx) and Section 65B certified PDF dossiers.
        </div>
      </div>
    </div>

    <div class="section-header">🔌 System Infrastructure & Network Port Map</div>
    <table class="spec-table">
      <thead>
        <tr>
          <th>Layer</th>
          <th>Component</th>
          <th>Technology</th>
          <th>Port</th>
        </tr>
      </thead>
      <tbody>
        <tr>
          <td><b>Presentation Layer</b></td>
          <td>Investigator UI</td>
          <td>Next.js 14 + React + Tailwind</td>
          <td><span class="badge-port">3000</span></td>
        </tr>
        <tr>
          <td><b>Processing Engine</b></td>
          <td>REST API Server</td>
          <td>FastAPI + Uvicorn Async (<span class="badge-code">api.py</span>)</td>
          <td><span class="badge-port">8000</span></td>
        </tr>
        <tr>
          <td><b>Processing Engine</b></td>
          <td>Autonomous Crawler</td>
          <td>Playwright + Stealth (<span class="badge-code">crawler.py</span>)</td>
          <td><span class="badge-port">Internal</span></td>
        </tr>
        <tr>
          <td><b>Processing Engine</b></td>
          <td>Video & OCR Engine</td>
          <td>PyAV + OpenCV + Tesseract (<span class="badge-code">extractframes.py</span>)</td>
          <td><span class="badge-port">Internal</span></td>
        </tr>
        <tr>
          <td><b>Processing Engine</b></td>
          <td>Air-Gapped LLM Vision</td>
          <td>LM Studio / Google Gemma 4 E4B</td>
          <td><span class="badge-port">1234</span></td>
        </tr>
        <tr>
          <td><b>Data & Storage Layer</b></td>
          <td>Database & Evidence Storage</td>
          <td>PostgreSQL 16 & Local Artifact Storage</td>
          <td><span class="badge-port">5432</span></td>
        </tr>
      </tbody>
    </table>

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
    html_path = os.path.abspath("clean_framework_architecture.html")
    with open(html_path, "w", encoding="utf-8") as f:
        f.write(HTML_CONTENT)
    print(f"[*] Generated clean architecture HTML: {html_path}")

    png_path = os.path.abspath("clean_framework_architecture.png")
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        page = await browser.new_page(viewport={"width": 1050, "height": 1500}, device_scale_factor=2)
        await page.goto(f"file://{html_path}")
        await page.wait_for_selector(".mermaid svg", timeout=20000)
        await asyncio.sleep(2.0)
        await page.screenshot(path=png_path, full_page=True)
        await browser.close()
    
    print(f"[+] Rendered clean architecture PNG: {png_path} (Filesize: {os.path.getsize(png_path)} bytes)")

if __name__ == "__main__":
    asyncio.run(main())
