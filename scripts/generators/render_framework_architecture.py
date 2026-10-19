#!/usr/bin/env python3
"""
render_framework_architecture.py
Generates an authentic, end-to-end architecture diagram of our exact codebase
and renders it to high-resolution PNG using Playwright.
"""

import asyncio
import os
from playwright.async_api import async_playwright

HTML_CONTENT = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <title>Cyber-Forensic Video & Web Analysis Framework — End-to-End System Architecture</title>
  <script src="https://cdn.jsdelivr.net/npm/mermaid@10/dist/mermaid.min.js"></script>
  <style>
    @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800;900&family=JetBrains+Mono:wght@400;600&display=swap');
    
    * {
      box-sizing: border-box;
    }

    body {
      font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
      background-color: #080c16;
      color: #f1f5f9;
      margin: 0;
      padding: 40px 30px;
      display: flex;
      flex-direction: column;
      align-items: center;
    }

    .header-box {
      text-align: center;
      max-width: 1400px;
      width: 100%;
      margin-bottom: 28px;
    }

    .framework-title {
      font-size: 28px;
      font-weight: 800;
      color: #38bdf8;
      letter-spacing: -0.6px;
      margin: 0 0 10px 0;
      text-transform: uppercase;
    }

    .framework-subtitle {
      font-size: 14.5px;
      color: #94a3b8;
      margin: 0 auto 18px auto;
      max-width: 1100px;
      line-height: 1.6;
    }

    .stage-badges {
      display: flex;
      flex-wrap: wrap;
      gap: 10px;
      justify-content: center;
      margin-bottom: 10px;
    }

    .stage-pill {
      font-size: 11.5px;
      font-weight: 700;
      padding: 5px 12px;
      border-radius: 6px;
      letter-spacing: 0.3px;
    }

    .pill-1 { background: #0f233d; color: #60a5fa; border: 1px solid #1d4ed8; }
    .pill-2 { background: #371b10; color: #fb923c; border: 1px solid #c2410c; }
    .pill-3 { background: #063124; color: #4ade80; border: 1px solid #15803d; }
    .pill-4 { background: #26173d; color: #c084fc; border: 1px solid #7e22ce; }
    .pill-5 { background: #380e22; color: #f472b6; border: 1px solid #be185d; }
    .pill-6 { background: #2d260c; color: #facc15; border: 1px solid #a16207; }
    .pill-7 { background: #132426; color: #2dd4bf; border: 1px solid #0f766e; }

    #diagram-container {
      background: #0d1527;
      border: 1px solid #1e293b;
      border-radius: 16px;
      padding: 36px 28px;
      box-shadow: 0 25px 50px -12px rgba(0, 0, 0, 0.85);
      max-width: 1560px;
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

    .footer-notes {
      margin-top: 24px;
      max-width: 1400px;
      width: 100%;
      display: grid;
      grid-template-columns: repeat(4, 1fr);
      gap: 16px;
    }

    .note-card {
      background: #0f172a;
      border: 1px solid #1e293b;
      border-radius: 10px;
      padding: 14px 16px;
      font-size: 12px;
      color: #94a3b8;
      line-height: 1.5;
    }

    .note-card strong {
      color: #38bdf8;
      display: block;
      font-size: 13px;
      margin-bottom: 4px;
    }
  </style>
</head>
<body>

  <div class="header-box">
    <div class="framework-title">End-to-End Cyber-Forensic Assessment Framework</div>
    <div class="framework-subtitle">
      Comprehensive architectural flow tracing the entire pipeline: Target Ingestion & REST Dispatch, Autonomous Headless Crawler & Anti-Bot Solvers, PyAV 1.0 FPS Demuxing & Dual-Pass OCR, Semantic Narrative Segmentation, Deterministic Multi-Vector Risk Engine, Air-Gapped Sovereign LLM Synthesis, and Court-Ready Judicial Reporting.
    </div>
    <div class="stage-badges">
      <span class="stage-pill pill-1">Stage 1: Ingestion & API Dispatch</span>
      <span class="stage-pill pill-2">Stage 2: Autonomous Crawler & Solvers</span>
      <span class="stage-pill pill-3">Stage 3: Video Demux & Vision OCR</span>
      <span class="stage-pill pill-4">Stage 4: Semantic Segmentation</span>
      <span class="stage-pill pill-5">Stage 5: Deterministic Risk Engine</span>
      <span class="stage-pill pill-6">Stage 6: Sovereign LLM & Section 65B</span>
      <span class="stage-pill pill-7">Stage 7: PostgreSQL & Next.js UI</span>
    </div>
  </div>

  <div id="diagram-container">
    <div class="mermaid">
flowchart TB
    %% ========================================================
    %% STAGE 1: INGESTION & DISPATCH
    %% ========================================================
    subgraph S1["<b>STAGE 1: Ingestion, Task Repository & Telemetry Stream</b>"]
        direction TB
        ClientReq["<b>Client Ingestion Request</b><br/>• <b>Sources:</b> Next.js UI (:3000), Streamlit (:8501), Cyber Cell REST Client<br/>• <b>Payload:</b> Target URL, Video File (.mp4/.webm), Complaint ID, Seed Creds"]
        
        FastAPI_App["<b>FastAPI REST Gateway (api.py)</b><br/>• <b>Port:</b> 8000 | <b>CORS:</b> Enabled<br/>• <b>Routes:</b> /api/crawl, /api/analyze, /submit_otp/{id}, /api/progress/{id}"]

        CleanArch["<b>Clean Architecture Dependency Container</b><br/>• <b>Use Cases:</b> CrawlWebpageUseCase, AnalyzeVideoUseCase, GenerateReportUseCase<br/>• <b>Adapters:</b> PlaywrightCrawler, TesseractVision, GeminiLLM, SQLAlchemyRepo"]

        TelemetryMgr["<b>In-Memory Live Telemetry Handler</b><br/>• <b>Class:</b> InMemoryTelemetryHandler(logging.Handler)<br/>• <b>State:</b> ContextVar(current_task_id) | Deque buffer (maxlen=600)<br/>• Real-time SSE / polling log stream to UI"]

        DB_Init[("<b>PostgreSQL 16 Database</b><br/>• <b>Port:</b> 5432 (Docker Container)<br/>• <b>Models:</b> VideoTask (status='pending', progress=0.0)")]

        ClientReq --> FastAPI_App
        FastAPI_App --> CleanArch
        CleanArch --> TelemetryMgr
        CleanArch --> DB_Init
    end

    %% ========================================================
    %% STAGE 2: AUTONOMOUS CRAWLER & ANTI-BOT ENGINE
    %% ========================================================
    subgraph S2["<b>STAGE 2: Autonomous Headless Crawler & Anti-Bot Engine (crawler_engine/)</b>"]
        direction TB
        CrawlerRunner["<b>Crawler Orchestrator (crawler_engine/runner.py)</b><br/>• Function: crawl_and_record(target_url, duration=60s)<br/>• Headless Chromium with 23 playwright-stealth anti-detection patches"]

        Preflight["<b>Pre-Flight Intelligence (preflight.py)</b><br/>• Multi-hop 301/302 redirect tracer<br/>• dnspython DNS resolver<br/>• SSL SAN cert parsing & WAF/Cloudflare detector"]

        SocialAPK["<b>Intelligence Harvesters</b><br/>• <b>Social (social_harvester.py):</b> Scrapes t.me/*, wa.me/*, referral IDs<br/>• <b>APK Hunter (apk_hunter.py):</b> Detects hidden CDN APKs (speedcdn.io) & SHA-256<br/>• <b>Legal (legal_harvester.py):</b> Scrapes Curacao/Malta license, checks Terms box"]

        Solvers["<b>Autonomous Anti-Bot Solvers (solvers.py)</b><br/>• <b>GeeTest Slider:</b> OpenCV Canny edge detection + template match + bezier drag<br/>• <b>Altcha PoW:</b> Decodes payload + SHA-256 brute force nonce solver (0.10s)<br/>• <b>Graphic OCR:</b> CLAHE + adaptive threshold + Tesseract character whitelist<br/>• <b>Turnstile / reCAPTCHA:</b> Automated iframe solver"]

        AuthModule["<b>Stealth Authentication (auth.py)</b><br/>• Auto-fills seed credentials; handles register-to-login tab toggle<br/>• <b>Human-in-the-loop:</b> CRAWLER_STATES event hook for SMS/OTP verification"]

        CashierModule["<b>Financial Cashier Triggering (cashier.py)</b><br/>• Explores wallet/deposit modals, selects amount, triggers UPI gateway<br/>• CDP Network Interception: sniffs JSON payloads for live UPI VPAs & dynamic QRs"]

        VideoRecorder["<b>CDP Video Recording Pipeline</b><br/>• Captures real-time browser viewport interactions<br/>• Emits forensic video: <b>crawled_session.webm / mp4</b>"]

        CrawlerRunner --> Preflight
        Preflight --> SocialAPK
        SocialAPK --> Solvers
        Solvers --> AuthModule
        AuthModule --> CashierModule
        CashierModule --> VideoRecorder
    end

    %% ========================================================
    %% STAGE 3: VIDEO DEMUX & COMPUTER VISION OCR
    %% ========================================================
    subgraph S3["<b>STAGE 3: Video Demuxing & Multi-Modal Feature Extraction (extractframes.py)</b>"]
        direction TB
        PyAV_Demux["<b>PyAV Packet Demuxing (FFmpeg 6.0 C-Bindings)</b><br/>• Uniform 1.0s sample rate (sampleSeconds=1.0) creates 1:1 second-to-frame index<br/>• Frame PTS timestamp synchronization & background progress callback"]

        HashFilter{"<b>Adaptive Pixel-Hash Drift Filter</b><br/>• Downsamples frame to 64x64 grayscale<br/>• Blank check: standard deviation &lt; 2.5?<br/>• Pixel drift: L1 diff against last OCR frame &lt; 8%?"}

        SkipFrame["<b>Adaptive Cache Hit (Skip OCR)</b><br/>• Static/duplicate screen detected<br/>• Reuses previous normalized OCR tokens<br/>• Eliminates 45–60% of CPU compute"]

        DualOCR["<b>Dual-Pass Tesseract OCR Engine</b><br/>• <b>Preprocessing:</b> Grayscale + 2x Bicubic upscale + Gaussian blur + Adaptive threshold<br/>• <b>Pass 1:</b> pytesseract (--oem 1 --psm 11)<br/>• <b>Pass 2 (Fallback):</b> Alphanumeric & currency whitelist (₹0-9 a-zA-Z) if digits missing"]

        ROICrop["<b>Payment Region of Interest (ROI) Crop</b><br/>• Crops bottom-center cashier area (y: 30–80%, x: 10–90%)<br/>• 2x bicubic upscale for fine print amounts, UTR numbers & beneficiary names"]

        QRScanner["<b>Matrix QR Code Decoder (engine/qr_scanner.py)</b><br/>• Dual engine: pyzbar + cv2.QRCodeDetector fallback<br/>• Decodes upi://pay?pa=... deep-links, IFSC codes, TRC-20 USDT wallets"]

        Annotator["<b>Forensic Bounding Box Annotator (engine/frame_annotator.py)</b><br/>• Overlays coordinate-aware boxes with 7 regulatory tiers:<br/>🟢 Green: Banking | 🟠 Orange: Gaming | 🟡 Yellow: Social | 🔵 Blue: Auth<br/>🟣 Purple: Legal | 🔴 Red: Payment Indicators | 🩵 Cyan: Rewards"]

        PyAV_Demux --> HashFilter
        HashFilter -- "Diff &lt; 8% (Static)" --> SkipFrame
        HashFilter -- "Diff &ge; 8% (Active)" --> DualOCR
        DualOCR --> ROICrop
        DualOCR --> Annotator
        ROICrop --> Annotator
        PyAV_Demux --> QRScanner
        QRScanner --> Annotator
    end

    %% ========================================================
    %% STAGE 4: SEMANTIC SEGMENTATION & PROOF CURATION
    %% ========================================================
    subgraph S4["<b>STAGE 4: Semantic Narrative Segmentation & Proof Curation (extractframes.py)</b>"]
        direction TB
        TokenNorm["<b>Token Normalization & Anchor Tracking</b><br/>• Lowercase conversion, special char stripping, stop-word purging<br/>• Anchor Tokens: alphabetic words &ge; 6 chars occurring &ge; 3 times"]

        JaccardSeg{"<b>Jaccard Stability Scene Detector</b><br/>• Evaluates token overlap: J = |A ∩ B| / |A ∪ B|<br/>• Does similarity drop &lt; 0.75 for 5 consecutive frames?"}

        NarrativeCluster["<b>Narrative Behavioral Clustering</b><br/>• Groups continuous frames into behavioral chapters:<br/>[1. Landing / Promo] ──► [2. Auth / KYC] ──► [3. Cashier / Deposit] ──► [4. Live Wagering]"]

        StandalonePay["<b>Standalone Payment Segment Injection</b><br/>• Deduplicates payment signatures (QR payload, amounts, counterparties)<br/>• Immediately isolates cashier/QR frames into high-priority 1-frame evidence"]

        ProofFrameCurator["<b>Authoritative Proof Frame Curation</b><br/>• Selects median timestamp keyframe (t_mid) for each segment<br/>• Saves high-resolution annotated image: <b>frame{N}_annotated.jpg</b>"]

        TokenNorm --> JaccardSeg
        JaccardSeg -- "J &ge; 0.75 (Same Scene)" --> NarrativeCluster
        JaccardSeg -- "J &lt; 0.75 (Scene Change)" --> NarrativeCluster
        NarrativeCluster --> StandalonePay
        NarrativeCluster --> ProofFrameCurator
        StandalonePay --> ProofFrameCurator
    end

    %% ========================================================
    %% STAGE 5: DETERMINISTIC MATHEMATICAL RISK ENGINE
    %% ========================================================
    subgraph S5["<b>STAGE 5: Deterministic Mathematical Risk Engine (engine/scoring.py)</b>"]
        direction TB
        CatalogMatching["<b>1,529 Signal Rules Catalog Matching</b><br/>• 497 Betting & Gaming Rules (rules/bettingSignals.json)<br/>• 1,032 Banking & Mule Rules (rules/transactionSignals.json)"]

        MathFormulas["<b>Deterministic Mathematical Scoring Models</b><br/>• <b>Context Confidence:</b> S_bank = 100·(1 - 0.88^N)·(0.70 + 0.30·min(1, K/6)) + Boost (Cap: 88%)<br/>• <b>Transaction Likelihood:</b> S_txn = min(85.0, Detected Signals × 18.0)<br/>• <b>Betting Saturation:</b> S_gamb = 100·(1 - e^(-Raw/35.0)) with 3-tap temporal smoothing<br/>• <b>Tri-Factor Execution:</b> Proof ∧ Completion ∧ Amount &rArr; 100% (EXECUTED)<br/>• <b>Purpose Attribution:</b> Temporal inverse-distance weighting &ge; 35% (Tobler's Law)"]

        DecisionMatrix["<b>SOP Decision Matrix & Classification (engine/final_verdict.py)</b><br/>• 🔴 <b>CRITICAL MALICIOUS:</b> S_gamb &ge; 70% ∧ S_bank &ge; 50% ∧ Purpose &ge; 35% ∧ Tri-Factor &ge; 85%<br/>• 🟠 <b>HIGH-RISK LOBBY:</b> S_gamb &ge; 70% ∧ S_bank &lt; 30%<br/>• 🟠 <b>HIGH-RISK EVASION:</b> S_gamb &ge; 50% ∧ (Off-store APK ∨ Telegram/WhatsApp Redirect)<br/>• 🟠 <b>HIGH-RISK CASHIER:</b> S_gamb &ge; 50% ∧ S_bank &ge; 50% ∧ S_txn &ge; 36%<br/>• 🟡 <b>MODERATE-HIGH CASH:</b> S_gamb &isin; [40%, 70%) ∧ S_bank &ge; 40%<br/>• 🟢 <b>INFORMATIONAL / CLEAN:</b> Baseline non-wagering platform"]

        CatalogMatching --> MathFormulas
        MathFormulas --> DecisionMatrix
    end

    %% ========================================================
    %% STAGE 6: SOVEREIGN LLM & SECTION 65B CERTIFICATION
    %% ========================================================
    subgraph S6["<b>STAGE 6: Sovereign Local LLM Synthesis & Digital Forensic Packaging</b>"]
        direction TB
        LocalLLM["<b>Air-Gapped Sovereign LLM (engine/llm_summary.py)</b><br/>• <b>Local Endpoint:</b> http://10.244.1.54:1234/v1 (LM Studio Sovereign Host)<br/>• <b>Model:</b> google/gemma-4-e4b (3.2 GB VRAM) | Zero external cloud API calls<br/>• Synthesizes executive narrative, transaction mechanics & statutory violations"]

        Sec65B["<b>Section 65B Electronic Evidence Packaging (hashlib)</b><br/>• Computes SHA-256 cryptographic hashes for video, proof frames & APKs<br/>• Embeds digital chain-of-custody certificate with UTC timestamps & machine specs"]

        ReportGen["<b>Court-Ready Judicial Dossier Generation</b><br/>• <b>DOCX Dossier (generate_docx_report.py):</b> 12-section court report with annotated exhibits<br/>• <b>PDF Export:</b> Headless LibreOffice / ReportLab binary compilation<br/>• <b>Interactive HTML (generate_html_report.py):</b> Standalone evidence viewer"]

        LocalLLM --> Sec65B
        Sec65B --> ReportGen
    end

    %% ========================================================
    %% STAGE 7: PERSISTENCE & FRONTEND DASHBOARD
    %% ========================================================
    subgraph S7["<b>STAGE 7: PostgreSQL Persistence & Next.js 14 Dashboard UI</b>"]
        direction TB
        DB_Persist[("<b>PostgreSQL 16 Relational Tables</b><br/>• <b>video_tasks:</b> Task status, progress, complaint ID, timestamps<br/>• <b>video_segments:</b> Segment start/end, AI summary, proof frame path<br/>• <b>analysis_summaries:</b> Native JSONB scoring vectors & attribution maps")]

        NextJS_UI["<b>Next.js 14 Enterprise Dashboard (Port 3000)</b><br/>• <b>OverviewTab.tsx:</b> Risk dials, high-level metrics, violation alert banners<br/>• <b>SegmentExplorerTab.tsx:</b> Synced video player scrubbing to annotated proof frames<br/>• <b>ReportsTab.tsx:</b> SOP verdict cards, rule audit trails, one-click PDF/DOCX downloads<br/>• <b>TransactionsTab.tsx:</b> Extracted UPI VPAs, bank IFSCs, crypto wallet tables<br/>• <b>TimelineTab.tsx:</b> Temporal chart tracking S_gamb vs S_bank progression"]

        DB_Persist --> NextJS_UI
    end

    %% ========================================================
    %% PIPELINE TRANSITIONS
    %% ========================================================
    CleanArch -.-> CrawlerRunner
    FastAPI_App -.-> PyAV_Demux
    VideoRecorder ==> PyAV_Demux
    SkipFrame --> TokenNorm
    Annotator --> TokenNorm
    ProofFrameCurator ==> CatalogMatching
    DecisionMatrix ==> LocalLLM
    ReportGen ==> DB_Persist
    DB_Init -.-> DB_Persist
    FastAPI_App <===> NextJS_UI

    %% STYLING
    linkStyle default stroke:#64748b,stroke-width:2px;
    </div>
  </div>

  <div class="footer-notes">
    <div class="note-card">
      <strong>Zero Cloud Data Leakage</strong>
      All OCR, computer vision, mathematical scoring, and LLM narrative synthesis run 100% on sovereign local infrastructure via PyTorch, Tesseract, and local LM Studio (:1234).
    </div>
    <div class="note-card">
      <strong>Legal Admissibility (Sec 65B)</strong>
      Every proof frame, video packet, and discovered APK binary is fingerprinted with SHA-256 cryptographic hashes for full compliance with the Indian Evidence Act.
    </div>
    <div class="note-card">
      <strong>Deterministic Math Core</strong>
      Verdicts are not left to probabilistic AI hallucinations. Classification uses a strict multi-vector decision matrix with asymptotic saturation and Tobler's temporal nexus.
    </div>
    <div class="note-card">
      <strong>Decoupled Architecture</strong>
      Clean separation between FastAPI REST services (:8000), Dockerized PostgreSQL 16 (:5432), and Next.js 14 React UI (:3000) ensures fault isolation and horizontal scale.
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
    html_path = os.path.abspath("framework_architecture_full.html")
    with open(html_path, "w", encoding="utf-8") as f:
        f.write(HTML_CONTENT)
    print(f"[*] Generated full architecture HTML: {html_path}")

    png_path = os.path.abspath("framework_architecture_full.png")
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        # Large viewport to capture all 7 stages in full clarity without truncation
        page = await browser.new_page(viewport={"width": 1700, "height": 3400}, device_scale_factor=2)
        await page.goto(f"file://{html_path}")
        await page.wait_for_selector(".mermaid svg", timeout=20000)
        await asyncio.sleep(2.0)
        await page.screenshot(path=png_path, full_page=True)
        await browser.close()
    
    print(f"[+] Rendered high-resolution architecture PNG: {png_path} (Filesize: {os.path.getsize(png_path)} bytes)")

if __name__ == "__main__":
    asyncio.run(main())
