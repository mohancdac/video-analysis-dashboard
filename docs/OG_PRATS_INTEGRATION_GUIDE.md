# Video Intelligence & Web Investigator — OG-PRATS Integration Architecture
**End-to-End Operational Specification, API Contracts & Diagnostic Report**  
*C-DAC Cyber Incident Investigation Infrastructure*

---

## Document Metadata

| Parameter | Configuration Value | Environment Context |
| :--- | :--- | :--- |
| **System Role** | Autonomous Web Investigator & Video Intelligence Engine | Production Forensic Worker |
| **Central CMS Platform** | OG-PRATS (C-DAC Cyber Incident Management) | Central Dispatcher & Database |
| **Central Server IP** | `http://10.244.0.148:8000` | Internal C-DAC Subnet |
| **Processing Node IP** | `http://10.244.1.33:8000` (API) / `:8501` (Dashboard) | Local Investigator Station |
| **Default Evidence Artifact** | `evidence_report.docx` (DOCX format mandatory) | Attached via `multipart/form-data` |
| **Verification Proof Case** | Complaint #153-2026 (Target: `croreplay.com`) | Crawl complete; Report ready |

---

## 1. Executive Summary & Purpose

This document provides the definitive architectural specification and technical walkthrough for the automated integration between the **Central C-DAC Incident Management Platform (OG-PRATS)** and the specialized **Video Analysis & Autonomous Web Investigator engine**.

The objective of this integration is **zero-touch evidence collection**:
1. An officer enters a cyber fraud complaint containing suspicious betting, gaming, or phishing URLs in OG-PRATS.
2. OG-PRATS automatically dispatches an HTTP REST call to our processing node.
3. Our autonomous crawler launches a stealth headless Chromium browser, records screen interactions, bypasses cloaked landing pages/splashes, extracts frames, detects UPI banking QR codes, identifies illegal betting games, and synthesizes an LLM forensic verdict.
4. The system compiles a court-ready forensic Word document (`evidence_report.docx`) with embedded high-resolution screenshots.
5. The report is dispatched back to OG-PRATS via an automated `multipart/form-data` callback and linked directly to the work item.

> [!NOTE]
> **Key Milestone**: Inbound triggering was verified on live Complaint **#153-2026** (`croreplay.com`). Our engine accepted the request, recorded the session video (`93_unknown_domain.webm`), produced the full AI verdict, and generated `evidence_report.docx` without error.

---

## 2. Network Topology & Interaction Flow

The integration operates as an asynchronous, event-driven REST architecture across the internal C-DAC LAN:

```mermaid
sequenceDiagram
    autonumber
    participant OG as Central OG-PRATS (10.244.0.148:8000)
    participant API as Video Analysis FastAPI (10.244.1.33:8000)
    participant Crawler as Playwright Autonomous Crawler
    participant AI as Multimodal AI Engine (OCR + Vision + LLM)
    participant Docx as Forensic Report Compiler
    
    OG->>API: POST /api/v1/investigate (JSON: Complaint #153-2026, Targets)
    API-->>OG: HTTP 200 Accepted (Task Enqueued)
    API->>Crawler: Launch Chromium Session (Target: croreplay.com)
    Crawler->>Crawler: Bypass 5s Splash Cloak & Record .webm Video
    Crawler->>AI: Send Video for Multimodal Extraction
    AI->>AI: Detect UPI QRs, Account Numbers, Betting Segments & Verdict
    AI->>Docx: Compile evidence_report.docx (Embedded Proof Images)
    Docx->>OG: POST /api/v1/ingestion/web-investigator/callback (multipart/form-data)
```

| Phase | Initiator | Target Endpoint | Payload Format | Description |
| :--- | :--- | :--- | :--- | :--- |
| **1. Ingestion** | OG-PRATS (`10.244.0.148`) | `POST http://10.244.1.33:8000/api/v1/investigate` | `application/json` | Dispatches target URLs under a Complaint ID. |
| **2. Execution** | Worker Node (`10.244.1.33`) | Playwright + FastWhisper + Qwen2-VL / Llama | Local Pipeline | Headless crawl, video capture, splash bypass, OCR & AI verdict. |
| **3. Artifact Gen** | Worker Node (`10.244.1.33`) | `python-docx` (`outputs/<task_id>/`) | `.docx` File | Generates `evidence_report.docx` with embedded proof screenshots. |
| **4. Callback** | Worker Node (`10.244.1.33`) | `POST http://10.244.0.148:8000/api/v1/ingestion/web-investigator/callback` | `multipart/form-data` | Uploads `evidence_report.docx` with complaint number and target channel. |

---

## 3. Complete API Specifications

### 3.1 Inbound Ingestion Request
* **Endpoint**: `POST http://10.244.1.33:8000/api/v1/investigate`
* **Content-Type**: `application/json`

#### Recommended Batch Payload:
```json
{
  "complaint_number": "153-2026",
  "job_id": "web-investigate-2b1ceae7-2f5f-4f44-a2e3-fc70ec03fa65",
  "targets": [
    {
      "target_id": "tgt_001_croreplay",
      "url": "https://croreplay.com"
    }
  ],
  "duration": 60,
  "callback_url": "http://10.244.0.148:8000/api/v1/ingestion/web-investigator/callback"
}
```

#### Expected Immediate Response (HTTP 200 OK):
```json
{
  "status": "accepted",
  "complaint_number": "153-2026",
  "job_id": "web-investigate-2b1ceae7-2f5f-4f44-a2e3-fc70ec03fa65",
  "total_targets": 1,
  "execution_mode": "sequential",
  "message": "Sequential investigation started for 1 target(s). Callbacks will be dispatched individually to OG-PRATS."
}
```

---

### 3.2 Outbound Callback Dispatch
* **Endpoint**: `POST http://10.244.0.148:8000/api/v1/ingestion/web-investigator/callback`
* **Content-Type**: `multipart/form-data`
* **Cadence**: 1 callback per target URL immediately upon target completion.

#### Form Data Fields:
| Field Name | Type | Requirement | Description |
| :--- | :--- | :--- | :--- |
| `complaint_number` | `string` | **Required** | The complaint identifier (e.g. `'153'` or `'153-2026'`). |
| `channel` | `string` | **Required** | The target URL analyzed (`https://croreplay.com`). Alias `'url'` also sent. |
| `status` | `string` | **Required** | `'completed'` or `'failed'` (case-insensitive). |
| `job_id` | `string` | Optional | Echoed back from original job for exact tracking. |
| `target_id` | `string` | Optional | Echoed back from original target for 1-to-1 work item resolution. |
| `file` | `binary` | **Required if status=completed** | **`evidence_report.docx`** (`application/vnd.openxmlformats-officedocument.wordprocessingml.document`). |
| `error` | `string` | Required if status=failed | Detailed failure message if crawl or analysis encountered an error. |

---

## 4. Autonomous Investigation & Engine Capabilities

1. **Playwright HD Screen Recording**: Launches an isolated Chromium session that navigates the target, scrolls through pages, and captures all DOM events as high-resolution video.
2. **Splash Screen Cloak Bypass**: Detects 5-second landing page cloaks and auto-clicks gateway triggers (*"Enter"*, *"Official Website"*, *"Play Now"*, *"Continue"*, *"Agree 18+"*).
3. **Multimodal OCR & Frame Extraction**: Scans keyframes for bank account numbers, IFSC codes, UPI handles, and known gambling titles.
4. **UPI QR & Cryptocurrency Attribution**: Automatically locates QR codes on screen, decodes the payment payload, and captures cryptocurrency deposit addresses.
5. **AI Summarization**: Synthesizes findings into a standardized executive forensic verdict.
6. **Word Report (.docx) Compiler**: Injects case metadata, executive verdict, timestamped segment log, and embedded 3.5" proof images into a single editable `.docx` file.

---

## 5. Streamlit Command Center: OG-PRATS Monitor

The dashboard (`http://10.244.1.33:8501`) features three dedicated operational modes in the left sidebar:

1. **🌐 Launch Autonomous Agent**: Ad-hoc crawler with real-time browser preview and progress steps.
2. **📂 Manual Evidence Upload**: Ingest offline MP4/WEBM/WAV evidence files for retroactive analysis.
3. **📡 OG-PRATS Web Investigator Monitor**: Dedicated control room for central C-DAC integration:
   * **Live KPI Counters**: Complaints Ingested, Targets Tracked, Active Ingestions, DOCX Callbacks Sent.
   * **Ingested Complaints Ledger**: Organized by Complaint Number with **`🔍 View Evidence`** and direct **`📝 DOCX`** download buttons.
   * **Outbound Callback Dispatch Ledger**: Real-time log showing exact HTTP status badges, file attachments, and server response previews.
   * **1-Click `🔄 Dispatch` Button**: Allows instant manual re-transmission of the forensic report to OG-PRATS without re-crawling.
   * **Test Simulator Sandbox**: Allows manual mock injection of OG-PRATS JSON payloads to test the entire pipeline locally.

---

## 6. Diagnostic Root Cause Analysis (HTTP 500 on Central Server)

### Summary of Status
* **Video Analysis Node (Our Side)**: **100% OPERATIONAL & VERIFIED** ✅
  * Complaint `#153-2026` was ingested, crawled, and analyzed.
  * Forensic report `evidence_report.docx` was compiled successfully.
* **Central OG-PRATS Node (10.244.0.148)**: **HTTP 500 INTERNAL SERVER ERROR** ❌
  * When our server POSTs the callback, OG-PRATS responds:
  ```json
  HTTP/1.1 500 Internal Server Error
  {
    "success": false,
    "message": "An internal error occurred.",
    "error": { "code": "INTERNAL_ERROR" },
    "request_id": "01f7b652-ccfc-4555-9c4b-5996e3444b9a"
  }
  ```

### Comparative Probe Results on `10.244.0.148:8000`:
| Endpoint Tested | Input Condition | Response Code | Diagnosis |
| :--- | :--- | :--- | :--- |
| `/api/v1/ingestion/telegram/callback` | Dummy Complaint `'test'` | `HTTP 404 Not Found` | Clean input validation (`"No complaint matches test"`). Working correctly. |
| `/api/v1/ingestion/web-investigator/callback` | Empty body (`{}`) | `HTTP 422 Validation Error` | FastAPI schema parser is functional (`"Field required: body.status"`). |
| `/api/v1/ingestion/web-investigator/callback` | `status: 'completed'`, `complaint_number: '153-2026'`, `file: evidence_report.docx` | `HTTP 500 Internal Error` | Python function `web_investigator_callback` crashes with an unhandled exception before file ingestion. |
| `/api/v1/ingestion/web-investigator/callback` | `status: 'failed'`, `error: 'test'` | `HTTP 500 Internal Error` | Crashes even without binary file, confirming the exception is inside the route handler logic. |

---

## 7. Action Items & Resolution Steps

1. **For OG-PRATS Backend Team**:
   * Inspect the server console/traceback on `10.244.0.148:8000` for **`request_id: 01f7b652-ccfc-4555-9c4b-5996e3444b9a`**.
   * The Python traceback will pinpoint the exact line in `web_investigator_callback` (typically an unhandled database query, missing table column, or directory permission issue when storing files).
2. **For Video Analysis Node Operator**:
   * Once the OG-PRATS backend developer applies the fix, open the Streamlit dashboard (`http://10.244.1.33:8501`).
   * Navigate to **OG-PRATS Web Investigator Monitor** and click **`🔄 Dispatch`** next to Complaint `#153-2026`.
   * The report will deliver immediately, updating the delivery ledger to **`✅ 200 OK`**.
