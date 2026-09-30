# How the collector works — a plain-language walkthrough

This file explains, step by step, what the collector does, how it plugs into the crawler, what
it saves, and where. You don't need to read the code first. Every section points to the exact
lines if you want to look.

---

## 1. The big idea in one paragraph

The crawler opens a real Chrome browser (through Playwright) and clicks through a website. While
it does that, the browser downloads hundreds of things: the HTML page, JavaScript files, CSS
files, API answers (JSON), images, fonts and so on. **The crawler looks at almost none of these.
It only keeps payment-related API answers.** The collector is a **silent observer**: it sits next
to the crawler, watches the same browser, and makes a copy of everything useful. The bulky data
(files, screenshots) goes to disk, and a small searchable index goes to the database. Later, a
similarity phase can use this to compare websites.

Think of it like a **dash-cam in a car**: the driver (the crawler) drives exactly as before. The
dash-cam (the collector) just records, and if the dash-cam breaks, the car keeps driving.

---

## 2. The files in this folder

| File | What it is | Size |
|---|---|---|
| [`__init__.py`](__init__.py) | Makes the folder a Python package; exposes `attach` | tiny |
| [`settings.py`](settings.py) | Reads the on/off switch and limits from environment variables | tiny |
| [`models.py`](models.py) | Defines the 4 new database tables | small |
| [`collector.py`](collector.py) | **All the actual logic**: listening, saving, snapshots, DB writes | main file |
| [`test_collector.py`](test_collector.py) | A self-check that runs without the real crawler | test |
| `README.md` / `MERGE_NOTES.md` | Notes for users / for the repo owner | docs |
| `HOW_IT_WORKS.md` | This file | docs |

---

## 3. What changed in `runner.py` (the only existing file touched)

`runner.py` contains `crawl_and_record()`, the function that runs one whole crawl. Two small
blocks were added. Nothing else in that file changed.

### Block 1 — "start recording" ([runner.py:130-135](../runner.py#L130-L135))

```python
# === similarity-collector (added) : START ===
_collector = None
if os.environ.get("COLLECTOR_ENABLED", "").strip().lower() in ("1", "true", "yes", "on"):
    from crawler_engine.collector import attach as _collector_attach
    _collector = await _collector_attach(page, context, task_id, clean_domain, url)
# === similarity-collector (added) : END ===
```

Line by line:
1. `_collector = None`: by default there is no collector.
2. `if os.environ.get("COLLECTOR_ENABLED") ...`: only continue if you switched it on.
3. `from ... import attach`: the collector code is loaded **only now**. If the switch is off,
   Python never even reads the collector files.
4. `attach(...)`: gives the collector the browser `page`, the browser `context` (the browser
   session, which owns all tabs), the `task_id`, the domain and the URL. It returns a
   `Collector` object that is now listening.

**Why here?** It sits right after the browser page is created and **before** the crawler visits
the website (`page.goto` comes next). So the collector sees the very first page load.

### Block 2 — "stop and save" ([runner.py:229-232](../runner.py#L229-L232))

```python
# === similarity-collector (added) : START ===
if _collector:
    await _collector.finish(forensic_store)
# === similarity-collector (added) : END ===
```

- If a collector exists, tell it the crawl is over, and hand it `forensic_store`, the crawler's
  own findings (APKs, payment APIs, legal info, social links).
- **Why here?** At this point the crawler has finished all phases and has just saved
  `forensic_store` to JSON, so it's complete. The browser is still open, so one last screenshot
  is possible.

### The crawl, before vs. after

```
BEFORE                                  AFTER (flag on)
──────                                  ───────────────
open browser + page                     open browser + page
                                        ▶ Block 1: attach()  ── collector starts listening
goto website                            goto website          ┐
login, APK hunt, legal, cashier ...     login, APK hunt, ...  │ collector silently records
save forensic_store to JSON             save forensic_store   ┘ everything in the background
                                        ▶ Block 2: finish()  ── final snapshot + save to DB
close browser, return video             close browser, return video
```

With the flag **off**, the "AFTER" column is identical to "BEFORE".

---

## 4. How "listening" works (the key concept)

Playwright lets you say "whenever X happens in the browser, call my function". These are called
**event listeners**, written as `page.on("event-name", my_function)`.

The crawler already uses one: `page.on("response", handle_payment_response)` in
[runner.py:111](../runner.py#L111). It is called for every response, but only keeps payment ones.

The collector adds **its own** listeners, right next to that one (not replacing it). They are set
up in [`start()` / `_watch()` — collector.py:170-178](collector.py#L170-L178):

| Listener | Fires when… | Collector calls… |
|---|---|---|
| `page.on("response")` | the browser receives any file/answer | `_on_response` → record it |
| `page.on("websocket")` | the site opens a live WebSocket connection | `_on_websocket` → record its URL |
| `page.on("framenavigated")` | the page moves to a new URL | `_on_nav` → schedule a snapshot |
| `context.on("page")` | a new tab/popup opens (payment gateway, legal page) | `_watch` → attach the same 3 listeners to it |

Because the listeners only **read**, they cannot change what the crawler does.

### "Background tasks" — why the crawl isn't slowed down

Saving a file takes time. If the collector did it directly, the crawler would have to wait. So each
piece of work is started as a **background task** ([`_spawn` — collector.py:180](collector.py#L180)):
the crawler keeps going while the collector does its saving in parallel. Actual disk writes and
database writes are pushed to a separate thread (`asyncio.to_thread`), so they never freeze the
browser control loop.

### "Never crash the crawl"

Every task runs inside `_run` ([collector.py:185](collector.py#L185)), and every listener inside
`_guarded` ([collector.py:191](collector.py#L191)). Both catch any error, note it in an error list
(`_fail`, [collector.py:197](collector.py#L197)), and carry on. An error in the collector can never
reach the crawler.

---

## 5. The four jobs of the collector

### Job A — record every network response ([`_on_response` — collector.py:204](collector.py#L204))

For **every** response the browser receives:

```
response arrives
   │
   ├─ read: URL, method (GET/POST), type (document/script/...), status (200/404/302...),
   │        content-type, all response headers
   ├─ clean headers: set-cookie → keep cookie NAMES only; drop authorization/cookie headers
   │        (_safe_headers, collector.py:43)
   ├─ if it came through redirects → build the redirect chain, e.g. /go (302) → /page2 (200)
   │        (_redirect_chain, collector.py:245)
   ├─ is it a type we keep the bytes of?
   │     YES for: HTML document, JavaScript, CSS, API answers that are JSON/text
   │     NO  for: images, fonts, video  (only URL + headers + size are kept)
   │   and is it ≤ 10 MB?
   │     → download the body (max 10 s wait)
   │     → compute its SHA-256 fingerprint
   │     → save to disk as bodies/<fingerprint>.<ext>  — skipped if that file already exists
   │        (_write_blob, collector.py:62)
   └─ add one row for the crawl_request table to the "pending rows" list
```

**What is SHA-256 / dedup?** SHA-256 turns any file into a 64-character fingerprint. Identical
files always get the identical fingerprint. The file is **named** by its fingerprint, so when the
same `app.js` loads on 10 pages it is stored **once**, while the database still has 10 rows all
pointing to it. The same trick is what lets the similarity phase ask *"which other websites load
this exact same JS file?"*

It also remembers the main page's HTML document response (`self.docs`), so snapshots can link to
the "raw HTML". The first time the main website answers successfully, it starts **Job C**.

### Job B — snapshots ([`_on_nav` → `_snapshot_when_settled` → `snapshot` — collector.py:262-311](collector.py#L262-L311))

Every time the page moves to a **new** URL (including app-style routes like `#/login`,
`#/deposit`):

```
page navigates to new URL
   → wait 2 seconds (let the page finish drawing)
   → still on the same URL?  (if it moved on, the next URL gets its own snapshot)
   → take the snapshot:
        • rendered HTML   = page.content()   (the page AFTER JavaScript built it)
        • title + URL
        • screenshot      = 1920×1080 PNG of what's visible
        • cookies         = names + domains only (never values)
        • raw HTML + document headers = linked from Job A (the page BEFORE JavaScript)
   → save files as pages/NN_<label>.html and pages/NN_<label>.png
   → write pending rows to the database (flush)
```

The label comes from the URL (`_slug`, [collector.py:56](collector.py#L56)), e.g.
`03_login`, `07_deposit`. Popup tabs get a `tab_` prefix. At most 15 snapshots per crawl
(configurable), and the same URL is never snapshotted twice, except the forced `final` one.

**Why both raw and rendered HTML?** These gambling sites are mostly JavaScript apps: the raw HTML
is an almost-empty shell and JavaScript builds the real page. Both are useful fingerprints.

### Job C — once-per-site facts ([`_collect_site` — collector.py:313](collector.py#L313))

Runs **once**, in the background, after the website first loads successfully:

| What | How | Saved in |
|---|---|---|
| Server IP | asked from Playwright (`server_addr`) | `crawl_capture.server_ip` |
| User agent | read from the browser | `crawl_capture.user_agent` |
| TLS certificate | opens its own connection to port 443, reads the cert: fingerprint, issuer, serial, domain list (SAN), valid dates (`_tls_info`, [collector.py:80](collector.py#L80)) | `crawl_capture.tls` |
| DNS | IPv4/IPv6 addresses of the domain (`_dns_info`, [collector.py:122](collector.py#L122)) | `crawl_capture.dns` |
| ASN (who owns the server's network) | asks whois.cymru.com (`_asn_info`, [collector.py:110](collector.py#L110)) | `crawl_capture.asn` |
| Exit IP (your crawler's public IP) | asks api.ipify.org through the browser | `crawl_capture.exit_ip` |
| robots.txt, sitemap.xml, security.txt, manifest, favicon | downloads each (5 s timeout) (`_fetch_site_file`, [collector.py:372](collector.py#L372)) | files in `special/`, rows in `crawl_request` with type `site:…` |

(ASN and exit IP contact outside services. Turn them off with `COLLECTOR_EXTERNAL_LOOKUPS=0`.)

### Job D — error/phase tracking ([`_WarningCapture` — collector.py:130-144](collector.py#L130-L144))

The crawler logs a WARNING whenever a phase has trouble (e.g. "Auth completed with warnings").
The collector adds a small log listener that copies every WARNING/ERROR line **from this crawl**
into `crawl_capture.errors`, and counts them in `error_count`. This answers "which phases
failed?" without touching the crawler's code.

*How does it know which crawl a log line belongs to?* `_current`
([collector.py:36](collector.py#L36)) is a `ContextVar`, a label that sticks to one running
crawl. If two crawls run at once, each one's warnings go to its own collector.

---

## 6. The end of the crawl ([`finish` — collector.py:427](collector.py#L427))

```
finish(forensic_store)
  1. take a "final" snapshot (always, even if the URL was seen before)
  2. wait up to 5 s for background tasks still saving things; cancel the rest
     (a cancelled response still keeps its row, just without the body)
  3. record final URL + finish time
  4. forensic_store → one database row per key (apks, payment_apis, legal_intelligence,
     social_intelligence, deposit_channels, ...), copied exactly as-is
  5. flush → write everything to the database
```

---

## 7. How data gets into the database ([`flush` / `_write_db` — collector.py:395-425](collector.py#L395-L425))

Writing one row at a time is slow, so rows are **collected in a list** (`self.rows`) and written
together in one go ("batch"). That happens after every snapshot and at the end.

```
self.rows (in memory):  [request row, request row, page row, ...]
          │ flush()
          ▼
  worker thread:
     ensure_tables()          → create the database + 4 tables if missing (first time only)
     open DB session          → the collector's own SessionLocal (models.py)
     first time? insert the crawl_capture row, else update it
     insert all pending rows
     commit
```

- **A separate database.** The video-analysis database (`video_analysis_db`: tasks, frames,
  evidence) is never written to. The collector has its own database, `crawl_similarity_db`, on the
  **same Postgres server / Docker container**. It only borrows the server address and password
  from the project's `DATABASE_URL`, so no extra container or config is needed. To put it
  somewhere else, set `COLLECTOR_DATABASE_URL`.
- **Why flush after each snapshot and not just at the end?** If the crawl crashes halfway,
  everything captured up to the last snapshot is already saved.
- **Automatic creation.** `ensure_tables` in [models.py](models.py) runs on the first write. If
  `crawl_similarity_db` doesn't exist it runs `CREATE DATABASE`, then it creates the 4 tables if
  they are missing.

```
Postgres server (Docker container "video_analysis_db", port 5433)
├── video_analysis_db        ← the project's DB: video_tasks, analysis_summaries, video_segments
└── crawl_similarity_db      ← YOUR DB: crawl_capture, crawl_request, crawl_page, crawl_forensic
```

---

## 8. Where everything is stored

### On disk

```
outputs/
└── {task_id}/                        ← already exists: the crawler's own folder for this task
    ├── crawler_forensics.json        ← crawler's own file (unchanged)
    ├── evidence_report.docx          ← crawler's own file (unchanged)
    └── collector/                    ← NEW, only the collector writes here
        ├── bodies/                   ← HTML / JS / CSS / JSON response bodies
        │   ├── 5355ea2a…d371d.js         (file name = SHA-256 of its content → stored once)
        │   ├── c6c5e74d…18ac0.css
        │   ├── c28febb2…b290c.html
        │   └── 9f1b…e21a.json
        ├── pages/                    ← snapshots
        │   ├── 01_home.html              (rendered HTML)
        │   ├── 01_home.png               (1920×1080 screenshot)
        │   ├── 02_login.html
        │   ├── 02_login.png
        │   ├── …
        │   ├── 09_final.html
        │   └── 09_final.png
        └── special/                  ← once-per-site files
            ├── 5d54cf41….txt             (robots.txt)
            ├── 0d0a329a….png             (favicon)
            └── 2afc23dd….webmanif        (manifest)
```

The root `outputs` can be changed with `COLLECTOR_OUTPUT_ROOT`.

### In the database: 4 new tables

They live in the separate database **`crawl_similarity_db`**, not in the video-analysis database.
Everything is linked by `task_id`, which is the same number as `video_tasks.id` in the other
database and as the `outputs/{task_id}` folder.

```
                        ┌──────────────────────────┐
                        │      crawl_capture        │  1 row per crawl
                        │  task_id, domain, IP, TLS │
                        └────────────┬─────────────┘
                                     │ task_id
           ┌─────────────────────────┼───────────────────────────┐
           ▼                         ▼                           ▼
┌─────────────────────┐   ┌──────────────────────┐   ┌───────────────────────┐
│    crawl_request     │   │      crawl_page       │   │    crawl_forensic      │
│ 1 row per response / │   │ 1 row per snapshot    │   │ 1 row per              │
│ websocket / site file│   │                       │   │ forensic_store key     │
└──────────┬──────────┘   └──────────┬───────────┘   └───────────────────────┘
           │ body_path                 │ *_path
           ▼                           ▼
   outputs/{id}/collector/bodies   outputs/{id}/collector/pages
```

#### Table `crawl_capture` — one row per crawl ([models.py:12](models.py#L12))

| Column | Meaning | Example |
|---|---|---|
| `id` | row number | `1` |
| `task_id` | the crawl's task number | `42` |
| `clean_domain` | website domain | `ts777.info` |
| `input_url` | URL the crawl was given | `https://www.ts777.info/#/register?…` |
| `final_url` | URL the browser ended on | `https://www.ts777.info/#/deposit` |
| `redirect_chain` | redirects of the first page load | `[{"url": "http://…", "status": 301}, {"url": "https://…", "status": 200}]` |
| `started_at` / `finished_at` | timestamps | `2026-09-29 15:42:30+00` |
| `collector_version` | version of this code | `1.0` |
| `network_label` | your label for VPN/network | `office-vpn` |
| `exit_ip` | crawler's public IP | `103.x.x.x` |
| `user_agent` / `viewport` | browser identity / size | `Mozilla/5.0 …` / `{"width":1920,"height":1080}` |
| `server_ip` | website's server IP | `172.67.x.x` |
| `asn` | server network owner | `{"asn": "13335", "as_name": "CLOUDFLARENET", "country": "US", …}` |
| `tls` | certificate facts | `{"sha256": "ab12…", "issuer": "CN=R3,O=Let's Encrypt", "san": ["ts777.info", …], …}` |
| `dns` | IP addresses | `{"A": ["172.67.x.x"], "AAAA": []}` |
| `error_count` / `errors` | crawl warnings + collector errors | `3` / `[{"source": "root", "message": "Auth completed with warnings…"}]` |

#### Table `crawl_request` — one row per network response ([models.py:37](models.py#L37))

Usually a few hundred rows per crawl.

| Column | Meaning | Example |
|---|---|---|
| `task_id` | which crawl | `42` |
| `page_url` | page that was open when it arrived | `https://ts777.info/#/home` |
| `request_url` | full URL incl. query string | `https://cdn.x.com/assets/index-8f3a.js` |
| `method` | GET / POST … | `GET` |
| `resource_type` | `document`, `script`, `stylesheet`, `xhr`, `fetch`, `image`, `font`, `media`, `websocket`, or `site:robots.txt` / `site:favicon` / … | `script` |
| `status` | HTTP status | `200` |
| `content_type` | file type | `application/javascript` |
| `headers` | response headers (cookie names only) | `{"server": "nginx", "set-cookie": ["sid"], …}` |
| `redirect_chain` | only if redirected | `[{"url": "/go", "status": 302}, {"url": "/page2", "status": 200}]` |
| `body_path` | file on disk (empty for images/fonts/video) | `outputs/42/collector/bodies/5355….js` |
| `body_sha256` | fingerprint of the body | `5355ea2a…` |
| `size` | bytes | `184233` |
| `seen_at` | when | timestamp |

#### Table `crawl_page` — one row per snapshot ([models.py:57](models.py#L57))

| Column | Meaning | Example |
|---|---|---|
| `task_id` | which crawl | `42` |
| `phase_label` | order + name | `03_login`, `09_final` |
| `page_url` / `title` | where / page title | `https://ts777.info/#/login` / `TS777` |
| `rendered_html_path` + `rendered_sha256` | HTML after JavaScript | `outputs/42/collector/pages/03_login.html` |
| `raw_html_path` + `raw_sha256` | original HTML from server | `outputs/42/collector/bodies/c28f….html` |
| `screenshot_path` | PNG | `outputs/42/collector/pages/03_login.png` |
| `response_headers` | headers of the page's HTML (server, CSP, CORS, x-powered-by…) | `{"server": "cloudflare", "content-security-policy": "…"}` |
| `cookies` | cookie names + domains | `[{"name": "sid", "domain": ".ts777.info"}]` |
| `seen_at` | when | timestamp |

#### Table `crawl_forensic` — the crawler's own findings, copied as-is ([models.py:76](models.py#L76))

| Column | Meaning | Example |
|---|---|---|
| `task_id` | which crawl | `42` |
| `kind` | which part of `forensic_store` | `payment_apis`, `apks`, `legal_intelligence`, `social_intelligence`, … |
| `payload` | exactly what the crawler found | `[{"url": "…/pay", "data": {"vpa": "abc@upi"}}]` |
| `seen_at` | when | timestamp |

---

## 9. Secrets: what is deliberately NOT saved

The crawler logs in with seed accounts, so passwords and session cookies flow through the browser.

| Secret | Why it isn't saved |
|---|---|
| Cookie **values** | `set-cookie` headers are cut down to names (`_safe_headers`), and cookies are stored as name + domain only |
| Password / OTP typed into forms | These travel in **request** bodies (POST), and the collector never reads request bodies |
| `Authorization` / bearer tokens | These are in **request** headers, which are never stored. They are also dropped from response headers |

The test checks this: it types a fake password, sets a fake cookie, and then searches the whole
database and every saved file to prove neither appears.

**Known gap:** if a site's login API *answers* with a token inside its JSON, or puts a token in a
URL, that is stored, because the requirement is to keep bodies and URLs as seen.

---

## 10. Settings (environment variables)

Defined in [settings.py](settings.py). Put them in `.env` or the shell.

| Variable | Default | Meaning |
|---|---|---|
| `COLLECTOR_ENABLED` | off | master switch (`1` = on) |
| `COLLECTOR_DATABASE_URL` | empty | where captured data goes; empty = `crawl_similarity_db` on the project's Postgres server |
| `COLLECTOR_OUTPUT_ROOT` | `outputs` | base folder for files |
| `COLLECTOR_MAX_BODY_MB` | `10` | bigger bodies are not saved |
| `COLLECTOR_MAX_SNAPSHOTS` | `15` | snapshot limit per crawl |
| `COLLECTOR_NETWORK_LABEL` | empty | label for the VPN/network used |
| `COLLECTOR_EXTERNAL_LOOKUPS` | on | exit-IP + ASN lookups (`0` = off) |

---

## 11. The test, in plain words ([test_collector.py](test_collector.py))

It pretends to be a small website and a small crawl, with no internet, no real crawler and no
Postgres:

1. Starts a tiny local web server with 2 pages sharing the same `app.js`, a CSS file, a JSON API,
   a font, robots.txt, a manifest, a favicon, a redirect `/go → /page2`, and a cookie `session=SECRET`.
2. Uses a temporary SQLite database and a temporary output folder.
3. Opens Chrome, calls `attach()`, visits the pages, types a fake password, sends a POST, opens a
   WebSocket, logs a fake crawler warning, then calls `finish()` with a fake `forensic_store`.
4. Checks: rows exist in all 4 tables; `app.js` seen twice but stored once; font bytes not stored;
   the redirect chain is recorded; site files are saved; snapshots have HTML + PNG; cookie names
   are there but the cookie value and password are nowhere; the warning was recorded.

Run it: `.venv/bin/python crawler_engine/collector/test_collector.py`. It should print `OK: …`.

---

## 12. Quick way to look at what was captured

After a crawl with `COLLECTOR_ENABLED=1` (replace 42 with your task id):

```sql
SELECT resource_type, count(*) FROM crawl_request WHERE task_id = 42 GROUP BY 1;
SELECT phase_label, page_url, screenshot_path FROM crawl_page WHERE task_id = 42 ORDER BY id;
SELECT kind, payload FROM crawl_forensic WHERE task_id = 42;
SELECT clean_domain, server_ip, tls->>'issuer', error_count FROM crawl_capture WHERE task_id = 42;
```

Or just open the folder `outputs/42/collector/pages/` and look at the screenshots.
