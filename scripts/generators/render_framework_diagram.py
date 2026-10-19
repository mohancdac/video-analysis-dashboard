#!/usr/bin/env python3
"""
Render Phased Mermaid Architecture Flow Diagram to high-resolution PNG using Playwright.
Clearly decomposes the pipeline into Phase 0 through Phase 7 with distinct subgraphs.
"""

import asyncio
import os
from playwright.async_api import async_playwright

HTML_CONTENT = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <title>Online Gaming Apps - Phased Forensic Architecture Framework</title>
  <script src="https://cdn.jsdelivr.net/npm/mermaid@10/dist/mermaid.min.js"></script>
  <style>
    @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap');
    body {
      font-family: 'Inter', sans-serif;
      background-color: #0b1120;
      color: #e2e8f0;
      margin: 0;
      padding: 40px 20px;
      display: flex;
      flex-direction: column;
      align-items: center;
    }
    .header {
      text-align: center;
      margin-bottom: 25px;
      max-width: 1000px;
    }
    h1 {
      font-size: 26px;
      color: #38bdf8;
      margin: 0 0 10px 0;
      letter-spacing: -0.5px;
    }
    p.subtitle {
      font-size: 14px;
      color: #94a3b8;
      margin: 0 0 15px 0;
      line-height: 1.5;
    }
    .phase-badge-row {
      display: flex;
      gap: 10px;
      justify-content: center;
      flex-wrap: wrap;
      margin-top: 10px;
    }
    .badge {
      font-size: 11.5px;
      padding: 4px 10px;
      border-radius: 6px;
      font-weight: 600;
      letter-spacing: 0.2px;
    }
    .badge-0 { background: #1e3a5f; color: #93c5fd; border: 1px solid #3b82f6; }
    .badge-1 { background: #372314; color: #fdba74; border: 1px solid #f97316; }
    .badge-2 { background: #143525; color: #86efac; border: 1px solid #22c55e; }
    .badge-3 { background: #2a1b4e; color: #d8b4fe; border: 1px solid #a855f7; }
    .badge-4 { background: #3b1828; color: #f472b6; border: 1px solid #ec4899; }
    .badge-5 { background: #1f2937; color: #cbd5e1; border: 1px solid #64748b; }

    #diagram-card {
      background: #111827;
      border: 1px solid #1f2937;
      border-radius: 14px;
      padding: 35px 30px;
      box-shadow: 0 25px 50px -12px rgba(0, 0, 0, 0.7);
      max-width: 1250px;
      width: 100%;
      box-sizing: border-box;
    }
    .mermaid {
      display: flex;
      justify-content: center;
    }
    .mermaid svg {
      max-width: 100% !important;
      height: auto;
    }
  </style>
</head>
<body>
  <div class="header">
    <h1>Online Gaming Apps — End-to-End Cyber-Forensic Assessment Framework</h1>
    <p class="subtitle">Complete Phased Pipeline Breakdown: Decomposing Ingestion, Autonomous Crawling, Computer Vision Extraction, Semantic Segmentation, Bayesian Scoring, Sovereign LLM Synthesis & Section 65B Certification.</p>
    <div class="phase-badge-row">
      <span class="badge badge-0">Phase 0: Intake & Triage</span>
      <span class="badge badge-1">Phase 1: Autonomous Crawler</span>
      <span class="badge badge-2">Phase 2: Video Decomposition</span>
      <span class="badge badge-3">Phase 3: Multi-Modal Vision</span>
      <span class="badge badge-4">Phase 4: Semantic Segmentation</span>
      <span class="badge badge-0">Phase 5: Bayesian Risk Scoring</span>
      <span class="badge badge-1">Phase 6: Sovereign Local LLM</span>
      <span class="badge badge-5">Phase 7: Court-Ready Reporting</span>
    </div>
  </div>

  <div id="diagram-card">
    <div class="mermaid">
flowchart TD
    %% ==========================================
    %% SUBGRAPH: PHASE 0 & 1
    %% ==========================================
    subgraph P01["<b>PHASE 0 & 1: Target Intake, Network Triage & Autonomous Crawler</b>"]
        Step1["<b>1. Target Complaint Intake</b><br/>• <b>Tech:</b> FastAPI + Pydantic + PostgreSQL 16 (:5432)<br/>• <b>Module:</b> api.py & models.py<br/>• Creates task record (status='pending'), validates URL / video"]
        
        Step2["<b>2. Pre-Flight Network & DNS Triage</b><br/>• <b>Tech:</b> dnspython + urllib3 + ssl + socket<br/>• <b>Module:</b> crawler_engine/preflight.py<br/>• Multi-hop redirect tracking, SSL SAN extraction, WAF detection"]

        Step3{"<b>3. Telegram Channel Detected?</b><br/>• <b>Tech:</b> Regex + BeautifulSoup4<br/>• Detects t.me/, wa.me/, social links"}

        Step3A["<b>3A. Telegram Evidence Mining</b><br/>• <b>Tech:</b> Telethon (MTProto API)<br/>• Density-normalized keyword mining, subscribers"]

        Step4["<b>4. Pre-Login Web Metadata Harvest</b><br/>• <b>Tech:</b> Playwright Async + BeautifulSoup4<br/>• Scrapes APK download URLs, footer Curacao/Malta licenses"]

        Step5["<b>5. Stealth Authentication & 4 CAPTCHA Solvers</b><br/>• <b>Tech:</b> Playwright + playwright-stealth (23 patches) + OpenCV<br/>• Solves GeeTest sliders, Altcha PoW (0.10s), Graphic OCR, Turnstile"]

        Step6["<b>6. Context Navigation & Session Recording</b><br/>• <b>Tech:</b> Chrome DevTools Protocol (CDP) + PyAV Recorder<br/>• Triggers deposit flow; captures live UPI/Crypto APIs; records .webm video"]
    end

    %% ==========================================
    %% SUBGRAPH: PHASE 2
    %% ==========================================
    subgraph P2["<b>PHASE 2: Video Decomposition & Temporal Deduplication</b>"]
        P2_1["<b>7. PyAV 1.0 FPS Packet Demuxing</b><br/>• <b>Tech:</b> PyAV (FFmpeg 6.0 C-bindings)<br/>• Uniform 1.0s interval creates 1:1 second-to-frame mapping"]

        P2_2{"<b>8. Frame Drift & Blank Screen Filter</b><br/>• <b>Tech:</b> NumPy + OpenCV<br/>• Blank check: std &lt; 2.5?<br/>• Pixel drift: 64x64 grayscale L1 delta &lt; 8%?"}

        P2_3["<b>8A. Adaptive Frame Skip</b><br/>• Skips redundant OCR on static screens<br/>• Eliminates 45–60% of unnecessary CPU compute"]

        P2_4["<b>8B. Valid Screen-Changing Frame</b><br/>• Dispatches to multi-modal extraction pipeline"]
    end

    %% ==========================================
    %% SUBGRAPH: PHASE 3
    %% ==========================================
    subgraph P3["<b>PHASE 3: Multi-Modal Computer Vision & Feature Extraction</b>"]
        P3_OCR["<b>9. Dual-Pass Tesseract OCR Engine</b><br/>• <b>Tech:</b> pytesseract (--oem 1 --psm 11)<br/>• Pass 1: CLAHE contrast + adaptive thresholding<br/>• Pass 2: Alphanumeric + currency whitelist (₹0-9 a-zA-Z)"]

        P3_ROI["<b>10. Payment Region-of-Interest (ROI) Crop</b><br/>• <b>Tech:</b> OpenCV bicubic 2x upscaling<br/>• Scans bottom-center (y: 30–80%, x: 10–90%) for cashier balances"]

        P3_QR["<b>11. 2D Matrix QR Code Decoder</b><br/>• <b>Tech:</b> pyzbar + OpenCV (cv2.QRCodeDetector) + re<br/>• Extracts upi://pay?pa=... deep-links, bank IFSC, TRC-20 USDT wallets"]

        P3_BOX["<b>12. Forensic Bounding Box Annotation</b><br/>• <b>Tech:</b> OpenCV (cv2.rectangle) + Pytesseract (Output.DICT)<br/>• Overlays color-coded boxes: Green=Banking, Orange=Odds, Red=UPI/QR, Blue=KYC"]
    end

    %% ==========================================
    %% SUBGRAPH: PHASE 4
    %% ==========================================
    subgraph P4["<b>PHASE 4: Semantic Narrative Segmentation & Proof Curation</b>"]
        P4_1["<b>13. Anchor Token Stability & Jaccard Drift</b><br/>• <b>Tech:</b> collections.Counter + Python set operations<br/>• Declares scene transition when Jaccard token overlap drops below 75%"]

        P4_2["<b>14. Chronological Narrative Clustering</b><br/>• Groups continuous frames into behavioral chapters:<br/>[Landing Page] ──► [Auth / KYC] ──► [Cashier / Deposit] ──► [Betting Gameplay]"]

        P4_3["<b>15. Authoritative Proof Frame Curation</b><br/>• <b>Tech:</b> Pillow (PILImage) + engine/frame_annotator.py<br/>• Selects median timestamp keyframe as verified court visual exhibit"]

        P4_4["<b>16. Standalone Payment Segment Injection</b><br/>• Automatically isolates frames with QR/UPI/IFSC into high-priority payment evidence"]
    end

    %% ==========================================
    %% SUBGRAPH: PHASE 5
    %% ==========================================
    subgraph P5["<b>PHASE 5: Deterministic Mathematical & Bayesian Risk Scoring</b>"]
        P5_1["<b>17. Rule-Based Signal Evaluation</b><br/>• <b>Tech:</b> engine/scoring.py + rules/*.json<br/>• Cross-references against 1,434 signals (UPI, Gateways, Odds, Casino)"]

        P5_2["<b>18. Multi-Vector Quantitative Risk Calculation</b><br/>• <b>Tech:</b> Python math + NumPy<br/>• Calculates S_fin (Financial), S_gamb (Gambling), S_evas (Anonymity)<br/>• Saturated Sigmoid: Confidence = 100 * (1 - e^(-x/35))"]

        P5_3["<b>19. Section 65B Cryptographic Hashing</b><br/>• <b>Tech:</b> hashlib (SHA-256)<br/>• Generates tamper-proof SHA-256 hash manifest for video & proof frames"]

        P5_4["<b>20. PostgreSQL 16 Persistence</b><br/>• <b>Tech:</b> SQLAlchemy + PostgreSQL 16 (:5432)<br/>• Persists tasks, segments, and native JSONB scoring vectors"]
    end

    %% ==========================================
    %% SUBGRAPH: PHASE 6 & 7
    %% ==========================================
    subgraph P67["<b>PHASE 6 & 7: Sovereign LLM Synthesis & Judicial Reporting</b>"]
        P6["<b>21. Sovereign Local LLM Evidence Synthesis</b><br/>• <b>Tech:</b> Google Gemma 4 E4B (GGUF) via LM Studio / Ollama (:1234)<br/>• <b>Module:</b> engine/final_summary.py<br/>• Air-gapped multi-modal narrative synthesis; zero third-party cloud data leakage"]

        P7["<b>22. Judicial Dossier Compilation & UI Delivery</b><br/>• <b>Tech:</b> python-docx + LibreOffice + ReportLab + Next.js 14 (:3000)<br/>• <b>Module:</b> generate_docx_report.py & api.py<br/>• Generates Section 65B certified PDF/DOCX reports + inter-agency CMS sync"]
    end

    %% ==========================================
    %% PIPELINE FLOW CONNECTIONS
    %% ==========================================
    Step1 --> Step2
    Step2 --> Step3
    Step3 -- Yes --> Step3A
    Step3 -- No --> Step4
    Step3A --> Step4
    Step4 --> Step5
    Step5 --> Step6

    %% From Crawl to Phase 2
    Step6 --> P2_1
    P2_1 --> P2_2
    P2_2 -- "Drift &lt; 8% (Unchanged)" --> P2_3
    P2_2 -- "Drift &gt;= 8% (Changed)" --> P2_4

    %% From Phase 2 to Phase 3
    P2_4 --> P3_OCR
    P3_OCR --> P3_ROI
    P2_4 --> P3_QR
    P3_OCR --> P3_BOX
    P3_ROI --> P3_BOX
    P3_QR --> P3_BOX

    %% From Phase 3 to Phase 4
    P3_BOX --> P4_1
    P4_1 --> P4_2
    P4_2 --> P4_3
    P4_2 --> P4_4

    %% From Phase 4 to Phase 5
    P4_3 --> P5_1
    P4_4 --> P5_1
    P5_1 --> P5_2
    P5_2 --> P5_3
    P5_3 --> P5_4

    %% From Phase 5 to Phase 6 & 7
    P5_4 --> P6
    P6 --> P7

    %% LINK STYLING
    linkStyle default stroke:#64748b,stroke-width:2px;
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

async def render():
    html_file = os.path.abspath("framework_diagram.html")
    output_png = os.path.abspath("framework_pipeline_architecture.png")
    
    with open(html_file, "w", encoding="utf-8") as f:
        f.write(HTML_CONTENT)
    print(f"Written Phased HTML template to {html_file}")

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        page = await browser.new_page(viewport={"width": 1450, "height": 3400}, device_scale_factor=2)
        await page.goto(f"file://{html_file}", wait_until="networkidle")
        
        # Wait for mermaid SVG to be rendered
        await page.wait_for_selector(".mermaid svg", timeout=15000)
        await page.wait_for_timeout(1000)
        
        # Screenshot the whole body card with high resolution
        card = page.locator("body")
        await card.screenshot(path=output_png)
        await browser.close()

    print(f"✅  Successfully generated Phased Architecture Diagram image at: {output_png}")

if __name__ == "__main__":
    asyncio.run(render())
