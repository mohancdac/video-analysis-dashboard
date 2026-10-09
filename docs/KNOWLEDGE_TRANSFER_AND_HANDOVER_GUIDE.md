# 🎓 Cyber-Forensic Video & Platform Analysis Engine: Complete Knowledge Transfer (KT) & Handover Guide

> **Target Audience**: Incoming Software Engineers, Cyber-Forensic Analysts, and Project Successors.  
> **Repository**: `e-security/gaming-app-analysis` / `video-analysis-dashboard`  
> **Maintained By**: CDAC E-Security Group

---

## 1. 🌟 Welcome & System Purpose

Welcome to the **Gaming App & Video Analysis Forensic Platform**! 

This system is an automated, court-admissible forensic intelligence platform built to investigate, crawl, record, and document **illegal online gambling, sports betting, and casino platforms** operating in India.

### Why this project exists:
Illegal betting platforms (e.g. Lotus365, Betbhai9, Puntit, Dafabet, Fairplay) utilize complex white-label architectures, offshore shell companies (Curaçao, Malta, Costa Rica), and illegal domestic payment gateways (mule UPI VPAs, dummy current accounts, and TRC-20 USDT crypto rails) to launder money.

This platform automates the entire investigative workflow:
1. **Autonomous Crawling**: Enters target sites, navigates in stealth, bypasses anti-bot defenses, and logs in using seed accounts.
2. **Payment & Social Discovery**: Traverses the cashier to trigger live payment rails (generating dynamic UPI QR codes and bank accounts) and extracts VIP Telegram/WhatsApp channels.
3. **Forensic Recording**: Records the entire browser session in full 1080p video.
4. **Computer Vision & OCR**: Samples video at 1 fps, runs dual-pass OCR, decodes QR codes (`pyzbar` + OpenCV), and classifies sportsbook/casino activity.
5. **Court-Ready Reporting**: Compiles formal **Microsoft Word (`.docx`)** and **PDF** evidence dossiers with cryptographic SHA-256 hashes, exact second-by-second timestamps (`01 mins 24 secs`), and evidentiary tables.

---

## 2. 🏛️ High-Level System Architecture

The application is structured into **6 modular components**:

```mermaid
flowchart TD
    subgraph Frontend ["💻 User Interfaces (Port 3000 / 8501)"]
        UI1["Next.js 14 React Dashboard (frontend/)"]
        UI2["Streamlit Analyst Tool (dashboard.py)"]
    end

    subgraph Backend ["⚙️ API & Orchestration (Port 8000)"]
        API["FastAPI Engine (api.py)"]
        DB[("PostgreSQL / SQLite Database")]
        UC["Clean Architecture Use Cases (use_cases/)"]
    end

    subgraph Crawler ["🕷️ Autonomous Crawler Engine (crawler_engine/)"]
        Playwright["Headless Stealth Chromium"]
        Solvers["Solvers: ALTCHA PoW, Turnstile, OpenCV Sliders"]
        Auth["Multi-Tier Authentication & Checkbox Shield"]
        Cashier["4-Hub Cashier & Form Self-Healing"]
        Social["Dual-Stage Social Harvester"]
    end

    subgraph Vision ["🎥 Video & Vision Engine (extractframes.py & engine/)"]
        Sampler["1 FPS Video Frame Sampler"]
        OCR["Dual-Pass Tesseract OCR Engine"]
        QRScanner["Multi-Engine QR Hunter (pyzbar + zxing-cpp + OpenCV WeChat)"]
        BettingClassifier["Casino & Sportsbook Classifier"]
    end

    subgraph Entity ["🕵️ Entity & Reporting Engine (engine/)"]
        Extractor["Financial & Social Extractor (entity_extractor.py)"]
        DocxGen["Court-Ready DOCX Generator (generate_docx_report.py)"]
        PDFGen["Evidence PDF Generator (generate_evidence_report.py)"]
    end

    UI1 & UI2 <--> API
    API <--> DB
    API --> UC
    UC --> Crawler
    Crawler --> Vision
    Vision --> Entity
    Entity --> DocxGen & PDFGen
    DocxGen & PDFGen --> UI1
```

---

## 3. 📂 Repository Tour & Key Directories

Here is where everything lives in the workspace:

| Directory / File | Description & Purpose | Detailed Component Doc |
| :--- | :--- | :--- |
| **`crawler_engine/`** | Core autonomous crawler engine (Playwright, stealth, solvers, auth, cashier, social). | [01_CRAWLER_ENGINE.md](file:///home/satyam/gaming-app-analysis/video-analysis-dashboard/docs/components/01_CRAWLER_ENGINE.md) |
| **`extractframes.py`** | Video frame sampling (1 fps), scene stabilization, and OCR transcript extraction. | [02_VIDEO_AND_FRAME_ANALYSIS_ENGINE.md](file:///home/satyam/gaming-app-analysis/video-analysis-dashboard/docs/components/02_VIDEO_AND_FRAME_ANALYSIS_ENGINE.md) |
| **`engine/`** | Vision algorithms, QR hunters, entity extractors, and report builders. | [03_ENTITY_EXTRACTION_AND_INTELLIGENCE.md](file:///home/satyam/gaming-app-analysis/video-analysis-dashboard/docs/components/03_ENTITY_EXTRACTION_AND_INTELLIGENCE.md) |
| **`engine/generate_docx_report.py`** | Official CDAC Word report builder with annotated proof frames and evidentiary tables. | [04_REPORT_GENERATION_ENGINE.md](file:///home/satyam/gaming-app-analysis/video-analysis-dashboard/docs/components/04_REPORT_GENERATION_ENGINE.md) |
| **`api.py`** | FastAPI server running the clean-architecture REST API and task orchestration. | [05_BACKEND_API_AND_ORCHESTRATION.md](file:///home/satyam/gaming-app-analysis/video-analysis-dashboard/docs/components/05_BACKEND_API_AND_ORCHESTRATION.md) |
| **`frontend/`** | Modern Next.js 14+ React dashboard (TypeScript, Tailwind CSS, Lucide icons). | [06_FRONTEND_AND_USER_INTERFACES.md](file:///home/satyam/gaming-app-analysis/video-analysis-dashboard/docs/components/06_FRONTEND_AND_USER_INTERFACES.md) |
| **`dashboard.py`** | Standalone Streamlit application for rapid local analyst exploration. | [06_FRONTEND_AND_USER_INTERFACES.md](file:///home/satyam/gaming-app-analysis/video-analysis-dashboard/docs/components/06_FRONTEND_AND_USER_INTERFACES.md) |
| **`rules/`** | Detection signal dictionaries (`bettingSignals.json`) and seed accounts (`seed_accounts.csv`). | — |
| **`docs/`** | Architecture guides, workflow references, and component manuals. | [Docs Index](file:///home/satyam/gaming-app-analysis/video-analysis-dashboard/docs/) |
| **`outputs/{task_id}/`** | Generated investigation artifacts: video (`.webm`), `crawler_forensics.json`, reports (`.docx`). | — |

---

## 4. 💻 Local Setup & Development Environment

### Prerequisites (Ubuntu Linux 22.04 / 24.04)
The system requires specific system libraries for OCR, computer vision, and video decoding:

```bash
# 1. System packages for Python, OCR, OpenCV, and QR scanning
sudo apt update && sudo apt install -y \
    python3 python3-venv python3-pip \
    tesseract-ocr libtesseract-dev \
    libzbar0 libzbar-dev \
    ffmpeg libgl1-mesa-glx \
    docker.io docker-compose

# 2. Node.js (v18+ or v20+) for the Next.js frontend
curl -fsSL https://deb.nodesource.com/setup_20.x | sudo -E bash -
sudo apt install -y nodejs
```

### Python Virtual Environment Setup
```bash
# In repository root
python3 -m venv venv
source venv/bin/activate

# Install Python requirements
pip install -r requirements.txt

# Install Playwright browser binaries (Chromium)
playwright install chromium
```

---

## 5. 🚀 Daily Developer Run Commands

To run the complete system locally, open two terminal windows:

### Terminal 1: Database & Backend API (Port 8000)
```bash
cd /home/satyam/gaming-app-analysis/video-analysis-dashboard

# Start PostgreSQL database (optional, engine will auto-fallback to SQLite if skipped)
docker compose up -d

# Activate virtual environment
source venv/bin/activate

# Start FastAPI backend server
uvicorn api:app --host 0.0.0.0 --port 8000 --reload
```
* API Documentation: `http://localhost:8000/docs`

### Terminal 2: Next.js Web Dashboard (Port 3000)
```bash
cd /home/satyam/gaming-app-analysis/video-analysis-dashboard/frontend

# Start Next.js development server
npm run dev
```
* Dashboard URL: `http://localhost:3000`

### (Optional) Alternative Streamlit Analyst Interface (Port 8501)
```bash
source venv/bin/activate
streamlit run dashboard.py --server.address 0.0.0.0 --server.port 8501
```

---

### Terminal 3: Automated Seed Account Forensic Benchmark Suite
To test all or a subset of seed accounts after making any code change (evaluating Login, QR codes, Company details, Social links, and APKs):

```bash
# Test top 5 seed accounts (Fast verification, ~45 seconds)
./venv/bin/python scripts/benchmark_seed_accounts.py --limit 5

# Test a specific target website (e.g. Puntit, Tashan, etc.)
./venv/bin/python scripts/benchmark_seed_accounts.py --site puntit

# Test ALL 130+ seed accounts with 4 concurrent workers
./venv/bin/python scripts/benchmark_seed_accounts.py --all --concurrency 4
```
* Generates an interactive scorecard in terminal with percentage pass rates.
* Generates an interactive HTML dashboard: `outputs/benchmark_results/benchmark_report_latest.html`.

---

## 6. 🔄 How an Investigation Task Runs (Lifecycle Walkthrough)

When you submit a URL (e.g., `https://www.puntit-cricket.com`) in the dashboard:

```text
[User clicks "Start Crawl"]
         │
         ▼
1. POST /tasks/crawl creates Task #303 in database (Status: 'crawling')
         │
         ▼
2. runner.py launches Playwright Chromium with stealth and WASM flags
         │
         ▼
3. solvers.py bypasses splash screens & Cloudflare Turnstile if present
         │
         ▼
4. apk_hunter.py inspects promo dialogs for QR codes BEFORE dismissing them
         │
         ▼
5. social_harvester.py executes Stage 1 (Public Social & Support Harvesting)
         │
         ▼
6. auth.py executes Phase 1 Multi-Tier Authentication:
   - Matches seed credentials for domain from rules/seed_accounts.csv
   - Solves ALTCHA WebAssembly PoW (in ~0.10s via Python fallback)
   - Checks Terms of Service while shielding mode-switch toggles
   - Dispatches 3-channel submit events (CDP force click + synthetic DOM + bounding-box click)
         │
         ▼
7. social_harvester.py executes Stage 2 (Member VIP Telegram / WhatsApp Support Harvesting)
         │
         ▼
8. cashier.py executes Phase 4 Cashier Traversal:
   - Discovers deposit modal via 4-hub priority
   - Performs 3-level form self-healing (pre-audit, error reading, stuck alternative sweep)
   - Renders live dynamic UPI QR code or crypto deposit wallet
         │
         ▼
9. Browser closes, saving outputs/303/session.webm and outputs/303/crawler_forensics.json
         │
         ▼
10. extractframes.py samples video at 1 fps, runs Tesseract OCR and pyzbar QR scanner
         │
         ▼
11. generate_docx_report.py compiles court-ready Word report with annotated proof frames
         │
         ▼
12. Task #303 marked 'completed' -> Dashboard displays full evidence dossier
```

---

## 7. 💡 The "Secret Sauce": Critical Edge Cases & Fallback Systems

As you maintain this codebase, keep these 6 architectural principles in mind:

### 1. ALTCHA / WebAssembly Proof-of-Work (PoW) Defense
* **What it is**: Modern gambling platforms (like Puntit) deployed ALTCHA (`/api/altcha` + `altcha_wasm_bg.wasm`), which requires computing SHA-256 hashes (`salt + number`) to prove non-bot status.
* **Why headless crawlers failed**: Headless Chromium throttles background WebWorkers. Crawlers typed fast and clicked submit before the worker finished, triggering error `ls_014` (`"Something went wrong please try again"`).
* **Our Solution**:
  1. Chromium launch flags (`--enable-features=SharedArrayBuffer,WebAssemblyTiering`, `--disable-background-timer-throttling`).
  2. `wait_and_solve_altcha()` in `crawler_engine/solvers.py`: Automatically synchronizes with the widget, and if the client worker is slow, extracts the challenge and solves the SHA-256 loop directly in Python in **~0.10s**, Base64-encodes the payload, injects it into `input[name="altcha"]`, and dispatches DOM verification events.

### 2. Mode-Switch Checkbox Shield
* **What it is**: To submit login or deposit forms, agreements (18+, Terms of Service) must be checked.
* **The Trap**: Many Chinese/Asian gambling white-labels use checkbox elements as form toggles (e.g. *"This is the account"*, *"This is the mobile phone"*). Checking them flips the input mode and erases the user ID.
* **Our Solution**: In `crawler_engine/auth.py`, `ensure_terms_and_agreements_checked` explicitly checks parent labels and regex-filters out mode-switch text.

### 3. Multi-Channel Submit Pipeline
* **What it is**: Modern Vue 3 / Vant UI mobile SPAs do not bind to standard JavaScript `.click()` events; they listen to pointer and touch lifecycle events.
* **Our Solution**: In `crawler_engine/auth.py`, submit buttons are triggered across 3 synchronized channels:
  1. CDP force click (`await submit_btn.click(force=True)`)
  2. Full synthetic DOM event sequence (`pointerdown` → `mousedown` → `pointerup` → `mouseup` → `click`)
  3. Physical mouse coordinate click (`await page.mouse.click(box.x, box.y)`)

### 4. Dual-Stage Social Harvesting
* Public landing pages only show generic social channels. **VIP Telegram channels and direct payment agent WhatsApp numbers are often hidden inside the authenticated member profile**.
* `crawler_engine/social_harvester.py` runs **Stage 1 (Pre-login)** on the public homepage and **Stage 2 (Post-login)** inside the member dashboard, deduplicating and merging findings.

### 5. Pre-Dismissal Promo QR Scanner
* Promotional modal dialogs frequently contain Crypto deposit addresses or Telegram bonus QR codes.
* Closing the popup immediately destroys this evidence. `crawler_engine/apk_hunter.py` scans all modal images with `pyzbar` / OpenCV **before** clicking dismiss.

### 6. 4-Hub Cashier Navigation
* Finding the deposit button on 120+ platforms requires cascading through 4 priority hubs: Direct On-Screen Buttons ➔ Bottom Navigation Bar ➔ Side Drawer Menu ➔ Direct SPA Route Injection (`/#/wallet/recharge`).

### 7. Modern Tailwind High-Z Fixed Modal & SVG-Only Dismissal
* Modern frameworks render splash modals as fixed high-z layers (`fixed inset-0 z-[999]`) without standard `role="dialog"` attributes.
* Their close buttons often use negative-margin positioning (`.absolute.-top-6.right-4`) or unlabeled black circles (`button.rounded-full.bg-black`).
* `crawler_engine/solvers.py` (`dismiss_role_dialogs`, `close_popups`) specifically targets these high-z layers and dismisses them, while `apk_hunter.py` sweeps them beforehand for app QR codes.

### 8. Non-Standard Heading & Semantic Login Triggers
* SPAs increasingly render primary navigation prompts using headings (`<h2>LOGIN</h2>`, `<h3>LOGIN</h3>`) or clickable styled divs rather than standard `<button>` or `<a>` tags.
* `crawler_engine/auth.py` probes heading tags directly and employs a universal boundary regex fallback (`re.compile(r"^\s*(login|log\s*in|sign\s*in)\s*$", re.IGNORECASE)`) with three-channel dispatch.

### 9. Multi-Engine QR Scanning with Checksum-Tolerant Placeholder Detection
* Platforms frequently display mock stock vector illustrations (e.g. iStockPhoto placeholders on app download modals) or suffer lossy WebM compression artifacts where Reed-Solomon checksums fail.
* `engine/qr_scanner.py` runs a 5-tier pipeline: `pyzbar` → `zxing-cpp` (with fast rotation/inversion) → OpenCV `wechat_qrcode` → `cv2.QRCodeDetector` → Visual Checksum-Tolerant Detector (`return_errors=True`). Dummy illustrations are classified as `SAMPLE_PLACEHOLDER_QR` with bounding box coordinates and image crops so no on-screen visual evidence is lost.

### 10. Level 4 Cashier Hurdle & Friction Self-Healing
* In addition to form filling (Levels 1–3), platforms frequently introduce multi-step deposit hurdles: mandatory deposit voucher selection drawers, KYC prompt dismissals, offline payment channel warnings, and pending order cancellation hurdles.
* `crawler_engine/cashier.py` implements Level 4 self-healing: `resolve_deposit_voucher_and_wallet_picker`, `handle_channel_failure_and_switch`, and `resolve_order_cancellation_hurdle`.

---

## 8. 🛠️ Troubleshooting & Common Gotchas Playbook

### Q1: The crawler runs but reports "Login unconfirmed / failed"?
* **Check Seed Accounts**: Verify that `rules/seed_accounts.csv` has a matching record for the domain.
* **Check Candidate Queue**: Platforms may require 10-digit mobile, 91+10-digit, username, or account ID. Look at the logs to see which candidate was attempted.
* **Check for Non-Standard Triggers**: Inspect if the login button is actually an `<h2>` or styled `<div>`.
* **Check for ALTCHA / Captcha**: Check if the site introduced a new captcha slider or ALTCHA challenge.

### Q2: Video recording is completely blank (white screen)?
* Single Page Applications often render via JavaScript after `domcontentloaded`.
* Ensure `wait_for_rendering(page, timeout_ms=8000)` and `bypass_splash_screen(page)` run before interacting.
* If page stayed on `about:blank`, the commit navigation fallback in `runner.py` will force reload.

### Q3: A dynamic QR code was rendered on screen but not detected in the report?
* Dark-mode or low-contrast backgrounds can cause `pyzbar` to miss the code.
* The system cascades through `zxing-cpp` and OpenCV's WeChat QR detector fallback with CLAHE contrast enhancement.
* If the QR is a dummy marketing graphic (e.g. iStockPhoto vector), the engine classifies it as `SAMPLE_PLACEHOLDER_QR` with crop coordinates. Check `engine/qr_scanner.py`.

### Q4: Port 8000 or Port 3000 is already in use?
```bash
# Find process on port 8000 or 3000
lsof -i :8000
lsof -i :3000

# Kill hanging process if needed
kill -9 <PID>
```

### Q5: Missing Python module (e.g. `cv2`, `zxingcpp`, or `pyzbar`)?
* Ensure you are running inside the virtual environment: `source venv/bin/activate`.
* If `libzbar.so` is missing, install the Linux system package: `sudo apt install libzbar0`.
* Ensure `zxing-cpp` is installed: `pip install zxing-cpp`.

### Q6: Click actions fail due to a greyed-out overlay or transparent backdrop?
* Modern Tailwind SPAs render promotional modals as `fixed inset-0 z-[999]` that intercept pointer events.
* Ensure `dismiss_role_dialogs()` and `close_popups()` run before attempting auth or cashier interactions.

---

## 9. 🛡️ The Zero-Regression Invariant (Golden Rule)

> ⚠️ **CRITICAL WARNING**:  
> Never fix a bug on one website by removing, mutating, or replacing universal fallbacks that other websites rely on.

When adding support for a new website:
1. **Prepend, Don't Replace**: Add website-specific selectors or candidate rules at the **top** of queues. Always leave universal fallbacks at the end.
2. **Safe try/except Wrappers**: All new checks must be non-blocking and exit in `< 5ms` if the specific feature is not found on screen.
3. **Keep Documentation Synchronized**: Whenever you add, modify, or delete any logic, update the corresponding file in `docs/components/`!

---

## 10. 📦 Git & GitHub Synchronization Script

To push changes to the private GitHub repository with automated commit slicing and branch cleanup, use the included helper script:

```bash
cd /home/satyam/gaming-app-analysis/video-analysis-dashboard

# Run the push script with a descriptive commit message
./push-github.sh "feat: your feature or bugfix description"
```

---

## 📚 Component Guides Sitemap
For deep-dive documentation on individual components, read:
1. [01_CRAWLER_ENGINE.md](file:///home/satyam/gaming-app-analysis/video-analysis-dashboard/docs/components/01_CRAWLER_ENGINE.md)
2. [02_VIDEO_AND_FRAME_ANALYSIS_ENGINE.md](file:///home/satyam/gaming-app-analysis/video-analysis-dashboard/docs/components/02_VIDEO_AND_FRAME_ANALYSIS_ENGINE.md)
3. [03_ENTITY_EXTRACTION_AND_INTELLIGENCE.md](file:///home/satyam/gaming-app-analysis/video-analysis-dashboard/docs/components/03_ENTITY_EXTRACTION_AND_INTELLIGENCE.md)
4. [04_REPORT_GENERATION_ENGINE.md](file:///home/satyam/gaming-app-analysis/video-analysis-dashboard/docs/components/04_REPORT_GENERATION_ENGINE.md)
5. [05_BACKEND_API_AND_ORCHESTRATION.md](file:///home/satyam/gaming-app-analysis/video-analysis-dashboard/docs/components/05_BACKEND_API_AND_ORCHESTRATION.md)
6. [06_FRONTEND_AND_USER_INTERFACES.md](file:///home/satyam/gaming-app-analysis/video-analysis-dashboard/docs/components/06_FRONTEND_AND_USER_INTERFACES.md)
7. [CRAWLER_WORKFLOW_AND_FALLBACKS.md](file:///home/satyam/gaming-app-analysis/video-analysis-dashboard/docs/crawler_architecture/CRAWLER_WORKFLOW_AND_FALLBACKS.md)
