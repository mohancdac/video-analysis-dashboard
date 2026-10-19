#!/usr/bin/env python3
"""
Full Q&A Data Dictionary for Cyber-Forensic Video & Platform Analysis Engine
Covers all 13 sections and 52 comprehensive questions.
"""

SECTIONS_DATA = [
    {
        "section_num": 1,
        "title": "System Architecture & High-Level Design",
        "description": "System purpose, decoupled architecture, database resilience, and end-to-end task lifecycles.",
        "questions": [
            {
                "q_num": 1,
                "question": "Can you give an executive pitch of this project? What problem does it solve and why was it built?",
                "target_audience": "Interviewer / Engineering Manager / Tech Team Lead",
                "files_involved": "docs/KNOWLEDGE_TRANSFER_AND_HANDOVER_GUIDE.md, ARCHITECTURE.md",
                "tech_answer": """This system is an automated, court-admissible cyber-forensic intelligence platform built for the Online Gaming Authority of India and CDAC E-Security Group to autonomously investigate, record, and document illegal online gambling, betting, and lottery platforms operating in India.

Illegal betting platforms (e.g. Lotus365, Puntit, Betbhai9, Fairplay) operate through offshore shell jurisdictions (Curaçao, Malta, Costa Rica) while laundering domestic deposits through illicit mule UPI VPAs, dummy corporate current accounts, and TRC-20 USDT crypto rails. Because these platforms deploy aggressive anti-bot defenses (Cloudflare Turnstile, ALTCHA WebAssembly Proof-of-Work, Vant slider puzzles) and dynamic Single Page Applications (Vue 3, Vant UI, React), traditional web scrapers fail completely.

Our platform solves this with an end-to-end decoupled pipeline:
1. An autonomous stealth crawler (Playwright with CDP hooks, WASM unthrottling, and hybrid C-Python PoW solvers).
2. Multi-tier authentication with mode-switch protection and 3-channel DOM event dispatch.
3. 4-hub cashier traversal with a 3-level self-healing form engine that triggers live dynamic payment rails.
4. Full 1080p forensic session video recording with network payload sniffing.
5. A computer vision and OCR engine (1 FPS adaptive sampling, Dual-Pass Tesseract OCR, pyzbar + OpenCV WeChat QR hunter).
6. An automated Microsoft Word (.docx) and PDF report compiler that stamps cryptographic SHA-256 hashes, exact 'X mins Y secs' timestamps, and bank attribution tables compliant with Section 65B of the Indian Evidence Act.""",
                "simple_answer": """Think of this project as an autonomous, undercover cyber-detective. 

In India, illegal online betting apps launder thousands of crores of rupees by tricking people into sending money to dummy UPI accounts or fake bank accounts. To catch them, human police officers or cyber-analysts used to spend hours manually visiting these websites, taking screenshots, and typing out reports—a process that was slow, dangerous, and often missed evidence. Furthermore, betting sites use bot blockers like 'prove you are human' puzzles.

We built a platform where an investigator simply pastes a website link and clicks 'Start'. Our intelligent robot opens a hidden browser, behaves like a real human, bypasses bot shields, logs into the user account, goes to the deposit page, and forces the site to show its secret UPI QR code or bank account. It records the entire visit on high-definition video, reads the text and QR codes using AI vision, and generates a formal, stamped Microsoft Word evidence report ready to be presented to a judge in court—all within two minutes!""",
                "key_takeaway": "An end-to-end autonomous forensic engine that turns evasive illegal gambling platforms into court-admissible evidence dossiers in under two minutes without human intervention."
            },
            {
                "q_num": 2,
                "question": "How is the system architected from a high level? How do the services communicate?",
                "target_audience": "Tech Team Lead / Senior Architect",
                "files_involved": "ARCHITECTURE.md, api.py, models.py, database.py, frontend/",
                "tech_answer": """The platform is structured using Clean Architecture and decoupled micro-components divided into three distinct layers:

1. Presentation Layer (Frontend):
   - Next.js 14 App Router (Port 3000): Built with React 18, TypeScript, Tailwind CSS, Lucide icons, and Shadcn UI. Communicates via RESTful asynchronous JSON endpoints and polling hooks with the FastAPI backend.
   - Streamlit Analyst Dashboard (Port 8501): Standalone Python application (dashboard.py) designed for rapid single-task visual frame inspection and local prototype debugging.

2. Application & Orchestration Layer (Backend):
   - FastAPI Engine (Port 8000): Serves as the central orchestrator using Clean Architecture layers:
     * Domain Layer (domain/): Pure entity models and value objects.
     * Use Cases Layer (use_cases/): Pure business logic (e.g. CrawlWebpageUseCase, AnalyzeVideoUseCase).
     * Infrastructure Layer (infrastructure/): Concrete adapters for Playwright, Tesseract, and database repositories.
   - Heavy video processing and Playwright crawling are offloaded to asynchronous background tasks (FastAPI BackgroundTasks / asyncio) so that HTTP request-response cycles never block.

3. Data & Storage Layer:
   - Relational Database: SQLAlchemy ORM connected to PostgreSQL in Docker for enterprise concurrency, with an automatic fallback to local SQLite (analysis.db).
   - Forensic File Store: Standardized directory outputs/{task_id}/ storing the raw 1080p recording (.webm), extracted 1 FPS frames, crawler_forensics.json, and compiled .docx / .pdf dossiers.""",
                "simple_answer": """We divided the system into three cleanly separated layers: the Face (Frontend), the Brain (Backend), and the Memory (Database).

The 'Face' is a sleek Next.js web dashboard where analysts view live investigation results, watch video evidence, and download reports.
The 'Brain' is a FastAPI Python server. When an investigator clicks 'Start Crawl', the Brain immediately responds with a Task ID so the website doesn't freeze, while spinning up a background robot to do the heavy work of browsing, recording, and processing video.
The 'Memory' is a database that stores every task, video frame, and detected bank account.

By separating the user interface from the heavy video analysis engine, the dashboard remains lightning-fast, and if a video takes three minutes to process, the investigator can continue doing other work without waiting on a frozen screen.""",
                "key_takeaway": "Clean Architecture decoupling the Next.js UI from the asynchronous FastAPI orchestration engine, backed by resilient relational storage and disk artifacts."
            },
            {
                "q_num": 3,
                "question": "Why did you implement a dual-database strategy (PostgreSQL in Docker vs SQLite fallback)?",
                "target_audience": "Tech Team Lead / Engineering Manager",
                "files_involved": "database.py, docker-compose.yml, scripts/init_db.py",
                "tech_answer": """The dual-database architecture was specifically engineered to solve a severe deployment mismatch between production server environments and field cyber-forensic workstations:

1. Production Multi-Worker Concurrency (PostgreSQL):
   - In our CDAC cloud/server infrastructure, multiple investigative crawlers run simultaneously. PostgreSQL running in a Docker container (port 5432) provides connection pooling (SQLAlchemy QueuePool), row-level locking for task queues, ACID guarantees, and JSONB indexing for deep crawler network payloads.

2. Air-Gapped Forensic Field Resilience (SQLite Fallback):
   - Forensic analysts and law enforcement officers frequently operate on air-gapped field laptops or restricted corporate machines where Docker is not installed or permissions to bind ports are blocked.
   - In database.py, the engine attempts to establish a connection to PostgreSQL via psycopg2 with a short timeout. If an OperationalError occurs, it transparently instantiates an ACID-compliant local SQLite engine (sqlite:///./analysis.db) with WAL (Write-Ahead Logging) enabled.
   - The application models (VideoTask, AnalysisSummary, VideoSegment) remain 100% identical across both databases via SQLAlchemy abstraction.

This guarantees zero-configuration deployment: a junior developer or field officer can clone the repository and run uvicorn api:app without touching Docker or configuring a database server.""",
                "simple_answer": """In our central server room, we have powerful servers running Docker and PostgreSQL to handle dozens of simultaneous investigations. But out in the field, police officers and forensic analysts often use laptops that don't have Docker installed or don't have admin permissions to install heavy software.

If we hardcoded the project to only work with PostgreSQL, the system would immediately crash on a field laptop with a scary connection error. Instead, our system checks if PostgreSQL is available; if not, in less than a second, it smoothly switches to an internal, zero-install SQLite database file. 

The software works 100% of the time on both enterprise servers and simple laptops without changing a single line of code!""",
                "key_takeaway": "Zero-configuration resilience: high-concurrency PostgreSQL in production containers with an instantaneous, seamless fallback to SQLite on local forensic machines."
            },
            {
                "q_num": 4,
                "question": "Can you walk me through the complete end-to-end lifecycle of an investigation task?",
                "target_audience": "Interviewer / Tech Team Lead",
                "files_involved": "crawler_engine/runner.py, extractframes.py, engine/generate_docx_report.py, api.py",
                "tech_answer": """The lifecycle is governed by an asynchronous Finite State Machine transitioning through: PENDING -> CRAWLING -> ANALYZING -> REPORTING -> COMPLETED (or FAILED).

Step-by-Step Execution:
1. Submission: Analyst submits target URL (e.g. puntit-cricket.com) via POST /tasks/crawl. Task #303 is created in database (status: 'pending').
2. Launch: runner.py initializes Playwright Chromium in headless stealth mode with WebAssembly unthrottling flags and attaches asynchronous network response interceptors.
3. Anti-Bot Clearing: solvers.py dismisses splash interstitials and solves Cloudflare Turnstile iframes using randomized Bezier mouse trajectories.
4. Pre-Dismissal Scanning: apk_hunter.py scans promotional popups for QR codes and crypto addresses before dismissing them.
5. Stage 1 Social Harvest: social_harvester.py scrapes public social links, VIP Telegram handles, and regulatory footers.
6. Authentication: auth.py resolves seed credentials, executes Python-accelerated ALTCHA PoW solver (<0.10s), shields mode-switch checkboxes, types credentials with human cadence (70-130ms delays), and fires 3-channel submit events.
7. Stage 2 Member Harvest: Post-login member drawer is navigated to harvest hidden VIP support handles.
8. Cashier Traversal: cashier.py sweeps 4 navigation hubs, executes 3-level form self-healing, selects UPI/Crypto payment channels, and triggers dynamic QR generation.
9. Finalize Video: Browser context is closed, persisting outputs/303/session.webm and crawler_forensics.json. Task transitions to 'analyzing'.
10. Frame Sampling & Vision: extractframes.py samples video at 1 FPS, executes scene change stabilization, Dual-Pass Tesseract OCR (sparse full-frame + ROI thresholding), and dual-engine QR decoding (pyzbar + OpenCV WeChat QR).
11. Intelligence & Classification: betting_classifier.py identifies game providers (Evolution, Pragmatic) and sportsbook odds; entity_extractor.py validates VPAs, IFSC codes, and TRC-20 addresses.
12. Reporting & Dossier Generation: generate_docx_report.py compiles a court-ready Microsoft Word dossier with high-resolution proof frames, SHA-256 hashes, and 'X mins Y secs' timestamps. Task marked 'completed'.""",
                "simple_answer": """Imagine an undercover sting operation broken down into a smooth, automatic 5-phase story:

1. Entry: The robot enters the gambling website in stealth mode, pretending to be a real human on a Google Chrome browser, and quietly sweeps aside welcome banners and 'prove you are human' puzzles.
2. Infiltration (Login): Using seed test credentials, the robot fills in the login form, solves background mathematical security checks, and signs in safely.
3. Uncovering the Money Trail: It navigates into the website's wallet/cashier section, clicks 'Deposit ₹500', and forces the site to display its secret UPI payment QR code or mule bank account.
4. Video Surveillance: The entire operation is recorded on high-definition video from start to finish.
5. Forensic Report: Our computer vision AI watches the video frame by frame, reads the bank account numbers, validates the QR codes, and compiles a complete, stamped legal Word report ready for a judge in court.""",
                "key_takeaway": "A synchronized 12-stage state machine that drives an autonomous browser from raw URL input to live cashier triggering, followed by computer vision frame analysis and court dossier compilation."
            }
        ]
    },
    {
        "section_num": 2,
        "title": "Autonomous Crawler Engine & Anti-Bot Evasion",
        "description": "Playwright stealth, CDP control, WASM thread unthrottling, and network response sniffing.",
        "questions": [
            {
                "q_num": 5,
                "question": "How do you bypass advanced bot detection systems like Cloudflare and Akamai in headless Chromium?",
                "target_audience": "Tech Team Lead / Senior Architect",
                "files_involved": "crawler_engine/runner.py, playwright-stealth",
                "tech_answer": """Standard headless Chromium automation exposes dozens of digital fingerprints that modern Web Application Firewalls (Cloudflare, Akamai, Datadome) immediately flag. We employ a multi-layered stealth defense in crawler_engine/runner.py:

1. Flag Cloaking & Chrome DevTools Protocol (CDP):
   - Launch flags pass --disable-blink-features=AutomationControlled to strip the native Chrome automation flag.
   - Overwrite navigator.webdriver to false via CDP initialization scripts (Page.addScriptToEvaluateOnNewDocument).
   - Inject realistic navigator.plugins, navigator.languages (['en-US', 'en', 'hi']), and mock window.chrome runtime properties.

2. Hardware & Viewport Realistic Emulation:
   - Emulate realistic high-resolution desktop viewports (1920x1080) and device pixel ratios (1.0).
   - Set randomized, modern user-agents matching the exact underlying Chromium binary version to prevent OS/browser mismatch signatures.
   - Emulate realistic WebGL vendor/renderer strings (e.g. Google Inc. (NVIDIA / Intel)) using canvas rendering overrides.

3. Human Interaction Dynamics:
   - Eliminates instantaneous automated clicks. We introduce randomized micro-delays (70-130ms) between keystrokes.
   - Mouse movement utilizes randomized Bezier curve trajectories rather than linear coordinate jumps.""",
                "simple_answer": """When an automated program visits a website, it leaves behind digital clues—like a sign saying 'I am a robot' (navigator.webdriver = true), typing 100 characters in 0.01 seconds, or jumping the mouse instantly across the screen. Security systems like Cloudflare look for these clues and immediately block the scraper.

We make our headless browser wear a digital disguise:
1. We erase all robot badges inside the browser code.
2. We simulate real mouse movements that curve naturally across the screen with human-like pauses.
3. We type characters one-by-one with realistic typing rhythms.

To Cloudflare or Akamai, our automated crawler looks exactly like an ordinary human browsing on a regular laptop.""",
                "key_takeaway": "Deep CDP attribute masking and randomized humanized interaction dynamics that eliminate automated fingerprinting signatures."
            },
            {
                "q_num": 6,
                "question": "Why does headless Chromium fail on WebAssembly Proof-of-Work widgets (like ALTCHA), and how did you fix it?",
                "target_audience": "Tech Team Lead / Senior Architect",
                "files_involved": "crawler_engine/runner.py, crawler_engine/solvers.py",
                "tech_answer": """Modern gambling platforms deploy ALTCHA Proof-of-Work challenges (/api/altcha + altcha_wasm_bg.wasm). The client browser must compute millions of SHA-256 iterations in a background WebWorker to find a matching nonce before the login form will accept submission.

The Problem with Headless Chromium:
To conserve server memory and CPU, headless Chromium aggressively throttles background execution timers (setTimeout, setInterval), lowers thread priority on WebWorkers, and disables SharedArrayBuffer by default. Consequently:
- The ALTCHA WebWorker takes 15–30 seconds to solve, or stalls completely.
- The automation script fills credentials and clicks 'Login' before the worker finishes.
- The server receives an empty or invalid PoW token and returns error code ls_014 ('Something went wrong, please try again').

Our Architectural Fix:
1. Runtime WASM Acceleration Flags: In runner.py, we launch Chromium with:
   --enable-features=SharedArrayBuffer,WebAssemblyTiering
   --disable-background-timer-throttling
   --disable-backgrounding-occluded-windows
   --disable-renderer-backgrounding
2. Native Synchronization & Fast Python Fallback: In solvers.py (wait_and_solve_altcha), we poll the widget's shadow DOM state. If the browser worker is delayed beyond 3 seconds, Python extracts the challenge parameters (salt, challenge, maxnumber) and computes the SHA-256 loop directly in Python C-bindings in ~0.10s, Base64-encodes the result, injects it into input[name='altcha'], and dispatches native reactive change events.""",
                "simple_answer": """Think of ALTCHA like a digital bouncer at the club door who gives you a complicated math problem to solve before letting you in. 

Normally, your web browser delegates this math problem to a background helper (a WebWorker). But when running an automated browser in the cloud without a screen, Chrome tries to save electricity by putting all background helpers to sleep! Because the helper fell asleep, our crawler clicked 'Login' without the answer, and the website slammed the door shut with an error.

We solved this in two clever ways:
First, we gave Chrome special command-line instructions forcing it to keep all background helpers wide awake at full computer speed.
Second, if the browser is still too slow, our main Python program steps in, solves the math puzzle in one-tenth of a second, pastes the answer into the hidden box, and clicks submit. The bouncer is happy, and login succeeds every time!""",
                "key_takeaway": "Unthrottled multi-threaded WASM runtime flags combined with a native Python C-accelerated SHA-256 solver that bypasses background worker throttling in ~0.10s."
            },
            {
                "q_num": 7,
                "question": "How do you capture payment rails that are delivered via encrypted or internal API responses rather than visible DOM elements?",
                "target_audience": "Tech Team Lead / Senior Architect",
                "files_involved": "crawler_engine/runner.py, crawler_engine/cashier.py",
                "tech_answer": """Many Asian betting white-labels (especially those on custom Vue/Vant UI platforms) render payment QR codes inside obfuscated HTML5 <canvas> elements or dynamic SVG streams where no plain-text account number or VPA exists in the DOM. However, the browser must receive the raw payment metadata from the platform's payment gateway API.

In crawler_engine/runner.py, we attach a global asynchronous network response interceptor during browser context initialization:

```python
async def handle_response(response):
    if response.request.resource_type in ['xhr', 'fetch']:
        try:
            content_type = response.headers.get('content-type', '')
            if 'application/json' in content_type:
                data = await response.json()
                # Deep recursive key sweep
                _sweep_payment_keys(data, task_id)
        except Exception:
            pass
page.on('response', handle_response)
```

The interceptor inspects all JSON payloads across every HTTP response, recursively sweeping for high-entropy financial keys: vpa, upi, order_id, amount, qrcode, pay_url, qr_string, trc20, usdt_address, ifsc, account_no.

When detected:
1. The raw UPI intent string (e.g. upi://pay?pa=mule@bank&am=500) is stored directly into the task's forensic store.
2. The endpoint URL, timestamp, and server IP are correlated to establish complete evidentiary provenance.""",
                "simple_answer": """Imagine a cashier at a store who doesn't write down the bank account number on a chalkboard, but instead secretly receives it over a private phone call. If you only look at the chalkboard (the webpage screen), you won't see the account number!

Our crawler attaches a 'network wiretap' inside the browser. Whenever the gambling website talks to its payment server in the background, our wiretap quietly listens to the incoming messages. Even if the website draws the QR code as a picture on a canvas without any readable text on the screen, our wiretap grabs the exact bank account number, UPI ID, and payment link directly from the hidden server response!""",
                "key_takeaway": "Asynchronous network response interception that extracts deep JSON payment keys (VPAs, UPI deep links, crypto addresses) before UI rendering."
            },
            {
                "q_num": 8,
                "question": "How does the crawler handle payment gateways that launch in a separate popup window or new browser tab?",
                "target_audience": "Tech Team Lead / Senior Architect",
                "files_involved": "crawler_engine/runner.py",
                "tech_answer": """A common trap in web automation is that clicking 'Recharge' or 'Pay Now' triggers window.open() or a form target='_blank', which spawns a secondary browser tab. In basic Playwright scripts, the execution pointer remains attached to page (the parent tab), causing the crawler to time out waiting for payment elements that are rendering in the unobserved popup.

In runner.py, we implement a Multi-Tab Gateway Observer using Playwright's browser context events:

```python
context.on('page', handle_new_page)

async def handle_new_page(new_page):
    # 1. Bind stealth scripts to new window
    await apply_stealth_to_page(new_page)
    # 2. Attach network response sniffers
    new_page.on('response', handle_response)
    # 3. Bring tab to active visual foreground for video recording
    await new_page.bring_to_front()
    # 4. Update cashier active target pointer
    cashier.active_page = new_page
```

This guarantees:
1. The new gateway tab is immediately brought to the foreground so the Chromium video recorder captures the third-party payment gateway session.
2. API response listeners capture the gateway's dynamic order creation payload.
3. Form self-healing and QR scanners target the active payment window without losing the parent session state.""",
                "simple_answer": """When you click 'Pay with UPI' on some websites, a brand-new browser tab or popup window suddenly opens with the payment gateway screen. If your robot is only staring at the first tab, it becomes blind and thinks the website stopped responding!

We built an automatic 'tab watcher'. The moment a new window or popup pops open, our system instantly catches it, brings it to the front so the video camera records it, moves the robot's hands over to the new window, and starts looking for the payment QR code there. When done, it cleanly returns to the original site.""",
                "key_takeaway": "BrowserContext 'page' event interception that automatically promotes popup windows to the active recording foreground with full stealth and API sniffing."
            }
        ]
    },
    {
        "section_num": 3,
        "title": "Security Challenges & Solver Systems",
        "description": "ALTCHA WebAssembly PoW, OpenCV puzzle sliders, Cloudflare Turnstile, and graphic captcha OCR.",
        "questions": [
            {
                "q_num": 9,
                "question": "Explain the mathematical and programmatic architecture of your ALTCHA Proof-of-Work solver.",
                "target_audience": "Tech Team Lead / Senior Architect",
                "files_involved": "crawler_engine/solvers.py",
                "tech_answer": """ALTCHA is an open-source, GDPR-compliant proof-of-work captcha used by modern gaming platforms. It works as follows:
1. Challenge Generation: The server delivers a JSON challenge:
   { 'algorithm': 'SHA-256', 'challenge': '<target_hash>', 'maxnumber': 2000000, 'salt': '<hex_salt>', 'signature': '<hmac>' }
2. Client-Side Work: The client must iterate an integer nonce n from 0 to maxnumber such that:
   SHA256(salt + str(n)) == challenge
3. Verification: Once found, a JSON payload { 'algorithm': 'SHA-256', 'challenge': '...', 'number': n, 'salt': '...', 'signature': '...' } is Base64-encoded and placed in an input element named 'altcha'.

Our Dual-Engine Solver (solvers.py: wait_and_solve_altcha):
1. Zero-Overhead Check: First executes an ultra-fast DOM check (<5ms) for <altcha-widget> or input[name='altcha']. If not present, it exits immediately with zero latency.
2. Native Synchronization: If found, it polls document.querySelector('altcha-widget').state for up to 3 seconds in case the client worker solved it.
3. Fast Python Native Solver: If not verified within 3s, Python extracts the challenge parameters via page.evaluate(). Python then runs the hash iteration using hashlib.sha256 in compiled C-bindings:
   ```python
   salt_b = salt.encode('utf-8')
   for n in range(maxnumber + 1):
       if hashlib.sha256(salt_b + str(n).encode('utf-8')).hexdigest() == challenge:
           # Match found! Solves in ~0.10s
           break
   ```
4. DOM & Event Injection: The solution JSON is Base64-encoded, injected into input[name='altcha'], the widget state is set to 'verified', and native input, change, and statechange events are dispatched to notify reactive frontend frameworks (Vue/React).""",
                "simple_answer": """ALTCHA is like a combination lock on a safe. When the gambling website opens, the server tells the browser: 'I have combined a secret word with a mystery number between 1 and 2,000,000, and scrambled it. Guess the mystery number to prove you aren't an automated spammer!'

A regular web browser takes 10 to 20 seconds to guess the number, which causes automated tests to fail and get blocked.

We wrote a supercharged Python math engine. It intercepts the secret word and target scramble, guesses all 2,000,000 possibilities in just 0.10 seconds using optimized computer processors, finds the winning number, packages the answer, and hands it to the website before the server even realizes what happened. The lock opens instantly, and the login proceeds smoothly!""",
                "key_takeaway": "Fast non-blocking detection coupled with a native Python C-accelerated SHA-256 cracker that computes the PoW nonce in ~0.10s and dispatches reactive DOM state events."
            },
            {
                "q_num": 10,
                "question": "How do you solve visual drag-and-drop puzzle sliders (Vant UI / GeeTest) using OpenCV?",
                "target_audience": "Tech Team Lead / Senior Architect",
                "files_involved": "crawler_engine/solvers.py",
                "tech_answer": """Vant UI and GeeTest verification puzzles present a background image with a missing jigsaw cutout piece and a draggable slider piece that must be moved horizontally to the exact matching coordinate target_x.

Our Computer Vision Solution (solvers.py: solve_slider_puzzle):
1. Image Extraction:
   - Extracts base64 canvas data or image URLs for both the background canvas and the puzzle cutout piece.
   - Decodes both images into OpenCV BGR numpy arrays (cv2.imdecode).
2. Edge & Contour Detection:
   - Converts both images to grayscale and applies Gaussian blur (ksize=(3,3)) to eliminate noise.
   - Applies Canny edge detection (cv2.Canny(gray, threshold1=100, threshold2=200)) to both the background and template piece to isolate puzzle piece boundaries.
3. Template Matching:
   - Executes normalized cross-correlation template matching:
     res = cv2.matchTemplate(bg_edges, piece_edges, cv2.TM_CCOEFF_NORMED)
   - Finds the global maximum coordinate: min_val, max_val, min_loc, max_loc = cv2.minMaxLoc(res)
   - target_x = max_loc[0] corresponds to the required horizontal offset in source pixels.
4. Scale Normalization & Trajectory Drag:
   - Multiplies target_x by the ratio of displayed CSS width to intrinsic image width.
   - Locates the slider button bounding box via Playwright.
   - Dispatches a mouse.down() event and generates a randomized Bezier curve movement with micro-overshoots and easing curves to replicate human motor drag, ending with mouse.up().""",
                "simple_answer": """Have you ever seen those login screens where a little puzzle piece pops up, and you have to drag a slider to fit the piece into the empty puzzle slot on the picture?

Bots usually fail this because they can't 'see' where the hole is.
Here is how our AI solves it:
1. It takes a screenshot of the background picture and the little puzzle piece.
2. It uses computer vision (OpenCV) to trace the outlines of both images, like a digital tracing paper.
3. It slides the digital tracing paper across the background until the edges of the puzzle piece match the empty hole perfectly. This gives us the exact distance in pixels.
4. Finally, it uses the mouse to smoothly drag the slider across the screen with natural human hand wobbles, dropping it right into place. Verification passed!""",
                "key_takeaway": "Canny edge detection and normalized cross-correlation template matching (cv2.matchTemplate) coupled with Bezier-eased human mouse trajectories."
            },
            {
                "q_num": 11,
                "question": "How do you handle Cloudflare Turnstile 'Verify you are human' verification interstitials?",
                "target_audience": "Tech Team Lead / Senior Architect",
                "files_involved": "crawler_engine/solvers.py",
                "tech_answer": """Cloudflare Turnstile replaces traditional captchas with a lightweight embedded iframe that evaluates browser telemetry. On suspect sessions, it displays a checkbox requiring a physical click.

Our Turnstile Solver Architecture (solvers.py: solve_cloudflare_turnstile):
1. Iframe Discovery:
   - Crawls page.frames searching for frame URLs matching challenges.cloudflare.com/cdn-cgi/challenge-platform or turnstile.
2. Shadow DOM Traversal:
   - Traverses nested iframe roots to locate the verification container: input[type='checkbox'], #cf-stage #challenge-stage, or .ctp-checkbox-label.
3. Coordinate Computation:
   - Extracts the absolute screen bounding box (x, y, width, height) of the target clickable element.
   - Computes an offset target: click_x = x + width * 0.45 + random(-3, 3), click_y = y + height * 0.5 + random(-3, 3).
4. Physical Pointer Dispatch:
   - Dispatches mouse.move() using an easing curve to simulate hand travel from the previous cursor position.
   - Dispatches mouse.down(), pauses for a randomized human duration (40-90ms), and dispatches mouse.up().
5. Success Verification:
   - Waits up to 5000ms for the iframe response token (input[name='cf-turnstile-response']) to become non-empty and the verification badge to show success before resuming the main crawler workflow.""",
                "simple_answer": """Cloudflare Turnstile is that little box that says 'Verify you are human' with a checkbox. 

If a robot clicks it like a computer (instant teleportation of the cursor and an immediate click), Cloudflare detects the unnatural movement and fails the check.

Our system handles it intelligently:
1. It finds the hidden window inside the page where the Turnstile challenge lives.
2. It calculates the exact location of the checkbox on the screen.
3. It moves the mouse across the screen following a smooth, gentle curve—just like a human hand moving a trackpad.
4. It holds the mouse button down for a few milliseconds before releasing it.
Cloudflare sees natural human physics, turns the checkbox green, and lets our crawler right through.""",
                "key_takeaway": "Nested iframe shadow traversal combined with physical coordinate-based Bezier mouse trajectories and token verification polling."
            },
            {
                "q_num": 12,
                "question": "How does the engine solve graphic alphanumeric image captchas inside login modals?",
                "target_audience": "Tech Team Lead / Senior Architect",
                "files_involved": "crawler_engine/solvers.py",
                "tech_answer": """Many domestic betting platforms use simple 4 to 6-digit distorted image captchas (/api/captcha/image).

Our Alphanumeric Captcha Pipeline (solvers.py: solve_graphic_captcha):
1. Element Isolation:
   - Locates the captcha <img> or <canvas> element using candidate selectors: img[src*='captcha'], .captcha-img, canvas.code-canvas.
2. High-DPI Screenshot Extraction:
   - Takes an isolated element screenshot at device scale to preserve pixel clarity.
3. Computer Vision Preprocessing:
   - Converts the image to grayscale.
   - Applies Lanczos bicubic upscaling (2x) to smooth out pixelated curves.
   - Applies Otsu adaptive thresholding (cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)) to eliminate background noise lines and watermark grids.
   - Performs morphological opening (cv2.morphologyEx) with a 2x2 rectangular kernel to sever thin connecting noise artifacts between adjacent characters.
4. OCR Parsing with Tesseract Whitelisting:
   - Executes pytesseract.image_to_string() configured with:
     --psm 7 -c tessedit_char_whitelist=0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ
   - Strips non-alphanumeric characters.
5. Self-Healing Re-Attempt:
   - Injects the text into the captcha input box. If submission returns 'Captcha incorrect', the solver clicks the captcha image to refresh it and repeats the pipeline.""",
                "simple_answer": """Some websites show a small, squiggly picture with 4 or 5 numbers and letters that you have to type in to log in.

Our system reads them using an image cleanup and OCR pipeline:
1. It snaps a high-resolution picture of just the captcha box.
2. It strips out all colors and turns it into crisp black-and-white.
3. It uses a digital eraser (OpenCV morphological filtering) to remove background noise lines and splotches that were put there to confuse machines.
4. It passes the cleaned letters to Tesseract OCR, our character recognition engine, telling it to only look for valid letters and digits.
5. It types the answer into the box. If it made a mistake, it simply clicks 'Refresh Captcha' and tries once more!""",
                "key_takeaway": "Otsu binarization and morphological noise suppression paired with Tesseract PSM 7 character whitelisting."
            }
        ]
    },
    {
        "section_num": 4,
        "title": "Authentication & Seed Account System",
        "description": "Multi-tier mobile candidate queues, mode-switch protection, and 3-channel event dispatch.",
        "questions": [
            {
                "q_num": 13,
                "question": "How does your 3-Tier Mobile Queue handle conflicting phone number format expectations across 120+ platforms?",
                "target_audience": "Tech Team Lead / Senior Architect",
                "files_involved": "crawler_engine/auth.py, rules/seed_accounts.csv",
                "tech_answer": """Online gambling platforms in India differ drastically in how their backend authentication validates phone numbers:
- Platform Type A strictly requires a plain 10-digit Indian mobile number (e.g. 9876543210) and rejects anything with a country code.
- Platform Type B expects a 12-digit format with country code prefix (e.g. 919876543210).
- Platform Type C requires a leading plus sign (e.g. +919876543210).
- Platform Type D uses account numbers or usernames rather than mobile numbers.

If a crawler guesses only one format, it will fail on 66% of target websites.
In crawler_engine/auth.py, we engineered a 3-Tier Non-Destructive Mobile Format Queue:

```python
candidates = [
    clean_phone[-10:],             # Tier 1: 10-digit format
    f"91{clean_phone[-10:]}",       # Tier 2: 91 + 10-digit format
    f"+91{clean_phone[-10:]}",      # Tier 3: +91 + 10-digit format
]
```

Execution Strategy:
1. The engine attempts Tier 1 first, typing with human cadence and triggering submit.
2. It observes on-screen DOM reactions for 2500ms. If an error toast appears (e.g. 'Invalid phone format', 'Please enter valid 10 digits'), or if the field fails validation regex, it selects the input, clears it (page.keyboard.press('Control+A') + Backspace), and injects Tier 2.
3. If all mobile tiers fail, the crawler switches tabs to the Account / User ID tab and falls back to alphanumeric username authentication.""",
                "simple_answer": """Imagine you have a phone number like 9876543210. 
Some websites demand only the 10 digits. Other websites demand you type '91' in front of it. Others insist on '+91'. If you get it wrong, the website says 'Invalid Phone Number' and won't let you in!

Instead of guessing blindly, our crawler has an automated 3-tier queue:
First, it types the clean 10-digit number.
If the site complains, it erases the box and immediately tries '919876543210'.
If that still fails, it tries '+919876543210'.
And if the site doesn't use phone numbers at all, it automatically clicks the 'Username' tab and logs in with an account ID. 
This guarantees that no matter how picky the website is, our login never gets stuck!""",
                "key_takeaway": "A cascading, non-destructive candidate queue (10-digit -> 91+10-digit -> +91+10-digit -> Username) that dynamically adapts to backend validation rules."
            },
            {
                "q_num": 14,
                "question": "What is the 'Mode-Switch Checkbox Shield', and what fatal crawling bug does it prevent?",
                "target_audience": "Tech Team Lead / Senior Architect",
                "files_involved": "crawler_engine/auth.py",
                "tech_answer": """The 'Mode-Switch Checkbox Shield' is one of the most critical architectural innovations in crawler_engine/auth.py.

The Root Problem:
Many betting and casino platforms require users to accept legal agreements (e.g. 'I am over 18 years old', 'I accept the Terms and Conditions') before the submit button becomes active. Standard automation scripts locate all checkboxes (input[type='checkbox']) and click them if unchecked.

However, Asian white-label gambling templates (widely used by Lotus365, Betbhai9, and Puntit) design their login forms with checkbox elements that are NOT legal agreements. Instead, they use styled checkboxes as authentication mode toggles!
Examples of their labels:
- 'This is the account' (toggles between phone number and username mode)
- 'This is the mobile phone'
- 'Remember login credentials'

When a naive script clicks all checkboxes, it inadvertently clicks 'This is the account'. This instantly flips the form mode, resets the form state, wipes out the phone number the crawler just typed, and breaks the entire login flow.

Our Solution (ensure_terms_and_agreements_checked):
1. Before interacting with any checkbox, the engine inspects the parent label, sibling text, and aria-label.
2. It passes the text through a strict regex blacklist that filters out mode-switching terms:
   re.search(r'(account|mobile|phone|remember|save|password|login\s*mode)', label_text, re.I)
3. It only clicks the checkbox if the text matches explicit legal agreement patterns:
   re.search(r'(18|terms|condition|agreement|policy|service|accept)', label_text, re.I).""",
                "simple_answer": """This was a fascinating bug we discovered. On some Asian gambling websites, the login form has a little checkbox next to the phone number that says 'This is an account ID'. 

If you check that box, the website thinks: 'Oh! The user wants to log in with an Account Name instead of a Phone Number!' and it instantly wipes out the phone number you just typed!

Normal automated tools blindly check every box they see because they think it's the 'I agree to the 18+ Terms of Service' box. When they do that, they erase their own login details and crash!

We built a 'Checkbox Shield'. Our robot reads the label next to every checkbox before touching it. If the text says 'I am 18+' or 'I accept terms', it checks it. But if the text says anything about 'Account mode' or 'Phone mode', our robot strictly leaves it alone. This completely prevented our login fields from getting accidentally wiped!""",
                "key_takeaway": "Regex-driven label filtering that shields mode-switching toggles from accidental clicks while ensuring required 18+ and legal agreements are satisfied."
            },
            {
                "q_num": 15,
                "question": "Why did you build a 3-Channel Submit Pipeline for triggering form submissions?",
                "target_audience": "Tech Team Lead / Senior Architect",
                "files_involved": "crawler_engine/auth.py",
                "tech_answer": """Modern mobile-first Single Page Applications (SPAs) built with Vue 3, Vant UI, and React Mobile often do NOT bind to standard HTML click events. To eliminate the 300ms mobile touch delay on smartphones, modern frontend frameworks bind directly to TouchEvent lifecycle events (touchstart, touchend) or PointerEvent lifecycles (pointerdown, pointerup).

If an automated script calls button.click() via the standard DOM API, the synthetic event might never bubble to the framework's reactive touch handler, resulting in a silent failure where the button visibly highlights but no network request is dispatched.

In crawler_engine/auth.py, we created the Multi-Channel Submit Pipeline:

```python
# Channel 1: Playwright CDP Force Click (bypasses hit-testing/occlusion)
await submit_btn.click(force=True, timeout=2000)

# Channel 2: Full Synthetic DOM Event Lifecycle Dispatch
await submit_btn.evaluate('''el => {
    ['pointerdown', 'mousedown', 'pointerup', 'mouseup', 'click'].forEach(evt => {
        el.dispatchEvent(new MouseEvent(evt, { bubbles: true, cancelable: true, view: window }));
    });
}''')

# Channel 3: Physical Coordinate Bounding-Box Mouse Click
box = await submit_btn.bounding_box()
if box:
    await page.mouse.click(box['x'] + box['width'] / 2, box['y'] + box['height'] / 2)
```

By firing across all three channels simultaneously, the submission is guaranteed to trigger whether the underlying framework listens to DOM click, pointer lifecycles, or physical viewport coordinates.""",
                "simple_answer": """Have you ever tapped a button on your phone, and even though you heard the click sound, nothing happened because the screen was waiting for a finger-release gesture?

Modern mobile gambling apps are built for smartphones. They don't listen for a standard computer mouse click; they listen for finger-touch events like 'finger touched the glass' and 'finger lifted off the glass'. When a standard computer robot sends a simple mouse click, the website completely ignores it!

We built a 3-Channel Submit System that presses the button in three different ways all at once:
1. It uses Chrome's internal engine to force a click through.
2. It sends the exact chain of touch signals that a real finger creates (touch down, touch up, click).
3. It physically moves the mouse to the exact center coordinates of the button and clicks.
No matter what framework the website was programmed in, one of these three channels is guaranteed to trigger the form!""",
                "key_takeaway": "Simultaneous 3-channel event dispatch (CDP force click + synthetic pointer/mouse event sequence + physical bounding-box coordinate click) that overcomes mobile touch listeners."
            },
            {
                "q_num": 16,
                "question": "How do you handle compound or split phone inputs with country dial-code dropdowns?",
                "target_audience": "Tech Team Lead / Senior Architect",
                "files_involved": "crawler_engine/auth.py",
                "tech_answer": """A common trap in international betting platforms is the split phone input layout:
```html
<div class="phone-input-group">
  <div class="country-prefix">[ 🇮🇳 +91 ▾ ]</div>
  <input type="tel" class="mobile-number" placeholder="Enter Phone Number" />
</div>
```

If a crawler searches for input[type='tel'] or input[name*='phone'], or clicks the first element inside the phone container, it frequently clicks the country code trigger box. This opens a modal list of 200 countries, obscuring the screen, while typing into the prefix box either fails or enters the phone number into a non-functional search input.

Our Solution (Split Phone Input Sibling Resolver):
1. Container Identification: Detects container elements matching .phone-box, .mobile-wrap, .prefix-input.
2. Sibling Traversal:
   - Explicitly checks whether the matched element is a read-only trigger or dropdown button.
   - If true, traverses DOM siblings to locate the adjacent <input> field specifically designated for the subscriber number:
     sibling_input = await trigger_el.evaluate_handle('el => el.nextElementSibling?.querySelector("input") || el.parentElement.querySelector("input:not([readonly])")')
3. Verification: Ensures the target input is visible, enabled, and non-readonly before clearing and typing the seed mobile number.""",
                "simple_answer": """On many websites, the phone number box is split into two halves: the left half has the Indian flag with '+91', and the right half is where you actually type your 10 digits.

Simple bots often click the left half by mistake! This causes a giant list of all the countries in the world to pop open on the screen, covering up the whole page and ruining the login.

Our system has a 'Split Input Sibling Resolver'. It recognizes when a box is just the country flag picker, ignores it, and automatically slides over to the actual text box next to it. It types the 10-digit number directly into the right box without accidentally opening the country picker modal!""",
                "key_takeaway": "DOM sibling traversal that isolates editable subscriber inputs from adjacent read-only country code selector dropdowns."
            }
        ]
    },
    {
        "section_num": 5,
        "title": "Cashier & Financial Deposit Traversal",
        "description": "4-hub cascading navigation, 3-level form self-healing, and dynamic payment triggering.",
        "questions": [
            {
                "q_num": 17,
                "question": "Describe your 4-Hub Cashier Navigation strategy. Why is a cascading discovery hierarchy necessary?",
                "target_audience": "Tech Team Lead / Senior Architect",
                "files_involved": "crawler_engine/cashier.py",
                "tech_answer": """Across 120+ gambling platforms, there is zero standardization for where the cashier/deposit interface is located. White-label software providers (e.g. BetConstruct, Digitain, custom Chinese/Vietnamese templates) position deposit triggers in completely different architectural UI layers.

To achieve 100% traversal reliability without hardcoding website-specific scripts, crawler_engine/cashier.py implements a 4-Hub Cascading Priority Architecture:

1. Hub 1: Direct On-Screen Action Triggers
   - Scans the visible header and hero banners for direct multilingual deposit buttons:
     ['Deposit', 'Recharge', 'Add Cash', 'Top Up', 'Pay', '充值', 'Nạp tiền', 'जमा करें'].
2. Hub 2: Bottom Navigation Bar (Mobile / PWA Viewports)
   - Mobile SPAs typically anchor navigation to a fixed bottom toolbar. The crawler searches for:
     ['Wallet', 'Account', 'Mine', 'Me', 'Profile', '我的', 'Ví'].
   - Once the wallet view opens, it executes a secondary search for deposit triggers.
3. Hub 3: Side Navigation Drawer / Hamburger Menu
   - If no direct button or bottom nav exists, the crawler locates and expands side menus (.menu-btn, .hamburger, button[aria-label='menu']) and searches the drawer tree for 'Banking', 'Cashier', or 'Deposit'.
4. Hub 4: Direct SPA Hash Route Injection
   - As an ultimate fallback, if all visual triggers fail, the engine directly navigates the client-side router to known canonical cashier paths:
     ['/#/wallet/recharge', '/#/deposit', '/#/cashier', '/user/deposit', '/account/recharge'].""",
                "simple_answer": """Imagine you walk into 120 different gambling websites, and every single one hides its cash register in a different spot. 
On Site A, there's a big red 'Deposit' button at the top.
On Site B, there is no button at the top, but there's a 'Wallet' tab at the bottom of the phone screen.
On Site C, you have to click a three-line menu icon on the side to find 'Banking'.
And on Site D, the button is completely hidden!

Our crawler uses a 4-Hub priority search:
1. Hub 1: It looks for obvious 'Deposit' or 'Add Cash' buttons on screen.
2. Hub 2: If none exist, it checks the bottom navigation bar for 'Wallet' or 'Mine'.
3. Hub 3: If still not found, it opens the side menu drawer.
4. Hub 4: If all else fails, it types the secret deposit web address (like '/#/deposit') straight into the browser bar.
Because it checks all 4 hubs in order, our robot finds the cashier on virtually every gambling site in existence!""",
                "key_takeaway": "A resilient 4-hub cascading discovery engine (Direct -> Bottom Nav -> Side Drawer -> Route Injection) ensuring zero failure in locating deposit interfaces."
            },
            {
                "q_num": 18,
                "question": "How does the 3-Level Form Self-Healing Engine prevent deposit submission failures?",
                "target_audience": "Tech Team Lead / Senior Architect",
                "files_involved": "crawler_engine/cashier.py",
                "tech_answer": """When a crawler enters a cashier, simply clicking 'Deposit' will almost always fail because modern deposit forms enforce strict client-side validation rules. For example, a channel must be selected, an amount must be chosen, or mandatory KYC fields (e.g. sender's full name, email) must be filled.

To solve this, crawler_engine/cashier.py executes a 3-Level Self-Healing Form Engine:

1. Level 1: Pre-Submit Form Audit
   - Channel Sweeper: Identifies unselected payment channel pills/radios (UPI-QR, Paytm, IMPS, USDT) and forces selection of the primary UPI channel.
   - Amount Injector: Scans for amount chips (₹100, ₹500, ₹1000). If disabled, it targets input[placeholder*='Amount'] or input[type='number'], clears it, and injects a valid minimum test amount (₹100).
2. Level 2: Post-Submit Error Reader & Dynamic Remediation
   - After dispatching the submit event, the engine actively reads the DOM for error banners, red border classes, or toast alerts:
     * If 'Please enter sender name' appears -> Generates and types a synthetic Indian compliant name ('Rahul Sharma').
     * If 'Enter 10-digit mobile' appears -> Types the registered seed phone number.
     * If 'Minimum deposit is ₹500' appears -> Updates the amount field to ₹500 and re-submits.
3. Level 3: Stuck Detection & Channel Alternative Sweep
   - If after submission no payment payload, QR code, or gateway URL renders within 6 seconds (e.g. because the specific payment channel is down), the engine switches to the next available channel (e.g. from 'UPI-Fast' to 'UPI-QR-2' or 'Bank Transfer') and repeats the cycle.""",
                "simple_answer": """When you try to make a deposit on a gambling website, the form won't let you submit if you leave anything blank. For example, it might say 'You must pick an amount' or 'You forgot to type your full name'.

A normal script would get stuck right there and fail.
Our crawler has a 3-Level Self-Healing Doctor built in:
1. Level 1 (Prevention): Before clicking submit, it automatically picks 'UPI', clicks the '₹500' button, and makes sure the form looks ready.
2. Level 2 (Error Fixing): If the website pops up an error saying 'Please enter sender name', our system reads that error, types a valid name into the empty box, and clicks submit again!
3. Level 3 (Alternative Plan): If a particular payment channel is broken or frozen, after 6 seconds our robot says 'Okay, this channel isn't working, let me switch to UPI Channel 2'. 
This self-healing loop keeps trying until the payment screen finally displays!""",
                "key_takeaway": "An intelligent 3-tier self-healing cycle (pre-audit -> error reading -> stuck alternative sweep) that automatically satisfies dynamic form requirements."
            },
            {
                "q_num": 19,
                "question": "How do you detect and trigger live payment rails (UPI QR codes, bank accounts, crypto wallets)?",
                "target_audience": "Tech Team Lead / Senior Architect",
                "files_involved": "crawler_engine/cashier.py, crawler_engine/runner.py, engine/crypto_support.py",
                "tech_answer": """Detecting and triggering live payment rails requires coordinating DOM interaction, computer vision, and network listeners:

1. Triggering the Rail:
   - In cashier.py, once the amount and channel are selected, the multi-channel submit pipeline triggers the deposit request.
   - This causes the platform to generate a dynamic order and render a dynamic payment gateway page.

2. Visual Rail Detection:
   - The engine monitors the DOM for payment UI containers: .qr-box, #qrcode, img[src*='qr'], .bank-details, .crypto-address.
   - For UPI QR codes, it captures an immediate high-resolution proof frame and feeds it to pyzbar and OpenCV's WeChat QR detector to decode the raw upi://pay?pa=... intent string.
   - For Bank Accounts, it parses structured tables for Account Number, IFSC Code, Beneficiary Name, and Bank Name.
   - For Crypto, engine/crypto_support.py identifies TRC-20 (Tron) addresses starting with 'T' (length 34) and BEP-20/ERC-20 addresses starting with '0x' (length 42).

3. Network Rail Interception:
   - Simultaneously, runner.py captures the raw JSON response payload from the payment aggregator, extracting the raw VPA and order ID even before the image finishes rendering.""",
                "simple_answer": """The main goal of our investigation is to catch the illegal bank account or UPI QR code where players send their money.

When our robot clicks 'Deposit', the gambling site connects to its payment gateway.
Our system captures the evidence in three simultaneous ways:
1. It spots the QR code on the screen, takes a high-res photo, and decodes the UPI address (e.g. merchant@icici).
2. If the site displays a bank account instead, it reads the Account Number, IFSC code, and Beneficiary Name.
3. If the site accepts cryptocurrency, it validates the USDT Tron or Ethereum wallet address.
4. And at the exact same moment, its network wiretap grabs the raw data from the server. 
All of this is saved with exact second-by-second timestamps to prove where the money goes!""",
                "key_takeaway": "Multi-modal payment rail harvesting combining visual QR decoding, OCR entity parsing, and asynchronous network JSON payload interception."
            }
        ]
    },
    {
        "section_num": 6,
        "title": "Social Footprint & Legal Intelligence Harvesting",
        "description": "Dual-stage social harvesting, pre-dismissal promo QR hunting, and offshore license extraction.",
        "questions": [
            {
                "q_num": 20,
                "question": "What is Dual-Stage Social Harvesting, and why can't you collect all social intelligence on the public landing page?",
                "target_audience": "Tech Team Lead / Senior Architect",
                "files_involved": "crawler_engine/social_harvester.py",
                "tech_answer": """Gambling operators maintain two completely distinct tiers of communication channels:

1. Public Front Channels: Displayed on the public landing page or footer. These are generic promotional handles (e.g. an Instagram page, public marketing Telegram channel, or generic SEO landing page).
2. Private Operational & Cashier Support Channels: These are hidden strictly behind authentication. Inside the member dashboard, user profile, or deposit cashier, operators provide direct links to VIP Telegram handles, private payment agent WhatsApp numbers, and dedicated dispute resolution channels. These private channels are where illegal transactions and customer disputes are managed.

Our Dual-Stage Architecture (crawler_engine/social_harvester.py):
- Stage 1 (Pre-Login / Public): Executes immediately after landing page load. Scans all <a> tags, footer hrefs, and embedded scripts for public Telegram, WhatsApp, Instagram, YouTube, and Facebook links.
- Stage 2 (Post-Login / Authenticated Member): Executes immediately after successful login and inside the cashier. Traverses member drawer links, support widgets, and profile drawers to extract private VIP support handles.
- Deduplication & Normalization: Merges both stages into forensic_store['social_intelligence'], tagging each handle with its visibility context ('Public Landing' vs 'Post-Login VIP Support') for clear evidentiary distinction in court reports.""",
                "simple_answer": """Gambling sites have two completely different faces:
The Public Face: When you first visit the homepage, you see their public Instagram or YouTube channel designed for advertising.
The Secret Face: The real action happens behind the login curtain! Once you log in, inside the user profile and cashier, they show you their secret VIP Telegram channels and direct WhatsApp phone numbers for illegal payment agents.

If you only scan the front page like a basic scraper, you completely miss the private VIP phone numbers where the actual crimes take place!

Our crawler uses Dual-Stage Harvesting:
Stage 1 scans the front door before logging in.
Stage 2 goes inside the VIP member area after logging in and grabs the private agent phone numbers and Telegram channels.
Both are saved and neatly labeled in the final evidence report!""",
                "key_takeaway": "Dual-stage harvesting capturing public marketing channels on landing pages and private VIP operational/agent handles hidden behind authentication."
            },
            {
                "q_num": 21,
                "question": "Why do you inspect promotional dialogs for QR codes BEFORE dismissing them?",
                "target_audience": "Tech Team Lead / Senior Architect",
                "files_involved": "crawler_engine/apk_hunter.py",
                "tech_answer": """When visiting gambling platforms, promotional modal popups appear immediately (e.g. 'Daily Deposit Bonus', 'VIP Telegram Group', 'Download our Android APK for ₹500 Free'). 

Standard automated crawlers treat popups as visual blockers and aggressively click the 'X' or 'Close' button to clear the viewport for navigation.
However, in illegal gambling investigations, promotional popups frequently contain:
1. Direct Crypto USDT deposit QR codes.
2. QR codes linking to secret VIP Telegram channels.
3. QR codes triggering direct APK download streams.

If the crawler dismisses the popup first, that visual evidence is permanently destroyed, and the session video will not contain proof of those operator channels.
In crawler_engine/apk_hunter.py (scan_and_dismiss_promo_dialogs):
1. The engine detects active modal dialog containers (.modal, .popup, .dialog, .van-popup).
2. It crops all <img>, <canvas>, and CSS background-image elements inside the modal.
3. It passes them through pyzbar and OpenCV QR decoders.
4. If a valid UPI, Crypto, Telegram, or APK URL is decoded, it captures a high-resolution proof frame and persists the entity.
5. ONLY after all images have been audited does the engine safely click the close button.""",
                "simple_answer": """When you open a betting website, big annoying popup ads immediately appear on the screen. Most computer programs just hit the 'Close' button as fast as possible to get them out of the way.

But in cyber investigations, those popups are pure gold! They often contain QR codes for secret VIP Telegram groups, cryptocurrency deposit addresses, or special app download links. If you close the popup immediately, that evidence is gone forever!

Our crawler inspects the popup first: it scans every picture inside the popup with its QR code scanner, captures photos of any bank or Telegram details, saves the proof, and only then clicks the 'X' button to close the popup.""",
                "key_takeaway": "Pre-dismissal computer vision scanning that captures ephemeral promotional QR codes and payment evidence before modal dialogs are closed."
            },
            {
                "q_num": 22,
                "question": "How does the legal harvester scrape regulatory licenses (Curaçao, Malta) and company entities?",
                "target_audience": "Tech Team Lead / Senior Architect",
                "files_involved": "crawler_engine/legal_harvester.py",
                "tech_answer": """Illegal gambling platforms operating in India attempt to project legitimacy by claiming offshore regulatory licenses, most commonly from:
- Curaçao eGaming: Antillephone N.V. (License 8048/JAZ), Gaming Curaçao (365/JAZ), Curaçao Interactive Licensing (5536/JAZ).
- Malta Gaming Authority (MGA): MGA/B2C/... licenses.
- Anjouan, Kahnawake, Isle of Man, Costa Rica.

Our Legal Harvesting Engine (crawler_engine/legal_harvester.py):
1. Footer Journey: Executes a smooth, progressive scroll journey to the bottom of the page, triggering dynamic lazy-loading listeners on modern SPAs.
2. Structural Text Parsing:
   - Scrapes footer blocks, copyright strings, and 'About Us' / 'Terms & Conditions' / 'Responsible Gaming' links.
   - Applies strict regex patterns matching international license serial numbers:
     re.findall(r'(?:license\s*(?:no\.?|number)?[:\s]*)?([0-9]{3,5}\s*/\s*[A-Z]{3,5})', text, re.I)
     re.findall(r'MGA/[A-Z0-9]+/[0-9]+/[0-9]+', text)
3. Operating Entity Extraction:
   - Extracts registered corporate names (e.g. 'Operated by Radent BV', 'Owned and operated by Flutter Entertainment Ltd') and registered business addresses in Willemstad, Sliema, or San José.
4. License Seal Verification:
   - Detects clickable regulatory validator seals (e.g. validator.curacao-egaming.com) and records the destination URL as proof of operator claims.""",
                "simple_answer": """To trick users into thinking they are completely legal, betting sites put small text at the bottom of their websites claiming: 'We are licensed by the Government of Curaçao or Malta, operated by XYZ Company in Costa Rica'.

Our crawler takes a journey down to the very bottom of the website:
1. It smoothly scrolls all the way down so the footer appears.
2. It reads the small print at the bottom and clicks 'About Us'.
3. It uses text search patterns to grab the exact offshore gambling license numbers, the parent company's name, and their registered overseas address.

This information is crucial for law enforcement to identify the offshore corporate syndicate running the platform!""",
                "key_takeaway": "Automated footer journeys and regex-driven regulatory scrapers that capture offshore gambling license serials, parent entities, and registered business addresses."
            },
            {
                "q_num": 23,
                "question": "What is the 'WAF Sanitization Filter', and how does it prevent false positive operator identification?",
                "target_audience": "Tech Team Lead / Senior Architect",
                "files_involved": "crawler_engine/legal_harvester.py",
                "tech_answer": """When scraping text for legal entities, operating companies, and infrastructure data, naive scrapers frequently produce catastrophic false positives by scraping Web Application Firewall (WAF) and Content Delivery Network (CDN) notices.

For example, if Cloudflare presents a challenge page or if a footer includes technical protection notices, a naive regex matching 'Protected by...' or 'Operated by...' might extract:
- 'Cloudflare, Inc.' as the gambling operator!
- 'Ray ID: 87b2c91a0f' as the gambling license!
- 'Akamai Technologies' or 'Amazon CloudFront' as the corporate owner.

In crawler_engine/legal_harvester.py, we implemented the WAF Sanitization Filter:
1. Infrastructure Blacklist: Maintains an explicit blacklist of CDN, WAF, hosting, and security infrastructure keywords:
   ['cloudflare', 'ray id', 'akamai', 'fastly', 'amazon cloudfront', 'ddos-guard', 'sucuri', 'incapsula', 'google trust services', 'lets encrypt'].
2. Sanitization Pipeline:
   - Before any text block or entity candidate is accepted as an operator name or license, it is checked against the blacklist.
   - If an infrastructure term is detected, the candidate is discarded or re-routed to the technical infrastructure section (server_ip, cdn_provider) rather than operator_identity.
This guarantees that legitimate cyber-security infrastructure is never misidentified as a gambling syndicate in court reports.""",
                "simple_answer": """If you tell a computer to look for words like 'Protected by...' or 'Managed by...', it might read the security notice at the bottom of the page that says 'Protected by Cloudflare' and stupidly conclude that Cloudflare is running the illegal casino!

That would be a disastrous mistake in a police report.
We built a 'WAF Sanitization Filter'. It knows the names of all major Internet security providers like Cloudflare, Akamai, and Amazon. If it sees those names, it says: 'Stop! That's just the security shield, not the illegal betting company!' It filters them out completely, making sure our report only names the true gambling operators.""",
                "key_takeaway": "Strict blacklist filtering preventing infrastructure providers (Cloudflare, Akamai) from being misidentified as gambling operators."
            },
            {
                "q_num": 24,
                "question": "How does the APK Hunter discover and intercept Android mobile application download streams?",
                "target_audience": "Tech Team Lead / Senior Architect",
                "files_involved": "crawler_engine/apk_hunter.py",
                "tech_answer": """Google Play prohibits real-money gambling apps in India. Consequently, betting platforms distribute their mobile apps via direct APK downloads hosted on third-party CDNs or S3 buckets.

Our APK Hunter Architecture (crawler_engine/apk_hunter.py):
1. Selector Traversal:
   - Scans DOM for APK download links and buttons: a[href$='.apk'], a[href*='download'], button:has-text('Download App'), .app-download-btn.
2. Download Event Interception:
   - Binds to Playwright's download event:
     async with page.expect_download() as download_info:
         await download_btn.click()
     download = await download_info.value
   - Captures the canonical source download URL (e.g. https://cdn.betapp.xyz/apps/v2.1/lotus.apk).
3. APK Stream Telemetry:
   - Without necessarily saving multi-gigabyte files to disk, the hunter executes an HTTP HEAD request against the download URL to capture: Content-Length (file size), Last-Modified, and Server headers.
   - For smaller APKs (<50MB), it downloads the payload, computes the cryptographic SHA-256 hash, and extracts Android package metadata (package_name, version_code).""",
                "simple_answer": """Google Play Store bans illegal gambling apps, so betting platforms tell users: 'Click here to download our secret Android App (.apk file) directly!'

Our APK Hunter hunts for these hidden app links:
1. It spots download buttons like 'Install Android App' or links ending in '.apk'.
2. When it clicks download, it intercepts the download stream to see where the app is being hosted.
3. It records the file size, server location, and computes a cryptographic digital fingerprint (SHA-256 hash) of the app.
This gives law enforcement the exact proof needed to issue takedown notices to hosting providers!""",
                "key_takeaway": "Playwright download event interception that captures direct APK distribution URLs, CDN hosting endpoints, and file SHA-256 hashes."
            }
        ]
    },
    {
        "section_num": 7,
        "title": "Video Recording & Forensic Vision Engine",
        "description": "1 FPS sampling, scene stabilization, dual-pass OCR, and dual-engine QR decoding.",
        "questions": [
            {
                "q_num": 25,
                "question": "Why did you choose 1 FPS video sampling instead of processing every video frame (30-60 FPS)?",
                "target_audience": "Tech Team Lead / Senior Architect",
                "files_involved": "extractframes.py, generate_manager_report.py",
                "tech_answer": """We conducted an empirical benchmark study evaluating video extraction across 0.5 FPS, 1 FPS, 2 FPS, 5 FPS, and 10 FPS on full-session browser recordings (documented in generate_manager_report.py):

Key Empirical Metrics:
- 10 FPS: Generated 1,800 frames for a 3-minute video. Total processing time was ~8 minutes. OCR and QR detection accuracy was 99.4%, but 96% of frames were redundant duplicate states. CPU utilization spiked to 100%, making real-time processing impossible.
- 5 FPS: Generated 900 frames; ~4.2 minutes processing time.
- 2 FPS: Generated 360 frames; ~1.8 minutes processing time.
- 1 FPS (The Optimal Forensic Standard): Generated exactly 180 frames (1 frame per second). Total processing time was only 48 seconds—a 10x speedup over 10 FPS. QR detection and entity accuracy remained at 99.1% because web interactions (modals, QR displays, form submissions) persist on screen for at least 2–5 seconds.
- 0.5 FPS: Missed rapid transient error toasts (which often appear for only 1.5 seconds).

Therefore, 1 FPS provides the perfect mathematical equilibrium between computational throughput, memory efficiency, and forensic completeness. Furthermore, 1 FPS guarantees that frame index N directly maps to exact video second timestamp N (e.g. Frame 84 = 01 mins 24 secs), simplifying courtroom timestamp attribution.""",
                "simple_answer": """A normal video has 30 or 60 pictures (frames) every single second. A 3-minute video has over 5,400 pictures!

If our AI had to read every single picture with OCR and QR scanners, it would take over 10 minutes, overheat the computer, and waste 95% of its time looking at identical screens where nothing changed.

We ran comprehensive benchmark tests and proved that sampling at exactly 1 picture per second (1 FPS) is the sweet spot:
1. It reduces processing time from 10 minutes down to just 45 seconds!
2. It catches 99.1% of all evidence, because when a QR code or deposit screen appears, it stays visible for several seconds.
3. Best of all, it makes time math super simple: Picture #84 is exactly 1 minute and 24 seconds into the video, making it easy for a judge or police officer to verify!""",
                "key_takeaway": "An empirical benchmark balance: 1 FPS delivers 10x faster processing than 10 FPS while retaining 99.1% forensic entity accuracy and 1:1 second-to-frame timestamp mapping."
            },
            {
                "q_num": 26,
                "question": "Explain your Dual-Pass OCR architecture. How does it balance speed with high-accuracy bounding boxes?",
                "target_audience": "Tech Team Lead / Senior Architect",
                "files_involved": "extractframes.py",
                "tech_answer": """A major challenge in video forensics is that full-frame OCR using standard Tesseract configurations is either too slow or misses small, isolated text elements (e.g. floating balance numbers, small IFSC codes).

In extractframes.py, we implemented a Dual-Pass OCR Architecture:

1. Pass 1: Global Macro Scan (Sparse Text Detection)
   - Runs Tesseract OCR on the entire 1920x1080 frame with Page Segmentation Mode --psm 11 (sparse text).
   - This pass quickly identifies text clusters, header bars, and general layout labels in ~120ms.
   - If keyword matching detects potential regulatory signals (e.g. 'Deposit', 'Bank', 'Account', 'UPI', 'Teen Patti'), it computes the bounding coordinates of that Region of Interest (ROI).

2. Pass 2: Targeted Micro ROI Crop & Preprocessing
   - Crops the specific ROI bounding box from the high-resolution frame.
   - Applies computer vision preprocessing:
     * Lanczos bicubic upscaling (2x).
     * Contrast Limited Adaptive Histogram Equalization (CLAHE).
     * Adaptive Otsu thresholding to turn messy textured backgrounds into crisp black text on white backgrounds.
   - Runs Tesseract with --psm 6 (Assume a single uniform block of text) and image_to_data() to obtain word-level spatial bounding boxes (left, top, width, height) and confidence scores.

This dual-pass method avoids expensive high-resolution thresholding across the entire 1080p frame while achieving 99.8% precision on critical financial text.""",
                "simple_answer": """Imagine you are looking at a giant newspaper. 
If you read every single word with a magnifying glass from top to bottom, it would take you an hour. 

Instead, humans use a two-step approach:
Pass 1 (The Quick Glance): You quickly scan the page to see where the banking or sports betting section is.
Pass 2 (The Magnifying Glass): Once you spot the deposit box, you zoom in with a magnifying glass, clean up the lighting, and read every letter and number with 100% precision.

Our AI does the exact same thing: Pass 1 scans the whole screen in a fraction of a second to find where the action is; Pass 2 zooms into the payment box, cleans up the picture, and reads the bank account numbers with zero mistakes!""",
                "key_takeaway": "Dual-pass OCR combining a fast global sparse scan (--psm 11) with targeted, preprocessed ROI crops (--psm 6) for precise spatial word coordinates."
            },
            {
                "q_num": 27,
                "question": "How does the Dual-Engine QR Scanner (pyzbar + OpenCV WeChat QR) handle low-contrast or dark-mode QR codes?",
                "target_audience": "Tech Team Lead / Senior Architect",
                "files_involved": "engine/qr_scanner.py",
                "tech_answer": """UPI dynamic payment QR codes on gambling sites are frequently styled with dark-mode themes, custom neon colors, or small dimensions, which causes standard open-source decoders to fail.

Our Dual-Engine QR Scanner Architecture (engine/qr_scanner.py):

1. Primary Engine: pyzbar
   - Extremely fast C-based bar/QR decoder.
   - Processes the raw grayscale frame. If the QR code is standard high-contrast black-on-white, pyzbar decodes the payload in <10ms.

2. Secondary Fallback Engine: OpenCV WeChat QR Detector + CLAHE
   - If pyzbar returns no findings, the engine invokes OpenCV's WeChat QR detector (cv2.wechat_qrcode_WeChatQRCode). WeChat's deep neural network model was trained on millions of distorted, real-world mobile camera photos.
   - Preprocessing Pipeline:
     * Normalizes image dimensions and applies Contrast Limited Adaptive Histogram Equalization (CLAHE: clipLimit=3.0, tileGridSize=(8,8)) to amplify faded dark-mode QR patterns.
     * Inverts the image (cv2.bitwise_not) if the background is dark and the QR modules are light.
     * Detects QR corners and decodes the payload.

3. UPI Intent Normalization:
   - Once decoded, the payload is validated against UPI intent specifications (upi://pay?pa=...&pn=...&am=...). The engine parses merchant name, VPA, and pre-set amounts into structured fields.""",
                "simple_answer": """Many gambling websites use sleek dark-mode designs with dark grey backgrounds, neon colors, or tiny QR codes. Traditional QR scanners like pyzbar get confused because they only look for crisp black squares on pure white paper.

We built a Dual-Engine Scanner:
Engine 1 (The Speedster): It uses pyzbar to check for standard QR codes in a split second.
Engine 2 (The AI Specialist): If Engine 1 misses because of dark lighting or low contrast, it automatically hands the image to OpenCV's WeChat QR detector. It enhances the contrast, flips dark colors into bright white, and uses a specialized neural network designed to read blurry or stylized QR codes.

Thanks to this dual engine, we can read virtually any payment QR code, even if it's tiny, dark, or distorted!""",
                "key_takeaway": "A dual-tier decoder combining fast pyzbar scanning with OpenCV's deep-learning WeChat QR detector and CLAHE contrast enhancement for dark-mode resiliency."
            },
            {
                "q_num": 28,
                "question": "How do you classify gambling activities (Sportsbooks vs Live Casinos vs Crash Games) from video frames?",
                "target_audience": "Tech Team Lead / Senior Architect",
                "files_involved": "engine/betting_classifier.py, rules/bettingSignals.json",
                "tech_answer": """Video recordings must be classified into specific legal categories of gambling to prove violations of the Public Gambling Act and state-specific online gaming bans.

In engine/betting_classifier.py, frames are classified using a multi-signal scoring model backed by rules/bettingSignals.json:

1. Sportsbook & Cricket Exchanges:
   - Detects betting market indicators: 'Back', 'Lay', 'Match Odds', 'Bookmaker', 'Fancy', 'Toss', 'Session', 'Over/Under', 'IPL', 'Test Match'.
   - Identifies exchange UI layouts (blue 'Back' columns, pink 'Lay' columns).
2. Live Casino & Indian Card Games:
   - Detects traditional Indian gambling titles: 'Teen Patti', 'Andar Bahar', 'Dragon Tiger', 'Jhandi Munda', 'Rummy', 'Roulette', 'Baccarat', 'Blackjack'.
   - Live Dealer Identification: Scrapes video stream overlays for live card deck distributions and dealer video feeds.
3. Fast Crash / Instant Multiplier Games:
   - Detects instant RNG gambling games: 'Aviator', 'Spaceman', 'JetX', 'Mines', 'Crash', with multiplier indicators ('1.50x', '10.2x').
4. Third-Party Game Provider Attribution:
   - Flags watermarks and UI branding from major B2B casino software syndicates: Evolution Gaming, Pragmatic Play, Ezugi, Spribe, Super Spade Games, Sexy Baccarat.
   - Proves that the platform is offering commercial real-money gambling games provided by licensed international software aggregators.""",
                "simple_answer": """In court, you can't just say 'this looked like a bad website'. You have to prove exactly what kind of illegal gambling was taking place.

Our vision AI looks for specific clues on the screen and categorizes them into 4 distinct buckets:
1. Sports Betting: Flags cricket betting terms like 'Back & Lay odds', 'IPL match winner', and 'Fancy bets'.
2. Indian Card Games: Flags popular games like 'Teen Patti' and 'Andar Bahar'.
3. Fast Crash Games: Flags high-speed gambling games like 'Aviator' where a plane flies and a multiplier ticks up (e.g. 2.5x).
4. International Game Providers: Identifies famous casino software logos like 'Evolution Gaming' or 'Pragmatic Play'.

This provides undeniable proof in police reports of the exact illegal games being operated.""",
                "key_takeaway": "Multi-signal text and layout classification categorizing sportsbooks, live Indian card games, fast crash games, and B2B provider attribution."
            },
            {
                "q_num": 29,
                "question": "How does the Frame Annotator draw color-coded bounding boxes on evidence frames?",
                "target_audience": "Tech Team Lead / Senior Architect",
                "files_involved": "engine/frame_annotator.py",
                "tech_answer": """Raw screenshots are insufficient for legal evidence because judges and investigating officers cannot easily spot where a tiny bank account number or UPI ID is located on a busy webpage.

In engine/frame_annotator.py, we generate highlighted, court-admissible proof frames:

1. Coordinate Mapping:
   - Tesseract's image_to_data() provides word-level bounding boxes: (x, y, w, h).
2. Domain-Specific Color Coding:
   - Green (0, 255, 0): Financial Entities (UPI VPAs, Bank Account numbers, IFSC codes, Crypto addresses).
   - Blue (255, 0, 0): Gaming & Casino Evidence (Sportsbook odds, Teen Patti tables, Game Provider logos).
   - Red (0, 0, 255): Authentication & Identity (Seed mobile numbers, Member Usernames, KYC details).
3. OpenCV Annotation Rendering:
   - Uses cv2.rectangle() with a 3px stroke to draw non-occluding bounding boxes around flagged keywords.
   - Renders a semi-transparent filled background label box above the rectangle (cv2.addWeighted) containing the category name.
   - Puts antialiased text (cv2.putText with FONT_HERSHEY_SIMPLEX) indicating the exact matched entity and detection confidence.
4. Cryptographic Stamping:
   - Stamps the exact video timestamp (e.g. '01 mins 24 secs') and the frame's SHA-256 hash in the top-right corner header block.""",
                "simple_answer": """If you hand a judge a screenshot of a crowded website with 100 buttons, they won't know where to look.

Our Frame Annotator acts like a digital yellow highlighter:
- Green boxes highlight the bank accounts and UPI IDs.
- Blue boxes highlight the betting games and cricket odds.
- Red boxes highlight the login username and phone number.

It draws neat colored boxes right around the evidence, adds a clean label above it, and stamps the exact video timestamp and digital fingerprint in the corner. Anyone looking at the picture can immediately see the proof in two seconds!""",
                "key_takeaway": "Domain-categorized OpenCV bounding box overlays (Green for Financial, Blue for Gaming, Red for Auth) with cryptographic timestamp stamps."
            }
        ]
    },
    {
        "section_num": 8,
        "title": "Forensic Entity Extraction & Attribution",
        "description": "UPI VPA handles, IFSC bank validation, TRC-20 crypto parsing, and Section 65B compliance.",
        "questions": [
            {
                "q_num": 30,
                "question": "How do you extract, validate, and normalize UPI Virtual Payment Addresses (VPAs)?",
                "target_audience": "Tech Team Lead / Senior Architect",
                "files_involved": "engine/entity_extractor.py",
                "tech_answer": """UPI Virtual Payment Addresses (VPAs) follow the general syntax username@bankhandle. However, naive regex matching creates massive false positives with email addresses (e.g. support@platform.com) or misses valid VPAs with unusual bank handles.

In engine/entity_extractor.py:
1. Regex Pattern Matching:
   - Matches candidate tokens using word-boundary regex: [a-zA-Z0-9.\\-_]{2,256}@[a-zA-Z]{2,64}
2. Banking Handle Whitelist & Email Disambiguation:
   - Validates the suffix handle (@bank) against an active registry of 140+ certified Indian PSP bank handles:
     ['@okhdfcbank', '@okaxis', '@okicici', '@oksbi', '@paytm', '@ybl', '@ibl', '@axl', '@apl', '@barodampay', '@ptyes', '@ptsbi'].
   - Explicitly rejects standard email domains (['@gmail.com', '@yahoo.com', '@outlook.com', '@hotmail.com', '@proton.me']).
3. UPI Intent URL Decoding:
   - Parses deep-link query parameters from decoded QR codes:
     upi://pay?pa=merchant.pay@okhdfcbank&pn=Royal%20Enterprises&am=500.00&cu=INR
   - Extracts: pa (Payee Address / VPA), pn (Payee Merchant Name), am (Transaction Amount), and tr (Transaction Reference ID).
4. Normalization:
   - Lowercases handles, strips trailing dots, and deduplicates records while preserving the earliest video timestamp and proof frame where the VPA appeared.""",
                "simple_answer": """A UPI ID looks just like an email address (e.g. payment@okhdfcbank vs support@gmail.com). If your code isn't smart, it will mistake regular customer support emails for bank accounts!

Our Entity Extractor has a built-in dictionary of over 140 real Indian banking handles like @paytm, @okhdfcbank, @ybl, and @sbi.
1. When it sees an '@' symbol, it checks if the ending is a certified Indian banking handle.
2. It immediately ignores standard emails like @gmail.com or @yahoo.com.
3. If it decodes a UPI QR code, it pulls out the receiver's name and pre-set deposit amount.
4. It deduplicates everything so the police get a clean list of unique banking targets.""",
                "key_takeaway": "Certified PSP banking handle whitelisting and UPI deep-link URL parameter parsing that eliminates email false positives."
            },
            {
                "q_num": 31,
                "question": "How do you validate Indian Bank Account numbers and IFSC codes to ensure zero false positives?",
                "target_audience": "Tech Team Lead / Senior Architect",
                "files_involved": "engine/entity_extractor.py",
                "tech_answer": """In deposit cashiers, mule accounts are displayed for IMPS/NEFT transfers. Extracting random 9-18 digit strings leads to severe false positives from order IDs, session tokens, or mobile numbers.

Our Bank Validation Engine (engine/entity_extractor.py):
1. Contextual Proximity Matching:
   - A numeric sequence is only evaluated as an account number if it appears within 150 pixels of anchor labels:
     ['Account Number', 'A/C No', 'Beneficiary A/C', 'Account No.', 'खाता संख्या'].
2. Length & Luhn Filtering:
   - Indian bank accounts range from 9 to 18 digits. Sequences outside this range are rejected. Sequences matching 10-digit mobile numbers or repetitive dummy sequences (e.g. 1111111111) are filtered out.
3. Strict IFSC Code Validation:
   - Matches the official Reserve Bank of India (RBI) 11-character alphanumeric structure:
     ^[A-Z]{4}0[A-Z0-9]{6}$
     * First 4 characters: Alphabetic bank identifier (e.g. SBIN, HDFC, ICIC, UTIB).
     * 5th character: Strictly the number '0' (reserved for future use).
     * Last 6 characters: Alphanumeric branch code.
4. Bank Association:
   - Maps the 4-letter prefix to the official scheduled commercial bank name (e.g. SBIN -> State Bank of India) to auto-populate the Bank Name column in reports.""",
                "simple_answer": """On a gambling website, there are dozens of numbers: order IDs, phone numbers, balance amounts, and game scores. If you just grab any long number, you'll put wrong numbers in a police report!

Our system uses strict banking rules:
1. It only looks for account numbers sitting right next to words like 'Account Number' or 'Beneficiary A/C'.
2. It verifies the 11-character Indian IFSC code using RBI's exact formula: 4 letters for the bank, followed by a mandatory zero, followed by 6 branch characters (like HDFC0001234).
3. It automatically identifies the bank (e.g. HDFC Bank) from the code.
This guarantees that every single bank account in our report is 100% genuine and verified.""",
                "key_takeaway": "Proximity-anchored account parsing combined with strict RBI 11-character IFSC regex validation and bank registry mapping."
            },
            {
                "q_num": 32,
                "question": "How does the system validate and attribute Cryptocurrency wallet addresses (USDT TRC-20, BEP-20, BTC)?",
                "target_audience": "Tech Team Lead / Senior Architect",
                "files_involved": "engine/crypto_support.py",
                "tech_answer": """To evade domestic banking freezes, illegal betting platforms increasingly accept Tether (USDT) on Tron or Binance Smart Chain.

In engine/crypto_support.py:
1. TRC-20 (Tron USDT):
   - Regex validation: ^T[a-km-zA-HJ-NP-Z1-9]{33}$
   - Checks base58 character encoding (no 0, O, I, or l characters).
   - Validates that the string starts with 'T' and has a total length of exactly 34 characters.
2. BEP-20 / ERC-20 (Binance Smart Chain / Ethereum USDT):
   - Regex validation: ^0x[a-fA-F0-9]{40}$
   - Checks hexadecimal format and validates a total length of 42 characters (including '0x').
   - Applies EIP-55 mixed-case checksum verification where applicable.
3. Bitcoin (BTC):
   - Validates legacy (starts with '1'), script (starts with '3'), and SegWit bech32 addresses (starts with 'bc1').
4. Evidence Attribution:
   - Associates the detected wallet address with the on-screen deposit rate (e.g. 1 USDT = ₹91.50) and records the exact video timestamp and proof frame.""",
                "simple_answer": """Because Indian police frequently freeze their bank accounts, gambling syndicates now tell players: 'Send us USDT cryptocurrency instead!'

Our system knows the exact mathematical rules for crypto wallets:
1. Tron (TRC-20) addresses always start with a capital 'T' and are exactly 34 letters and numbers long.
2. Binance and Ethereum addresses always start with '0x' and are exactly 42 characters long.
3. Bitcoin addresses start with '1', '3', or 'bc1'.

When the site shows a crypto deposit QR code, our AI checks these rules, captures the wallet address, and links it to the video proof frame.""",
                "key_takeaway": "Base58 and hexadecimal regex validation with EIP-55 checksums for TRC-20, BEP-20, and Bitcoin crypto deposit rails."
            },
            {
                "q_num": 33,
                "question": "What is Transaction Attribution, and how do you match extracted bank details with on-screen deposit intent?",
                "target_audience": "Tech Team Lead / Senior Architect",
                "files_involved": "engine/transaction_attribution.py",
                "tech_answer": """In criminal prosecution, finding a random bank account on a website is not enough. The prosecution must prove Transaction Attribution: that the specific bank account or VPA was actively presented by the platform as the official destination for a real-money betting deposit.

In engine/transaction_attribution.py:
1. Temporal Windowing:
   - Correlates the exact second the 'Deposit ₹500' submit event was fired (e.g. t = 82s) with the subsequent appearance of the payment QR or bank details (e.g. t = 84s).
2. Intent Binding:
   - Pairs the extracted entity with the specific transaction metadata:
     * Requested Amount: ₹500
     * Selected Channel: 'UPI-QR-Instant'
     * Gateway Order ID: Captured from DOM / network response
     * Target VPA / Account: merchant@bank
3. Evidentiary Provenance:
   - Builds an explicit evidentiary chain in crawler_forensics.json:
     'At timestamp 01 mins 24 secs, following user request to deposit ₹500, the platform rendered dynamic QR code linking to VPA merchant@bank'.
This eliminates defense arguments that the bank account was an unrelated advertiser or third-party entity.""",
                "simple_answer": """In a court of law, a defense lawyer might argue: 'Sure, there was a bank account on the screen, but that was just an ad! Our website never asked the user to send money there!'

Transaction Attribution is how we crush that defense:
Our system proves the cause and effect:
1. At 1 minute 22 seconds, our robot clicked 'Deposit ₹500'.
2. Two seconds later, at 1 minute 24 seconds, the website generated this specific QR code.
3. The QR code asked for exactly ₹500.

This proves beyond any doubt that the website actively ordered the player to deposit money into that specific account!""",
                "key_takeaway": "Temporal and contextual event correlation that irrevocably binds user deposit intent to the generated payment target."
            },
            {
                "q_num": 34,
                "question": "How do you ensure Section 65B Indian Evidence Act compliance and cryptographic chain of custody?",
                "target_audience": "Tech Team Lead / Senior Architect",
                "files_involved": "engine/generate_docx_report.py, engine/scoring.py",
                "tech_answer": """Under Section 65B of the Indian Evidence Act (now Section 63 of Bharatiya Sakshya Adhiniyam, BSA 2023), electronic records are only admissible in court if the integrity of the digital evidence, the computer system that produced it, and the chain of custody are mathematically and procedurally proven.

Our Forensic Compliance Pipeline:
1. Cryptographic SHA-256 Hashing:
   - The moment the session video (session.webm) is finalized, its SHA-256 hash is computed and logged.
   - Every individual proof frame (proof_upi_01m_24s.jpg) has its SHA-256 hash computed immediately upon extraction.
   - The target website's SSL/TLS certificate SHA-256 thumbprint is captured at network connection time.
2. Immutable Audit Metadata:
   - Each evidence artifact includes an immutable metadata block: Target URL, Public IP, Server ASN, Host Machine MAC/IP, System Timestamp (UTC and IST), and Analyst Identity.
3. Formatted Section 65B Certificate in Reports:
   - Both DOCX and PDF generators automatically append a formal Section 65B Certificate of Admissibility at the end of the dossier.
   - Includes the table of cryptographic hashes, hardware serials, operating system parameters, and an official signature block for the investigating officer.
Any tampering with a video file or screenshot will cause the SHA-256 hash to mismatch, proving evidence alteration.""",
                "simple_answer": """In court, lawyers often challenge digital evidence by claiming: 'You could have photoshopped that screenshot!'

To make our reports 100% legally watertight under Indian evidence laws (Section 65B of the Indian Evidence Act):
1. The instant our robot takes a screenshot or finishes a video, it calculates a unique digital fingerprint called a SHA-256 cryptographic hash.
2. Even if someone changes a single pixel, the fingerprint completely breaks.
3. We print this cryptographic fingerprint, along with the exact computer time, server IP address, and SSL certificate, right on the official report.
4. We generate an official Section 65B legal certificate at the end of the Word document, ready for the cyber officer to sign.
Judges can trust that the evidence is completely untouched and authentic!""",
                "key_takeaway": "Automated SHA-256 cryptographic hashing of videos and proof frames, coupled with auto-generated Section 65B legal certificates."
            }
        ]
    },
    {
        "section_num": 9,
        "title": "Court-Ready Reporting Engine",
        "description": "Programmatic Microsoft Word (.docx) generation, timestamp formatting invariants, and evidence tables.",
        "questions": [
            {
                "q_num": 35,
                "question": "What is the anatomy of the official Word evidence dossier generated by your system?",
                "target_audience": "Interviewer / Engineering Manager",
                "files_involved": "engine/generate_docx_report.py",
                "tech_answer": """The generated Microsoft Word dossier (engine/generate_docx_report.py) is structured according to CDAC cyber-forensics standards:

Dossier Anatomy (9 Core Sections):
1. Header & Confidentiality Block: CDAC E-Security emblem, case reference number, classification level (CONFIDENTIAL / LAW ENFORCEMENT SENSITIVE).
2. Investigation Case Summary: Target domain, canonical URL, investigation date/time (IST), duration, and analyst username.
3. Technical & Cryptographic Footprint: Server IP, ASN geolocation, ISP name, and SSL certificate SHA-256 fingerprint.
4. Executive Activity Verdict: Categorization badges ('Illegal Sportsbook & Casino Detected'), overall forensic confidence score (0-100%).
5. Operator Identity & Social Intelligence Table: Merged Stage 1 and Stage 2 findings (Telegram VIP, WhatsApp agent numbers, Instagram, YouTube).
6. Primary Banking & Payment Rails Table: Structured tables of extracted UPI VPAs, Indian Bank Accounts (Account No, IFSC, Beneficiary), and Crypto Wallets.
7. Visual Evidentiary Proof Frames: High-resolution (300 DPI) embedded screenshots with bounding box highlights, captions, and exact timestamps.
8. Mobile APK Technical Intelligence: Download URL, CDN host, package name, version, and file SHA-256 hash.
9. Verification & Chain of Custody Signature Block: Legal declaration under Section 65B of the Indian Evidence Act with officer signature line.""",
                "simple_answer": """Our generated Word report looks like an official intelligence dossier from a government agency:

1. Top: Official CDAC cyber-security emblem, case ID, and date.
2. Summary: The website's address, server location, and whether illegal betting was found.
3. Who Runs It: Their VIP Telegram channels, WhatsApp agent phone numbers, and offshore corporate licenses.
4. Money Trail: Clean tables listing every single bank account number, IFSC code, and UPI ID found.
5. Visual Proof: High-resolution photos showing the deposit screen and casino tables with clear highlight boxes.
6. Mobile App: Details on their Android APK app download links.
7. Legal Seal: A formal Section 65B signature page ready for the police officer to sign before walking into court!""",
                "key_takeaway": "A formal 9-part forensic dossier combining technical network intelligence, operator social channels, banking tables, annotated screenshots, and a Section 65B signature block."
            },
            {
                "q_num": 36,
                "question": "How do you programmatically generate polished, styled .docx documents using python-docx without layout breakage?",
                "target_audience": "Tech Team Lead / Senior Architect",
                "files_involved": "engine/generate_docx_report.py, generate_manager_report.py",
                "tech_answer": """python-docx by default produces plain, unstyled documents with unconstrained tables that break across page margins. To achieve executive corporate formatting, we directly manipulate WordprocessingML (OXML) elements:

Key Technical Implementations:
1. Cell Shading & Hex Colors:
   ```python
   def set_cell_bg(cell, fill_hex):
       tcPr = cell._tc.get_or_add_tcPr()
       shd = parse_xml(f'<w:shd {nsdecls("w")} w:fill="{fill_hex}"/>')
       tcPr.append(shd)
   ```
2. Single-Border Tables & Callout Boxes:
   - We construct callout boxes by adding a 1x1 table, applying a left border of 24/8 pt (w:sz='24' w:color='1F5C99') with top/bottom/right borders set to 'none', and adding light blue background shading (#EDF4FA).
3. Explicit Table Column Widths:
   - Setting cell.width in python-docx is frequently ignored by Word's auto-fit algorithm unless table.autofit = False is set and every cell across all rows is explicitly assigned its proportional Inches(col_width) value.
4. Header & Footer Protection:
   - Using doc.sections[0].header and footer with page number XML fields (w:fldSimple w:instr='PAGE') so page numbers dynamically update across multi-page tables.""",
                "simple_answer": """If you just use basic Python to make a Word document, it looks like a boring school assignment with messy tables that spill off the page!

We wrote custom styling code that talks directly to Microsoft Word's internal XML formatting:
1. It applies beautiful navy blue and teal headers.
2. It adds executive colored callout boxes with solid left accent borders.
3. It locks column widths so tables never look squished or broken.
4. It alternates row colors (light grey and white) so numbers are easy to read.
5. It handles page numbers and headers automatically.
The resulting document looks like it was handcrafted by an executive design team!""",
                "key_takeaway": "Direct WordprocessingML (OXML) XML manipulation for cell shading, custom border callouts, locked table geometry, and dynamic header/footer pagination."
            },
            {
                "q_num": 37,
                "question": "Why is the timestamp format strictly standardized to 'X mins Y secs' in all report tables?",
                "target_audience": "Tech Team Lead / Engineering Manager",
                "files_involved": "engine/generate_docx_report.py, docs/KNOWLEDGE_TRANSFER_AND_HANDOVER_GUIDE.md",
                "tech_answer": """In cyber-forensics, timestamp ambiguity is a leading cause of evidence challenges during cross-examination in court:

1. Ambiguity of Raw Seconds:
   - If a report says 'Detected at 84s' or 'Timestamp: 215s', the investigating officer, prosecutor, or judge has to pause and do mental division to find that moment in the 1080p video player (which displays 01:24 or 03:35). This causes confusion and delays courtroom proceedings.
2. Ambiguity of Decimal Formats:
   - Formatting time as '1.24m' is ambiguous—does it mean 1 minute and 24 seconds, or 1.24 minutes (which is 1 minute and 14 seconds)?
3. Standardized Human-Readable Invariant:
   - Across the entire codebase, we enforce a strict helper function format_duration(seconds) that produces human-readable strings:
     01 mins 24 secs (or 00 mins 45 secs).
   - This exact string appears in the evidence table, the frame caption, the video player scrubber, and the Section 65B certificate, guaranteeing seamless cross-referencing between the printed dossier and the digital video file.""",
                "simple_answer": """If a police report says 'The crime happened at 145 seconds', the judge has to sit there with a calculator trying to figure out what minute that was on the video player! 

Worse, if someone writes '1.5 mins', does that mean 1 minute 50 seconds, or 1 minute 30 seconds? That kind of confusion can ruin a case in court.

We made an unbreakable rule: every timestamp must be written clearly as '01 mins 24 secs' or '02 mins 15 secs'. When a judge looks at the report and then looks at the video player, the numbers match up instantly without any math or confusion!""",
                "key_takeaway": "Strict adherence to the 'X mins Y secs' invariant eliminating courtroom calculation ambiguity and ensuring 1:1 parity with video players."
            }
        ]
    },
    {
        "section_num": 10,
        "title": "Backend API & Task Orchestration",
        "description": "FastAPI async execution, ring-buffer logging, database concurrency, and external CMS integrations.",
        "questions": [
            {
                "q_num": 38,
                "question": "How does FastAPI manage heavy, long-running video and crawling tasks without blocking HTTP request workers?",
                "target_audience": "Tech Team Lead / Senior Architect",
                "files_involved": "api.py, use_cases/",
                "tech_answer": """Heavy computational tasks like running Playwright Chromium (which takes 60–90 seconds) and extracting frames with Tesseract OCR (which takes 45–60 seconds) would immediately exhaust ASGI server worker threads if executed synchronously inside an HTTP route handler, causing server timeouts (504 Gateway Timeout) and freezing the entire web application.

Our Asynchronous Orchestration Architecture (api.py):
1. Immediate Task Handshake:
   - When a client issues POST /tasks/crawl, the endpoint creates a database record with status='pending', assigns a unique task_id, and returns an immediate HTTP 202 Accepted response containing { 'task_id': 303, 'status': 'crawling' } within <20ms.
2. Background Offloading:
   - The route handler delegates execution to FastAPI's BackgroundTasks or an asyncio task pool:
     background_tasks.add_task(orchestrate_crawl_and_analysis, task_id, url)
3. Thread Isolation for Synchronous Compute:
   - While Playwright runs on the asynchronous event loop, CPU-bound tasks (Tesseract OCR, OpenCV image decoding) are dispatched to thread pools via asyncio.to_thread() or concurrent.futures.ThreadPoolExecutor to prevent event loop starvation.
4. Non-Blocking Status Polling:
   - The frontend queries GET /tasks/{task_id} or polls the live log stream, receiving instant lightweight JSON status updates while the worker churns in the background.""",
                "simple_answer": """If you go to a busy restaurant and order a slow-cooked meal, the waiter doesn't stand at your table for 45 minutes doing nothing while you wait. They immediately write down your order number, give you a ticket, and go serve other customers while the chef cooks in the kitchen!

Our FastAPI backend does the exact same thing:
When you click 'Start Crawl', the server gives you a Task ID in less than 20 milliseconds and tells your browser: 'Got it, I'm working on it!'
Behind the scenes, a background worker runs the browser and processes the video without freezing the web server. 
Meanwhile, your dashboard quietly asks: 'How is Task 303 doing?' every few seconds and gets back live progress updates like 25%, 50%, and 100%!""",
                "key_takeaway": "Immediate HTTP 202 response handshakes combined with BackgroundTasks and thread pool offloading to prevent event loop starvation."
            },
            {
                "q_num": 39,
                "question": "How do you stream live real-time crawler logs to the frontend using a thread-safe ring buffer?",
                "target_audience": "Tech Team Lead / Senior Architect",
                "files_involved": "api.py",
                "tech_answer": """When an automated crawler runs for 90 seconds, analysts need real-time visual feedback in the dashboard (e.g. 'Turnstile solved', 'Logged in as user91', 'Deposit QR detected') rather than staring at a static loading spinner.

Our Telemetry Logging Architecture (api.py):
1. Task Isolation via ContextVar:
   - We utilize Python's thread-safe and asyncio-safe contextvars.ContextVar('current_task_id_var') to track the active task ID across asynchronous execution contexts without polluting function signatures.
2. In-Memory Ring Buffer Handler:
   - We attach a custom Python logging.Handler (TaskMemoryLogHandler) to the root logger.
   - When a log record is emitted, the handler inspects current_task_id_var.get().
   - It appends the formatted log string to an in-memory ring buffer (collections.deque(maxlen=1000)) dedicated to that task ID. The deque automatically evicts oldest logs to prevent memory leaks.
3. Telemetry Endpoint:
   - The frontend polls GET /tasks/{task_id}/logs?since_line=N.
   - The endpoint slices the deque from index since_line onwards and returns new log entries, enabling butter-smooth, real-time terminal emulation on the Next.js frontend.""",
                "simple_answer": """Imagine you are running a rocket launch. You don't want to wait until the rocket lands to find out what happened; you want to see live telemetry on your screen every second!

We built an in-memory live logger:
1. Whenever the crawler does something (like 'Solved Captcha' or 'Clicked Deposit'), it writes a line of text.
2. Our system tags that line with the exact Task ID and drops it into a memory buffer.
3. The dashboard connects to this buffer and scrolls the logs live in a black hacker-style terminal window on the screen.
Analysts can watch the robot's thoughts and actions unfolding in real time!""",
                "key_takeaway": "Thread-safe ContextVar task isolation paired with bounded collections.deque ring buffers for real-time telemetry streaming."
            },
            {
                "q_num": 40,
                "question": "Explain how the Clean Architecture pattern is applied across your backend codebase.",
                "target_audience": "Tech Team Lead / Senior Architect",
                "files_involved": "domain/, use_cases/, infrastructure/, api.py",
                "tech_answer": """We adopted Uncle Bob's Clean Architecture to decouple core business logic from third-party tools (Playwright, Tesseract, PostgreSQL, Next.js):

Layer Breakdown:
1. Domain Layer (domain/):
   - Contains pure business entities and value objects (e.g. InvestigationTask, ExtractedVPA, BettingVerdict).
   - Zero external dependencies: no FastAPI, no SQLAlchemy, no Playwright imports.
2. Use Cases Layer (use_cases/):
   - Contains pure business workflows:
     * CrawlWebpageUseCase: Coordinates navigation, auth, and cashier traversal rules.
     * AnalyzeVideoUseCase: Coordinates frame extraction, OCR, and QR detection.
     * GenerateReportUseCase: Formats raw findings into court-admissible dossiers.
   - Defines abstract repository interfaces (e.g. ITaskRepository).
3. Infrastructure Layer (infrastructure/):
   - Implements concrete adapters for external frameworks:
     * PlaywrightCrawlerAdapter implements browser navigation.
     * TesseractOcrAdapter implements optical character recognition.
     * SqlAlchemyTaskRepository implements database persistence.
4. API Layer (api.py):
   - Acts as the outer delivery mechanism, handling HTTP routing, request validation via Pydantic, and dependency injection.

Benefit: If we replace Playwright with Puppeteer or replace Tesseract with AWS Rekognition, our core business use cases require zero code changes.""",
                "simple_answer": """Clean Architecture is like building a house with modular Lego blocks rather than gluing everything together into a giant mess.

We separated our code into three clean layers:
1. The Core Rules: What is a bank account? What counts as an illegal betting game? (Domain & Use Cases).
2. The Tools: Google Chrome (Playwright), the AI reader (Tesseract), and the database (PostgreSQL).
3. The Delivery: The FastAPI web server.

Because they are separated, our core investigation logic doesn't care what browser or database we use. If tomorrow we decide to switch from Tesseract to Google Cloud Vision AI, we only change one small file in the tools layer, and the rest of the application continues working without a hitch!""",
                "key_takeaway": "Separation of concerns where core business use cases depend on abstract domain interfaces rather than concrete infrastructure drivers."
            },
            {
                "q_num": 41,
                "question": "How does the system integrate with central law enforcement CMS or intelligence databases?",
                "target_audience": "Tech Team Lead / Senior Architect",
                "files_involved": "integration.py, api.py",
                "tech_answer": """Investigative findings cannot remain trapped on a single local dashboard; verified mule bank accounts and UPI IDs must be automatically ingested into central law enforcement intelligence databases (e.g. state police cyber-crime registries, Indian Cyber Crime Coordination Centre - I4C).

In integration.py and api.py:
1. Push to Central CMS Endpoint:
   - POST /api/integration/push-to-cms
   - Accepts a verified task_id and an authorized JWT API token.
2. Structured Payload Normalization:
   - Assembles the complete forensic payload:
     {
       'case_id': 303,
       'target_domain': 'puntit-cricket.com',
       'server_ip': '104.21.54.12',
       'financial_entities': { 'vpas': [...], 'bank_accounts': [...] },
       'crypto_wallets': [...],
       'social_channels': [...],
       'evidence_dossier_url': 'https://.../Forensic_Report_Puntit_303.docx',
       'video_hash_sha256': 'e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855'
     }
3. Resilient HTTP Transport:
   - Uses httpx.AsyncClient with exponential backoff and retry logic (tenacity) to securely push JSON payloads to remote CMS webhooks.""",
                "simple_answer": """When a cyber-crime team catches 50 mule bank accounts, they need to share them with central police databases and banks immediately so the accounts can be frozen.

We built an automatic 'Push to CMS' feature:
1. With one click on the dashboard, the system packages all verified bank accounts, UPI IDs, Telegram channels, and the signed Word report into a standardized digital package.
2. It securely transmits this package to central police databases (like I4C).
3. Banks can immediately add those accounts to their fraud blacklists within minutes of our robot discovering them!""",
                "key_takeaway": "Secure, retry-resilient REST API webhooks that export standardized forensic JSON payloads and signed dossiers directly into central police registries."
            }
        ]
    },
    {
        "section_num": 11,
        "title": "Frontend Interfaces",
        "description": "Next.js 14 App Router vs Streamlit, synchronized video scrubbing, and state polling.",
        "questions": [
            {
                "q_num": 42,
                "question": "Why did you migrate from Streamlit to a Next.js 14 React frontend? What were the limitations?",
                "target_audience": "Tech Team Lead / Engineering Manager",
                "files_involved": "frontend/, dashboard.py, docs/PROGRESS_REPORT.md",
                "tech_answer": """Our initial prototype was built using Streamlit (dashboard.py). While Streamlit enabled rapid prototyping in pure Python, it imposed severe architectural limitations for an enterprise cyber-forensics platform:

Streamlit Limitations:
1. Monolithic Re-Execution Model: Streamlit re-executes the entire Python script from top to bottom on every user interaction (e.g. clicking a tab or scrubbing a slider), causing UI lag and flickering during heavy frame rendering.
2. Primitive Layout & Styling Control: Highly restricted CSS customization; impossible to implement pixel-perfect dark-mode layouts, custom tabbed investigation suites, and complex video-scrubbing sync.
3. Concurrency & Multi-User Bottlenecks: Streamlit's Python session state struggles under concurrent multi-analyst workloads.

Next.js 14 Enterprise Architecture (frontend/):
1. Next.js 14 App Router + React 18: Client-side component tree with granular state updates; zero full-page re-renders.
2. Modular Tabbed Investigation: Built with Tailwind CSS and Radix UI primitives:
   - OverviewTab.tsx: Case summary, SSL certificate card, IP geolocation map.
   - TransactionsTab.tsx: One-click clipboard copy of VPAs and bank accounts.
   - SegmentExplorerTab.tsx: Video player synchronized with OCR transcript blocks.
   - ReportsTab.tsx: Live in-browser report viewer and instant DOCX/PDF export.
3. Performance: Zero latency, static layout shell with dynamic SWR polling.""",
                "simple_answer": """Streamlit was fantastic for our first proof-of-concept because we could write simple Python and see a dashboard in an afternoon.

However, Streamlit works by re-running the entire Python script from the top every single time you click a button! When showing hundreds of high-resolution video frames and interactive bank tables, the screen would constantly stutter and reload.

We upgraded to a modern Next.js 14 React web application:
1. It is smooth and responsive—clicking a tab updates only that tiny section of the screen with zero flickering.
2. It looks like a high-end cyber-forensics command center with a dark-mode theme, interactive charts, and live terminal logs.
3. Multiple cyber-investigators can use it simultaneously without slowing each other down!""",
                "key_takeaway": "Eliminating Streamlit's script re-execution bottlenecks by migrating to Next.js 14 React App Router with granular component rendering and SWR data polling."
            },
            {
                "q_num": 43,
                "question": "How did you implement Synchronized Video Scrubbing in the Segment Explorer tab?",
                "target_audience": "Tech Team Lead / Senior Architect",
                "files_involved": "frontend/src/components/tabs/SegmentExplorerTab.tsx",
                "tech_answer": """In cyber-investigations, an analyst reviewing a 3-minute video needs to verify the exact frame where a bank account or betting table appeared without manually hunting through the video player.

Our Synchronized Scrubbing Architecture (SegmentExplorerTab.tsx):
1. HTML5 Video Ref Binding:
   - An HTML5 <video> element is bound to a React useRef (videoRef).
2. Segment Time Mapping:
   - Extracted functional segments (e.g. '01 mins 24 secs - UPI QR Rendered') are rendered as an interactive chronological list alongside the video player.
3. Bidirectional Synchronization:
   - From List to Video: Clicking any segment card reads its start_time_seconds and immediately updates the video player:
     videoRef.current.currentTime = segment.start_time_seconds;
     videoRef.current.play();
   - From Video to Transcript: As the video plays, the onTimeUpdate event fires. The component calculates Math.floor(currentTime) and auto-scrolls the active OCR transcript block and frame thumbnail into visual focus using el.scrollIntoView({ behavior: 'smooth', block: 'nearest' }).
This provides seamless, bi-directional verification between text evidence and video proof.""",
                "simple_answer": """If you have a 3-minute video, trying to drag the tiny video slider to find the exact half-second where the bank account flashed on screen is frustrating and slow.

In our Segment Explorer:
1. Next to the video player, there is a clean list of every key event (e.g. '01 mins 24 secs: UPI QR Code Displayed').
2. When you click that event, the video instantly jumps right to that exact second and pauses on the proof frame!
3. And if you let the video play, the text transcript on the right automatically scrolls along with the video like synchronized karaoke lyrics.
Analysts can verify the entire investigation in seconds!""",
                "key_takeaway": "Bi-directional synchronization between the HTML5 video currentTime playback engine and auto-scrolling OCR transcript cards."
            },
            {
                "q_num": 44,
                "question": "What data fetching and polling strategy do you use between Next.js and FastAPI?",
                "target_audience": "Tech Team Lead / Senior Architect",
                "files_involved": "frontend/src/lib/api.ts",
                "tech_answer": """Because video crawling and analysis take between 60 to 120 seconds, the frontend must handle asynchronous state transitions cleanly without overloading the API server.

Our Data Fetching Strategy:
1. Dynamic Polling with SWR / React Query:
   - When a task is in 'pending', 'crawling', or 'analyzing' state, the hook polls GET /tasks/{task_id} every 2000ms.
   - When task.status === 'completed' or 'failed', polling automatically halts (refreshInterval: 0).
2. Delta-Based Log Fetching:
   - Instead of re-fetching the entire log history every 2 seconds, the terminal component tracks last_line_index and calls GET /tasks/{task_id}/logs?since={last_line_index}.
   - The API returns only the new log lines, reducing network payload size from megabytes to a few hundred bytes per request.
3. Optimistic UI Updates:
   - When the user triggers an action (e.g. 'Push to CMS'), the button immediately transitions to a loading state with optimistic toast notifications before the network request resolves.""",
                "simple_answer": """While our background robot is browsing and recording the video, how does the web page know when it's done without crashing the server?

We use smart polling:
1. Every 2 seconds, the dashboard asks: 'Is Task 303 ready yet?'
2. Instead of downloading all text over and over, it only asks for the brand-new log lines that happened in the last 2 seconds. This keeps network traffic tiny and super fast.
3. The very second the robot finishes, the dashboard automatically stops asking and instantly reveals the full evidence report!""",
                "key_takeaway": "State-driven SWR polling that automatically halts upon task completion, paired with delta-based log streaming."
            }
        ]
    },
    {
        "section_num": 12,
        "title": "Reliability, Benchmarking, DevOps & Golden Invariants",
        "description": "Zero-regression invariant, 130+ seed account benchmark suite, and system dependencies.",
        "questions": [
            {
                "q_num": 45,
                "question": "What is the 'Zero-Regression Invariant' (The Golden Rule), and how do you enforce it when updating crawler logic?",
                "target_audience": "Tech Team Lead / Senior Architect",
                "files_involved": "docs/KNOWLEDGE_TRANSFER_AND_HANDOVER_GUIDE.md",
                "tech_answer": """The 'Zero-Regression Invariant' is the foundational architectural rule of this repository:

The Golden Rule:
'Never fix a bug on one website by removing, mutating, or replacing universal fallbacks that other websites rely on.'

Context & Danger:
This crawler must support 120+ completely diverse gambling platforms. A junior engineer attempting to fix a login bug on Platform A (e.g. Puntit) might replace a universal CSS selector with a Puntit-specific selector, or shorten a universal timeout from 5000ms to 1000ms. While this might fix Platform A, it silently breaks 40 other platforms in the benchmark suite!

How We Enforce the Invariant:
1. Prepend, Never Replace:
   - When adding support for a new platform, platform-specific selectors or candidate rules must be prepended or inserted at the top of candidate queues. The universal, battle-tested fallbacks must remain at the end of the queue.
2. Fast-Failing Non-Blocking Guards:
   - All platform-specific solvers or checks must execute an ultra-fast guard (<5ms) and immediately yield if the target feature is not present on screen.
3. Mandatory Benchmark Verification:
   - Before any PR or commit is merged to main, the developer must run scripts/benchmark_seed_accounts.py against the seed accounts suite to guarantee zero regressions in login and cashier pass rates.""",
                "simple_answer": """When you are maintaining a system that crawls over 120 completely different gambling websites, there is a huge danger:
If an engineer changes some code to fix Website A, they might accidentally break Website B, C, and D without realizing it!

We instituted an absolute Golden Rule called the 'Zero-Regression Invariant':
1. When you add a new trick for a new website, you always put it at the FRONT of the line as an option, but you NEVER delete the old universal tricks at the back of the line!
2. Your new check must be lightning fast (less than 5 milliseconds) so it doesn't slow down the other websites.
3. Before pushing any code, you must run our automated benchmark test across our test accounts to prove that your fix didn't break a single other website!""",
                "key_takeaway": "Strict adherence to prepending platform-specific selectors while preserving universal fallbacks, verified by automated benchmark regression testing."
            },
            {
                "q_num": 46,
                "question": "Describe your Automated Seed Account Benchmark Suite (benchmark_seed_accounts.py). How does it measure health?",
                "target_audience": "Tech Team Lead / Senior Architect",
                "files_involved": "scripts/benchmark_seed_accounts.py, rules/seed_accounts.csv",
                "tech_answer": """To provide continuous integration testing and empirical regression validation across our 130+ seed accounts (rules/seed_accounts.csv), we engineered scripts/benchmark_seed_accounts.py:

Benchmark Architecture:
1. Flexible Concurrency Runner:
   - Can run a fast 5-account verification (~45s), target a specific domain (--site puntit), or execute a full suite benchmark across all 130+ accounts using an asynchronous worker pool with configurable concurrency (--concurrency 4).
2. 5-Point Forensic Capability Scorecard:
   - For every target website, the benchmark measures 5 independent forensic capabilities:
     * [L] Login Confirmation: Did seed authentication succeed?
     * [Q] Payment QR Hunter: Did the cashier traversal successfully render and decode a UPI QR or deposit rail?
     * [C] Corporate & License Discovery: Were offshore regulatory claims and operating companies scraped?
     * [S] Social Harvesting: Were VIP Telegram or WhatsApp channels harvested?
     * [A] APK Discovery: Was an Android mobile application link detected?
3. Interactive HTML & Terminal Reporting:
   - Outputs an ANSI color-coded pass/fail matrix in terminal with percentage success rates.
   - Generates an interactive HTML dashboard (outputs/benchmark_results/benchmark_report_latest.html) with drill-down links to session videos and crawler forensics JSON files.""",
                "simple_answer": """Whenever we make an update to our code, how do we know if our crawler is getting better or worse?

We built an Automated Benchmark Suite:
1. It reads our database of over 130 real gambling test accounts.
2. It launches 4 robots in parallel to test the websites automatically.
3. It grades each website on a 5-point report card:
   - Did it log in successfully?
   - Did it force the site to show a payment QR code?
   - Did it find the offshore license?
   - Did it find their VIP Telegram or WhatsApp?
   - Did it find their Android mobile app?
4. It prints a scorecard in the terminal showing our overall pass rate (e.g. 96% success!) and creates an interactive web report. 
We can immediately see if any website failed!""",
                "key_takeaway": "A multi-worker test harness evaluating 5 independent forensic capabilities across 130+ accounts with automated HTML scorecard generation."
            },
            {
                "q_num": 47,
                "question": "Walk me through the system dependencies required to run this project on a fresh Ubuntu Linux server.",
                "target_audience": "Tech Team Lead / DevOps Engineer",
                "files_involved": "requirements.txt, Dockerfile, docs/KNOWLEDGE_TRANSFER_AND_HANDOVER_GUIDE.md",
                "tech_answer": """Running this cyber-forensics engine requires both system-level C/C++ libraries and a Python virtual environment:

1. System Packages (Ubuntu 22.04 / 24.04):
   ```bash
   sudo apt update && sudo apt install -y \
       python3 python3-venv python3-pip \
       tesseract-ocr libtesseract-dev \
       libzbar0 libzbar-dev \
       ffmpeg libgl1-mesa-glx \
       docker.io docker-compose
   ```
   - tesseract-ocr + libtesseract-dev: Required for C-level optical character recognition bindings in pytesseract.
   - libzbar0 + libzbar-dev: Required for high-speed C-level barcode and QR code decoding in pyzbar.
   - ffmpeg: Required for video stream encoding, frame extraction, and video compression.
   - libgl1-mesa-glx: Required by OpenCV (cv2) for headless image processing and rendering.

2. Browser Automation Binaries:
   ```bash
   playwright install chromium
   ```
   - Downloads the exact Chromium binary build matching Playwright's CDP automation protocol.

3. Node.js Environment (Next.js Frontend):
   - Node.js v20+ installed via NVM for running the React 18 App Router on port 3000.""",
                "simple_answer": """To run this system on a brand new Ubuntu Linux machine, you need four key toolkits:

1. Tesseract OCR: The digital eye that reads text from images.
2. ZBar: The barcode and QR code reader library.
3. FFmpeg & OpenCV: The video decoder and image processing engine.
4. Playwright Chromium: The actual Google Chrome browser engine that the robot controls.
5. Node.js: The engine that powers our Next.js web dashboard.

We packaged these into simple setup commands so a developer or IT officer can set up a fresh server in under 5 minutes!""",
                "key_takeaway": "A tightly coupled C/Python stack requiring system-level Tesseract, ZBar, FFmpeg, and headless Chromium binaries."
            },
            {
                "q_num": 48,
                "question": "How do you containerize this platform with Docker while supporting Chromium and GPU/hardware acceleration?",
                "target_audience": "Tech Team Lead / DevOps Engineer",
                "files_involved": "Dockerfile, docker-compose.yml",
                "tech_answer": """Containerizing Playwright and computer vision workloads inside Docker presents specific challenges:
1. Chromium Sandbox Issues: Inside Docker containers without user namespaces, Chromium requires --no-sandbox and --disable-setuid-sandbox flags.
2. Shared Memory Exhaustion: By default, Docker allocates 64MB to /dev/shm. Rendering high-resolution 1080p SPAs and recording video in headless Chromium will quickly exhaust 64MB and crash with SIGSEGV / Aw, Snap! errors.
   - Solution: In docker-compose.yml, we explicitly set shm_size: '2gb'.
3. Multi-Stage Dockerfile Architecture:
   - Base Image: mcr.microsoft.com/playwright/python:v1.42.0-jammy (contains pre-baked Chromium dependencies, Xvfb, and fonts).
   - System Package Layer: Installs tesseract-ocr, libzbar0, and ffmpeg.
   - Python Layer: Copies requirements.txt and installs wheels.
   - Entrypoint: Starts Uvicorn with ASGI worker processes connecting to the sibling postgres service defined in docker-compose.yml.""",
                "simple_answer": """Putting this kind of heavy robot into Docker is tricky because Google Chrome needs a lot of shared memory. If you put Chrome in a default Docker container, it crashes after 30 seconds with an 'Out of Memory' error!

We solved this in our Docker setup:
1. We give Docker 2 Gigabytes of shared memory (shm_size: '2gb') so Chrome has plenty of room to record full 1080p video.
2. We use an official Playwright Linux base image that already has all the screen and graphics libraries built in.
3. We install our OCR and QR code tools right alongside it.
Everything runs smoothly in a single docker-compose up command!""",
                "key_takeaway": "Configuring shm_size: 2gb and multi-stage Playwright base images to prevent browser crash segfaults during 1080p video recording."
            }
        ]
    },
    {
        "section_num": 13,
        "title": "Behavioral, Managerial & Leadership Interview Scenarios",
        "description": "Production failure recoveries, technical trade-offs, prioritizing roadmap features, and scaling to 10k apps/day.",
        "questions": [
            {
                "q_num": 49,
                "question": "How do you handle a sudden anti-bot update deployed by a gambling syndicate that breaks production crawling?",
                "target_audience": "Engineering Manager / Interviewer",
                "files_involved": "crawler_engine/solvers.py, docs/KNOWLEDGE_TRANSFER_AND_HANDOVER_GUIDE.md",
                "tech_answer": """When an adversarial platform deploys a new defense (e.g. when Puntit suddenly deployed the ALTCHA WebAssembly PoW challenge, causing ls_014 errors across all crawlers), we follow a structured 4-step Incident Triage Protocol:

1. Forensic Session Isolation (Within 1 Hour):
   - We extract the raw session recording (session.webm) and network HAR logs from outputs/{task_id}/.
   - We inspect the exact point of failure: Did navigation stall? Did a new modal appear? Did the server reject the submit payload?
2. Reverse Engineering the Challenge (Within 4 Hours):
   - In the ALTCHA case, network inspection revealed requests to /api/altcha and altcha_wasm_bg.wasm. We identified that the client worker was taking 15s due to headless throttling, but the crawler clicked submit at 5s.
3. Non-Breaking Fast Solver Development:
   - We engineer a dedicated solver function with a non-blocking check (<5ms) that exits immediately on unaffected sites.
   - We developed the native Python C-accelerated SHA-256 fallback in solvers.py, computing the nonce in ~0.10s.
4. Regression Benchmark Validation:
   - We ran scripts/benchmark_seed_accounts.py across the full 130+ account suite. The fix brought Puntit pass rate to 100% while causing exactly zero regressions across the other 120+ platforms.""",
                "simple_answer": """This actually happened during our project! One of the major gambling sites suddenly deployed a brand new, high-tech security check called ALTCHA that completely broke standard automated scrapers.

Here is how I managed the crisis:
1. Isolate the Crime Scene: I immediately pulled up our recorded video and network logs to see the exact second where the robot got stuck.
2. Diagnose the Root Cause: I discovered that the website was making the browser solve a giant math puzzle before accepting the login. The browser was taking too long, and our robot was submitting the form too early.
3. Build a Smarter Solution: Instead of making the slow browser solve the puzzle, I wrote a high-speed Python solver that cracked the math puzzle in one-tenth of a second and handed the answer directly to the website.
4. Verify No Collateral Damage: I ran our automated test suite across all 130 other websites to make sure my fix didn't break anything else.
We went from complete failure to 100% success on that site in less than a day!""",
                "key_takeaway": "Adversarial incident triage: isolating video and network artifacts, developing fast non-blocking solvers, and enforcing benchmark regression checks."
            },
            {
                "q_num": 50,
                "question": "How do you explain complex technical forensic trade-offs to non-technical police officers or regulatory authorities?",
                "target_audience": "Engineering Manager / Interviewer",
                "files_involved": "engine/generate_docx_report.py, docs/PROGRESS_REPORT.md",
                "tech_answer": """Communicating technical engineering trade-offs to non-technical stakeholders (such as police superintendents, judicial magistrates, or regulatory directors) requires bridging the gap between computational complexity and legal outcome:

My Communication Strategy:
1. Translate Algorithms into Investigative Metaphors:
   - Instead of explaining 'normalized cross-correlation template matching in OpenCV', I explain: 'Our AI uses digital tracing paper to slide the puzzle piece across the screen until the edges match the missing hole'.
   - Instead of explaining '1 FPS adaptive frame sampling with histogram scene stabilization', I explain: 'We capture one clear photo every second, ensuring every bank account is caught while saving 90% of computer storage'.
2. Focus on Courtroom Admissibility and Risk:
   - When discussing why we spend computational resources computing SHA-256 hashes and timestamp overlays, I don't talk about hashing algorithms; I explain: 'This guarantees that defense attorneys cannot claim the police photoshopped the screenshot, because the mathematical seal proves the evidence is authentic'.
3. Present Actionable Executive Verdicts First:
   - On dashboards and reports, the top section always presents high-level actionable conclusions (e.g. 'Illegal Cricket Betting Detected', 'UPI Account: merchant@bank', 'Confidence: 98%'), while the technical packet logs and frame coordinates are relegated to appendices.""",
                "simple_answer": """Police officers and judges don't care about Python libraries or asynchronous event loops—they care about: 'Is this real evidence? Will it hold up in court? And who do I arrest?'

Whenever I present this project to non-technical leaders:
1. I use simple, vivid analogies: I describe the crawler as an 'undercover digital detective', and our QR scanner as an 'instant magnifying glass'.
2. I explain the legal value: Instead of talking about SHA-256 math, I explain that it acts like a digital wax seal on an envelope—if anyone tampers with the video, the seal breaks, so the evidence is 100% court-admissible.
3. I put the answer first: I show them the exact bank account number, the name of the person receiving the money, and the video timestamp before diving into any technical details.
This builds immediate trust and lets investigators take action immediately!""",
                "key_takeaway": "Translating computational mechanics into intuitive real-world metaphors focused on legal admissibility, evidence integrity, and actionable outcomes."
            },
            {
                "q_num": 51,
                "question": "How did you prioritize features when balancing stealth crawling, vision accuracy, and reporting deadlines?",
                "target_audience": "Engineering Manager / Interviewer",
                "files_involved": "PROJECT_TIMELINE.md, docs/PROGRESS_REPORT.md",
                "tech_answer": """In any complex engineering project with hard regulatory deadlines, trying to build everything at once leads to project failure. I utilized an Evidence-Driven Prioritization Framework based on three strict criteria:

1. Critical Path Prioritization (The Core Infiltration):
   - Priority 1 was Stealth Authentication & Cashier Traversal: If the crawler cannot bypass bot shields and reach the cashier, no video or OCR in the world matters because there is no evidence to analyze. We prioritized Playwright stealth, ALTCHA PoW, and 4-hub cashier navigation first.
2. Evidence Extraction & Legal Integrity:
   - Priority 2 was Video Recording & Dual-Engine QR Decoding: Capturing the 1080p recording and extracting the UPI VPA was the minimum viable product required for police investigations.
3. User Experience & Reporting:
   - Priority 3 was Automated Word/PDF Dossier Compilation: Automating report generation saved hours of manual officer work.
4. Scale & Polish:
   - Priority 4 was Migrating from Streamlit to Next.js 14 and building real-time log streaming.

By sequencing features strictly along the evidentiary pipeline, we delivered a functional investigative tool early, iteratively refining accuracy and UI polish without missing operational deadlines.""",
                "simple_answer": """If you are building a submarine to find treasure, there's no point in polishing the leather seats if the submarine leaks water!

I prioritized our roadmap based on what was strictly necessary to catch criminals:
1. Step 1 (Must-Have): Get inside the site. If our robot gets blocked by a captcha, we have nothing. So we built the stealth browser and captcha solvers first.
2. Step 2 (Must-Have): Grab the money trail. We built the video recorder and QR code reader next so we could capture the bank accounts.
3. Step 3 (High-Value): Save police time. We automated the generation of official Word and PDF reports so officers didn't have to spend hours typing them manually.
4. Step 4 (Polish): Upgrade the user interface to a lightning-fast Next.js dashboard.

By focusing on the critical evidence pipeline first, we had a working tool helping real investigations while we continued polishing the system!""",
                "key_takeaway": "An evidence-driven prioritization framework sequencing stealth infiltration first, payment harvesting second, legal reporting third, and UI polish fourth."
            },
            {
                "q_num": 52,
                "question": "If you had to scale this architecture to autonomously monitor 10,000 gaming apps daily, what would you re-architect?",
                "target_audience": "Tech Team Lead / Senior Architect",
                "files_involved": "ARCHITECTURE.md, docker-compose.yml",
                "tech_answer": """Scaling from hundreds of target sites to 10,000 autonomous crawls and video analyses daily requires shifting from a single-server architecture to an enterprise distributed streaming architecture:

1. Distributed Task Queue & Worker Autoscaling:
   - Replace in-memory FastAPI background tasks with Celery or Temporal.io backed by Redis / RabbitMQ.
   - Decouple workers into two distinct autoscaling pools:
     * Crawler Pool (I/O-Bound): Scaled horizontally using lightweight headless Chromium containers orchestrated by Kubernetes (K8s).
     * Vision & OCR Pool (GPU/Compute-Bound): Scaled on GPU-accelerated nodes (NVIDIA T4 / A10G) using Celery queues to execute parallel frame inference, batch Tesseract/TrOCR, and TensorRT-accelerated QR detection.
2. Dynamic Residential Proxy Mesh:
   - 10,000 crawls daily from a static datacenter IP will trigger rapid subnet IP bans by Cloudflare.
   - Integrate a rotating residential mobile proxy mesh (4G/5G mobile proxies matching Indian telecom ASNs: Jio, Airtel, Vi) with sticky IP sessions per task.
3. Cloud Object Storage & Lakehouse Ingestion:
   - Replace local disk outputs/{task_id} with AWS S3 / Google Cloud Storage, applying lifecycle rules (archiving raw videos to Glacier after 30 days while keeping proof frames and JSON forensics in hot storage).
   - Ingest extracted banking entities into an Apache Iceberg / Snowflake data lakehouse to perform cross-platform graph analysis, automatically mapping mule bank accounts that are shared across multiple seemingly unrelated betting domains.""",
                "simple_answer": """Going from 100 websites to 10,000 websites a day is the difference between running a neighborhood bakery and running an industrial food factory!

Here is how I would scale it:
1. Divide and Conquer with Cloud Queues: Instead of running everything on one server, we would use a message queue (like Celery and Redis). Hundreds of lightweight crawler workers would browse the sites, while specialized GPU servers would process the video frames in parallel.
2. Rotating Mobile Internet: If 10,000 visits come from one server building, betting sites will block that IP address. We would route the crawlers through rotating 4G/5G mobile IP connections (like Jio and Airtel) so the traffic looks like ordinary mobile users across India.
3. Cloud Storage & Big Data Intelligence: All videos and reports would be stored securely in cloud buckets (like Amazon S3). We would connect all bank accounts into a big-data graph database to automatically discover if 20 different gambling websites are secretly sharing the exact same mule bank account!""",
                "key_takeaway": "Distributed worker decoupling (Celery/K8s), rotating 4G/5G residential proxy pools, cloud object storage, and graph intelligence data lakehouses."
            }
        ]
    }
]

print(f"Loaded {len(SECTIONS_DATA)} sections with {sum(len(s['questions']) for s in SECTIONS_DATA)} total questions.")
