# How the collector works — a plain-language walkthrough (v3)

This file explains what the collector does, how it plugs into a crawler, what it saves and
where, and which algorithms it uses while storing. You don't need to read the code first.
Sections point to the exact lines if you want to look.

---

## 1. The big idea

A crawler drives a real Chrome browser (through Playwright). While it does, the browser
downloads hundreds of things: HTML, JavaScript, CSS, API answers, images, WebSocket messages.
**The crawler keeps almost none of it.**

The collector is a **plugin on the browser session**. It watches the session, copies everything
a future similarity parameter might need, puts files on disk, and puts a searchable index in its
own database.

```
ANY Playwright crawler ──(browser session watched by)──▶ COLLECTOR ──▶ ~/similarity-data + DB "similarity"
                                                                              │
                                                                              ▼
                                                     SIMILARITY-CHECK (future, separate component)
                                                     derives parameters → compares all sites → score
```

Think of it as a **dash-cam**:
- It doesn't care who drives or how. The current crawler, a rewritten one, or the benchmark runner
  all work, as long as they use a Playwright browser session.
- It records **however far the drive goes**. A crawl that stops after one page still gets that page stored.
- If the car crashes (the crawler errors out or the browser dies), the footage up to that point is
  already saved.
- If the dash-cam breaks, the car keeps driving.

---

## 2. The files in this folder

| File | What it is |
|---|---|
| [`__init__.py`](__init__.py) | Makes the folder a package; exposes `attach` |
| [`settings.py`](settings.py) | On/off switch, paths and limits, from environment variables |
| [`models.py`](models.py) | The collector's **own** database connection and its 7 tables |
| [`collector.py`](collector.py) | **All the logic**: listening, storing, snapshots, database writes |
| [`docker-compose.yml`](docker-compose.yml) | The collector's own Postgres container (`similarity_db`, port 5434) |
| [`backup.sh`](backup.sh) | Database backup (pg_dump), keeps the newest 14 |
| [`test_collector.py`](test_collector.py) | Self-check that runs without the real crawler |

---

## 3. How it plugs into `runner.py` (the only existing file touched)

### Block 1 — plug in ([runner.py:81-86](../runner.py#L81-L86))

```python
context = await browser.new_context(...)          # the crawler creates its browser session

# === similarity-collector (added) : START ===
_collector = None
if os.environ.get("COLLECTOR_ENABLED", "").strip().lower() in ("1", "true", "yes", "on"):
    from crawler_engine.collector import attach as _collector_attach
    _collector = await _collector_attach(context, task_id=task_id)
# === similarity-collector (added) : END ===

page = await context.new_page()                    # the crawler's first tab
```

- The collector is given **only the browser session** (`context`), plus the task number so its
  data can be matched to the dashboard's task later.
- It is plugged in **before the first tab exists**, so it sees every tab from the very first one.
  It needs no page, URL or domain.
- If the switch is off, the collector code is never even loaded.

### Block 2 — optional "finish" ([runner.py:229-232](../runner.py#L229-L232))

```python
if _collector:
    await _collector.finish(extra=forensic_store)
```

- **If called:** it takes a final snapshot of every open tab and stores the crawler's
  `forensic_store` as-is.
- **If not called** (a future crawler, or a crash before this line): the collector notices the
  browser session closing and saves everything by itself.

---

## 4. How "listening" works

Playwright lets you say "whenever X happens, call my function" (**event listeners**). The
collector registers these ([`start` / `_watch` — collector.py:344-363](collector.py#L344-L363)):

| Listener | Fires when… | Collector does… |
|---|---|---|
| `context.on("page")` | any new tab/popup opens (including the first page) | numbers it (`page_seq` 0, 1, 2…) and attaches the listeners below |
| `page.on("response")` | any file/answer arrives on that tab | Job A: record it |
| `page.on("websocket")` | the tab opens a live socket | record URL + messages |
| `page.on("download")` | the browser downloads a file (e.g. an APK) | record URL + hashes |
| `page.on("framenavigated")` | the tab moves to a new URL | Job B: schedule a snapshot |
| `context.on("close")` / `browser.on("disconnected")` | the session ends or crashes | save everything (§6) |

All tabs are treated **the same**. There is no special "main page".

- **Never slows or crashes the crawl.** Each job runs as a background task
  ([`_spawn` — collector.py:365](collector.py#L365)). Disk and database work runs in a separate
  thread. Every task and listener is wrapped in error catchers (`_run`, `_guarded`), so an error
  is noted and the crawl carries on.

---

## 5. The collector's jobs

### Job A — every request and response ([`_on_response` — collector.py:424](collector.py#L424))

```
response arrives on any tab
   ├─ 1. decide whether to keep the body (_body_plan, collector.py:411):
   │       3xx redirect → no ("redirect")   video/audio/font → no ("skipped_media")
   │       analytics/ad beacon hosts (Google Analytics, DoubleClick…) → no ("vendor_skipped";
   │           their IDs are in the URL, which is kept)
   │       image > 300 KB or other > 10 MB → no ("too_large")
   │       everything else — HTML, JS, CSS, ALL xhr/fetch, images ≤ 300 KB, manifests → YES
   │       API polling: once an endpoint has 3 different bodies stored, further new ones keep
   │           only their hash ("polling_cap", _over_polling_cap collector.py:489)
   ├─ 2. if yes, START reading the body immediately (Chrome deletes bodies when a page navigates)
   ├─ 3. URL, host, method, type, status, content-type, response headers
   ├─ 4. request headers: every NAME kept; auth/token/session/key/cookie… values → null
   ├─ 5. POST/PUT body: field NAMES only, e.g. ["pw", "remember"]
   ├─ 6. redirects → the hop list, e.g. /go (302) → /page2 (200)
   ├─ 7. body arrived → stored in the blob store (§7) → its SHA-256 goes in the row
   │       JS/CSS → look for "sourceMappingURL" → fetch that source map as well
   │       body lost → one safe re-fetch of the GET in the same session ("refetched")
   └─ 8. one crawl_request row, with body_note saying what happened
```

- **WebSockets:** up to 200 messages per socket. **Received** messages are kept (up to 64 KB each).
  **Sent** messages keep only their field **names**, because a socket login can carry a token.
- **Downloads:** URL, filename, SHA-256, MD5 and size. The file itself isn't kept.

### Job B — snapshots ([collector.py:611-768](collector.py#L611-L768))

Every time **any tab** moves to a **new** URL:

```
navigates → wait 2 s → still there? → snapshot:
   • rendered HTML (after JavaScript)       • raw HTML (as the server sent it, from Job A)
   • title, URL, page kind: home / cashier / other
   • 1920×1080 JPEG screenshot; home & cashier pages also get a FULL-PAGE one (≤ 8000 px)
   • cookie names + domains      • non-standard window names ("Stomp", "__reactRouterVersion", …)
   • that page's HTML response headers
   → HTML and JPEGs go to the blob store; links appear in captures/<uid>/pages/ for browsing
```

**Page changes without navigation** ([`_watch_dom` — collector.py:672](collector.py#L672)). A drawer,
modal or support panel often opens **without the URL changing**, so no navigation snapshot is taken.
For that, every 2 s per tab the collector reads two numbers from the page: the element count and the
text length. It's a read-only check of a few milliseconds.

```
big change (≥ 15%), not just after a navigation, ≥ 5 s since this tab's last capture?
   → save the HTML ONLY ("NN_domchange"): no screenshot, no clicking, nothing left in the page
limits: max 20 per session, identical HTML skipped; a failing check is logged once and retried
```

- **Limits:** 15 snapshots per session, plus two special ones:
  - `home_clean`: 8 s after a tab lands on a home page, once popups have been dismissed.
  - `final`: every open tab, when `finish()` is called.
- **Label names:** the first tab's labels look like `03_wallet_recharge`; other tabs get a prefix,
  like `05_tab1_wallet_recharge`.

### Job C — facts per host ([`_collect_host` — collector.py:799](collector.py#L799))

For **every distinct host that delivers a page** in any tab (the target, its mirrors, a payment
gateway in a popup; up to 10 per session), once each:

| What | How |
|---|---|
| Server IP | from Playwright |
| TLS certificate | own connection to port 443: SHA-256 fingerprint, issuer, subject, serial, SAN list, dates |
| DNS: A, AAAA, CNAME, NS, MX, TXT | DNS-over-HTTPS through the browser session |
| ASN (who owns the server's network) | Team Cymru DNS records, via the same DNS-over-HTTPS |
| robots.txt, sitemap.xml, security.txt, assetlinks.json, apple-app-site-association, ads.txt, app-ads.txt, manifest, favicon | downloaded once each (5 s timeout) |

Once per session, it also records the user agent, viewport and exit IP.

### Job D — which phases failed ([`_WarningCapture` — collector.py:290](collector.py#L290))

Every WARNING or ERROR the crawler logs during the session goes into `crawl_capture.errors`.
A `ContextVar` keeps parallel crawls apart.

---

## 6. How a session ends ([collector.py:869-955](collector.py#L869-L955))

```
Periodic flush:  every 5 s, pending rows → database   (a crash loses at most ~5 s)

finish(extra) called          → end_reason = "finished"
   final snapshot of every open tab → wait ≤ 5 s for in-flight work → store extra → flush
session closed without finish → end_reason = "context_closed"
browser died                  → end_reason = "browser_disconnected"
   wait ≤ 5 s for in-flight work → flush        (no snapshot: the pages are already gone)
```

Whichever happens first wins; the rest are ignored.

---

## 7. Storage algorithms

| Step | Algorithm | Why |
|---|---|---|
| **File identity** | **SHA-256** of the bytes: a 64-character fingerprint that is identical for identical files | exact "same file" matching across sites |
| **Content-addressed store** ([`_write_blob` — collector.py:196](collector.py#L196)) | path = `blobs/<first 2 hex>/<next 2 hex>/<sha256>.<ext>`; written **once**, skipped if already there; written to a temp file and atomically renamed | a JS bundle used by 100 sister sites is stored once; the 2-level folders keep each directory small |
| **Compression** | **gzip** (level 6) on non-image files, kept only if it saves >10% → `<sha256>.<ext>.gz`, `encoding = gzip`. The SHA-256 is still of the **original** bytes | text ~8× smaller on disk |
| **Inline images** ([`_split_inline_images` — collector.py:168](collector.py#L168)) | base64 `data:` URIs ≥ 4 KB inside HTML are decoded, stored as their own image blobs, and replaced in the HTML by `data:<mime>;collector-sha256=<sha>`. Only canonical base64 is replaced, so it can be rebuilt exactly. File marked `.inl`, `encoding = inline+gzip` | one site had 2.75 MB of inline PNGs repeated in every snapshot; now stored once |
| **Reading back** ([`read_blob` — collector.py:221](collector.py#L221)) | gunzip if `.gz`; if `.inl`, replace each reference with the base64 of its image blob → **byte-identical original** (the test checks the SHA-256) | the similarity-check never sees the storage tricks |
| **Polling cap** ([`_over_polling_cap` — collector.py:489](collector.py#L489)) | per (method, host, path): store the first 3 *different* bodies; later new ones keep row + SHA-256 in `details`, no bytes | live-rank/odds endpoints don't fill the disk |
| **Soft 404** | site files (robots, sitemap, security.txt, …) answered with `text/html` → `soft_404_html`, hash only | the home page isn't stored again as "security.txt" |
| **Screenshots** | JPEG, quality 80 | ~3–5× smaller than PNG; perceptual hashes are unaffected |
| **Page-change detection** ([`_watch_dom` — collector.py:672](collector.py#L672)) | every 2 s: element count + text length; capture if either moved ≥ 15% (min 30 elements / 200 chars), ≥ 4 s after a navigation, ≥ 5 s since the last capture; max 20; identical HTML (same SHA-256) skipped | drawers/modals captured without flooding |
| **Schema upgrades** | additive only: new model columns → `ALTER TABLE … ADD COLUMN` on start-up | stored data never touched |
| **Blob index** | `crawl_blob` row per unique file, inserted with **`INSERT … ON CONFLICT DO NOTHING`**, in the same transaction and *before* the rows that point to it | no duplicates; links always valid |
| **Keep-or-skip rules** | the table in Job A step 1 | bounded storage without losing signal |
| **Lost-body recovery** | read immediately; if Chrome dropped it, **one** re-fetch of a safe GET (never logout/claim/order/pay-like URLs; max 200 per session) | bodies lost on navigation |
| **Header redaction** | regex on header **name**: `auth|token|session|sign|key|secret|pass|otp|csrf|xsrf|cookie` → value null; set-cookie → names | structure kept, secrets dropped |
| **Field-name flattening** ([`_field_names` — collector.py:115](collector.py#L115)) | JSON → dotted key paths (`data.user.id`, `items[].sku`, first 50 array items); form bodies → `parse_qs` keys; multipart → `name="…"`; socket.io → prefix digits stripped. Values thrown away | API shape without credentials |
| **Redirect chain** | walk Playwright's `redirected_from` links back to the first hop, then reverse | full hop list with statuses |
| **Source maps** | regex `sourceMappingURL=` over the last 4 KB of JS/CSS (or the `SourceMap` header); resolve relative URL; max 30 | original file paths / project names |
| **Snapshot timing** | 2 s settle; skip URLs already captured; cap 15; `home_clean` 8 s after a home URL | stable screenshots within budget |
| **Page kind** ([`_page_kind` — collector.py:152](collector.py#L152)) | URL rules: empty/`home`/`index` path or fragment → home; deposit/recharge/cashier/wallet/payment/withdraw → cashier | decides which pages get full-page shots |
| **Window globals** | **set difference**: page's `window` names − a blank https page's names (from a private session the crawl can't see) | only the site's own additions |
| **TLS** | raw DER certificate → SHA-256 fingerprint + X.509 fields | exact certificate match across sites |
| **DNS / ASN** | DNS-over-HTTPS JSON; ASN from Team Cymru `d.c.b.a.origin.asn.cymru.com` TXT (IP octets reversed) | works where port 43/53 are blocked |
| **Downloads** | streaming SHA-256 + MD5 in 1 MB chunks | APK identity without keeping the file |
| **Batching** | rows buffered in memory → one transaction per flush (every 5 s, after each snapshot, at the end) → in a worker thread | no blocking on the crawl; partial crawls kept |
| **Semi-structured data** | Postgres **JSONB** | queryable JSON (`headers->>'server'`) |

---

## 8. The database: `similarity` (in the `similarity_db` container)

The project's database (`video_analysis_db`) is **never used**.

```
Container "video_analysis_db" (port 5433)   ← the project's (never touched by the collector)
Container "similarity_db"      (port 5434)   ← the collector's own
└── database "similarity"
```

### Relationships

```
                           ┌──────────────────────┐
                           │    crawl_capture     │  1 row per browser session
                           └──────────┬───────────┘
                                      │ capture_id
     ┌───────────────┬────────────────┼─────────────────┬──────────────────┐
     ▼               ▼                ▼                 ▼                  ▼
 crawl_host     crawl_request     crawl_page      crawl_ws_frame      crawl_extra
 per host       per request/      per snapshot    per WS message      finish(extra=…)
                response/…
                     │ body_sha256     │ rendered/raw/screenshot/fullpage _sha256
                     └────────┬────────┘
                              ▼
                         crawl_blob          1 row per unique file, shared by ALL captures
                              │ path
                              ▼
             ~/similarity-data/blobs/ab/cd/<sha256>.<ext>
```

### `crawl_capture` — one row per browser session

| Column | Type | Meaning / example |
|---|---|---|
| `id` | int PK | |
| `capture_uid` | uuid text, unique | the collector's own ID; also the `captures/<uid>/` folder |
| `task_id` | int, nullable, indexed | dashboard task (`video_tasks.id`); empty for CLI/benchmark runs |
| `source` | text | which crawler attached: `runner` |
| `first_url` / `last_url` | text | first and last page URL seen in any tab |
| `started_at` / `finished_at` | timestamptz | |
| `end_reason` | text | `finished` / `context_closed` / `browser_disconnected` |
| `collector_version` | text | `3.0` |
| `network_label` / `exit_ip` | text | your VPN label / `210.212.x.x` |
| `user_agent` / `viewport` | text / jsonb | `{"width":1920,"height":1080}` |
| `error_count` / `errors` | int / jsonb | crawl warnings + collector errors |

### `crawl_host` — one row per distinct host that delivered a page

| Column | Type | Meaning / example |
|---|---|---|
| `capture_id` | FK → crawl_capture | |
| `host` | text, indexed | `www.cricway.online`, `pay.gateway.xyz` |
| `first_url` / `first_status` / `redirect_chain` | | how the host was first reached |
| `server_ip` | text, indexed | `108.159.61.18` |
| `asn` | jsonb | `{"asn":"16509","as_name":"AMAZON-02 …","prefix":"108.159.61.0/24","country":"US"}` |
| `tls` | jsonb | `{"sha256":"…","issuer":"CN=Amazon RSA 2048 M01,…","serial":"…","san":[…],"not_after":"…"}` |
| `dns` | jsonb | `{"A":[…],"CNAME":["d19….cloudfront.net."],"NS":["june.ns.cloudflare.com."],"MX":[],"TXT":[]}` |

### `crawl_request` — one row per request/response (plus websocket, download, source map, site file)

| Column | Type | Meaning / example |
|---|---|---|
| `capture_id` | FK, indexed | |
| `page_seq` / `page_url` | int / text | which tab, and what it showed |
| `request_url` | text | full URL with query string |
| `host` | text, indexed | `api.robuzz.lol` |
| `method` / `resource_type` | text | `GET` / `document`, `script`, `stylesheet`, `xhr`, `fetch`, `image`, `font`, `media`, `websocket`, `download`, `sourcemap`, `site:robots.txt` … |
| `status` / `content_type` | int / text | `200` / `application/json` |
| `request_headers` | jsonb | `{"x-brand-id":"kit","authorization":null}` |
| `post_fields` | jsonb | `["pw","remember"]` |
| `headers` | jsonb | response headers; `set-cookie` → names |
| `redirect_chain` | jsonb | `[{"url":"/go","status":302},{"url":"/page2","status":200}]` |
| `body_sha256` | FK → crawl_blob | the stored body (empty if none) |
| `body_note` | text | `ok`, `refetched`, `too_large`, `skipped_media`, `vendor_skipped`, `polling_cap`, `soft_404_html`, `redirect`, `empty`, `timeout`, `unavailable…`, `http_404`, `hash_only` |
| `size` | int | bytes |
| `details` | jsonb | download `{"filename","sha256","md5"}`; source map `{"referenced_by": …}` |
| `seen_at` | timestamptz | |

### `crawl_page` — one row per snapshot

| Column | Type | Meaning / example |
|---|---|---|
| `capture_id`, `page_seq` | | |
| `phase_label` / `page_kind` | text | `05_tab1_wallet_recharge` / `cashier` |
| `page_url` / `title` | text | |
| `rendered_sha256` / `raw_sha256` | FK → crawl_blob | HTML after / before JavaScript |
| `screenshot_sha256` / `fullpage_sha256` | FK → crawl_blob | viewport PNG / full-page PNG |
| `response_headers` | jsonb | server, CSP, CORS, x-powered-by… |
| `cookies` | jsonb | `[{"name":"sid","domain":".site.cc"}]` |
| `window_globals` | jsonb | `["Stomp","__reactRouterVersion"]` |

### `crawl_ws_frame` — WebSocket messages

| Column | Type | Meaning / example |
|---|---|---|
| `capture_id`, `page_seq`, `ws_url` | | which socket |
| `direction` | text | `received` / `sent` |
| `payload` | text | received message (≤ 64 KB; binary as base64) |
| `payload_keys` | jsonb | sent messages: field names only, e.g. `["action","token"]` |
| `is_binary`, `size`, `seen_at` | | |

### `crawl_extra` — whatever the crawler passes to `finish(extra=…)`

| Column | Type | Meaning / example |
|---|---|---|
| `capture_id` | FK | |
| `kind` | text | `payment_apis`, `apks`, `legal_intelligence`, … (the `forensic_store` keys today) |
| `payload` | jsonb | exactly as the crawler had it |

### `crawl_blob` — the content-addressed file store

| Column | Type | Meaning / example |
|---|---|---|
| `sha256` | char(64) **PK** | the file's identity (SHA-256 of the **original** bytes) |
| `size` / `content_type` / `ext` | | original size `184233` / `application/javascript` / `js` |
| `path` | text | relative to `~/similarity-data`: `blobs/53/55/5355ea2a….js.gz` |
| `encoding` | text | `gzip`, `inline+gzip` (HTML with inline images moved out), or empty (stored as-is) |
| `stored_size` | int | bytes on disk, e.g. `41210` |
| `first_seen_at` / `first_capture_id` | | which capture first delivered it |

**Always read a blob with `read_blob(path)`.** It returns the original bytes whatever the encoding.

### `domain_lookup` — per-domain facts from public sources (filled by `enrich.py`)

Not per crawl: a domain's registration and certificate history are the same whichever crawl saw it.
The separate enrichment job ([enrich.py](enrich.py)) fills this table after crawls; it never runs
inside one.

| Column | Type | Meaning / example |
|---|---|---|
| `domain` | text, indexed | `tswindd.cc` (from `crawl_host.host` minus `www.`) |
| `source` | text | `rdap` (registrar, dates), `crtsh` (certificate history), `certspotter` (current certificates) |
| `fetched_at` | timestamptz | each refresh adds a row, so history is kept |
| `status` / `http_status` / `error` | | `ok`, `not_found`, `error` (retried on the next run) |
| `payload` | jsonb | the raw answer as received, e.g. RDAP `events` → registered `2025-08-01`, registrar `Name.com, Inc.` |

### On disk

```
~/similarity-data/
├── postgres/                              database files (managed by the container)
├── blobs/53/55/5355ea2a…d371d.js.gz       every unique file, once, across all crawls (text gzipped)
├── blobs/97/c5/97c5aa36…20e9.html.inl.gz  HTML with its inline images moved out to their own blobs
├── captures/<capture_uid>/pages/          01_home.html.gz, 01_home.jpg, 01_home_full.jpg, 04_domchange.html.gz … (links)
└── backups/                               similarity_YYYYMMDD_HHMMSS.dump
```

---

## 9. Secrets: what is deliberately NOT saved

| Secret | Why it isn't saved |
|---|---|
| Cookie **values** | set-cookie → names; cookies stored as name + domain only |
| Passwords / OTP typed into forms | POST bodies keep field **names** only |
| Auth tokens in request headers | secret-looking header names get value `null` |
| Tokens sent over WebSockets | sent messages keep field **names** only |

The test checks all of these by searching the whole DB and every blob for a fake password,
cookie value and bearer token. **Known gap (by design):** responses, received socket messages
and URLs are stored as seen, so they may contain the seed account's IDs. The similarity-check
removes those.

---

## 10. The test ([test_collector.py](test_collector.py))

A local web server and a local WebSocket server, plus four browser sessions:
1. **A full crawl.**
   - The home page is served as a 404, and pages contain a 6 KB inline base64 image.
   - The session opens a popup cashier tab, sends a bearer token, POSTs a password, polls an API
     5 times, exchanges socket messages, downloads an APK, **clicks open a support drawer** (no URL
     change) and hits a redirect. `sitemap.xml` answers with HTML.
   - Then it calls `finish(extra=…)`.
2. **A crawl that just closes.** No task ID and no `finish()`. It must save itself.
3. **Flood.** The page content changes every 100 ms; page-change captures must stay within the limits.
4. **Failing check.** The page-change check throws every time; the crawl must finish normally.

It checks:
- every capture path
- byte-exact recovery of every blob through `read_blob`
- inline-image splitting, gzip, JPEG, the polling cap and soft-404
- that the drawer's Telegram/WhatsApp links are in a saved HTML
- that no secret appears anywhere (compressed files are decompressed first)
- that **no database write failed**

It passes on SQLite and on Postgres.

---

## 11. Quick look at what was captured

```bash
docker exec -it similarity_db psql -U similarity -d similarity
```

```sql
SELECT id, task_id, end_reason, first_url, error_count FROM crawl_capture ORDER BY id DESC;
SELECT host, server_ip, asn->>'as_name', tls->>'issuer' FROM crawl_host WHERE capture_id = 1;
SELECT resource_type, body_note, count(*) FROM crawl_request WHERE capture_id = 1 GROUP BY 1, 2 ORDER BY 3 DESC;
SELECT page_seq, phase_label, page_kind, window_globals FROM crawl_page WHERE capture_id = 1 ORDER BY id;
-- which captures share a file with capture 1?
SELECT DISTINCT r2.capture_id FROM crawl_request r1 JOIN crawl_request r2 USING (body_sha256)
WHERE r1.capture_id = 1 AND r2.capture_id <> 1;
```

Or open `~/similarity-data/captures/<capture_uid>/pages/` and look at the screenshots.
