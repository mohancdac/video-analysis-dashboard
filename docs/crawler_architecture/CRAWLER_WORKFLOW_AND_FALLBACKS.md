# 🚀 Autonomous Forensic Crawler Engine: Workflow & Comprehensive Fallback Architecture

## 📌 Executive Overview
The **Automated Forensic Crawler Engine** is an autonomous, self-healing, multi-phase stealth agent designed to investigate, navigate, authenticate, and harvest forensic evidence across **120+ online gambling, betting, and lottery platforms**.

It is engineered to seamlessly handle diverse web architectures including:
- **UI Frameworks**: Vue.js / Vant UI, React / Ant Design, Angular, Flutter Web, and custom Single Page Applications (SPAs).
- **Multilingual Environments**: English, Hindi (हिंदी), Chinese (中文), Vietnamese (Tiếng Việt), Russian (Русский), Portuguese (Português), and Spanish (Español).
- **Anti-Bot & PoW Defenses**: ALTCHA WebAssembly Proof-of-Work (PoW), Cloudflare Turnstile, GeeTest / Vant slider puzzles, alphanumeric graphic captchas, and WAF interstitials.

---

## 🏛️ High-Level Execution Pipeline

```mermaid
flowchart TD
    A["0. Initialization & Stealth Setup (WASM / Threading Flags)"] --> B["1. Navigation, Splash Bypass & Pre-Dismissal QR Hunt"]
    B --> C["2. Stage 1: Pre-Login Social & Public Intelligence"]
    C --> D["3. Phase 1: Multi-Tier Authentication & ALTCHA PoW Solver"]
    D --> E["4. Stage 2: Post-Login Member Socials & Legal Harvesting"]
    E --> F["5. Phase 2 & 3: Context & Affiliate Exploration"]
    F --> G["6. Phase 4: 4-Hub Multilingual Cashier & Payment Extraction"]
    G --> H["7. Forensic Aggregation & Evidence Reporting (DOCX/PDF/JSON)"]
```

---

## 🔍 Detailed Module-by-Module Fallback Architecture

### 1. 🛡️ Stealth Orchestration & WASM Runtime Optimization (`crawler_engine/runner.py`)
Responsible for browser lifecycle, viewport management, full-session video recording, and real-time network payload inspection.

* **Anti-Bot Stealth**: Disables `navigator.webdriver`, masks Chromium automation flags (`--disable-blink-features=AutomationControlled`), and randomizes user interactions.
* **WebAssembly & Multi-Threading Optimization**:
  - Headless Chromium by default aggressively throttles background timers and WebWorkers.
  - **Fallback Flags**: Configured with `--enable-features=SharedArrayBuffer,WebAssemblyTiering`, `--disable-background-timer-throttling`, `--disable-backgrounding-occluded-windows`, and `--disable-renderer-backgrounding` so WebAssembly workers (such as ALTCHA PoW engines) execute at native multi-core CPU speed.
* **Payment API Interception**: Global asynchronous `response` listener inspects JSON payloads across all network traffic for merchant parameters:
  - Intercepts keys: `vpa`, `upi`, `order`, `amount`, `merchant`, `qrcode`, `pay_url`, `url`, `qr`, `trc20`, `usdt`, `ifsc`, `account`.
* **Multi-Tab / Gateway Observer**:
  - **Fallback Mechanism**: When a payment gateway opens in a **new tab or popup window** (`context.on("page")`), the crawler binds the stealth layer and response interceptors to the new tab and brings it to the front (`bring_to_front()`) without losing the parent session.

---

### 2. ⚡ ALTCHA WebAssembly & Proof-of-Work (PoW) Solver Architecture (`crawler_engine/solvers.py`)
Protects against modern Proof-of-Work verification gates (deployed on platforms like Puntit, etc.).

```text
┌────────────────────────────────────────────────────────────────────────┐
│                   ALTCHA PoW DUAL-ENGINE SOLVER                        │
├────────────────────────────────────────────────────────────────────────┤
│ 1. Zero-Overhead Fast DOM Check (< 5ms on standard pages)              │
│ 2. Native WebWorker / Shadow-DOM Activation & State Synchronization    │
│ 3. Asynchronous Poll for Client Completion (state === 'verified')     │
│ 4. Fast Python Fallback Engine: Solves SHA-256 PoW in ~0.10s          │
│ 5. Base64 JSON Payload Construction & DOM / Event Injection           │
│ 6. Post-Submit Error Interception & Automatic Re-Challenge Loop        │
└────────────────────────────────────────────────────────────────────────┘
```

#### How ALTCHA Proof-of-Work Works:
1. The platform issues a challenge JSON from `/api/altcha`:
   ```json
   {
     "algorithm": "SHA-256",
     "challenge": "e8d64188f6a455a004b901ddb84b55e88862cfbb05e1974de05ee90cb944eb95",
     "maxnumber": 2000000,
     "salt": "a4d3cfecbfa966394db4380ec5",
     "signature": "..."
   }
   ```
2. The client must find an integer `number` in range `0..maxnumber` such that `SHA256(salt + str(number)) == challenge`.
3. The solution payload is Base64-encoded and submitted inside `<input type="hidden" name="altcha" value="...">`.
4. **The Headless Failure Mode**: If headless Chromium throttles WebWorkers, or if form submission occurs before the worker finishes, the server returns rejection code `ls_014` (`"Something went wrong please try again"`).

#### Our 3-Layer Solution:
1. **Browser Runtime Unthrottling**: Multi-threading and shared array buffers are enabled during launch.
2. **Hybrid Python Fallback Solver (`wait_and_solve_altcha`)**:
   - If the browser worker is delayed beyond 3s, Python extracts the challenge (`salt`, `challenge`, `maxnumber`, `signature`) and solves the SHA-256 hash search directly in Python C-bindings in **~0.10s**.
   - Injects the Base64 token into `input[name="altcha"]`, sets `altcha-widget` state to `verified`, and dispatches `input`, `change`, and custom reactive events.
3. **Pre-Submit Synchronization & Self-Healing Re-Try**:
   - `crawler_engine/auth.py` synchronizes before clicking submit to guarantee the token is populated.
   - If an `ls_014` or `"Something went wrong"` toast appears, it re-fetches a fresh challenge, re-solves, and re-submits automatically.

---

### 3. 🧩 Interstitial, Captcha & Dialog Solvers (`crawler_engine/solvers.py`)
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
  - **Modern Tailwind High-Z Fallback**: Inspects fixed high-z containers lacking ARIA dialog roles (`[class*="z-[999]"]`, `[class*="z-[5000]"]`, `div.fixed.inset-0:not([class*="pointer-events-none"])`). Targets modern negative-margin offset buttons (`.absolute.-top-6.right-4`, `button[class*="-top-"]`) and unlabeled rounded icon buttons (`button.rounded-full.bg-black`, `div.fixed.inset-0 button`).
  - **Pre-Dismissal Intelligence Capture**: Inspects high-z containers with `apk_hunter.py` for APK download buttons and promo QR codes before executing dismissal.

---

### 4. 🌐 Dual-Stage Social & Support Channel Harvester (`crawler_engine/social_harvester.py`)
Extracts operator identity and communication channels across two distinct visibility phases:

1. **Stage 1 (Pre-Login / Public)**:
   - Scans landing pages and footers for public channels: Telegram (`t.me`, `@channel`), WhatsApp (`wa.me`, `+91`), Instagram, YouTube, Facebook, Twitter/X, LiveChat widgets, and App APK downloads.
2. **Stage 2 (Post-Login / Authenticated Member)**:
   - Traverses user profile, wallet, and support drawers to uncover **private VIP support handles**, direct payment agent numbers, and internal CRM chat links invisible to the public.
3. **Forensic Deduplication & Evidence Mapping**:
   - Normalizes handles, strips tracking tags, and merges data into `forensic_store["social_intelligence"]` for automatic presentation in DOCX and PDF evidentiary reports.

---

### 5. 🔐 Phase 1: Multi-Tier Authentication Engine (`crawler_engine/auth.py`)
Handles login modals, dedicated pages, and registration redirects with a cascading fallback queue.

```text
┌────────────────────────────────────────────────────────────────────────┐
│                   MULTI-TIER AUTHENTICATION QUEUE                     │
├────────────────────────────────────────────────────────────────────────┤
│ 1. URL Auto-Correction (Redirect /register ➔ /login)                   │
│ 2. 3-Tier Mobile Queue ([10-digit] ➔ [91+10-digit] ➔ [+91+10-digit])   │
│ 3. Compound / Split Phone Input Sibling Resolver                       │
│ 4. Tab Switch Fallback (Phone Tab ➔ Account / Username / Email Tab)   │
│ 5. Safe Terms & Legal 18+ Checkbox Engine (with Mode-Switch Shield)    │
│ 6. ALTCHA Proof-of-Work Solver Synchronization                         │
│ 7. 2-Step Login Traversal (Next / Continue / Proceed Buttons)          │
│ 8. Non-Standard Trigger Discovery (h1..h3 headings & exact regex)     │
│ 9. Multi-Channel Submit Pipeline (CDP + Synthetic DOM + Bounding Box)  │
└────────────────────────────────────────────────────────────────────────┘
```

* **URL Auto-Correction**: Automatically converts `#/register` and `/register?invitationCode=...` into `#/login` endpoints.
* **Compound / Split Phone Input Sibling Resolver**:
  - **Fallback Mechanism**: Distinguishes between the country dial-code trigger box (`[ 🇮🇳 +91 ▾ ]`) and the actual subscriber input box (`input[placeholder*='Phone Number']`). Skips read-only prefix triggers and targets the adjacent sibling input.
* **Tab Switch Fallback**:
  - If mobile login fails, automatically switches tabs to **Account / User ID / Member Code** and inputs alternative seed credentials.
* **Terms & Legal Checkbox Engine with Mode-Switch Shield**:
  - Automatically checks unchecked checkboxes for terms of service, privacy policies, and 18+ age confirmations via native event dispatches.
  - **Mode-Switch Protection**: Strictly excludes field-mode toggles (e.g. *"This is the account"*, *"This is the mobile phone"*) to prevent accidental flipping of form authentication modes.
* **Human Cadence Typing**:
  - Injects credentials character-by-character with 70–130ms randomized delays and dispatches native `input`, `change`, and `keydown` events.
* **Non-Standard Semantic Trigger Discovery (`h1`–`h3`, `div`)**:
  - Inspects headings (`h2:has-text('LOGIN')`, `h1..h3`) and styled container triggers when standard `<button>` or `<a>` elements are absent.
  - Runs a secondary regex scan (`re.compile(r"^\s*(login|log\s*in|sign\s*in)\s*$", re.IGNORECASE)`) to detect custom clickable components and clicks their coordinate bounding box.
* **Multi-Channel Submit Event Pipeline & Tab Pill Disambiguation**:
  - Selectors filter out navigational pills (e.g. `"Password Login"` or `"Code login"`).
  - Submissions fire across 3 synchronized channels: Playwright CDP force click (`click(force=True)`), synthetic DOM event dispatch (`pointerdown` → `mousedown` → `pointerup` → `mouseup` → `click`), and direct bounding-box mouse clicks (`page.mouse.click(x, y)`).

---

### 6. 📱 Pre-Dismissal Promo QR & APK Intelligence (`crawler_engine/apk_hunter.py`, `crawler_engine/legal_harvester.py`)

* **Pre-Dismissal Promo QR Scanner**:
  - Promotional dialogs often display VIP Telegram QRs or Crypto deposit addresses that disappear once closed.
  - **Fallback Mechanism**: Inspects modal images, canvas elements, and background styles with `pyzbar` / OpenCV before dismissing any popup, capturing evidence immediately.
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

### 7. 💳 Phase 4: 4-Hub Cashier & Financial Execution (`crawler_engine/cashier.py`)
Navigates complex white-label cashiers and extracts banking details, UPI IDs, and QR codes.

```text
┌────────────────────────────────────────────────────────────────────────┐
│                        4-HUB CASHIER NAVIGATOR                         │
├────────────────────────────────────────────────────────────────────────┤
│ Hub 1: Direct On-Screen Deposit Triggers (Buttons & Styled Containers) │
│  └── Fallback ➔ Hub 2: Bottom Navigation Bar (Wallet / Account / Mine) │
│       └── Fallback ➔ Hub 3: Side Drawer / Hamburger Menu (Banking/Cashier)│
│            └── Fallback ➔ Hub 4: Direct SPA Route Injection (#/wallet/recharge)│
└────────────────────────────────────────────────────────────────────────┘
```

#### 🔄 4-Level Self-Healing Form Engine:
1. **Level 1 — Pre-Submit Form Audit**:
   - Sweeps for unselected payment channel radio buttons (`UPI-QR`, `PAYTM`, `IMPS`, `NetBanking`) and forces the selection of the primary channel.
   - Clears disabled chips and types standard deposit values (`₹100`, `₹500`) directly into custom amount fields.
2. **Level 2 — Post-Submit Error Reader**:
   - Detects on-screen error banners (`"Please enter full name"`, `"Enter 10-digit mobile"`).
   - Auto-fills required placeholder fields with compliant synthetic credentials and re-triggers submission.
3. **Level 3 — Stuck Detection & Alternative Sweep**:
   - If a channel fails to render a payment payload or QR code within 6s, switches systematically to alternative deposit channels.
4. **Level 4 — Friction Hurdle & Flow Resolvers**:
   - **Voucher & KYC Pickers**: Automatically selects deposit voucher chips and bypasses KYC selection modals (`resolve_deposit_voucher_and_wallet_picker`).
   - **Offline Channel Failover**: Intercepts disabled/offline channel alerts and switches to live backup rails (`handle_channel_failure_and_switch`).
   - **Order Cancellation Hurdles**: Automatically confirms cancellation dialogues when moving past unfulfilled previous orders (`resolve_order_cancellation_hurdle`).

---

### 8. 📊 Forensic Aggregation & Multi-Format Reporting (`engine/entity_extractor.py`, `engine/generate_docx_report.py`)

* **Forensic Data Store (`crawler_forensics.json`)**:
  - Stores all structured findings: SSL Certificate SHA-256 fingerprint, server IP/ASN geolocation, decoded UPI VPAs (`upi://pay?...`), bank account numbers, IFSC codes, UTR requirements, and screenshots.
* **Synchronized Reporting**:
  - Generates forensic **DOCX**, **PDF**, and **HTML** reports with standardized time formatting (`min + sec`), embedded QR codes, social intelligence tables, and evidentiary screenshots.

---

## 📋 Complete Fallback Quick-Reference Matrix

| Category | Challenge / Edge Case | Root Cause / Behavior | Automated Fallback Solution | Implementation File |
| :--- | :--- | :--- | :--- | :--- |
| **WASM / PoW** | ALTCHA PoW Challenge | WebWorker throttled in headless mode or premature submit | Multi-threaded Chromium launch flags + Native sync + Python SHA-256 Solver (<0.10s) | [`crawler_engine/solvers.py`](file:///home/satyam/gaming-app-analysis/video-analysis-dashboard/crawler_engine/solvers.py) |
| **Social Intelligence** | Socials Hidden Behind Login | Member-only VIP channels hidden on public landing page | Dual-Stage Harvester (Stage 1 Public + Stage 2 Post-Login member crawl) | [`crawler_engine/social_harvester.py`](file:///home/satyam/gaming-app-analysis/video-analysis-dashboard/crawler_engine/social_harvester.py) |
| **Popups & Evidence** | Promo Modals with QRs | Crypto / Telegram QRs vanish once modal is dismissed | Pre-Dismissal QR & Image Hunter captures evidence before dialog close | [`crawler_engine/apk_hunter.py`](file:///home/satyam/gaming-app-analysis/video-analysis-dashboard/crawler_engine/apk_hunter.py) |
| **Popups & Evidence** | Tailwind High-Z Overlays | Non-role dialog backdrop (`fixed inset-0 z-[999]`) blocks clicks | High-z inspection + negative-top `.absolute.-top-6.right-4` and `.rounded-full.bg-black` dismissal | [`crawler_engine/solvers.py`](file:///home/satyam/gaming-app-analysis/video-analysis-dashboard/crawler_engine/solvers.py) |
| **Authentication** | Checkbox Mode Flipping | Checking checkboxes accidentally flips "This is mobile" toggle | Mode-Switch Protection regex shields mode toggles while checking 18+ & TOS | [`crawler_engine/auth.py`](file:///home/satyam/gaming-app-analysis/video-analysis-dashboard/crawler_engine/auth.py) |
| **Authentication** | Mobile Format Incompatibility | Server expects 10-digit, 91+10-digit, or +91+10-digit | 3-Tier Non-Destructive Mobile Candidate Queue | [`crawler_engine/auth.py`](file:///home/satyam/gaming-app-analysis/video-analysis-dashboard/crawler_engine/auth.py) |
| **Authentication** | Heading / Non-Button Triggers | Login trigger rendered as `<h2>LOGIN</h2>` or styled `div` | Probes `h1..h3` headings + regex boundary scanner across all elements | [`crawler_engine/auth.py`](file:///home/satyam/gaming-app-analysis/video-analysis-dashboard/crawler_engine/auth.py) |
| **Authentication** | SPA Touch/Pointer Submit | Standard `btn.click()` ignored by Vue/React mobile touch listeners | Multi-channel firing (CDP force click + synthetic pointer/mouse events + bounding-box click) | [`crawler_engine/auth.py`](file:///home/satyam/gaming-app-analysis/video-analysis-dashboard/crawler_engine/auth.py) |
| **Captcha** | Slider Puzzle Verification | Drag-and-drop puzzle piece verification gate | OpenCV edge template matching (`cv2.matchTemplate`) + bezier mouse drag | [`crawler_engine/solvers.py`](file:///home/satyam/gaming-app-analysis/video-analysis-dashboard/crawler_engine/solvers.py) |
| **Captcha** | Cloudflare Turnstile | "Verify you are human" iframe challenge | Nested iframe traversal + bounding-box randomized bezier click trajectory | [`crawler_engine/solvers.py`](file:///home/satyam/gaming-app-analysis/video-analysis-dashboard/crawler_engine/solvers.py) |
| **Cashier / Deposit** | Payment Gateway Popup Tab | Gateway opens in new window/tab, losing session observer | Multi-Tab Observer binds stealth & network listener to `context.on("page")` | [`crawler_engine/runner.py`](file:///home/satyam/gaming-app-analysis/video-analysis-dashboard/crawler_engine/runner.py) |
| **Cashier / Deposit** | Hidden Deposit Button | Deposit button buried in sidebar or bottom navigation bar | 4-Hub Cascading Cashier Navigator (Direct ➔ Bottom Nav ➔ Side Drawer ➔ Route Injection) | [`crawler_engine/cashier.py`](file:///home/satyam/gaming-app-analysis/video-analysis-dashboard/crawler_engine/cashier.py) |
| **Cashier / Deposit** | Form Validation Blockers | Missing full name, email, or unselected deposit channel chip | 3-Level Self-Healing Form Engine (Pre-audit ➔ Error reader ➔ Stuck alternative sweep) | [`crawler_engine/cashier.py`](file:///home/satyam/gaming-app-analysis/video-analysis-dashboard/crawler_engine/cashier.py) |
| **Cashier / Deposit** | KYC / Voucher / Cancellation | Modal hurdles block entry to live deposit QR payment channel | Level 4 Hurdle Resolvers (Voucher picker ➔ Channel failover ➔ Order cancellation) | [`crawler_engine/cashier.py`](file:///home/satyam/gaming-app-analysis/video-analysis-dashboard/crawler_engine/cashier.py) |

