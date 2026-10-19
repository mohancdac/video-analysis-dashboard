# 📖 Comprehensive Repository Architecture & Directory Reference Guide

> **Project**: Video Evidence Promotion & Regulatory Tracking Platform  
> **Repository**: `e-security/gaming-app-analysis` / `video-analysis-dashboard`  
> **Target Audience**: Core Developers, Incoming Engineers, Technical Leads, and System Evaluators.  
> **Purpose**: Definitive, file-by-file encyclopedia explaining the purpose, use case, and lifecycle role of every directory and file in the codebase.

---

## 📑 Table of Contents
1. [Executive Summary & Purpose](#1-executive-summary--purpose)
2. [End-to-End System Data Flow (The Investigation Lifecycle)](#2-end-to-end-system-data-flow-the-investigation-lifecycle)
3. [Root Directory Files Reference](#3-root-directory-files-reference)
4. [Subdirectory Encyclopedic Reference](#4-subdirectory-encyclopedic-reference)
   - [4.1 `crawler_engine/` (Stealth Crawler & APK Forensics)](#41-crawler_engine-stealth-crawler--apk-forensics)
   - [4.2 `engine/` (Computer Vision, OCR, AI & Reporting)](#42-engine-computer-vision-ocr-ai--reporting)
   - [4.3 `frontend/` (Next.js Enterprise UI)](#43-frontend-nextjs-enterprise-ui)
   - [4.4 `similarity_check/` (Syndicate Cross-Platform Similarity)](#44-similarity_check-syndicate-cross-platform-similarity)
   - [4.5 `domain/`, `infrastructure/`, `use_cases/` (Clean Architecture DDD)](#45-domain-infrastructure-use_cases-clean-architecture-ddd)
   - [4.6 `rules/` (Signals, Dictionaries & Seed Accounts)](#46-rules-signals-dictionaries--seed-accounts)
   - [4.7 `docs/` (Handover, Specifications & Reports Center)](#47-docs-handover-specifications--reports-center)
   - [4.8 `scripts/` (Maintenance, Benchmarks & Generators)](#48-scripts-maintenance-benchmarks--generators)
   - [4.9 `assets/` & `lib/` (Logos & Shared Libraries)](#49-assets--lib-logos--shared-libraries)
   - [4.10 `tests/` (Automated Test Suites)](#410-tests-automated-test-suites)
5. [Git Mirroring & Handover Best Practices](#5-git-mirroring--handover-best-practices)

---

## 1. Executive Summary & Purpose

The **Video Evidence Promotion & Regulatory Tracking Platform** is an automated, court-admissible digital forensics platform developed to investigate, crawl, document, and analyze illegal online betting platforms, sportsbooks, and casino syndicates operating in India.

### Core Problems Solved
- **Anti-Bot Evasion**: Bypass Cloudflare, Turnstile, and slider captchas to access restricted platforms.
- **Automated Authentication**: Authenticate using pre-configured seed accounts with automatic OTP handling.
- **Financial Attribution**: Traverse the site's cashier to trigger live payment gateways (generating dynamic UPI QR codes, merchant VPAs, mule bank accounts, and USDT crypto addresses).
- **Computer Vision & OCR**: Extract keyframes from recorded video at 1 FPS, run coordinate-aware OCR, and decode payment QR codes using dual-engine decoders.
- **Court-Admissible Reporting**: Generate publication-ready Microsoft Word (`.docx`) and PDF dossiers stamped with cryptographic SHA-256 hashes, exact timestamps, and structured evidentiary tables for submission to law enforcement and regulatory authorities.

---

## 2. End-to-End System Data Flow (The Investigation Lifecycle)

```mermaid
flowchart TD
    A[Investigator submits Target URL via UI] --> B[FastAPI Endpoint: /tasks/crawl]
    B --> C[Playwright Stealth Crawler Launches]
    C --> D[Bypass Bot Protection & Solve Captchas]
    D --> E[Seed Account Login & Cashier Traversal]
    E --> F[Trigger Live UPI QR Codes & Record 1080p Video]
    F --> G[Video Frame Extractor: 1 FPS Sampling]
    G --> H[Coordinate-Aware Dual-Pass OCR & QR Scanning]
    H --> I[Gemini Vision LLM / LM Studio Gemma Summaries]
    I --> J[Entity Extractor: UPI, Mule Banks, Crypto, Syndicate Links]
    J --> K[Similarity Pipeline: Cross-Platform Syndicate Mapping]
    K --> L[DOCX & PDF Court Evidence Report Generation]
    L --> M[Next.js Interactive Dashboard & Report Preview]
```

1. **Submission**: The user enters a target URL in the Next.js frontend (`:3000`) or Streamlit dashboard (`:8501`).
2. **Stealth Crawl**: `crawler_engine/runner.py` launches a Chromium session with stealth flags, dismisses popups, logs in using `rules/seed_accounts.csv`, and navigates to the deposit/cashier section.
3. **Recording**: The entire interaction is captured as a high-definition `.webm` video in `outputs/{task_id}/`.
4. **CV & OCR**: `extractframes.py` breaks the video into 1-second keyframes, detects scene shifts, and draws coordinate-aware bounding boxes around betting, banking, and legal terms.
5. **Entity Extraction**: `engine/entity_extractor.py` parses decoded QR codes, payment APIs, footer links, and support channels into structured JSON.
6. **Syndicate Similarity**: `similarity_check/` computes infrastructure embeddings to identify sister domains sharing the same payment gateway or backend.
7. **Report Compilation**: `engine/generate_docx_report.py` compiles a formal, court-ready `.docx` report with hyperlinked evidence and cryptographic hashes.

---

## 3. Root Directory Files Reference

The project root is intentionally kept clean and contains only top-level entrypoints and configurations:

| File | Type | Primary Role & Use Case |
| :--- | :--- | :--- |
| [`api.py`](file:///home/satyam/gaming-app-analysis/video-analysis-dashboard/api.py) | Python (FastAPI) | **Primary Backend Server.** Exposes REST endpoints for crawl triggering, video analysis, report downloads, YouTube scraping, live Server-Sent Events (SSE) progress streams, and OCR queries. Runs on port `8000`. |
| [`dashboard.py`](file:///home/satyam/gaming-app-analysis/video-analysis-dashboard/dashboard.py) | Python (Streamlit) | **Standalone Analyst Tool.** Rapid, local investigative UI providing interactive frame review, OCR filtering, and report downloads. Runs on port `8501`. |
| [`crawler.py`](file:///home/satyam/gaming-app-analysis/video-analysis-dashboard/crawler.py) | Python (CLI) | **Crawler Entrypoint.** Lightweight CLI wrapper to launch Playwright crawls directly from the command line without using the web UI. |
| [`database.py`](file:///home/satyam/gaming-app-analysis/video-analysis-dashboard/database.py) | Python (SQLAlchemy) | **Database Connection Engine.** Configures SQLAlchemy sessions, pooling, PostgreSQL connections, and SQLite fallback logic. |
| [`models.py`](file:///home/satyam/gaming-app-analysis/video-analysis-dashboard/models.py) | Python (ORM) | **Database Schemas.** Defines SQLAlchemy tables for `VideoTask`, `TaskAnalysis`, `TaskAudit`, and crawler execution states. |
| [`extractframes.py`](file:///home/satyam/gaming-app-analysis/video-analysis-dashboard/extractframes.py) | Python (OpenCV/PyAV) | **Video Processing Engine.** Performs 1 FPS keyframe extraction, scene-change detection, coordinate-aware Tesseract OCR, and keyword bounding-box overlays. |
| [`integration.py`](file:///home/satyam/gaming-app-analysis/video-analysis-dashboard/integration.py) | Python | **External Integration Bridge.** Handles callbacks to external regulatory platforms (e.g. OG-PRATS), report filename normalization, and external webhook delivery. |
| [`dev.sh`](file:///home/satyam/gaming-app-analysis/video-analysis-dashboard/dev.sh) | Shell Script | **Service & Port Manager.** High-level management utility for developers. Commands: `./dev.sh start` (launches backend + frontend), `./dev.sh stop`, `./dev.sh clean-ports` (frees 8000, 3000, 8501), `./dev.sh status`, and `./dev.sh logs`. |
| [`push-github.sh`](file:///home/satyam/gaming-app-analysis/video-analysis-dashboard/push-github.sh) | Shell Script | **Subtree Mirroring Tool.** Automatically slices `video-analysis-dashboard` commits from the CDAC monorepo and pushes them to your standalone private GitHub backup repository. |
| [`docker-compose.yml`](file:///home/satyam/gaming-app-analysis/video-analysis-dashboard/docker-compose.yml) | Docker Compose | **Infrastructure Orchestrator.** Spins up local PostgreSQL (`5432`) and supporting services in containerized environments. |
| [`Dockerfile`](file:///home/satyam/gaming-app-analysis/video-analysis-dashboard/Dockerfile) | Docker | **Backend Container Specification.** Builds Debian-based container with Python 3.11, Tesseract OCR, ZBar, FFmpeg, and Playwright Chromium. |
| [`.dockerignore`](file:///home/satyam/gaming-app-analysis/video-analysis-dashboard/.dockerignore) | Config | Excludes local virtual environments (`venv/`), raw videos (`outputs/`), and git logs from Docker build context. |
| [`.env.example`](file:///home/satyam/gaming-app-analysis/video-analysis-dashboard/.env.example) | Config | Sanitized environment variable template with guidance for `DATABASE_URL`, `GEMINI_API_KEY`, and `LM_STUDIO_URL`. |
| [`.gitignore`](file:///home/satyam/gaming-app-analysis/video-analysis-dashboard/.gitignore) | Git Config | Comprehensive ignore rules preventing commits of heavy video outputs (`outputs/`, `temp_videos/`), sensitive credentials (`seed_accounts.csv`), and local `.db` files. |
| [`requirements.txt`](file:///home/satyam/gaming-app-analysis/video-analysis-dashboard/requirements.txt) | Python Manifest | Complete list of Python packages (FastAPI, Playwright, OpenCV, PyTorch, SQLAlchemy, python-docx, etc.). |
| [`package.json`](file:///home/satyam/gaming-app-analysis/video-analysis-dashboard/package.json) | Node.js Manifest | Root npm configuration and scripts. |
| [`README.md`](file:///home/satyam/gaming-app-analysis/video-analysis-dashboard/README.md) | Markdown | **Primary Project Guide.** Overview, architecture diagrams, capability matrix, quickstart guide, and links to handover documentation. |
| [`ARCHITECTURE.md`](file:///home/satyam/gaming-app-analysis/video-analysis-dashboard/ARCHITECTURE.md) | Markdown | In-depth technical architecture blueprint detailing microservice boundaries and component communication. |
| [`PROJECT_TIMELINE.md`](file:///home/satyam/gaming-app-analysis/video-analysis-dashboard/PROJECT_TIMELINE.md) | Markdown | Milestone tracker and chronological sprint log. |
| [`SETUP_GUIDE.md`](file:///home/satyam/gaming-app-analysis/video-analysis-dashboard/SETUP_GUIDE.md) | Markdown Symlink | Convenient symlink pointing directly to `docs/TEAM_SETUP_AND_TROUBLESHOOTING_GUIDE.md`. |

---

## 4. Subdirectory Encyclopedic Reference

### 4.1 `crawler_engine/` (Stealth Crawler & APK Forensics)
Houses the autonomous browser agent built on top of Playwright.

- **`runner.py`**: Main orchestrator loop. Initializes the stealth browser context, handles navigation timeouts, records video, and directs the overall crawl.
- **`auth.py`**: Intelligent seed-account login engine. Handles username/mobile radio toggles, inputs credentials from `rules/seed_accounts.csv`, and triggers an automated OTP pause/resume workflow when two-factor authentication is detected.
- **`cashier.py`**: Financial traversal engine. Discovers deposit buttons, selects payment channels (UPI, NetBanking), enters standard test amounts (`₹500`), and forces payment gateways to render live QR codes on-screen.
- **`solvers.py`**: Automated defense bypass engine. Handles Cloudflare Turnstile, ALTCHA proof-of-work, and uses OpenCV template matching to solve drag-and-drop slider captchas.
- **`apk_hunter.py`**: Automated Android APK discovery module. Intercepts `.apk` direct download URLs, modal download buttons, and captures cryptographic hashes (SHA-256/MD5).
- **`apk_analyzer.py`**: **Static Forensic APK Analyzer.** Decompiles and inspects harvested APKs without execution. Extracts AXML `AndroidManifest.xml` permissions, multi-DEX C2 backend endpoints, hardcoded cloud secrets, and cryptographically validates signing certificates (v1/v2/v3).
- **`forensic_intel.py`**: Aggregator combining crawler network telemetry, payment APIs, footer legal links, and static APK reports into `crawler_forensics.json`.
- **`social.py`**: Social intelligence harvester scanning webpages for syndicate Telegram channels, WhatsApp agent numbers, and VIP clubs.

---

### 4.2 `engine/` (Computer Vision, OCR, AI & Reporting)
Contains the core analytical, computer vision, and document compilation algorithms.

- **`generate_docx_report.py`**: **Official CDAC Court Report Generator.** Compiles an authoritative Microsoft Word document (`.docx`) adhering to CDAC/MeitY formatting standards. Includes a 12-row executive summary, dynamic Table of Contents, second-by-second timestamps, hyperlinked frame evidence, decoded QR dossiers, and syndicate similarity findings.
- **`generate_evidence_report.py`**: Compiles evidence dossiers into downloadable, printable PDF format.
- **`generate_html_report.py`**: Generates a self-contained, single-file HTML5 evidence dossier embedding proof screenshots as Base64 images for air-gapped viewing.
- **`entity_extractor.py`**: Regex and heuristic intelligence parser that extracts UPI VPAs, bank account numbers, IFSC codes, crypto wallets (TRC-20 USDT), corporate registration details, and WhatsApp/Telegram links from raw OCR and crawler dumps.
- **`llm_summary.py`**: Multimodal AI integration supporting Google Gemini Vision (`gemini-2.5-flash`) and local LM Studio (Gemma-4B) to generate plain-English evidence summaries above each proof screenshot.
- **`scoring.py`**: Heuristic scoring engine calculating confidence scores (0–100) across Betting, Banking, and Regulatory compliance signals.
- **`betting_classifier.py`**: Categorizes activity into Sportsbook (Cricket, Football) vs. Casino (Roulette, Teen Patti, Aviator) based on weighted keyword frequencies.
- **`crypto_support.py`**: Detects and validates cryptocurrency addresses across TRC-20, ERC-20, and Bitcoin networks.
- **`final_verdict.py`**: Compiles individual segment scores into a unified prima facie verdict (`CONFIRMED_BETTING`, `FINANCIAL_INFRASTRUCTURE_SUSPICIOUS`, or `BENIGN`).
- **`youtube_investigator.py`**: Module utilizing `yt-dlp` to analyze YouTube promotional betting videos, age-restricted clips, and scrape video descriptions for redirect links.

---

### 4.3 `frontend/` (Next.js Enterprise UI)
A modern, decoupled React frontend built with Next.js 15, TypeScript, Tailwind CSS, and Lucide icons.

- **`src/app/`**: Next.js App Router structure:
  - `page.tsx`: Main dashboard landing view with live crawl progress, stats counters, and task launch forms.
  - `tasks/[id]/page.tsx`: Detailed forensic task view with interactive tabs.
- **`src/components/tabs/`**: Dedicated forensic examination tabs:
  - `OverviewTab.tsx`: High-level verdict, confidence gauges, and domain metadata.
  - `EvidenceTab.tsx`: Interactive keyframe gallery with coordinate-aware OCR bounding boxes and second-by-second scrubbers.
  - `ApkTab.tsx`: APK Forensics tab displaying 0–100 risk gauges, manifest permissions matrices, DEX C2 endpoints, and cryptographic signing certificates.
  - `MuleBankingTab.tsx`: Cashier intelligence table showing decoded UPI VPAs, bank accounts, and payment gateway redirects.
  - `SimilarSitesTab.tsx`: Interactive syndicate infrastructure network graph displaying sister domains sharing payment rails.
  - `ReportPreviewTab.tsx`: Pixel-perfect in-browser A4 Word report preview before downloading.
  - `OsintTab.tsx`: WHOIS data, IP geolocation, SSL certificate telemetry, and DNS records.

---

### 4.4 `similarity_check/` (Syndicate Cross-Platform Similarity)
Identifies interconnected betting syndicates operating across multiple domains using PostgreSQL vectors and heuristic fingerprinting.

- **`pipeline.py`**: Core pipeline runner computing domain similarity scores based on shared payment VPAs, identical legal entities, DNS nameservers, and UI structure.
- **`models.py`**: Database models for domain similarity clusters and syndicates.
- **`syndicate_cluster.py`**: Graph-based clustering algorithm grouping distinct websites into common syndicate networks (e.g., Lotus365 syndicate, Mahadev Book network).

---

### 4.5 `domain/`, `infrastructure/`, `use_cases/` (Clean Architecture DDD)
Implements Domain-Driven Design (DDD) to keep business logic independent of frameworks and database engines.

- **`domain/`**:
  - `entities.py`: Pure Python dataclasses representing core domain objects (`VideoTaskEntity`, `ProofFrameEntity`, `EvidenceVerdictEntity`).
  - `interfaces.py`: Abstract Base Classes (ABCs) defining repository and service contracts (`ICrawlerService`, `IVisionEngine`, `ITaskRepository`).
- **`use_cases/`**:
  - `crawl_webpage.py`: Encapsulates the business workflow for initiating and monitoring a webpage crawl.
  - `analyze_video.py`: Business workflow for frame sampling, OCR, and AI scoring.
  - `generate_report.py`: Workflow orchestrating report generation across DOCX, PDF, and HTML.
- **`infrastructure/`**:
  - `sqlalchemy_repository.py`: Concrete SQLAlchemy implementation of `ITaskRepository`.
  - `playwright_crawler.py`: Concrete implementation of `ICrawlerService`.
  - `tesseract_vision.py`: Concrete implementation of `IVisionEngine`.
  - `gemini_llm.py`: Concrete implementation of `ILLMService`.

---

### 4.6 `rules/` (Signals, Dictionaries & Seed Accounts)
Configures the heuristic detection rules and credentials used during analysis.

- **`bettingSignals.json`**: Keyword dictionary containing hundreds of weighted terms categorized by gaming type (e.g. `cricket_betting`, `live_dealer_casino`, `odds_markets`).
- **`transactionSignals.json`**: Keyword patterns for identifying banking rails (e.g. `UPI`, `IMPS`, `Cashfree`, `Razorpay`, `USDT-TRC20`).
- **`seed_accounts.example.csv`**: Sanitized template showing the format required for automated login accounts (`domain`, `url`, `username`, `mobile`, `password`).
- **`seed_accounts.csv`**: Local active credential database (strictly excluded from Git via `.gitignore`).
- **`sheet_sync_config.json`**: Synchronization state tracking automated syncs with the CDAC centralized Google Sheets database.

---

### 4.7 `docs/` (Handover, Specifications & Reports Center)
Central documentation hub organized for seamless team handover.

- **`KNOWLEDGE_TRANSFER_AND_HANDOVER_GUIDE.md`**: Master onboarding and operational playbook for incoming engineers.
- **`TEAM_SETUP_AND_TROUBLESHOOTING_GUIDE.md`**: Zero-to-running local development guide with port conflict recovery solutions.
- **`specifications/`**: Product Requirements Document (`prd.md`), technical design (`design.md`), system architecture (`architecture.md`), rules (`rules.md`), and sprint tasks (`tasks.md`).
- **`reports_and_dossiers/`**: Archived academic research papers, scoring logic guides, annotated evidence case studies, and managerial dossiers.
- **`architecture/diagrams/`**: High-resolution system blueprints, prima facie decision flowcharts, and Draw.io source diagrams (`.png`, `.svg`, `.drawio`).
- **`components/`**: Deep-dive component manuals covering the crawler, video engine, and report builders.

---

### 4.8 `scripts/` (Maintenance, Benchmarks & Generators)
Houses utility scripts, test runners, and offline document compilers.

- **`benchmark_seed_accounts.py`**: Automated test suite that executes fast, headless verification across seed accounts and generates HTML scorecards.
- **`init_db.py`**: Initializes PostgreSQL schema tables and indexes.
- **`generators/`**: Offline compilers used to regenerate academic papers, managerial scoring dossiers, and architecture diagrams:
  - `build_academic_research_paper.py`: Compiles the publication-ready research paper.
  - `build_manager_scoring_goldmine_docx.py`: Compiles the scoring logic manager guide.
  - `generate_fps_benchmark_visuals.py`: Renders frame-rate benchmark graphs.

---

### 4.9 `assets/` & `lib/` (Logos & Shared Libraries)
- **`assets/`**: Contains official, high-resolution logos (`cdac-logo.png`, `meity-logo.png`) embedded in headers and covers of official Word and PDF reports.
- **`lib/`**: Contains `libzbar.so` (ZBar barcode and QR code decoding shared library), enabling zero-dependency QR code decoding on Linux systems.

---

### 4.10 `tests/` (Automated Test Suites)
- **`test_crawler.py`**: Unit tests verifying crawler stealth, URL normalization, and element selectors.
- **`test_otp_flow.py`**: Integration tests verifying that the crawler pauses and awaits OTP submission during two-factor authentication.

---

## 5. Git Mirroring & Handover Best Practices

### Monorepo vs. Standalone Mirroring
The repository operates in a dual-remote setup:
1. **CDAC Internal GitLab (`origin`):** Main monorepo at `git@git-hyd.hyderabad.cdac.in:e-security/gaming-app-analysis.git`. The dashboard lives inside `video-analysis-dashboard/`.
2. **Private GitHub (`github`):** Backup mirror at `https://github.com/sahusatyam050/video-analysis-dashboard.git`. Sliced via `push-github.sh` so `video-analysis-dashboard` serves as the standalone root.

### Developer Golden Rules
1. **Never commit `rules/seed_accounts.csv`**: Contains live credentials and must remain gitignored.
2. **Never commit large media files**: The `outputs/`, `uploads/`, and `temp_videos/` folders are ignored to prevent git repository bloat.
3. **Use `./dev.sh` for service management**: Avoid manual background process clutter by running `./dev.sh clean-ports` and `./dev.sh start`.
4. **Follow atomic commits**: Commit each feature, refactor, or fix as an isolated Git commit with conventional commit prefixes (`feat:`, `fix:`, `refactor:`, `docs:`, `chore:`).
