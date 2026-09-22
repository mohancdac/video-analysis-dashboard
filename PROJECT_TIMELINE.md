# 📅 Project Evolution & Engineering Timeline
## Video Evidence Promotion & Regulatory Tracking System (Forensics Dashboard)

> **Document Classification**: Project Lifecycle & Engineering Milestones Report  
> **Initial Inception Date**: **July 29, 2026**  
> **Current Version Date**: **September 12, 2026**  
> **Primary Author / Lead Engineer**: Satyam Sahu  
> **Project Scope**: Autonomous Cybercrime Investigation, Stealth Crawling, Computer Vision (OCR + Bounding Boxes), LLM Forensic Evidence Summarization, and C-DAC / OG-PRATS Central Integration.

---

## Executive Summary

The **Video Evidence Promotion & Regulatory Tracking System** was initiated on **July 29, 2026** to automate the detection, recording, analysis, and forensic reporting of illicit online betting platforms and illegal financial payment gateways (fiat, UPI, and cryptocurrency).

Over a period of **6+ weeks (July 29, 2026 – September 12, 2026)**, the platform evolved across 5 major developmental phases:
1. **Phase 1: Foundation & Video Analytics Engine** (July 29 – August 18, 2026)
2. **Phase 2: Base Computer Vision & First Streamlit Dashboard** (August 19 – August 27, 2026)
3. **Phase 3: Autonomous Stealth Crawler & LLM Summarization** (August 28 – September 3, 2026)
4. **Phase 4: Architecture Restructuring & C-DAC / OG-PRATS Integration** (September 4 – September 10, 2026)
5. **Phase 5: Forensic Integrity (Section 65B/BSA), Bounding Boxes & Dual Theming** (September 11 – September 12, 2026)

---

## Chronological Project Timeline

```mermaid
timeline
    title Video Forensics Dashboard Development Journey
    section Phase 1 : Foundations
        July 29, 2026 : Project Inception (Initial Commit)
        August 17, 2026 : Automated Scene Detection & Slicing
        August 18, 2026 : Video Analytics Engine v2
    section Phase 2 : UI & OCR
        August 24, 2026 : Base Scoring & Heuristic Rules
        August 27, 2026 : First Complete Streamlit Dashboard & PDF Reports
    section Phase 3 : Crawling & AI
        August 30-31, 2026 : Playwright Stealth Crawler & Session Recording
        September 02, 2026 : LLM Summarization Engine (Gemini Vision) & Demo
        September 03, 2026 : Financial & Betting Signal Rules Expansion
    section Phase 4 : Enterprise
        September 07, 2026 : Codebase Modularization & Seed CSV Templates
        September 10, 2026 : C-DAC / OG-PRATS Ingestion & Outbound Callbacks
    section Phase 5 : Forensics
        September 11, 2026 : OCR Bounding Box Highlighter & Proof Frame Engine
        September 11-12, 2026 : Dark/Light Theming & Legal Cryptographic Hashes (SHA-256/MD5)
```

---

### Phase 1: Inception & Core Video Analytics Engine
**Timeline: July 29, 2026 – August 18, 2026**

* **July 29, 2026 (`51c3782`)** — *Initial commit: Video Analysis Dashboard*
  - Repository initialized.
  - Basic project structure established for ingesting video files.
* **August 17, 2026 (`decaae5`)** — *feat: completed automated video analytics engine*
  - Implemented dynamic scene change detection using `PyAV` and `OpenCV`.
  - Built intelligent temporal video segmentation (splitting continuous screen recordings into distinct UI interactions).
* **August 18, 2026 (`71c930c`)** — *video analysis version-2*
  - Refactored frame extraction pipeline (`extractframes.py`) for optimized frame sampling rates.
  - Eliminated redundant static frames to reduce disk and memory overhead.

---

### Phase 2: Computer Vision OCR & First Streamlit Dashboard
**Timeline: August 19, 2026 – August 27, 2026**

* **August 24, 2026 (`53b92f3`)** — *BASE MODEL*
  - Introduced coordinate-aware Optical Character Recognition (OCR) via `Tesseract`.
  - Defined initial heuristic dictionaries (`rules/bettingSignals.json`, `rules/transactionSignals.json`).
  - Added initial QR code payload decoding via `pyzbar`.
* **August 27, 2026 (`5ea206b`, `122d231`)** — *Complete Streamlit dashboard with PDF reports, OCR visualization, and synced video playback*
  - Developed the first comprehensive **Streamlit Command Center** (`dashboard.py`).
  - Added synchronized video player with segment timeline seeking.
  - Implemented automated ReportLab **PDF Evidence Report generation**.
  - Built segment radar/bar visualizers comparing financial context vs. betting context.

---

### Phase 3: Autonomous Stealth Crawler & Multimodal LLM Summarization
**Timeline: August 28, 2026 – September 3, 2026**

* **August 30 – August 31, 2026 (`9200b92`, `f5c3dfe`, `e20f398`, `9409745`)** — *Playwright Crawler & Navigation Pipeline*
  - Built autonomous browser investigator (`crawler.py`) utilizing `Playwright` with anti-bot stealth plugins.
  - Designed automated splash-screen dismissers, age verification bypasses, and interactive lobby navigators.
  - Implemented automated full-screen WebM/MP4 session video capture.
* **September 02, 2026 (`e7f7ae8`, `98c4c96`, `41d3a2d`, `5f13588`)** — *LLM Summarization Engine & Executive Review*
  - Built Multimodal AI Summarization Engine (`engine/llm_summary.py`) with Google Gemini Vision integration.
  - Implemented FastAPI REST API server (`api.py`) for asynchronous task handling.
  - Added standalone HTML Evidence Report generator (`engine/generate_html_report.py`) with base64 embedded proof frames.
  - Authored comprehensive `PROJECT_USER_GUIDE.md` and user documentation.
  - **Milestone Demonstration**: Conducted formal architecture and pipeline presentation for leadership (*"mahesh sir seen 02 sep"*).
* **September 03, 2026 (`b1bb31d`)** — *Signal Expansion & Seed Accounts*
  - Integrated dynamic seed credential injection (`rules/seed_accounts.csv`) with automatic 2FA/OTP pause-and-resume web flow.
  - Expanded betting dictionaries with Indian regional betting games (Andar Bahar, Teen Patti, Aviator, Jhandi Munda, Cricket Satta).

---

### Phase 4: Enterprise Restructuring & C-DAC / OG-PRATS Integration
**Timeline: September 4, 2026 – September 10, 2026**

* **September 07, 2026 (`5761548`, `21db788`)** — *Repository Restructure & Clean Architecture*
  - Separated concerns into modular engine packages (`engine/`, `rules/`, `scripts/`, `tests/`).
  - Created standardized seed account templates (`rules/seed_accounts.example.csv`).
  - Added `docker-compose.yml` and PostgreSQL integration schemas.
* **September 10, 2026 (`13e9581`, `9b63b55`, `75d90f3`)** — *Connected with C-DAC OG-PRATS Central Investigation Bridge*
  - Implemented real-time integration with the **OG-PRATS** platform (`integration.py`).
  - Built automated inbound complaint receiver (`POST /api/v1/investigate`).
  - Implemented sequential background task scheduler and queue dispatcher.
  - Developed automated outbound HTTP callback dispatch (`POST /api/v1/investigation_complete`) transmitting generated `.docx` forensic reports.
  - Created live OG-PRATS telemetric monitoring tab in the Streamlit Command Center.

---

### Phase 5: Digital Forensics Integrity, Visual Proof Engine & Modern UX
**Timeline: September 11, 2026 – September 12, 2026 (Current Production Version)**

* **Evidence Integrity & Legal Compliance (Section 65B / BSA 2023)**:
  - Added automated cryptographic hashing (`hashlib.sha256` and `hashlib.md5`) for all source video files and proof frames (`engine/entity_extractor.py`).
  - Guarantees non-repudiation, anti-tampering verification, and chain-of-custody compliance required by Indian digital evidence laws.
* **Visual Bounding Box Highlighter Engine (`engine/frame_annotator.py`)**:
  - Engineered an automated proof frame annotator.
  - Solved OCR punctuation and formatting issues with token normalization and multi-word phrase matching.
  - Renders 3px high-contrast colored bounding boxes with category pills:
    - 🟠 **Gaming / Betting**: Orange (`#F97316`)
    - 🟢 **Financial / Banking**: Emerald Green (`#22C55E`)
    - 🔴 **Payment / UPI / QR**: Crimson Red (`#EF4444`)
    - 🔵 **Authentication**: Vivid Blue (`#3B82F6`)
  - Automatically embeds annotated proof frames into **DOCX**, **PDF**, **HTML**, and the **Streamlit Dashboard**.
* **Entity Extraction Precision**:
  - Enhanced RegEx algorithms for phone numbers, WhatsApp links, and bank account numbers to eliminate false positive classifications.
* **Modern Dual Theming (Dark Mode & Light Mode)**:
  - Engineered dynamic CSS theming in `dashboard.py` and `engine/generate_html_report.py`.
  - Positioned high-accessibility toggle buttons in the top-right corner of the dashboard and HTML reports.
  - Implemented persistent theme memory via browser `localStorage` and `st.session_state`.

---

## Architectural Comparison: Day 1 vs. Today

| Feature / Capability | Initial Version (July 29, 2026) | Current Production Version (September 12, 2026) |
| :--- | :--- | :--- |
| **Execution Mode** | Manual single script CLI execution | Fully automated microservice stack (FastAPI + Streamlit + PostgreSQL) |
| **Web Crawling** | None (manual video recordings only) | Autonomous Playwright crawler with stealth bypass, modal closing & OTP intercept |
| **Computer Vision** | Raw OpenCV frame slicing | PyAV scene-detection + Tesseract OCR + PyZbar QR intent extraction |
| **Evidence Highlighting** | None (raw screenshots) | **Automated Bounding Box Annotator** with category badges on proof frames |
| **AI Summarization** | None | **Google Gemini Vision** natural-language forensic intelligence |
| **External Integration** | Standalone tool | Real-time C-DAC **OG-PRATS** complaint ingestion & callback delivery |
| **Legal Compliance** | Unverified video | **SHA-256 + MD5 Cryptographic Hashes** (Section 65B / BSA 2023 compliant) |
| **Report Formats** | Basic text / draft PDF | Forensic **Word (DOCX)**, **PDF**, **Standalone HTML5**, and **JSON** packages |
| **User Interface** | Basic prototype UI | Modern **Streamlit Command Center** with real-time telemetry & **Dark/Light Mode** |

---

## Technical Stack Summary

- **Backend**: Python 3.10+, FastAPI, Uvicorn, SQLAlchemy, Pydantic
- **Crawler & Automation**: Playwright, Playwright-Stealth, Chromium
- **Computer Vision & OCR**: OpenCV (`cv2`), PyAV, Tesseract OCR (`pytesseract`), PyZbar, Pillow (`PIL`)
- **Forensic AI**: Google Gemini 1.5 / Flash Vision Multimodal LLM
- **Document Generators**: `python-docx`, ReportLab (`reportlab.platypus`), Jinja2 / HTML5
- **Frontend & Visualizations**: Streamlit (with Custom Responsive CSS Theming), Plotly, Matplotlib
- **External Bridge**: C-DAC OG-PRATS Ingestion & Dispatch API
