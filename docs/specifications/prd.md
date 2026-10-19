# Product Requirement Document (PRD)
## Video Evidence Promotion & Regulatory Tracking Platform

---

### 1. Purpose & Product Vision

The **Video Evidence Promotion & Regulatory Tracking Platform** is an enterprise-grade digital forensics system designed for law enforcement agencies, cyber crime units, and regulatory compliance auditors. 

It automates the discovery, navigation, video recording, computer vision analysis, LLM vision summarization, and legal documentation of illicit online betting platforms, illegal casino games, and underground payment gateways.

---

### 2. User Personas

| Persona | Primary Needs | Key Workflows |
| :--- | :--- | :--- |
| **Cyber Crime Investigator** | Rapidly collect audit-ready evidence of illegal gambling sites and mule bank accounts. | Submits target URLs, monitors automated crawl, reviews video segments, downloads `.docx`/`.pdf` evidence reports. |
| **Regulatory Auditor** | Verify platform compliance, corporate entities, jurisdiction licenses, and age disclaimers. | Inspects Legal Intelligence tables, checks Curaçao/Malta license numbers, reviews official contact channels. |
| **System Administrator** | Maintain crawler uptime, seed account credentials, and system scaling. | Manages `rules/seed_accounts.csv`, monitors FastAPI endpoints (`:8000`), inspects database persistence. |

---

### 3. Core Functional Requirements

#### 3.1 Autonomous Stealth Crawling & Session Recording
* **Anti-Bot Evasion**: Bypass Cloudflare, Akamai, and perimeter security using `playwright-stealth`.
* **Captcha & Splash Bypass**: Solve drag-and-drop slider puzzle captchas via OpenCV template matching (`solve_slider_puzzle()`).
* **Hierarchical Authentication**: Automatically look up seed credentials in `rules/seed_accounts.csv`, handle mobile/username tab switching, and trigger OTP user pauses when required.
* **Financial Gateway Navigation**: Force-click custom radio channel labels (`Channel DQ`, `Channel BQ`), populate deposit amount (`500`), and navigate to live UPI QR payment gateways.
* **Full-HD Video Recording**: Record high-definition screen capture (`.webm`) of the entire navigation session.

#### 3.2 Computer Vision & Coordinate-Aware OCR
* **Keyframe Sampling**: Extract keyframes using OpenCV at 1-second intervals.
* **Coordinate-Aware OCR**: Perform PyTesseract OCR to retrieve exact text bounding box coordinates `(x, y, w, h)`.
* **Bounding Box Annotations**: Draw color-coded bounding boxes around regulatory keywords (Financial 🟢, Gaming 🔵, Authentication 🟡, Legal 🟣, Payment 🔴).

#### 3.3 Multimodal LLM Vision Summarization
* **Payload Optimization**: Resize keyframes to a maximum dimension of `1024px` using PIL Lanczos resampling for token efficiency.
* **Vision Summaries**: Call Google Gemini Flash API (`gemini-2.5-flash` / `gemini-1.5-flash`) to generate concise, 2-3 sentence evidence descriptions per segment.

#### 3.4 Multi-Format Evidence Report Generation
* **Publication-Ready Exports**: Generate editable `.docx`, downloadable `.pdf`, and standalone interactive `.html` evidence packages.
* **Structured Data Tables**:
  * **Summary & Key Details Table**: Platform domain, target URL, crawl timestamp, primary category, evidence confidence score.
  * **Decoded QR Code & UPI Details Table**: Merchant VPA, UPI ID, preset amount, transaction intent URI (conditionally rendered when QR is present).
  * **Legal Intelligence Table**: Company entity, registration number, registered address, stated gambling license, official WhatsApp/Telegram support.
  * **Mobile APK Downloads Table**: Discovered `.apk` filenames, size in MB, MD5, and SHA256 cryptographic hashes.

#### 3.5 Interactive Analysis Search & Suggestion Engine
* **Suggested Quick Select Pills**: Displays quick click buttons for the top recent / high-confidence evidence cases (e.g. `kixo9.com`, `gameexch247.com`) for instant 1-click case switching.
* **Live Search & Filter Bar**: Real-time filtering across target domain names, task IDs, complaint numbers, or merchant VPAs.
* **Rich Status Formatting**: Enhances select options with domain labels, complaint IDs, and payment QR verification badges.

---

### 4. Non-Functional Requirements

* **Performance**: Complete the full end-to-end pipeline (crawl + video analysis + LLM summary + report generation) in under 3 minutes per site.
* **Reliability**: Self-healing navigation with up to 3 submit attempts and fallback channel selection.
* **Data Integrity**: Calculate MD5 and SHA-256 cryptographic hashes for recorded source videos to preserve chain-of-custody.
* **Architectural Compliance**: Strictly follow Clean Architecture (`domain/`, `use_cases/`, `infrastructure/`, `presentation/`).
