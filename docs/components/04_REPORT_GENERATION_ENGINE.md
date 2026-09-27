# 📑 Component Guide: Evidence Report Generation Engine

## 📌 Component Overview
The **Report Generation Engine** transforms raw forensic outputs, extracted video frames, and structured entity intelligence into court-ready, legally admissible investigative reports.

It supports 3 export formats:
1. **Microsoft Word (`.docx`)** via `python-docx` (`engine/generate_docx_report.py`) — The primary official evidence dossier.
2. **Adobe PDF (`.pdf`)** via ReportLab / WeasyPrint (`engine/generate_evidence_report.py`) — Static archival format.
3. **Interactive HTML (`.html`)** (`engine/generate_html_report.py`) — Standalone responsive browser viewer.

---

## 📂 File Structure & Responsibilities

```text
engine/
├── generate_docx_report.py      # Primary DOCX generator: CDAC header, structured tables, annotated proof frames
├── generate_evidence_report.py  # High-resolution PDF report builder
├── generate_html_report.py      # Standalone interactive HTML report builder
└── assets/                      # Emblems, CDAC logos, watermarks, and evidentiary templates
```

---

## 🏛️ Report Anatomy & Section Structure (`generate_docx_report.py`)

The generated Word document is structured strictly according to legal cyber-forensics standards:

```text
┌────────────────────────────────────────────────────────────────────────┐
│                        EVIDENCE DOSSIER ANATOMY                        │
├────────────────────────────────────────────────────────────────────────┤
│ 1. Header & Title Block (CDAC Forensic Unit Emblem + Confidentiality)  │
│ 2. Investigation Case Summary (Target URL, Investigation Date, Analyst)│
│ 3. Cryptographic Proof (SSL SHA-256 Fingerprint, IP Geolocation, ASN)  │
│ 4. Executive Finding & Activity Categorization (Sportsbook, Casino)   │
│ 5. Operator Identity & Social Intelligence (Telegram, WhatsApp, etc.) │
│ 6. Primary Banking & Payment Rails (UPI VPAs, Bank Accounts, Crypto)  │
│ 7. Visual Evidentiary Proof Frames (Annotated Screenshots + Timestamps)│
│ 8. Mobile Application (APK) Technical Intelligence                   │
│ 9. Verification & Chain of Custody Signature Block                     │
└────────────────────────────────────────────────────────────────────────┘
```

---

## 📐 Evidentiary Formatting Invariants & Standards

### 1. Standardized Timing Format (`X mins Y secs`)
* All video timestamps must be human-readable and formatted in exact minutes and seconds (e.g. `01 mins 24 secs` or `00 mins 45 secs`).
* Avoid raw seconds (`84s`) or ambiguous decimal times in report tables.

### 2. High-Resolution Visual Evidence Embeds
* Each critical finding (e.g. dynamic UPI QR code rendered on screen, live casino table with Evolution Gaming watermark) is embedded as a 300 DPI high-resolution proof frame.
* Below each image, an evidentiary caption lists:
  - **Frame Timestamp**: When the event occurred in the recorded video session.
  - **Identified Entities**: Extracted VPA, Beneficiary Name, or Wallet Address.
  - **Detection Method**: e.g., `Decoded via pyzbar Dual-Engine QR Scanner`.

### 3. Evidentiary Financial Tables
Financial findings are arranged in clean tables:
* **UPI Table**: `Merchant Name`, `VPA / UPI ID`, `Timestamp`, `Associated Bank`.
* **Bank Table**: `Bank Name`, `Account Number`, `IFSC Code`, `Beneficiary Name`.
* **Cryptocurrency Table**: `Network / Chain`, `Asset (USDT/BTC)`, `Wallet Address`.

### 4. Social & Operator Footprint Table
Merges Stage 1 (Pre-login) and Stage 2 (Post-login) social findings:
* `Channel / Platform` (Telegram, WhatsApp, Instagram, YouTube)
* `Account Handle / Direct URL`
* `Context / Visibility` (Public Landing vs. Post-Login VIP Support)

---

## 🚀 API Endpoint Integration
The report is dynamically generated and downloaded on demand via:
* `GET /analyses/{task_id}/export/docx` ➔ Returns `Forensic_Report_{Domain}_{TaskID}.docx`
* `GET /analyses/{task_id}/export/pdf` ➔ Returns `Forensic_Report_{Domain}_{TaskID}.pdf`
* `GET /analyses/{task_id}/export/html` ➔ Returns interactive HTML report

---

## 🛠️ How to Extend or Modify This Component
1. **Modifying Table Layouts**: Use `python-docx` table styling utilities in `engine/generate_docx_report.py`. Always ensure column widths add up to 100% of printable page width.
2. **Adding New Sections**: When adding a new finding category, insert it **before** the final Chain of Custody verification block.
