# 🕷️ Component Guide: Crawler Engine (`crawler_engine/`)

## 📌 Component Overview
The **Crawler Engine** is an autonomous, self-healing Playwright-based crawler built specifically for navigating, bypassing anti-bot shields, authenticating, and harvesting financial/social evidence across **120+ online gaming, betting, and lottery platforms**.

Unlike standard web scrapers, it is engineered for:
1. **Dynamic Single Page Applications (SPAs)**: Vue.js, Vant UI, React, Ant Design, Angular, Flutter Web.
2. **Stealth & Evasion**: Headless Chromium flag cloaking, WebAssembly unthrottling, randomized human interaction cadences.
3. **Forensic Recording**: Full 1080p browser session video recording and network response JSON sniffing for court evidence.

---

## 📂 File Structure & Responsibilities

```text
crawler_engine/
├── __init__.py           # Unified exports for all crawler phases and helpers
├── runner.py             # Orchestrates browser lifecycle, network sniffers, and pipeline phases
├── auth.py               # Phase 1: Multi-tier authentication, tab switching, and mode shields
├── solvers.py            # Security solvers: ALTCHA PoW, OpenCV slider, Turnstile, Captcha OCR
├── social_harvester.py   # Dual-Stage (Pre-Login + Post-Login) social footprint extraction
├── apk_hunter.py         # Pre-dismissal promo QR scanner & APK download stream hunter
├── legal_harvester.py    # Footer journey, regulatory license scraping & entity extraction
├── cashier.py            # Phase 4: 4-Hub cashier navigator & 4-level self-healing deposit form
├── credentials.py        # Seed account loader, URL normalizer & credential resolver
└── collector/            # Passive browser session recorder for cross-site similarity analysis
```

---

## ⚙️ Core Architecture & Execution Lifecycle

```mermaid
sequenceDiagram
    autonumber
    actor Runner as runner.py
    participant Browser as Chromium (Playwright)
    participant Solver as solvers.py
    participant Auth as auth.py
    participant Harvester as social_harvester.py
    participant Cashier as cashier.py

    Runner->>Browser: Launch Chromium (Stealth + WASM Tiering Flags)
    Runner->>Browser: Attach Network Response Listener (UPI/QR Sniffer)
    Runner->>Browser: Navigate to Target URL (Normalize /register -> /login)
    Runner->>Solver: Bypass Splash & Solve Cloudflare Turnstile
    Runner->>Harvester: Stage 1: Pre-Login Social & Promo Scan
    Runner->>Auth: Phase 1: Multi-Tier Authentication
    Auth->>Solver: Synchronize & Solve ALTCHA PoW / Captchas
    Auth->>Browser: Human-cadence credential typing & 3-channel submit
    Runner->>Harvester: Stage 2: Post-Login Member Socials & Support Scan
    Runner->>Cashier: Phase 4: 4-Hub Cashier & Deposit Traversal
    Cashier->>Browser: Audit Form, Select UPI/Crypto Channel, Trigger Payment QR
    Runner->>Runner: Finalize Video & Save crawler_forensics.json
```

---

## 🛡️ Key Solvers & Security Challenge Handlers

### 1. ALTCHA WebAssembly Proof-of-Work Solver (`wait_and_solve_altcha`)
* **Problem**: Target platforms (e.g. Puntit) deploy an ALTCHA WebAssembly Proof-of-Work challenge (`/api/altcha` + `altcha_wasm_bg.wasm`). Headless Chromium throttles background WebWorkers, causing form submission before the SHA-256 computation finishes and triggering error `ls_014` (`"Something went wrong please try again"`).
* **Dual-Engine Solution**:
  1. **Runtime Acceleration**: Browser launched with `--enable-features=SharedArrayBuffer,WebAssemblyTiering`, `--disable-background-timer-throttling`, and `--disable-renderer-backgrounding`.
  2. **Native Worker Synchronization**: Polling for `<altcha-widget>` or `input[name="altcha"]` state.
  3. **High-Speed Python Native Fallback**: If the browser worker is delayed, Python intercepts the challenge payload and solves the SHA-256 Proof-of-Work (`SHA256(salt + number) == challenge`) in **~0.10s**, Base64-encodes the JSON response, injects it into `input[name="altcha"]`, and fires DOM events (`input`, `change`, `statechange`).

### 2. OpenCV Drag-and-Drop Puzzle Slider Solver (`solve_slider_puzzle`)
* **Problem**: Vant and GeeTest verification sliders require sliding a cutout puzzle piece into the exact matching slot on a background canvas.
* **Solution**: Extracts both the background image and piece image from DOM / base64 canvas data. Uses OpenCV edge detection (`cv2.Canny`) and normalized cross-correlation template matching (`cv2.matchTemplate`) to pinpoint the cutout offset `target_x`. Moves the mouse slider handle using a randomized Bezier trajectory with micro-pauses.

### 3. Cloudflare Turnstile Solver (`solve_cloudflare_turnstile`)
* **Problem**: "Verify you are human" interstitial iframes block navigation.
* **Solution**: Traverses all page iframes, locates the Turnstile checkbox, computes the exact bounding box, and dispatches a randomized curved cursor trajectory with variable click down/up pauses.

### 4. Graphic Alphanumeric Captcha OCR (`solve_graphic_captcha`)
* **Problem**: 4 to 6-digit image captchas inside login modals.
* **Solution**: Screenshots the captcha canvas/image, enhances contrast via LANCZOS grayscale interpolation, and parses text using Tesseract OCR with character whitelisting (`--psm 7`).

### 5. Modern Tailwind High-Z Modal & Unlabeled Button Dismissal (`dismiss_role_dialogs`, `close_popups`)
* **Problem**: Modern SPAs (e.g. Tailwind CSS) often construct intrusive promotional popups without semantic `role="dialog"` attributes, utilizing fixed high-z layers (e.g. `div.fixed.inset-0.z-[999]`, `div.fixed.inset-0.z-[5000]`). The close buttons frequently lack descriptive text, aria-labels, or standard icons, instead utilizing negative-margin positioning (e.g. `.absolute.-top-6.right-4`), black rounded containers (`button.rounded-full.bg-black`), or raw unlabelled SVGs. These unclosed backdrops intercept pointer events and prevent subsequent login or cashier clicks.
* **Solution**:
  1. `dismiss_role_dialogs()` inspects high-z fixed overlays matching `[class*="z-[999]"]`, `[class*="z-[5000]"]`, and `div.fixed.inset-0:not([class*="pointer-events-none"])`.
  2. `close_popups()` prioritizes modern negative-top and SVG-only selectors (`.absolute.-top-6.right-4`, `button.rounded-full.bg-black`, `button[class*="-top-"]`, `div.fixed.inset-0 button`).
  3. Pre-dismissal APK and promo hunters (`apk_hunter.py`) sweep these containers for app download QRs and bonus URLs *before* the backdrop is dismissed.

---

## 🔐 Authentication Engine (`auth.py`)

### 1. 3-Tier Non-Destructive Mobile Format Queue
When logging in with a mobile number, platforms differ on format expectations:
1. `Tier 1`: Clean 10-digit number (`9876543210`)
2. `Tier 2`: 12-digit number with country prefix (`919876543210`)
3. `Tier 3`: 12-digit number with plus sign (`+919876543210`)
If all mobile formats fail, cascades to **Account ID / Username / Member Code** fallbacks.

### 2. Mode-Switch Checkbox Shield
* **Problem**: To click legal age (18+) and Terms of Service agreements, automated scripts often click any checkbox. However, Asian gambling platforms use styled checkboxes as authentication mode toggles (e.g., *"This is the account"*, *"This is the mobile phone"*). Clicking them accidentally flips the login mode and wipes the input field.
* **Solution**: The agreement scanner regex strictly ignores mode-switch toggles, ensuring only true legal/TOS checkboxes are checked.

### 3. Multi-Channel Submit Pipeline
Modern mobile SPAs (Vue 3, Vant UI) do not rely on standard JavaScript `.click()` events. Submissions are dispatched across 3 synchronized channels:
1. Playwright CDP force click (`click(force=True, timeout=2000)`).
2. Synthetic Pointer/Mouse/Touch DOM event dispatch (`pointerdown` → `mousedown` → `pointerup` → `mouseup` → `click`).
3. Direct coordinate bounding-box pointer click (`page.mouse.click(x, y)`).

### 4. Non-Standard Trigger Discovery (`h1`–`h3`, `div`, `span`)
* **Problem**: Gambling SPAs frequently abandon `<button>` and `<a>` elements for primary navigation triggers, rendering login prompts as headings (e.g. `<h2>LOGIN</h2>` or `<h3>LOGIN</h3>`) or styled `<div>` containers with custom pointer event listeners. Standard button-only scrapers fail to open the authentication modal.
* **Solution**:
  1. Login trigger selectors explicitly probe heading and container tags (`h2:has-text('LOGIN')`, `h1..h3`).
  2. A secondary universal scanner uses an exact boundary regex (`re.compile(r"^\s*(login|log\s*in|sign\s*in)\s*$", re.IGNORECASE)`) across all visible DOM elements, executing three-channel submit events on the matched coordinate box.

---

## 💳 4-Hub Cashier & Deposit Traversal (`cashier.py`)

### Cascading Hub Discovery
Gambling platforms hide the deposit button in various locations. The crawler searches in a 4-hub priority:
1. **Hub 1**: Direct on-screen multilingual buttons & containers (`"Deposit"`, `"Recharge"`, `"Add Cash"`, `"充值"`, `"Nạp tiền"`, including styled `div:text-is('Deposit')` and `div[class*='cursor-pointer']`).
2. **Hub 2**: Bottom navigation bar (`Wallet`, `Account`, `Mine`, `Me`).
3. **Hub 3**: Side navigation drawer / Hamburger menu (`Banking`, `Cashier`).
4. **Hub 4**: Direct SPA hash route injection (`/#/wallet/recharge`, `/#/deposit`).

### 4-Level Self-Healing Form Engine
1. **Level 1 (Pre-Audit)**: Automatically selects unselected channel chips (`UPI`, `Paytm`, `IMPS`, `USDT`) and fills synthetic compliant amounts (`₹100`, `₹500`).
2. **Level 2 (Error Reader)**: Intercepts on-screen validation errors (`"Please enter sender name"`) and injects compliant synthetic values.
3. **Level 3 (Stuck Alternative Sweep)**: If a channel fails to generate a QR code within 6 seconds, systematically switches to alternative payment channels.
4. **Level 4 (Workflow & Friction Hurdle Resolver)**:
   - **Voucher & Wallet Disambiguation**: Bypasses mandatory deposit voucher popups and KYC prompt drawers (`resolve_deposit_voucher_and_wallet_picker`).
   - **Offline Channel Failover**: Detects maintenance notices (`"Channel Under Maintenance"`, `"Offline"`) and seamlessly re-routes to healthy backup payment rails (`handle_channel_failure_and_switch`).
   - **Order Cancellation Hurdles**: Automatically confirms cancellation modals when navigating past uncompleted pending transactions (`resolve_order_cancellation_hurdle`).

---

## 🛠️ How to Extend or Modify This Component
1. **Adding a New Selector**: Always **prepend or insert** your selector into candidate lists. Never delete universal fallbacks from the end.
2. **Modifying Solvers**: Ensure all solvers have a non-blocking fast check (< 5ms) to prevent adding latency on platforms that do not use that protection.
3. **Always Update Documentation**: When adding or changing any crawler logic, update this file and [`docs/crawler_architecture/CRAWLER_WORKFLOW_AND_FALLBACKS.md`](file:///home/satyam/gaming-app-analysis/video-analysis-dashboard/docs/crawler_architecture/CRAWLER_WORKFLOW_AND_FALLBACKS.md).
