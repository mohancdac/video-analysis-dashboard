# 💻 Component Guide: Frontend & User Interfaces

## 📌 Component Overview
The application provides two complementary frontend interfaces designed for cyber-forensic analysts, law enforcement investigators, and research teams:

1. **Next.js 14+ React Dashboard (`frontend/`)**: Modern, high-performance web interface running on port 3000 with real-time telemetry, synchronized video scrubbing, and tabbed evidence investigation.
2. **Streamlit Analyst Tool (`dashboard.py`)**: Python-native rapid exploration tool running on port 8501 for single-task visual frame inspection.

---

## 📂 File Structure & Responsibilities

```text
├── frontend/                     # Next.js 14+ React Application (TypeScript + Tailwind CSS)
│   ├── src/
│   │   ├── app/                 # Next.js App Router (layout.tsx, page.tsx)
│   │   ├── components/
│   │   │   ├── tabs/            # Multi-view forensic investigation tabs
│   │   │   │   ├── OverviewTab.tsx         # Executive verdict, SSL, geolocation & operator
│   │   │   │   ├── TransactionsTab.tsx     # Extracted UPI, bank accounts & crypto wallets
│   │   │   │   ├── SegmentExplorerTab.tsx  # Video scrubbing synchronized with OCR transcripts
│   │   │   │   ├── BettingTab.tsx          # Sportsbook & live casino classification proof
│   │   │   │   ├── SimilarityTab.tsx       # Cross-platform owner & software similarity clustering
│   │   │   │   ├── SecurityTab.tsx         # Passive security posture & vulnerability audit
│   │   │   │   ├── TimelineTab.tsx         # Chronological navigation event timeline
│   │   │   │   └── ReportsTab.tsx          # Evidentiary report preview & DOCX/PDF export
│   │   │   └── ui/              # Reusable UI primitives (Buttons, Badges, Modals, Cards)
│   │   └── lib/                 # API client utilities and state helpers
├── dashboard.py                  # Standalone Streamlit application
```

---

## 🎨 Next.js Dashboard Architecture (`frontend/`)

### 1. Technology Stack
* **Framework**: Next.js 14 (App Router) + React 18 + TypeScript.
* **Styling**: Tailwind CSS + Lucide React icons + Radix UI primitives.
* **State & Data Fetching**: SWR / React query hooks polling FastAPI on port 8000.

### 2. Multi-View Forensic Tabs

#### 📊 Overview Tab (`OverviewTab.tsx`)
* **Case Metadata**: Target URL, Task ID, Investigation date, crawl duration.
* **High-Level Verdicts**: Activity classification badge (*Illegal Betting & Casino Detected*), confidence score meter.
* **Infrastructure Card**: SSL SHA-256 certificate fingerprint, IP address, server ASN, hosting country.
* **Corporate & License Card**: Claimed regulatory jurisdiction (Curaçao, Malta, etc.) and operating entity name.

#### 💳 Transactions & Banking Tab (`TransactionsTab.tsx`)
* Lists all extracted UPI Virtual Payment Addresses (VPAs), Indian bank accounts (IFSC + Beneficiary), and cryptocurrency wallet addresses.
* Includes one-click **Copy to Clipboard** and links to the specific video timestamp where the payment QR appeared on screen.

#### 🎬 Segment Explorer Tab (`SegmentExplorerTab.tsx`)
* Embedded HTML5 video player synchronized with frame thumbnails.
* Scrubbing through the timeline automatically scrolls to the corresponding OCR text block and identified UI state (e.g. *Login Modal*, *Casino Lobby*, *Deposit Drawer*).

#### 🎰 Betting & Casino Tab (`BettingTab.tsx`)
* Highlights identified sports betting exchanges (Cricket IPL, Football) and live dealer casino tables (Teen Patti, Andar Bahar, Roulette).
* Displays detected third-party game providers (*Evolution Gaming*, *Pragmatic Play*, *Ezugi*, *Spribe*).

#### 📑 Reports Tab (`ReportsTab.tsx`)
* Interactive in-browser report viewer.
* Buttons for direct download of the court-ready **Microsoft Word (`.docx`)** report and **PDF** dossier.
* Push evidence button to sync findings to central investigation databases.

#### 🔗 Similar Sites Tab (`SimilarityTab.tsx`)
* Queries `GET /api/tasks/{task_id}/similarity` powered by the `similarity_check` engine.
* Analyzes captured network traffic, DOM snapshots, and TLS certificates against all historical websites in PostgreSQL (`similarity` database).
* Computes dual-layer similarity scores:
  * **Operator Score**: Shared cryptocurrency wallets, UPI VPAs, Google Tag Manager IDs, cashier gateway hosts, and support contacts.
  * **Template Score**: Shared JavaScript bundles, API route schemas, CSS class-name vocabularies, and visual screenshot perceptual hashes (dHash).
* Renders tier classifications: `Mirror (same website?)`, `Likely same owner`, `Possible link`, and `Same software`.

#### 🛡️ Security Audit Tab (`SecurityTab.tsx`)
* Evaluates target platform's passive security posture, headers configuration, exposed API endpoints, and infrastructure leakages.

#### 📡 API Capture Tab (`ApiCaptureTab.tsx`)
* Dedicated network and cashier telemetry inspection console:
  * **Captured Endpoints Table**: Full directory of HTTP and WebSocket calls (`POST`, `GET`, `WS`) with status codes, action triggers, and timestamps.
  * **Payment & Cashier Highlights**: Extracts detected payment gateway aggregators (e.g., `api.dmfirst9api.com`, `apiweb.apiarbpay.com`), deposit recharge slabs (e.g., `₹500, ₹1000, ₹50,000`), and payee VPAs.
  * **Host Topology Mapping**: Categorizes origin hosts vs. third-party payment gateways vs. analytics beacons.
  * **1-Click Export**: Allows analysts to download all captured routes as court-ready CSV or structured JSON dossiers.

---

## 🖥️ Streamlit Analyst Application (`dashboard.py`)

A pure-Python interactive tool primarily used for manual inspection and local rapid prototyping:
* **Sidebar Controls**: Input target gaming URL, enter seed credentials, or upload an existing `.mp4`/`.webm` video.
* **Live Status**: Displays phase progress updates from the crawler engine.
* **Frame Gallery**: Browse sampled frames at 1 fps with OCR annotations.
* **One-Click Exports**: Trigger Word/PDF report compilation locally.

---

## 🚀 Running the Frontend Services

### Starting the Next.js Dashboard (Port 3000)
```bash
cd frontend
npm install   # (First run only)
npm run dev
# Dashboard accessible at: http://localhost:3000
```

### Starting the Streamlit Dashboard (Port 8501)
```bash
source venv/bin/activate
streamlit run dashboard.py --server.address 0.0.0.0 --server.port 8501
# Accessible at: http://localhost:8501
```

---

## 🛠️ How to Extend or Modify This Component
1. **Adding a New Field to the Dashboard**: Update the API response interface in `frontend/src/lib/api.ts` and bind the component inside the relevant tab in `frontend/src/components/tabs/`.
2. **Styling Invariant**: Maintain the cyber-forensic dark aesthetic (`slate-900`/`zinc-950` backgrounds with cyan/blue accents).
