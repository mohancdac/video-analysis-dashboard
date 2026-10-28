# Presentation Blueprint: Manual Investigation vs. Autonomous Framework

**Audience:** Senior Government Officials & Regulators  
**Date:** 04 November 2026  
**Presenter:** Satyam (Core Framework Engineer)  
**Topic:** Transitioning from Manual Web Evidence Collection to an Autonomous UX Profiling & Financial Interception System

---

## Executive Summary: The Strategic Transition

| Dimension | Manual Investigation (Current State) | Autonomous Framework (Our Solution) |
| :--- | :--- | :--- |
| **Investigation Time** | **3 to 5 hours** per website | **3 to 5 minutes** per website (**50x Faster**) |
| **Operational Scale** | ~2–3 targets / analyst / day (Max 15/day team capacity) | **100+ automated targets / day** per single server instance |
| **Financial Rail Capture** | Manual screenshots; often misses dynamic background API redirects | **Real-time API interceptor + OpenCV QR decoder** captures beneficiary VPA, merchant code & bank account instantly |
| **Anti-Bot & Cloaking** | Analysts get blocked by Cloudflare, device fingerprinting, or IP bans | **Stealth mobile emulation** with authentic touch gestures & seed account pool bypasses bot shields |
| **The "Whack-a-Mole" Problem** | Single-domain blocking; operators launch new mirrors within minutes | **Mirror Fleet Radar** queries Certificate Transparency (`crt.sh`) to unmask and block the entire mirror network at once |
| **Promoter & Traffic Intelligence** | Unknown traffic sources; cannot prove target audience | **Affiliate & Promoter Radar** tracks `btag` tokens and models audience traffic volume (SimilarWeb-style metrics) |
| **Report Generation** | Manual Word formatting, manual screenshot cropping, subjective notes | **1-Click Standardized 15-Page Technical Dossier (DOCX/PDF)** with cryptographic SHA-256 hashes |

---

## Slide-by-Slide Presentation Structure (12-Slide Deck)

### Slide 1: Title & Strategic Mission
* **Headline:** Autonomous UX Profiling & Behavioral Analysis Framework
* **Subtitle:** An Autonomous Intelligence System for Rapid Detection, Financial Rail Interception, and Evidence Generation for Illegal Wagering Platforms
* **Presenter:** Satyam | Core Engineering Team
* **Key Visual:** System architectural diagram linking Suspect Gaming Website ➔ Autonomous Stealth Engine ➔ Banking Evidence ➔ Standardized Assessment Report.

---

### Slide 2: The National Challenge & Threat Landscape
* **The Problem:** Offshore illegal betting and wagering networks systematically target domestic users.
* **Exploitation of Domestic Financial Rails:**
  - Illicit use of **Unified Payments Interface (UPI)**, corporate current accounts, and temporary mule accounts.
  - Dynamic QR codes generated on short-lived timers (5 to 10 minutes).
  - Rapid domain hopping ("Whack-a-Mole"): Operators cycle through 10–20 mirror domains (e.g., `brand-bet.vip`, `brand24.com`).
* **The Goal:** Provide enforcement authorities and regulators with actionable, irrefutable, and timely technical intelligence to shut down websites and freeze financial rails.

---

### Slide 3: The Manual Investigation Workflow (Current Operational Bottlenecks)
* **Step 1 — Discovery & Access:** Officer receives a tip-off URL, attempts to open on desktop browser. Frequently blocked by mobile user-agent cloaking.
* **Step 2 — Manual Account Registration:** Officer manually inputs personal/test mobile number, waits for SMS OTP, enters credentials.
* **Step 3 — Screen Recording & Gameplay:** Officer uses third-party desktop recorder, manually clicks through games, betting lobbies, and deposit options.
* **Step 4 — Manual Financial Rail Interception:** Officer navigates to cashier, clicks "Deposit via UPI", manually takes screenshot of QR code, attempts manual scanner decoding.
* **Step 5 — Manual Documentation:** Officer spends 2–3 hours cropping images, typing OCR text into a Word template, calculating file hashes, and converting to PDF.
* **Total Time Expended:** **3 to 5 hours per website.**

---

### Slide 4: Pain Points & Vulnerabilities of the Manual Approach
1. **Critical Velocity Deficit:** By the time a manual report is compiled (3–5 hours), the illegal operator has already rotated the mule bank account and updated the deposit gateway.
2. **Device Cloaking Evasion:** Sophisticated wagering platforms hide their deposit cashiers from desktop browsers, showing payment options *only* to real mobile touch screens.
3. **Single-Domain Myopia:** Manual analysts only investigate the single reported URL, leaving 10+ live sister mirrors actively taking bets.
4. **Human Inconsistency:** Reports vary depending on analyst skill, resulting in incomplete banking tables or missing evidence trails.

---

### Slide 5: The Autonomous Solution — Architecture & Philosophy
* **Core Philosophy:** Automate the entire investigative lifecycle from URL input to 1-click evidence report.
* **Autonomous Interaction Layer:**
  - **Stealth Playwright Engine:** Emulates authentic mobile touch gestures, mobile device screen profiles, and anti-bot evasion.
  - **Hybrid Interaction Engine:** Fast DOM-based navigation with **OmniParser (Visual AI screen parser)** fallback for HTML5 Canvas games and obfuscated WebViews.
  - **Automated Credential & Seed Pool:** Handles dynamic registration, login, and OTP verification seamlessly.

---

### Slide 6: Continuous Evidence Pipeline & Computer Vision
* **Continuous HD Screencast Recording:** Records 100% of the session in high definition (`.webm` / `.mp4`).
* **FFmpeg Semantic Scene Segmentation:** Automatically segments continuous video into interaction milestones (Landing Page ➔ Account Registration ➔ Gameplay Activity ➔ Cashier Checkout).
* **Tesseract OCR Engine:** Frame-by-frame text extraction across English, Hindi, and regional scripts.
* **OpenCV & Industrial QR Decoder:** Automatically detects and decodes live UPI QR codes into standard NPCI URI format (`upi://pay?pa=...&pn=...&am=...`).

---

### Slide 7: Ground-Truth Financial Rail Interception
* **Live Network Traffic Interceptor:** Captures background XHR/Fetch API calls, WebSocket frames, and payment aggregator webhooks directly from the browser runtime.
* **Extracted Banking Intelligence:**
  - Beneficiary Virtual Payment Addresses (VPAs / UPI IDs)
  - Merchant Names & IFSC Codes
  - Corporate Current Bank Account Numbers
  - Cryptocurrency Deposit Addresses (USDT-TRC20, Bitcoin, Ethereum)
* **Purpose Attribution Nexus:** A mathematical temporal algorithm that correlates active gambling segments directly to subsequent payment requests, scientifically refuting claims of "benign e-commerce".

---

### Slide 8: Solving the "Whack-a-Mole" Problem (Mirror Fleet & Affiliate Radar)
* **The Problem:** Operators evade blocking by creating new mirrors daily.
* **Mirror Fleet Radar:**
  - Automatically queries Certificate Transparency (`crt.sh`) logs for SSL certificates issued to related domains.
  - Uses JARM TLS fingerprinting and Favicon MurmurHash3 to locate all sibling/clone domains hosted on the same infrastructure.
  - Predicts domain permutations using an integrated DGA (Domain Generation Algorithm) engine.
* **Affiliate & Promoter Radar:**
  - Extracts tracking parameters (`btag`, `affid`, `ref`) to reveal which marketing networks and Telegram channels drive traffic to the site.
  - Models audience scale, monthly visit estimates, and geographic concentration (SimilarWeb-style telemetry).

---

### Slide 9: Platform Relationship & Similarity Engine
* **Syndicate Disambiguation (Dual-Score Model):**
  - **Score A: "Same Operator/Entity"** (Shared payment gateways, shared bank accounts, identical analytics IDs, common SSL certificates).
  - **Score B: "Same White-label Software"** (Shared commercial casino template, identical game vendor APIs).
* **Visual dHash Fingerprinting:** Detects identical visual UI layouts even when the brand logo or colors change.
* **Interactive Network Graph:** Visually maps relationships between operators, mirrors, and payment funnels in an interactive graph.

---

### Slide 10: 1-Click Standardized Evidence Reporting
* **Standardized 15-Page Technical Assessment Report:**
  - Executive Summary & Platform Verdict (Gambling vs. Benign).
  - Target Platform Technical Profile (Domain, IP, ASN, Registrar, Hosting).
  - Complete Intercepted Banking & Financial Rails Table.
  - Scene-by-Scene Evidence Log with High-Resolution Proof Screenshots.
  - Cryptographic Verification Block: Every video, image, and data file has a verifiable **SHA-256 hash** for evidentiary integrity.
* **Export Formats:** 1-Click DOCX, Court-ready PDF with in-console page manifest viewer, and standalone offline HTML dossier.

---

### Slide 11: Quantitative Comparison: Manual vs. Autonomous

| Performance Metric | Manual Investigation | Autonomous Framework | Multiplier / Improvement |
| :--- | :---: | :---: | :---: |
| **Investigation Time** | 180–300 minutes | **3–5 minutes** | **50x to 60x Faster** |
| **Daily Target Capacity** | 2–3 per officer | **100+ per server** | **30x to 50x Scale** |
| **Financial Rail Capture Rate** | ~40% (misses fast-rotating VPAs) | **>95% (intercepts background APIs)** | **2.4x Higher Detection** |
| **Mirror Fleet Discovery** | Reactive (after user complaints) | **Proactive (via real-time CT logs)** | **Predictive Coverage** |
| **Report Generation Time** | 90–120 minutes | **Instant (under 15 seconds)** | **Immediate Availability** |
| **External API Licensing Cost** | High (commercial API tools) | **₹0 (100% Free Open Telemetry)** | **Zero Recurring Cost** |

---

### Slide 12: Operational Deployment & Live Demonstration Plan
* **Live System Status:**
  - Successfully cataloged over **480+ live investigation cases**.
  - Dual-tier deployment: Python FastAPI engine with Next.js 16 / React 19 Analyst Command Center.
* **Proposed Live Demonstration Sequence for the Meeting:**
  1. **Step 1:** Launch autonomous crawl on a live target (e.g., `Task #482` / `pari-betting.com` or `Task #485` / `khelo24match.com`).
  2. **Step 2:** Show live screencast recording and automated scene segmentation.
  3. **Step 3:** Open **Banking & Payment Intel** tab to show intercepted UPI VPAs, bank accounts, and decoded QR codes.
  4. **Step 4:** Open **Mirror Fleet Radar** to demonstrate unmasking 10+ live backup mirrors.
  5. **Step 5:** Download and open the generated **15-page DOCX/PDF Technical Assessment Report**.
