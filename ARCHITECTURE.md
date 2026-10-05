# Video Evidence Promotion & Regulatory Tracking System
## Full End-to-End System Architecture Specification

This document provides the authentic, code-accurate technical architecture of the entire Cyber-Forensic Assessment and Video Intelligence System, tracing every module from target intake to court-ready Section 65B evidence packaging.

---

## 1. Architectural Overview & System Flow Diagram

The architecture is organized into **7 Phased Execution Stages**, ensuring complete separation of concerns, zero cloud data leakage (100% sovereign air-gapped computation), deterministic legal defensibility, and asynchronous high-throughput execution.

![End-to-End System Architecture](framework_architecture_full.png)

*Interactive version available at:* [`framework_architecture_full.html`](file:///home/satyam/gaming-app-analysis/video-analysis-dashboard/framework_architecture_full.html)

---

## 2. Exhaustive Step-by-Step Pipeline Walkthrough

### **Stage 1: Target Ingestion, Task Repository & Telemetry Stream**
- **Entry Points:**
  - Automated REST requests or interactive uploads from the Next.js 14 Dashboard (`:3000`) or Streamlit UI (`:8501`).
  - FastAPI REST Gateway (`api.py` on port `:8000`).
- **Endpoints:**
  - `POST /api/crawl`: Accepts target URL, complaint ID, seed credentials, and proxy settings.
  - `POST /api/analyze`: Accepts raw video uploads (`.mp4`, `.webm`, `.mkv`).
  - `POST /submit_otp/{task_id}`: Human-in-the-loop hook for 2FA / SMS OTP bypass.
  - `GET /api/progress/{task_id}`: Polling endpoint tracking progress from `0.0` to `1.0`.
- **Clean Architecture Domain Container:**
  - Use Cases: `CrawlWebpageUseCase`, `AnalyzeVideoUseCase`, `GenerateReportUseCase`.
  - Infrastructure Adapters: `PlaywrightCrawlerAdapter`, `TesseractVisionAdapter`, `GeminiLLMAdapter`, `SQLAlchemyTaskRepository`.
- **Real-Time Telemetry:**
  - `InMemoryTelemetryHandler(logging.Handler)` maintains a 600-entry in-memory ring buffer bound to `contextvars.ContextVar("current_task_id")`, streaming real-time logs to the UI via SSE / polling.
- **Initial Persistence:**
  - Records task in PostgreSQL 16 (`video_tasks`) with `status='pending'` and `progress=0.0`.

---

### **Stage 2: Autonomous Headless Crawler & Anti-Bot Engine (`crawler_engine/`)**
- **Orchestrator:** `crawler_engine/runner.py` (`crawl_and_record`).
  - Launches headless Chromium via Playwright instrumented with 23 `playwright-stealth` evasions to mask `navigator.webdriver`, WebGL vendor strings, and permissions flags.
- **Pre-Flight Intelligence (`crawler_engine/preflight.py`):**
  - Resolves DNS and nameservers via `dnspython`.
  - Traces multi-hop HTTP 301/302 redirects to identify cloaked mirror domains.
  - Parses SSL SAN certificates and fingerprints Cloudflare / AWS WAF defenses.
- **Social & Referral Mining (`crawler_engine/social_harvester.py`):**
  - Extracts Telegram channels (`t.me/*`), WhatsApp support numbers (`wa.me/*`), and affiliate referral codes.
- **APK Hunter (`crawler_engine/apk_hunter.py`):**
  - Detects background APK download buttons and hidden CDN mirrors (e.g., `speedcdn.io`).
  - Downloads APK binaries in the background and computes SHA-256 integrity hashes.
- **Legal Harvester (`crawler_engine/legal_harvester.py`):**
  - Performs smooth human-like footer scrolling to extract Curacao e-Gaming / Malta MGA license numbers and auto-check mandatory Terms & Conditions checkboxes.
- **Stealth Authentication & Anti-Bot Solvers (`crawler_engine/solvers.py`, `auth.py`):**
  - Handles registration-to-login tab toggling and autofills test credentials.
  - Employs 4 automated CAPTCHA solvers:
    1. *GeeTest Slider:* OpenCV Canny edge detection + template matching to calculate slide gap distance and simulate human-bezier drag.
    2. *Altcha PoW:* Multi-threaded SHA-256 brute force nonce solver (resolves in ~0.10s).
    3. *Graphic OCR:* CLAHE contrast + adaptive thresholding + Tesseract character whitelist.
    4. *Turnstile / reCAPTCHA:* Automated iframe element solvers.
- **Financial Cashier Exploration (`crawler_engine/cashier.py`):**
  - Navigates deposit modals, selects predefined amounts (e.g. ₹500), and triggers payment gateway checkout.
  - Intercepts Chrome DevTools Protocol (CDP) network JSON streams to extract live merchant UPI VPAs (`pa=`), dynamic QR codes, and gateway URLs.
- **Session Video Capture:**
  - Emits high-framerate `.webm` recording (`crawled_session.webm`) of the autonomous session.

---

### **Stage 3: Video Decomposition & Computer Vision Feature Extraction (`extractframes.py`)**
- **PyAV Packet Demuxing:**
  - Reads video stream via PyAV (FFmpeg 6.0 C-bindings).
  - Enforces a uniform 1.0s sample rate (`sampleSeconds=1.0`), guaranteeing a strict 1:1 second-to-frame index.
- **Adaptive Pixel-Hash Drift Filter:**
  - Downsamples each frame to 64x64 grayscale.
  - *Blank Screen Rejector:* Skips frames with standard deviation $\sigma < 2.5$ (solid white/black loading screens).
  - *Pixel Difference Filter:* Calculates mean $L_1$ pixel delta against the last OCR frame. If delta $< 8.0\%$, reuses previous OCR results, bypassing Tesseract and saving 45–60% of CPU compute.
- **Dual-Pass Tesseract OCR Engine:**
  - *Preprocessing (`preprocess_for_ocr`):* Grayscale conversion, 2x bicubic upscaling, Gaussian blur ($5\times 5$), adaptive Gaussian thresholding.
  - *Pass 1:* `pytesseract` with `--oem 1 --psm 11` (sparse text segmentation).
  - *Pass 2 (Whitelist Fallback):* If length $\ge 15$ characters and digits are missing, invokes alphanumeric/currency whitelist (`₹0-9 a-zA-Z`).
- **Payment Region of Interest (ROI) Crop:**
  - Crops center-bottom cashier quadrant ($y \in [30\%, 80\%]$, $x \in [10\%, 90\%]$), upscales 2x, extracting fine print amounts and UTR reference numbers.
- **Matrix QR Code Decoder (`engine/qr_scanner.py`):**
  - Dual-engine scanning: `pyzbar` with OpenCV `cv2.QRCodeDetector` fallback.
  - Extracts UPI deep links (`upi://pay?pa=...`), bank IFSC codes, and TRC-20 USDT crypto wallet addresses.
- **Forensic Bounding Box Annotator (`engine/frame_annotator.py`):**
  - Overlays coordinate-accurate bounding boxes across 7 regulatory tiers:
    - 🟢 Green (`0, 200, 0`): Banking / Financial
    - 🟠 Orange (`255, 120, 0`): Gaming / Betting
    - 🟡 Yellow (`255, 190, 0`): Social / Telegram / WhatsApp
    - 🔵 Blue (`0, 0, 230`): Authentication / KYC / Registration
    - 🟣 Purple (`180, 50, 180`): Legal / Regulatory / Licensing
    - 🔴 Red (`0, 0, 255`): Payment Indicators (UPI IDs, Gateways, QR Codes)
    - 🩵 Cyan (`0, 215, 255`): Rewards / Bonus / Cashback

---

### **Stage 4: Semantic Narrative Segmentation & Proof Curation (`extractframes.py`)**
- **Token Normalization & Anchor Tracking:**
  - Strips punctuation, isolates tokens $\ge 4$ characters, purges numeric noise, and tracks stable anchor words ($\ge 6$ alphabetic chars occurring $\ge 3$ times).
- **Jaccard Stability Scene Detector:**
  - Evaluates consecutive token overlap: $J = \frac{|A \cap B|}{|A \cup B|}$.
  - When $J < 0.75$ for 5 consecutive frames (`maxLow = 5`), a scene boundary is triggered.
  - Chronologically groups frames into behavioral chapters: `[Landing / Promo]` $\to$ `[Auth / KYC]` $\to$ `[Cashier / Deposit]` $\to$ `[Live Wagering]`.
- **Standalone Payment Segment Injection:**
  - When QR codes or payment details are detected, injects isolated 1-frame high-priority payment evidence segments (`seen_payment_signatures`).
- **Authoritative Proof Frame Curation:**
  - Automatically identifies the median timestamp keyframe ($t_{\text{mid}}$) of each segment.
  - Persists high-resolution annotated image: `frame{N}_annotated.jpg`.

---

### **Stage 5: Deterministic Mathematical Risk Engine (`engine/scoring.py`)**
- **1,529 Signal Rules Catalog:**
  - 497 Betting & Gaming rules (`rules/bettingSignals.json`).
  - 1,032 Banking, Mule & Payment rules (`rules/transactionSignals.json`).
- **Mathematical Scoring Models:**
  1. *Banking Confidence ($S_{\text{bank}}$):*
     $$S_{\text{bank}} = 100 \cdot (1 - 0.88^N) \cdot \left(0.70 + 0.30 \cdot \min\left(1, \frac{K}{6}\right)\right) + \text{Boost} \quad (\text{Capped at } 88.0\%)$$
  2. *Transaction Likelihood ($S_{\text{txn}}$):*
     $$S_{\text{txn}} = \min(85.0, \text{Detected Signals} \times 18.0)$$
  3. *Betting Saturation ($S_{\text{gamb}}$):*
     $$S_{\text{gamb}} = 100 \cdot (1 - e^{-\text{Raw}/35.0}) \quad \text{with 3-tap temporal smoothing } [0.25, 0.50, 0.25]$$
  4. *Tri-Factor Execution Gating:*
     $$\text{Execution} = (\text{Proof}) \wedge (\text{Completion}) \wedge (\text{Amount}) \implies 100\% \text{ (EXECUTED)}$$
  5. *Purpose Attribution Nexus (Tobler's First Law of Geography):*
     $$\text{Purpose Score} = \frac{\sum_{j} S_j \cdot (1 + |i - j|)^{-1}}{\sum_{j} (1 + |i - j|)^{-1}} \ge 35.0\%$$
- **SOP Decision Matrix & Classification (`engine/final_verdict.py`):**
  - 🔴 **CRITICAL MALICIOUS:** $S_{\text{gamb}} \ge 70\% \wedge S_{\text{bank}} \ge 50\% \wedge \text{Purpose} \ge 35\% \wedge \text{Tri-Factor} \ge 85\%$
  - 🟠 **HIGH-RISK LOBBY:** $S_{\text{gamb}} \ge 70\% \wedge S_{\text{bank}} < 30\%$
  - 🟠 **HIGH-RISK EVASION:** $S_{\text{gamb}} \ge 50\% \wedge (\text{Off-store APK} \vee \text{Telegram/WhatsApp Redirect})$
  - 🟠 **HIGH-RISK CASHIER:** $S_{\text{gamb}} \ge 50\% \wedge S_{\text{bank}} \ge 50\% \wedge S_{\text{txn}} \ge 36\%$
  - 🟡 **MODERATE-HIGH CASH:** $S_{\text{gamb}} \in [40\%, 70\%) \wedge S_{\text{bank}} \ge 40\%$
  - 🟢 **INFORMATIONAL / CLEAN:** Non-wagering, licensed utility or entertainment platforms.

---

### **Stage 6: Sovereign Local LLM Synthesis & Digital Forensic Packaging**
- **Air-Gapped Sovereign LLM (`engine/llm_summary.py`):**
  - Interacts exclusively with local LM Studio endpoint (`http://10.244.1.54:1234/v1` or `http://127.0.0.1:1234/v1`).
  - Utilizes quantized `google/gemma-4-e4b` (3.2 GB VRAM footprint).
  - Synthesizes executive narrative, transaction mechanics, and statutory culpability matrix with **zero external cloud API calls**.
- **Section 65B Electronic Evidence Packaging:**
  - Computes SHA-256 cryptographic hashes for the raw video, all proof frames, and discovered APK binaries.
  - Embeds digital custody certificate signed with machine environment specs and UTC timestamps.
- **Court-Ready Multi-Format Dossiers:**
  - `generate_docx_report.py`: 12-section judicial Word document (.docx).
  - Headless LibreOffice / ReportLab binary compilation to PDF.
  - `generate_html_report.py`: Standalone, interactive HTML forensic report.

---

### **Stage 7: PostgreSQL Persistence & Next.js 14 Dashboard UI**
- **Relational Schema (`models.py`, `database.py`):**
  - `video_tasks`: Stores task status, progress, complaint ID, target URL, and execution timestamps.
  - `video_segments`: Stores temporal boundaries, banking/betting scores, AI summaries, and proof frame paths.
  - `analysis_summaries`: Stores native JSONB multi-vector scores, attribution dictionaries, and custody logs.
- **Next.js 14 Enterprise Dashboard (`frontend/src/` on port `:3000`):**
  - `OverviewTab.tsx`: KPI cards, risk dials, alert indicators, and compliance summaries.
  - `SegmentExplorerTab.tsx`: Synced video player scrubbing to annotated proof frames with interactive bounding box toggles.
  - `ReportsTab.tsx`: SOP decision cards, full statutory audit trail, one-click PDF/DOCX downloads.
  - `TransactionsTab.tsx`: Extracted UPI VPAs, IFSCs, crypto wallets, and merchant accounts.
  - `TimelineTab.tsx`: Temporal evolution chart of $S_{\text{gamb}}$ vs $S_{\text{bank}}$ over time.

---

## 3. How to Run the Complete Stack

```bash
# 1. Start PostgreSQL 16 Database
docker-compose up -d

# 2. Start FastAPI Backend (Port 8000)
source venv/bin/activate
uvicorn api:app --reload --host 0.0.0.0 --port 8000

# 3. Start Next.js 14 Dashboard (Port 3000)
cd frontend
npm run dev

# 4. (Optional) Run Streamlit Dashboard (Port 8501)
streamlit run dashboard.py
```
