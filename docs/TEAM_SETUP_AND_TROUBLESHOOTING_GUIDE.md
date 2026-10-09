# 🛠️ Team Setup, Environment Configuration & Troubleshooting Guide

> **System**: Gaming App & Video Analysis Forensic Intelligence Platform  
> **Repository**: `e-security/gaming-app-analysis` / `video-analysis-dashboard`  
> **Audience**: Development Team, Forensic Analysts, and Onboarding Engineers  

---

## 📌 Executive Summary

This guide provides the complete setup, configuration, and troubleshooting steps for setting up this codebase on any new machine. It answers two critical operational questions:
1. **What is excluded from the Git repository (and why)?**
2. **Why do video frames or playback fail to render on newly cloned setups, and how do you fix it?**

---

## 1. 📦 Git Repository Architecture & Excluded Files

When pulling code from the central GitLab repository (`origin/main`), certain files and folders are intentionally ignored via `.gitignore`. 

### What is NOT pushed to Git and WHY:

| Directory / File | Description | Technical & Operational Reason for Exclusion |
| :--- | :--- | :--- |
| **`outputs/`** | Video recordings (`.webm`), extracted frame images (`outputs/{id}/frames/`), proof frames (`frame_annotated.jpg`), Word/PDF dossiers, and JSON dumps. | **1. Repository Bloat**: Each crawl or video analysis generates 50MB–200MB+ of binary media. Over 50–100 runs, this would balloon the repository to **10GB–50GB+**, causing GitLab clone timeouts and exceeding storage quotas.<br>**2. Dynamic Runtime Artifacts**: Outputs are generated on-demand by the engine, not source code.<br>**3. Evidence Isolation & Privacy**: Live evidence contains real bank accounts, UPI IDs, and investigator session data that must not live in permanent Git history. |
| **`*.db`, `*.sqlite` (`analysis.db`)** | Local SQLite database containing task tables (`VideoTask`, `AnalysisSummary`, `VideoSegment`). | **1. Binary Merge Conflicts**: SQLite is a binary file; Git cannot merge conflicting writes.<br>**2. Machine-Specific Paths**: Databases store local absolute and relative file paths that exist only on the machine where the task ran.<br>**3. Auto-Initialization**: FastAPI automatically initializes clean database tables on startup via SQLAlchemy. |
| **`video/`, `uploads/`, `temp_videos/`** | Raw video files uploaded by investigators or recorded by Playwright. | Large binary media files that would bloat Git version control. |
| **`rules/seed_accounts.csv`** | Real-world credentials (phone numbers, usernames, passwords) for live platforms. | **Security & Compliance Mandate**: Never store live passwords in Git. Only the sanitized template `rules/seed_accounts.example.csv` is committed. |
| **`venv/`, `.venv/`** | Python virtual environment. | Virtual environments contain compiled C-extensions and binaries tied strictly to the creator's OS, CPU architecture, and Python binary path. Each machine must build its own environment. |
| **`.env`** | Local secrets (Gemini API keys, database credentials). | Prevents secret leakage in shared repositories. Configured via `.env.example`. |
| **`video_projects/`, `scratch*`** | Generated video clips and scratch scripts. | Local experimentation files. |

> ⚠️ **Key Takeaway**: Because `outputs/` and `analysis.db` are not in Git, **past task outputs created on one developer's computer will NOT automatically appear on another developer's computer after pulling Git**. Each machine processes and stores its own tasks.

---

## 2. 🔍 Why Video Frames Do Not Appear on Fresh Teammate Setups

If teammates pull the repository, run the services, but report that **"video frames are not coming"** or **"no proof frames available"**, the issue is caused by one of four exact root causes:

### Root Cause 1: Looking at Tasks Run on Another Machine
* **Symptom**: Opening Task #379 or #385 in the dashboard shows `"No proof frame available"` or broken images.
* **Explanation**: The task record may exist in a shared database or history, but the image files (`outputs/379/frames/frame0_annotated.jpg`) were generated on another machine and were **never committed to Git**.
* **Solution**: 
  - To view past evidence, either **transfer the specific `outputs/{task_id}` folder** from the original machine, OR
  - **Execute a fresh task** (crawl a website or upload a sample video) on the new machine.

---

### Root Cause 2: Missing Linux System Packages (`tesseract-ocr`, `ffmpeg`, `libzbar`)
* **Symptom**: Running a fresh analysis or crawl causes the task to finish with 0 frames, or the backend logs show an unhandled exception.
* **Explanation**: Python libraries in `requirements.txt` are only wrappers around system C-libraries:
  1. `pytesseract` requires the Linux binary `tesseract-ocr`. Without it, Python throws:
     ```text
     pytesseract.TesseractNotFoundError: tesseract is not installed or it's not in your PATH
     ```
     This crashes the frame extraction loop before proof frames can be saved!
  2. `av` (PyAV) requires system multimedia codecs (`ffmpeg`, `libgl1-mesa-glx`) to decode WebM/MP4 video streams.
  3. `pyzbar` requires `libzbar0` (`libzbar.so`) to decode QR codes.
* **Solution**: Teammates must install the required Linux system packages:
  ```bash
  sudo apt update && sudo apt install -y \
      tesseract-ocr libtesseract-dev \
      ffmpeg libgl1-mesa-glx \
      libzbar0 libzbar-dev
  ```

---

### Root Cause 3: Playwright Chromium Browser Binaries Missing
* **Symptom**: Web crawl tasks finish immediately with errors or produce a 0-byte video recording.
* **Explanation**: Running `pip install -r requirements.txt` only installs the Python Playwright library, **not the Chromium browser engine or its Linux OS dependencies**.
* **Solution**: Teammates must run:
  ```bash
  playwright install chromium
  playwright install-deps
  ```

---

### Root Cause 4: Next.js Reverse Proxy & Port Misalignment
* **Symptom**: Frames exist in `outputs/` on disk, but the browser displays broken image icons.
* **Explanation**: The Next.js frontend (`localhost:3000`) uses rewrites in `frontend/next.config.ts`:
  ```typescript
  {
    source: "/outputs/:path*",
    destination: "http://127.0.0.1:8000/outputs/:path*",
  }
  ```
  If the teammate:
  1. Did not start FastAPI on port 8000, or
  2. Runs FastAPI on a different port (e.g., 8080), or
  3. Accessed the dashboard via an external network IP without FastAPI listening on `0.0.0.0:8000`,  
  Next.js cannot fetch the images from FastAPI, returning `502 Bad Gateway` or `404 Not Found`.
* **Solution**: Ensure FastAPI is running on `0.0.0.0:8000` (`uvicorn api:app --host 0.0.0.0 --port 8000`).

---

## 3. 🚀 Complete Step-by-Step Setup Guide (Copy & Paste)

Send these exact steps to any teammate setting up the project:

### Step 1: Install Ubuntu Linux System Dependencies
Open a terminal and run:
```bash
sudo apt update && sudo apt install -y \
    python3 python3-venv python3-pip \
    tesseract-ocr libtesseract-dev \
    ffmpeg libgl1-mesa-glx \
    libzbar0 libzbar-dev \
    nodejs npm \
    docker.io docker-compose
```

---

### Step 2: Clone the Repository & Setup Python Environment
```bash
# Navigate to project directory
cd /path/to/video-analysis-dashboard

# Create virtual environment
python3 -m venv venv

# Activate virtual environment
source venv/bin/activate

# Upgrade pip and install Python packages
pip install --upgrade pip
pip install -r requirements.txt
pip install zxing-cpp

# Install Playwright browser and system libraries
playwright install chromium
playwright install-deps
```

---

### Step 3: Configure Environment & Seed Credentials
```bash
# Copy example environment configuration
cp .env.example .env

# Copy example seed accounts file
cp rules/seed_accounts.example.csv rules/seed_accounts.csv
```
*(If you need live crawling on specific test accounts, add credentials to `rules/seed_accounts.csv`).*

---

### Step 4: Install Frontend Node Dependencies
```bash
cd frontend
npm install
cd ..
```

---

### Step 5: Verify System Setup
Run this quick diagnostic command to verify that all vision and OCR libraries are functioning properly:
```bash
./venv/bin/python -c "
import cv2, av, pytesseract, zxingcpp
print('✅ OpenCV version:', cv2.__version__)
print('✅ PyAV version:', av.__version__)
print('✅ ZXing-C++ loaded successfully')
try:
    import pyzbar.pyzbar as pyzbar
    print('✅ PyZbar loaded successfully')
except Exception as e:
    print('⚠️ PyZbar warning:', e)
print('🎉 All vision dependencies are correctly installed!')
"
```

---

## 4. 🏃 How to Run the Platform Daily

Open two terminal windows:

### Terminal 1: Backend API (Port 8000)
```bash
cd /path/to/video-analysis-dashboard
source venv/bin/activate
uvicorn api:app --host 0.0.0.0 --port 8000 --reload
```
* **API Documentation**: `http://localhost:8000/docs`
* **Health Check**: `http://localhost:8000/health`

### Terminal 2: Frontend Dashboard (Port 3000)
```bash
cd /path/to/video-analysis-dashboard/frontend
npm run dev
```
* **Dashboard URL**: `http://localhost:3000`

---

## 5. 🧪 How to Verify Video Frames Are Working

To confirm that the frame extraction pipeline is 100% operational on a new machine:

1. Open `http://localhost:3000` in your web browser.
2. Go to the **Analyze Video** tab.
3. Upload any small `.mp4` or `.webm` screen recording (or submit a target URL in the **Web Investigator** tab).
4. Watch the progress bar in the UI.
5. Once complete, navigate to the **Segment Explorer** tab:
   * You should see the annotated proof frames with bounding boxes.
   * You should see the synchronized video player.
   * Check your local disk: `outputs/{task_id}/frames/` should contain `frame0.jpg`, `frame1.jpg`, etc.

---

## 6. 🛠️ Common Errors & Quick Solutions

### Q1: `TesseractNotFoundError`
* **Fix**: Run `sudo apt install -y tesseract-ocr`. Verify with `which tesseract`.

### Q2: `libzbar.so: cannot open shared object file`
* **Fix**: Run `sudo apt install -y libzbar0 libzbar-dev`.

### Q3: `playwright._impl._errors.Error: Executable doesn't exist at ...`
* **Fix**: Run `playwright install chromium && playwright install-deps`.

### Q4: Port 8000 or 3000 already in use
* **Fix**:
  ```bash
  # Check who is using port 8000 or 3000
  lsof -i :8000
  lsof -i :3000
  # Kill the stale PID
  kill -9 <PID>
  ```

### Q5: Can teammates share a specific past task's video and frames?
* **Yes!** Simply copy the folder `outputs/<TASK_ID>` from your computer to their computer under their `outputs/` folder, and export/import the task entry in `analysis.db`.
