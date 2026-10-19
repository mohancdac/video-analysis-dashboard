# 🎬 Video Evidence Promotion & Regulatory Tracking System

[![Python Version](https://img.shields.io/badge/python-3.10%20%7C%203.11%20%7C%203.12-blue)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.100+-009688.svg)](https://fastapi.tiangolo.com)
[![Streamlit](https://img.shields.io/badge/Streamlit-1.30+-FF4B4B.svg)](https://streamlit.io)
[![Next.js](https://img.shields.io/badge/Next.js-15-black)](https://nextjs.org/)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-15-336791.svg)](https://www.postgresql.org/)
[![Docker](https://img.shields.io/badge/Docker-Enabled-2496ED.svg)](https://www.docker.com/)

An enterprise-grade digital forensics and regulatory compliance investigation platform designed to identify, record, analyze, and document illegal online betting/gambling platforms and illicit financial transactions (fiat, UPI, crypto).

---

## 🏗️ High-Level Architecture

The platform operates as a decoupled microservice stack:

```mermaid
graph TD
    User([Investigator / User])
    
    subgraph Presentation Layer
        UI_Streamlit["Streamlit Dashboard<br/>(:8501)"]
        UI_NextJS["Next.js React Frontend<br/>(:3000)"]
    end
    
    subgraph Processing Engine
        API["FastAPI Backend (:8000)<br/>(api.py)"]
        Crawler["Playwright Stealth Crawler<br/>(crawler.py)"]
        CV_Engine["Frame Extraction & OCR<br/>(extractframes.py)"]
        AI_Engine["Gemini Vision & Heuristic Scoring<br/>(engine/)"]
    end
    
    subgraph Data & Storage
        DB[(PostgreSQL Database)]
        FS[/"File Storage<br/>(uploads/, outputs/)"/]
    end

    User --> UI_Streamlit
    User -.-> UI_NextJS
    
    UI_Streamlit -->|REST API| API
    UI_NextJS -->|REST API| API
    
    API --> Crawler
    API --> CV_Engine
    API --> DB
    
    Crawler -->|Browser Recordings| FS
    CV_Engine -->|Extracted Frames| FS
    CV_Engine --> AI_Engine
    AI_Engine -->|Verdicts & Attribution| DB
```

---

## ✨ Key Capabilities

1. **Automated Stealth Crawling & Session Recording**:
   - Automated navigation using `playwright` with stealth plugins to bypass anti-bot protections.
   - Seed account authentication with automatic OTP pause/resume handling.
   - Dismisses promotional popups, banners, and modals.
   - Records full-HD screen capture of user journeys into MP4/WebM.

2. **Computer Vision & Coordinate-Aware OCR**:
   - Scene-change detection using PyAV (`av`) and OpenCV (`cv2`).
   - Coordinate-aware OCR via `pytesseract.image_to_data()` to draw visual bounding boxes around sensitive terms:
     - 🟢 **Financial**: Banking, UPI, deposit, withdrawal, crypto networks.
     - 🔵 **Gaming**: Casino, sportsbook, odds, roulette, slots.
     - 🔴 **Authentication**: Login, register, OTP, password, KYC.
     - 🟡 **Legal / Social**: Terms, license entities (Curacao/Malta), Telegram, WhatsApp.
   - Automated QR code detection and UPI payment gateway intent extraction via `pyzbar`.

3. **Forensic AI & Transaction Attribution**:
   - **Google Gemini Vision LLM**: Generates natural-language evidence summaries for key proof frames.
   - **Heuristic Scoring**: Categorizes domain evidence (Betting vs. Non-Betting, Fiat vs. Crypto).
   - **Payment Attribution**: Maps suspicious UPI handles, bank IFSCs, and crypto deposit addresses (TRC20, ERC20, BTC).

4. **Multi-Format Evidence Reports**:
   - Generates downloadable forensic evidence packages in **PDF**, **Microsoft Word (.docx)**, **HTML5 (standalone with base64 screenshots)**, and structured **JSON**.

---

## 📚 Handover & Onboarding Documentation

For incoming engineers, managers, and external evaluators, start with these key resources:

| Guide | Description |
| :--- | :--- |
| [**Knowledge Transfer & Handover Guide**](docs/KNOWLEDGE_TRANSFER_AND_HANDOVER_GUIDE.md) | Comprehensive engineering handover: system overview, data flows, operational playbooks, and troubleshooting procedures. |
| [**Directory & File Architecture Encyclopedia**](docs/KNOWLEDGE_SHARING_STRUCTURE_GUIDE.md) | Exhaustive, file-by-file and folder-by-folder knowledge-sharing guide detailing every component's role and use case. |
| [**Team Setup & Troubleshooting Guide**](docs/TEAM_SETUP_AND_TROUBLESHOOTING_GUIDE.md) | Zero-to-running local development environment guide, system dependencies, and port conflict recovery. |
| [**System Architecture Reference**](ARCHITECTURE.md) | Microservice architecture, component interactions, and forensic pipeline design. |
| [**Product Requirements & Design Specs**](docs/specifications/) | PRD, system design specifications, operational rules, memory logs, and roadmap task breakdown. |
| [**Architecture Diagrams**](docs/architecture/diagrams/) | System diagrams, data flow schemas, and visual architecture blueprints (`.png`, `.svg`, `.drawio`). |
| [**Reports & Executive Dossiers**](docs/reports_and_dossiers/) | Compiled academic research papers, cyber forensic scoring methodology, annotated case studies, and managerial dossiers. |

---

## 📁 Repository Structure

```text
video-analysis-dashboard/
├── .dockerignore                 # Docker context exclusion rules
├── .gitignore                    # Git rules (excludes videos, DBs, and credentials)
├── docker-compose.yml            # PostgreSQL & services container definition
├── Dockerfile                    # Container definition for backend
├── requirements.txt              # Python dependencies
├── package.json                  # Root npm configuration
├── dev.sh                        # Service & port management script (start/stop/clean-ports)
├── README.md                     # Main project guide
├── ARCHITECTURE.md               # Technical architectural reference
├── PROJECT_TIMELINE.md           # Project roadmap and sprint milestones
├── SETUP_GUIDE.md                # Quick link to setup documentation
│
├── api.py                        # FastAPI REST API endpoints
├── dashboard.py                  # Streamlit forensic analytics dashboard
├── database.py                   # SQLAlchemy engine & session factory
├── models.py                     # Database tables & schemas
├── crawler.py                    # Playwright crawler with stealth & OTP support
├── extractframes.py              # Frame extraction & OCR engine
├── integration.py                # External system sync & callbacks
│
├── crawler_engine/               # Stealth crawler automation & APK hunter
├── domain/                       # Core domain entities & interfaces (DDD)
├── engine/                       # Core scoring, vision LLM, and report builders
├── frontend/                     # Next.js React enterprise frontend
├── infrastructure/               # Concrete repository & service implementations
├── similarity_check/             # Cross-platform syndicate similarity pipeline
├── use_cases/                    # Business use cases & workflows
├── rules/                        # Detection patterns, seed accounts & sync configs
│
├── docs/                         # Documentation & Handover Center
│   ├── KNOWLEDGE_TRANSFER_AND_HANDOVER_GUIDE.md
│   ├── TEAM_SETUP_AND_TROUBLESHOOTING_GUIDE.md
│   ├── specifications/           # PRD, design, memory, rules, and task specs
│   ├── architecture/diagrams/    # Visual architecture assets (.png, .svg, .drawio)
│   ├── reports_and_dossiers/     # Manager dossiers, research papers, and case studies
│   └── crawler_architecture/     # Crawler lifecycle documentation
│
├── scripts/                      # Setup & maintenance scripts
│   ├── generators/               # Offline document compilers & diagram renderers
│   └── maintenance/              # Seed account benchmarking & sync utilities
│
└── tests/                        # Automated unit and integration tests
```

---

## 🚀 Quick Start Guide

### 1. Prerequisites
- **Operating System**: Linux (Ubuntu 22.04+ recommended), macOS, or Windows WSL2
- **Python**: 3.10, 3.11, or 3.12
- **Docker & Docker Compose**: For PostgreSQL
- **Tesseract OCR**: 
  ```bash
  sudo apt install tesseract-ocr libzbar0
  ```

### 2. Installation
```bash
# Clone the repository
git clone https://github.com/your-org/video-analysis-dashboard.git
cd video-analysis-dashboard

# Create and activate virtual environment
python3 -m venv venv
source venv/bin/activate

# Install dependencies
pip install -r requirements.txt
playwright install chromium
```

### 3. Configure Credentials & Environment
1. **Seed Accounts Template**:
   ```bash
   cp rules/seed_accounts.example.csv rules/seed_accounts.csv
   # Edit rules/seed_accounts.csv with your test credentials (never committed to git)
   ```
2. **Google Gemini API Key** (Optional, for Vision LLM summaries):
   ```bash
   export GEMINI_API_KEY="AIzaSyYourActualGeminiApiKey"
   ```

---

## 🏃 Running the Services

### Terminal 1: Launch Database (PostgreSQL)
```bash
docker-compose up -d

# Initialize database tables
python scripts/init_db.py
```

### Terminal 2: Launch FastAPI Backend (Port 8000)
```bash
source venv/bin/activate
uvicorn api:app --host 0.0.0.0 --port 8000 --reload
```
* Interactive API Documentation: [http://localhost:8000/docs](http://localhost:8000/docs)

### Terminal 3: Launch Streamlit Dashboard (Port 8501)
```bash
source venv/bin/activate
streamlit run dashboard.py
```
* Web Dashboard: [http://localhost:8501](http://localhost:8501)

*(Optional) Launch Next.js React Frontend (Port 3000)*:
```bash
cd frontend
npm install
npm run dev
```

---

## 🔒 Security & Privacy Guidelines
* **Never commit `rules/seed_accounts.csv`**: Contains active test accounts and passwords.
* **Keep Video Files Local**: All raw screen captures in `uploads/` and `temp_videos/` are ignored by `.gitignore` to prevent repository bloat.
* **Database Binaries**: SQLite `.db` files are ignored; production state should live in managed PostgreSQL.
