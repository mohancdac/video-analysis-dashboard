# C-DAC Video Analysis & Autonomous Web Investigator Framework
## Full Command-by-Command (CMD-Wise) Laptop Deployment Guide

This guide contains the exact copy-paste terminal commands to deploy and run the entire framework from scratch on any new laptop or workstation running **Ubuntu / Debian Linux** (or **Windows WSL2**).

---

## 📑 Quick Navigation

1. [Phase 1: Install System Prerequisites & OS Packages](#phase-1-install-system-prerequisites--os-packages)
2. [Phase 2: Install Node.js (v20 LTS) & npm](#phase-2-install-nodejs-v20-lts--npm)
3. [Phase 3: Clone Repository from GitLab or GitHub](#phase-3-clone-repository-from-gitlab-or-github)
4. [Phase 4: Setup Python Virtual Environment & Playwright](#phase-4-setup-python-virtual-environment--playwright)
5. [Phase 5: Setup Frontend (Next.js)](#phase-5-setup-frontend-nextjs)
6. [Phase 6: Database Setup (Zero-Config SQLite vs PostgreSQL)](#phase-6-database-setup-zero-config-sqlite-vs-postgresql)
7. [Phase 7: Configure Environment Variables (.env)](#phase-7-configure-environment-variables-env)
8. [Phase 8: Launch Framework (One-Command or Manual)](#phase-8-launch-framework-one-command-or-manual)
9. [Phase 9: Verification & Smoke Test](#phase-9-verification--smoke-test)
10. [Troubleshooting & Handy Commands](#troubleshooting--handy-commands)

---

## Phase 1: Install System Prerequisites & OS Packages

Open your terminal and install the essential build tools, media libraries (ffmpeg), OCR engine (tesseract), QR decoder (libzbar), PDF thumbnail generator (poppler-utils), and document converter (libreoffice):

```bash
# 1.1 Update package repository index
sudo apt update && sudo apt upgrade -y

# 1.2 Install core development tools, Python 3, venv, git, and curl
sudo apt install -y python3 python3-pip python3-venv git curl wget lsof build-essential

# 1.3 Install media processing & computer vision libraries (ffmpeg & tesseract)
sudo apt install -y ffmpeg tesseract-ocr tesseract-ocr-eng libzbar0

# 1.4 Install PDF rasterizer (poppler-utils for pdftoppm) and LibreOffice (for DOCX -> PDF)
sudo apt install -y poppler-utils libreoffice libreoffice-writer
```

---

## Phase 2: Install Node.js (v20 LTS) & npm

The dashboard frontend uses **Next.js 16**. Install Node.js v20 LTS using the official NodeSource repository:

```bash
# 2.1 Download and run NodeSource Node.js 20 LTS setup script
curl -fsSL https://deb.nodesource.com/setup_20.x | sudo -E bash -

# 2.2 Install Node.js and npm
sudo apt install -y nodejs

# 2.3 Verify installation versions
node -v   # Expected: v20.x.x
npm -v    # Expected: 10.x.x
python3 --version  # Expected: Python 3.10, 3.11, or 3.12
```

---

## Phase 3: Get the Framework Code (ZIP File vs Git Clone)

You can either copy the **portable 23 MB ZIP package** directly to the laptop, or clone via Git:

### Option A: Using the Portable ZIP Package (**RECOMMENDED — FASTEST & NO GIT REQUIRED**)
Copy `video_analysis_framework_package.zip` (23 MB) to your laptop via USB pendrive, LAN, or download link:
```bash
# 3.1 Unzip the framework package
unzip video_analysis_framework_package.zip

# 3.2 Enter the newly extracted directory
cd video-analysis-dashboard
```
> **Bonus**: The ZIP package already comes bundled with the **zero-config SQLite database (`video_analysis.db` with 630+ past cases)** and **pre-configured `.env`**, so you can skip manual database copying!

---

### Option B: Clone from C-DAC Internal GitLab (Inside C-DAC / VPN)
```bash
# Using SSH (if SSH keys are configured)
git clone git@git-hyd.hyderabad.cdac.in:e-security/gaming-app-analysis.git

# OR using HTTPS:
git clone http://git-hyd.hyderabad.cdac.in/e-security/gaming-app-analysis.git

# Navigate into the framework folder:
cd gaming-app-analysis/video-analysis-dashboard
```

---

### Option C: Clone from GitHub Mirror
```bash
git clone https://github.com/sahusatyam050/video-analysis-dashboard.git
cd video-analysis-dashboard
```

---

## Phase 4: Setup Python Virtual Environment & Playwright

Create an isolated virtual environment to prevent package collisions:

```bash
# 4.1 Create a Python virtual environment named 'venv'
python3 -m venv venv

# 4.2 Activate the virtual environment
source venv/bin/activate

# 4.3 Upgrade pip, setuptools, and wheel
pip install --upgrade pip setuptools wheel

# 4.4 Install all project Python dependencies (FastAPI, SQLAlchemy, OpenCV, docx, etc.)
pip install -r requirements.txt

# 4.5 Install Playwright Chromium headless browser and system-level browser dependencies
playwright install --with-deps chromium
```

---

## Phase 5: Setup Frontend (Next.js)

Install the frontend packages and verify compilation:

```bash
# 5.1 Navigate to frontend folder
cd frontend

# 5.2 Install Node dependencies
npm install

# 5.3 (Optional but recommended) Run build check to verify clean compilation
npm run build

# 5.4 Return back to project root
cd ..
```

---

## Phase 6: Database Setup (Zero-Config SQLite vs PostgreSQL)

Choose the setup that best fits your requirements:

### Option A: Zero-Config SQLite (Instant Setup - Recommended for Laptops)
If you have the database package `video_analysis_database_package.zip` or the export database file `video_analysis_export.db`:

```bash
# 6.1 Copy the standalone database file to the active location
cp video_analysis_export.db video_analysis.db

# If starting completely fresh with an empty database:
python3 -c "from database import init_db; init_db(); print('Clean database initialized!')"
```
> **Advantage**: Requires zero daemon services, zero passwords, and zero RAM overhead. All historical investigation cases, user scorecards, and reports load instantly!

---

### Option B: PostgreSQL Production Database (Alternative)
If you prefer running a local PostgreSQL instance:

```bash
# 6.2 Install PostgreSQL
sudo apt install -y postgresql postgresql-contrib

# 6.3 Start and enable PostgreSQL service
sudo systemctl start postgresql
sudo systemctl enable postgresql

# 6.4 Create user and database
sudo -u postgres psql -c "CREATE USER postgres WITH PASSWORD 'postgres' SUPERUSER;"
sudo -u postgres psql -c "CREATE DATABASE video_analysis_db OWNER postgres;"

# 6.5 (If restoring from database backup dump)
# gunzip -k exports/video_analysis_db_dump.sql.gz
# psql -U postgres -h localhost -d video_analysis_db < exports/video_analysis_db_dump.sql
```

---

## Phase 7: Configure Environment Variables (.env)

Create your `.env` configuration file in the project root:

```bash
cat << 'EOF' > .env
# ==============================================================================
# C-DAC Video Analysis & Autonomous Web Investigator Configuration
# ==============================================================================

# --- Database Connection ---
# Option A: Zero-config SQLite (Recommended)
DATABASE_URL=sqlite:///./video_analysis.db

# Option B: PostgreSQL (Uncomment if using PostgreSQL)
# DATABASE_URL=postgresql://postgres:postgres@localhost:5432/video_analysis_db

# --- Security & Port Settings ---
SECRET_KEY=cdac-cyber-investigation-secret-key-change-in-prod
ALGORITHM=HS256
PORT=8000
FRONTEND_PORT=3000

# --- C-DAC Internal Lab Microservices (Air-Gapped Network) ---
# Central OG-PRATS Ingestion Webhook / Callback receiver
OG_PRATS_SERVER=http://10.244.0.148:8000
OG_PRATS_CALLBACK_URL=http://10.244.0.148:8000/api/v1/ingestion/web-investigator/callback

# Local LM Studio / Gemma-4B air-gapped LLM inference endpoint
LM_STUDIO_URL=http://10.244.1.54:1234/v1
LOCAL_LLM_URL=http://10.244.1.54:1234/v1

# OmniParser UI Element Detector
OMNIPARSER_URL=http://10.244.1.202:8000/parse

# --- Flowchart in Reports Toggle ---
# Set to 'false' while refining diagram accuracy; 'true' once finalized
INCLUDE_WORKFLOW_DIAGRAM_IN_DOCX=false

# --- Web Traffic & Radar API Keys (Optional) ---
CLOUDFLARE_RADAR_TOKEN=
EOF
```

---

## Phase 8: Launch Framework (One-Command or Manual)

Make sure your virtual environment is active (`source venv/bin/activate`).

### Method 1: All-in-One Manager Script (`dev.sh`) - **RECOMMENDED**
The framework includes a built-in process manager that handles ports, launches background processes, and tracks logs:

```bash
# 8.1 Make script executable
chmod +x dev.sh

# 8.2 Launch both FastAPI Backend and Next.js Frontend
./dev.sh start
```

Other convenient commands with `dev.sh`:
```bash
./dev.sh status        # Check status of ports 8000, 3000 and running database tasks
./dev.sh logs          # Tail all logs live
./dev.sh logs backend  # Tail FastAPI backend logs
./dev.sh logs frontend # Tail Next.js frontend logs
./dev.sh restart       # Clean restart
./dev.sh stop          # Gracefully shut down all services and free ports
```

---

### Method 2: Manual Two-Terminal Launch

If you prefer running services interactively in separate terminal tabs:

#### **Terminal 1: FastAPI Backend**
```bash
cd gaming-app-analysis/video-analysis-dashboard  # (or your project directory)
source venv/bin/activate
uvicorn api:app --host 0.0.0.0 --port 8000 --reload
```

#### **Terminal 2: Next.js Frontend**
```bash
cd gaming-app-analysis/video-analysis-dashboard/frontend
npm run dev
```

---

## Phase 9: Verification & Smoke Test

Open your web browser and test the URLs:

* **Web Application UI**: [http://localhost:3000](http://localhost:3000)
* **Backend API Documentation (Swagger UI)**: [http://localhost:8000/docs](http://localhost:8000/docs)
* **Backend Health Check**:
  ```bash
  curl -I http://localhost:8000/health || curl -I http://localhost:8000/
  ```

---

## Troubleshooting & Handy Commands

### 1. Port 8000 or 3000 Already in Use
```bash
# Free port 8000 (Backend)
fuser -k 8000/tcp || sudo lsof -ti:8000 | xargs kill -9

# Free port 3000 (Frontend)
fuser -k 3000/tcp || sudo lsof -ti:3000 | xargs kill -9

# Or use the built-in command:
./dev.sh clean-ports
```

### 2. Playwright Headless Browser Missing Libraries
If Chromium crashes with missing shared library errors (`libnss3.so`, `libatk-1.0.so`):
```bash
source venv/bin/activate
playwright install --with-deps chromium
```

### 3. Permission Errors on SQLite Database
```bash
chmod 664 video_analysis.db
```

### 4. Updating to Latest Code from GitLab or GitHub
```bash
# Pull latest commits
git pull origin main

# Rebuild frontend if components changed
cd frontend && npm install && cd ..
```
