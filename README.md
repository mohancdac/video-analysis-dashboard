# 🌐 Web Gaming App Analysis

[![Python Version](https://img.shields.io/badge/python-3.12-blue)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.141+-009688.svg)](https://fastapi.tiangolo.com)
[![Next.js](https://img.shields.io/badge/Next.js-16.3-black)](https://nextjs.org/)
[![React](https://img.shields.io/badge/React-19-61DAFB.svg)](https://react.dev/)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-15+-336791.svg)](https://www.postgresql.org/)
[![Docker](https://img.shields.io/badge/Docker-Enabled-2496ED.svg)](https://www.docker.com/)

An automated technical assessment and regulatory investigation platform built for **C-DAC** to navigate, record, analyze, and document illegal online gaming/betting web applications and their underlying payment infrastructure (UPI VPAs, QR codes, bank accounts, gateways, and crypto wallets).

---

## 🏗️ High-Level Architecture

The platform operates as a modular, layered system with isolated background processing and direct external integrations:

```mermaid
flowchart TB
    User(["👤 Investigator / Analyst"]):::actor
    CTT(["🏛️ Complaint Tracking Tool<br/>(CTT Portal)"]):::external

    subgraph Presentation["Presentation Layer"]
        direction TB
        UI["🖥️ Next.js Web UI (:3000)"]:::ui
    end

    subgraph Engine["Processing Engine"]
        direction TB
        API["⚡ FastAPI Backend (:8000)"]:::core
        Crawler["🌐 Stealth Browser<br/>(crawler_engine/)"]:::process
        Frames["🎞️ Video, OCR & QR<br/>(extractframes.py)"]:::process
        Worker["🧠 AI & Report Worker<br/>(engine/worker.py)"]:::worker
    end

    subgraph External["External Services"]
        direction LR
        Omni["👁️ OmniParser v2.0 + Gemma-4"]:::external
        Sim["🔍 Similarity Check & SimilarWeb"]:::external
    end

    subgraph Storage["Data & Storage"]
        direction LR
        FS[/"📁 File Storage<br/>(Videos, DOCX, PDF)"/]:::storage
        DB[("🗄️ PostgreSQL / SQLite<br/>Database")]:::storage
    end

    User --> UI
    UI -->|REST API| API
    CTT <-->|Jobs & Reports| API

    API --> Crawler
    API --> Worker
    API --> DB

    Crawler -->|Frames| Frames
    Frames -->|Text & QR| Worker

    Crawler -->|Video| FS
    Worker -->|DOCX / PDF| FS
    Worker -->|Results| DB

    Crawler -->|Visual Fallback| Omni
    Worker -->|Summary & Clones| Sim

    classDef actor fill:#1e293b,stroke:#64748b,stroke-width:1.5px,color:#f8fafc
    classDef ui fill:#1d4ed8,stroke:#60a5fa,stroke-width:1.5px,color:#ffffff
    classDef core fill:#4338ca,stroke:#818cf8,stroke-width:1.5px,color:#ffffff
    classDef process fill:#0e7490,stroke:#22d3ee,stroke-width:1.5px,color:#ffffff
    classDef worker fill:#047857,stroke:#34d399,stroke-width:1.5px,color:#ffffff
    classDef external fill:#b45309,stroke:#fbbf24,stroke-width:1.5px,color:#ffffff
    classDef storage fill:#334155,stroke:#94a3b8,stroke-width:1.5px,color:#f8fafc

    style Presentation fill:#0f172a,stroke:#3b82f6,stroke-width:1.5px,color:#93c5fd
    style Engine fill:#0f172a,stroke:#6366f1,stroke-width:1.5px,color:#c7d2fe
    style External fill:#0f172a,stroke:#f59e0b,stroke-width:1.5px,color:#fcd34d
    style Storage fill:#0f172a,stroke:#10b981,stroke-width:1.5px,color:#6ee7b7
```

---

## ✨ Key Capabilities

1. **Autonomous Stealth Navigation & Payment-First Discovery (`crawler_engine/`)**:
   - Launches headless Chromium (`1920×1080`) with `playwright-stealth` across primary and popup payment tabs, with blank-DOM and `404` lobby-recovery guards.
   - Solves anti-bot challenges automatically: **Cloudflare Turnstile**, **OpenCV slider puzzles**, **OCR graphic CAPTCHAs**, **ALTCHA proof-of-work**, and splash/cookie/age popups.
   - Authenticates via domain-matched credentials (`rules/seed_accounts.csv`) with human-like typing cadence and **Human-in-the-Loop (HITL) OTP interception** on the live HUD.
   - **OmniParser v2.0 Visual Fallback (`omniparser_fallback.py`)**: Calls local `YOLOv9-E + Florence-2` (with optional `LM Studio` VLM tie-breaking and a 120s cooldown circuit-breaker) whenever DOM selectors miss on Canvas/WebGL or icon-only UIs.
   - **Payment-First 4-Hub Cashier Traversal (`cashier.py`)**: Executes deposit/cashier navigation immediately post-login while sessions are fresh, binding passive JSON API listeners (`page.on("response")`) to capture merchant VPAs, gateways, bank details, and crypto addresses.
   - Sweeps homepage Android APKs (`apk_hunter.py`), social/agent channels (`social_harvester.py`), and footer licensing/legal entities (`legal_harvester.py`).

2. **Isolated Video Analysis, OCR & QR Decoding (`extractframes.py`, `engine/worker.py`)**:
   - Runs heavy C++/AI workloads in an isolated OS subprocess (`engine/worker.py`) so FastAPI remains non-blocking.
   - Decodes 1080p `.webm` evidence with **PyAV** (`1.0 FPS`), skips blank/static frames via pixel-delta filtering, and runs **dual-pass Tesseract OCR** + **Region-of-Interest (ROI)** upscaling.
   - Scans keyframes with dual QR decoders (**Pyzbar** + **ZXing-CPP** in `engine/qr_scanner.py`) to extract NPCI `upi://pay` URIs, bank IFSCs, and crypto wallets, and stamps 7-color evidence bounding boxes (`engine/frame_annotator.py`).

3. **Deterministic Scoring, Visual VLM & External Attribution (`engine/`)**:
   - **Multi-Signal Scoring (`engine/scoring.py`)**: Evaluates semantic segments against curated gambling and financial signal rules (`rules/bettingSignals.json`, `rules/transactionSignals.json`).
   - **Air-Gapped Vision Synthesis (`engine/llm_summary.py`)**: Uses local **LM Studio (Google Gemma 4 E4B)** (with optional Gemini API fallback) to synthesize visual screenshot observations.
   - **Similarity Check Integration (`similarity_client.py`)**: Notifies the standalone `similarity-check` microservice (`:8020`) to score mirror fleets, shared infrastructure, and UI/technical clones without blocking core reporting.
   - **SimilarWeb + Live DNS (`engine/similarweb_client.py`, `engine/affiliate_radar.py`)**: Disk-cached 15-month userbase intelligence matrix paired with live Cloudflare `1.1.1.1` DoH DNS checks and honest quota/unindexed reporting.

4. **Court-Ready Report Compilation & CTT Delivery**:
   - Compiles branded **Microsoft Word (`.docx`)** and **300-DPI PDF** dossiers (`engine/generate_docx_report.py`) featuring SHA-256 video seals, Section 65B certificates, SimilarWeb 12-row appendices, and similarity reports.
   - Integrates with the **Complaint Tracking Tool (CTT)** (`integration.py`) for automated job ingestion and retry-enabled multipart DOCX/PDF evidence callbacks.

---

## 📁 Repository Structure

```text
video-analysis-dashboard/
├── api.py                        # FastAPI REST API gateway, task orchestration & CTT endpoints
├── crawler.py                    # CLI/helper wrapper around crawler_engine
├── database.py                   # SQLAlchemy engine & PostgreSQL/SQLite session factory
├── models.py                     # ORM models (VideoTask, AnalysisSummary, VideoSegment)
├── extractframes.py              # PyAV 1 FPS extractor, OCR, segmentation & frame annotator
├── integration.py                # Complaint Tracking Tool (CTT) webhook & callback client
├── similarity_client.py          # HTTP client for standalone similarity-check service (:8020)
├── dev.sh                        # Service & port manager (FastAPI :8000 + Next.js :3000)
├── docker-compose.yml            # PostgreSQL & service containers
├── Dockerfile                    # Backend container definition
├── requirements.txt              # Python dependency manifest
│
├── crawler_engine/               # Autonomous Playwright stealth crawler & solvers
│   ├── runner.py                 # Main multi-phase crawl orchestrator (payment-first flow)
│   ├── auth.py                   # Seed login, human typing & HITL OTP handler
│   ├── cashier.py                # 4-Hub cashier traversal & payment API extraction
│   ├── solvers.py                # Turnstile, OpenCV slider, OCR graphic & ALTCHA solvers
│   ├── omniparser_fallback.py    # OmniParser v2.0 + LM Studio visual fallback adapter
│   ├── apk_hunter.py / apk_analyzer.py
│   ├── legal_harvester.py / social_harvester.py
│   ├── forensic_intel.py / endpoints_capture.py
│   └── collector/                # Similarity capture hooks attached to browser context
│
├── engine/                       # Isolated evidence analysis & report generation
│   ├── worker.py                 # Subprocess pipeline runner (extractframes -> DB -> reports)
│   ├── scoring.py                # Deterministic multi-vector risk scoring
│   ├── qr_scanner.py             # Pyzbar + ZXing-CPP UPI/crypto QR decoder
│   ├── llm_summary.py            # Local LM Studio (Gemma-4) & Gemini vision summarizer
│   ├── similarweb_client.py      # Disk-cached 15M SimilarWeb REST client
│   ├── affiliate_radar.py        # Live DNS (1.1.1.1 DoH) + SimilarWeb profile builder
│   ├── generate_docx_report.py   # Branded DOCX + 300-DPI PDF + Section 65B compiler
│   └── ...                       # Chart generators, HTML report, YouTube investigator
│
├── frontend/                     # Next.js 16 + React 19 + Tailwind CSS v4 Command Center
│   ├── next.config.ts            # Dev/LAN origins & /api -> :8000 proxy rewrites
│   └── src/components/           # Live 8-stage HUD, 19 case tabs & Operations views
│
├── rules/                        # Detection rules, seed_accounts.example.csv & sync configs
├── docs/                         # Technical dossiers, deployment & hosting guides
├── scripts/                      # Maintenance, benchmarking & dossier utilities
└── tests/                        # Unit tests (e.g. test_omniparser_fallback.py)
```

---

## 🚀 Quick Start

### 1. Prerequisites
- **OS**: Linux (Ubuntu 22.04+ / 24.04 recommended)
- **Python**: `3.12`
- **Node.js**: `20+` (for Next.js 16 frontend)
- **System Packages**:
  ```bash
  sudo apt install -y tesseract-ocr libzbar0 libreoffice
  ```

### 2. Installation & Configuration
```bash
cd video-analysis-dashboard
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
playwright install chromium

# Frontend dependencies
cd frontend && npm install && cd ..

# Environment & Seed Accounts
cp .env.example .env
cp rules/seed_accounts.example.csv rules/seed_accounts.csv
```

Key `.env` variables:
- `DATABASE_URL`: PostgreSQL connection string (or SQLite fallback for local testing)
- `OMNIPARSER_URL`: OmniParser v2.0 endpoint (e.g. `http://127.0.0.1:8005/parse`)
- `SIMILARITY_URL`: Similarity Check service URL (default `http://127.0.0.1:8020`)
- `LM_STUDIO_URL`: Local LM Studio OpenAI-compatible URL (e.g. `http://127.0.0.1:1234/v1`)
- `SIMILARWEB_API_KEY`: SimilarWeb REST API key for Userbase Lookup
- `OG_PRATS_CALLBACK_URL`: Complaint Tracking Tool (CTT) evidence callback endpoint

### 3. Launch Services
```bash
# Start FastAPI backend (:8000) and Next.js frontend (:3000)
./dev.sh
```
- **Command Center UI**: `http://localhost:3000`
- **Backend API & Swagger Docs**: `http://localhost:8000/docs`

*(Optional companion services: OmniParser v2.0 on `:8005`, Similarity Check on `:8020`, LM Studio on `:1234`.)*

---

## 🔒 Security & Data Hygiene
- **Never commit `rules/seed_accounts.csv` or `.env`**: Both contain live credentials and API keys (excluded via `.gitignore`).
- **Keep raw media & caches local**: `uploads/`, `temp_videos/`, `outputs/`, and `cache/` are excluded from Git.
