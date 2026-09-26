# 🚀 Autonomous Forensic Crawler Engine: Workflow & Comprehensive Fallback Architecture

## 📌 Executive Overview
The **Automated Forensic Crawler Engine** is an autonomous, self-healing, multi-phase stealth agent designed to investigate, navigate, authenticate, and harvest forensic evidence across **120+ online gambling, betting, and lottery platforms**.

It is engineered to seamlessly handle diverse web architectures including:
- **UI Frameworks**: Vue.js / Vant UI, React / Ant Design, Angular, Flutter Web, and custom Single Page Applications (SPAs).
- **Multilingual Environments**: English, Hindi (हिंदी), Chinese (中文), Vietnamese (Tiếng Việt), Russian (Русский), Portuguese (Português), and Spanish (Español).
- **Anti-Bot Defenses**: Cloudflare Turnstile, GeeTest / Vant slider puzzles, alphanumeric graphic captchas, and WAF interstitials.

---

## 🏛️ High-Level Execution Pipeline

```mermaid
flowchart TD
    A["0. Initialization & Stealth Setup"] --> B["1. Navigation & Splash Bypass"]
    B --> C["2. Phase 1: Multi-Tier Authentication"]
    C --> D["3. APK Hunt & Footer Legal Harvesting"]
    D --> E["4. Phase 2 & 3: Context & Affiliate Exploration"]
    E --> F["5. Phase 4: 4-Hub Multilingual Cashier & Payment Extraction"]
    F --> G["6. Forensic Aggregation & Evidence Reporting"]
```

---

## 🔍 Detailed Module-by-Module Fallback Architecture

### 1. 🛡️ Stealth Orchestration & Network Observer (`crawler_engine/runner.py`)
Responsible for browser lifecycle, viewport management, full-session video recording, and real-time network payload inspection.

* **Anti-Bot Stealth**: Disables `navigator.webdriver`, masks Chromium automation flags (`--disable-blink-features=AutomationControlled`), and randomizes user interactions.
* **Payment API Interception**: Global asynchronous `response` listener inspects JSON payloads across all network traffic for merchant parameters:
  - Intercepts keys: `vpa`, `upi`, `order`, `amount`, `merchant`, `qrcode`, `pay_url`, `url`, `qr`.
* **Multi-Tab / Gateway Observer**:
  - **Fallback Mechanism**: When a payment gateway opens in a **new tab or popup window** (`context.on("page")`), the crawler binds the stealth layer and response interceptors to the new tab and brings it to the front (`bring_to_front()`) without losing the parent session.

---

### 2. 🧩 Interstitial, Captcha & Dialog Solvers (`crawler_engine/solvers.py`)
Ensures that visual blockers, security challenges, and modals do not halt the crawl.

* **Cloudflare Turnstile Solver**:
  - Automatically identifies Cloudflare challenge iframes (`challenges.cloudflare.com`, `turnstile`) and *"Verify you are human"* verification boxes.
  - **Fallback Mechanism**: Traverses nested frames, calculates the bounding box of the checkbox element, and dispatches a human-like randomized bezier mouse trajectory to solve the challenge.
* **Drag-and-Drop Puzzle Slider Solver**:
  - Detects visual slider puzzle challenges (GeeTest, Vant UI).
  - **OpenCV Fallback**: Extracts background canvas and slider piece, applies edge template matching (`cv2.matchTemplate`), computes the exact pixel distance, and slides the handle with micro-delays.
* **Graphic Alphanumeric Captcha OCR**:
  - Captures the captcha canvas/image, performs LANCZOS grayscale enhancement, and parses text using Tesseract OCR with character whitelisting (`--psm 7`).
* **Modal & Dialog Dismissal**:
  - Automatically suppresses daily login rewards, announcements, VIP notices, and promotional popups.

---

### 3. 🔐 Phase 1: Multi-Tier Authentication Engine (`crawler_engine/auth.py`)
Handles login modals, dedicated pages, and registration redirects with a 4-tier cascading fallback queue.

```text
┌────────────────────────────────────────────────────────────────────────┐
│                   MULTI-TIER AUTHENTICATION QUEUE                     │
├────────────────────────────────────────────────────────────────────────┤
│ 1. URL Auto-Correction (Redirect /register ➔ /login)                   │
│ 2. 3-Tier Mobile Queue ([10-digit] ➔ [91+10-digit] ➔ [+91+10-digit])   │
│ 3. Compound / Split Phone Input Sibling Resolver                       │
│ 4. Tab Switch Fallback (Phone Tab ➔ Account / Username / Email Tab)   │
│ 5. Auto-Checking Terms, Privacy & Legal 18+ Checkboxes                 │
│ 6. 2-Step Login Traversal (Next / Continue / Proceed Buttons)          │
└────────────────────────────────────────────────────────────────────────┘
```

* **URL Auto-Correction**: Automatically converts `#/register` and `/register?invitationCode=...` into `#/login` endpoints.
* **Compound / Split Phone Input Sibling Resolver**:
  - **Fallback Mechanism**: Distinguishes between the country dial-code trigger box (`[ 🇮🇳 +91 ▾ ]`) and the actual subscriber input box (`input[placeholder*='Phone Number']`). Skips read-only prefix triggers and targets the adjacent sibling input.
* **Tab Switch Fallback**:
  - If mobile login fails, automatically switches tabs to **Account / User ID / Member Code** and inputs alternative seed credentials.
* **Terms & Legal Checkbox Engine**:
  - Automatically checks unchecked checkboxes for terms of service, privacy policies, and 18+ age confirmations via native event dispatches.
  - **Mode-Switch Protection**: Strictly excludes field-mode toggles (e.g. *"This is the account"*, *"This is the mobile phone"*) to prevent accidental flipping of form authentication modes.
* **Form-Level Mode Toggle Handler**:
  - Dynamically activates the corresponding mode toggle (`"This is the mobile phone number"` vs `"This is the account"`) based on active candidate tier.
* **Nickname / Custom ID Fallback**:
  - Extends `alt_candidates` to include platform nicknames/custom handles from seed accounts when standard mobile and account IDs are exhausted.
* **Human Cadence Typing**:
  - Injects credentials character-by-character with 70–130ms randomized delays and dispatches native `input`, `change`, and `keydown` events.
* **Multi-Channel Submit Event Pipeline & Tab Pill Disambiguation**:
  - **The Problem**: Modern mobile SPAs (Vue 3, Vant, React) listen to touch/pointer events rather than simple JavaScript `btn.click()`. Also, navigational pills (like `"Password Login"` or `"Code login"`) share the text `"Login"` and can intercept submit selectors.
  - **The Solution**: 
    1. Selectors filter out navigational pills and tabs.
    2. Submissions fire across 3 synchronized channels: Playwright CDP force click (`click(force=True)`), synthetic DOM event dispatch (`pointerdown` → `mousedown` → `pointerup` → `mouseup` → `click`), and direct bounding-box mouse clicks (`page.mouse.click(x, y)`).


---

### 4. 📱 APK Intelligence & Legal Harvesting (`crawler_engine/apk_hunter.py`, `crawler_engine/legal_harvester.py`)

* **APK Hunter**:
  - Scans for downloadable `.apk` links, modal triggers, and direct download buttons.
  - Intercepts download streams to extract package names, version codes, and file hashes.
* **Footer Journey & Legal Disclosures**:
  - Executes a smooth scroll journey to trigger dynamic footer rendering.
  - Scrapes Terms of Service, Privacy Policy, and "About Us" links.
  - Extracts registered company entities, registered business addresses, and offshore gambling licenses (Curaçao, MGA Malta, Isle of Man, Costa Rica).
* **WAF & CDN Sanitization**:
  - **Fallback Mechanism**: Blacklists Cloudflare Ray IDs, challenge URLs, and CDN notices so legal disclosures are never contaminated by infrastructure text.

---

### 5. 💳 Phase 4: 4-Hub Cashier & Financial Execution (`crawler_engine/cashier.py`)
Navigates complex white-label cashiers and extracts banking details, UPI IDs, and QR codes.

```text
┌────────────────────────────────────────────────────────────────────────┐
│                        4-HUB CASHIER NAVIGATOR                         │
├────────────────────────────────────────────────────────────────────────┤
│ Hub 1: Direct On-Screen Deposit Triggers (Multilingual buttons/banners)│
│  └── Fallback ➔ Hub 2: Bottom Navigation Bar (Wallet / Account / Mine) │
│       └── Fallback ➔ Hub 3: Side Drawer / Hamburger Menu (Banking/Cashier)│
│            └── Fallback ➔ Hub 4: Direct SPA Route Injection (#/wallet/recharge)│
└────────────────────────────────────────────────────────────────────────┘
```

#### 🔄 3-Level Self-Healing Form Engine:
1. **Level 1 — Pre-Submit Form Audit**:
   - Sweeps for unselected payment channel radio buttons (`UPI-QR`, `PAYTM`, `IMPS`, `NetBanking`) and forces the selection of the primary channel.
   - Clears disabled chips and types standard deposit values (`₹100`, `₹500`) directly into custom amount fields.
2. **Level 2 — Post-Submit Error Reader**:
   - Detects on-screen error banners (`"Please enter full name"`, `"Enter 10-digit mobile"`).
   - Auto-fills required placeholder fields with compliant synthetic credentials and re-triggers submission.
3. **Level 3 — Stuck Detection & Alternative Sweep**:
   - If a channel fails to render a payment payload or QR code, switches to alternative deposit channels.

---

### 6. 📊 Forensic Aggregation & Multi-Format Reporting (`engine/entity_extractor.py`, `engine/generate_docx_report.py`)

* **Forensic Data Store (`crawler_forensics.json`)**:
  - Stores all structured findings: SSL Certificate SHA-256 fingerprint, server IP/ASN geolocation, decoded UPI VPAs (`upi://pay?...`), bank account numbers, IFSC codes, UTR requirements, and screenshots.
* **Synchronized Reporting**:
  - Generates forensic **DOCX**, **PDF**, and **HTML** reports with standardized time formatting (`min + sec`), embedded QR codes, and evidentiary tables.
