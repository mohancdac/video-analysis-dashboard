# Similarity collector (v3, plugin)

A passive **plugin on a Playwright browser session**. Attach it to a `BrowserContext` and it
records whatever happens there — every tab, request, response, WebSocket message, download
and navigation — until the session closes. It doesn't know or care how the crawl works, how
far it gets, or whether it succeeds.

It stores raw material for the separate, future **similarity-check** component, which derives
parameters (pixel/analytics IDs, cashier hosts, API shape, tenant IDs, bundle/favicon/DOM
hashes, visual hashes, …) and scores sites against each other. **The collector stores only.
It does no extraction, filtering or scoring.**

It only listens and reads. It never clicks, navigates or waits on the crawl, and every
operation is wrapped: a failure is logged and the crawl continues.

## Using it from any crawler

```python
context = await browser.new_context(...)
collector = await attach(context, task_id=123)   # before the first page; task_id is optional
page = await context.new_page()                   # every tab is picked up automatically
...crawl however you like...
await collector.finish(extra=forensic_store)      # optional: final snapshot of all tabs + extra data
```

Without `finish()`, the collector still saves everything when the session closes or the
browser crashes (`end_reason` = `context_closed` / `browser_disconnected`). Pending rows are
also flushed every 5 s, so a crashed crawl keeps what it captured.

## Setup

```bash
docker compose -f crawler_engine/collector/docker-compose.yml up -d   # own Postgres, port 5434
COLLECTOR_ENABLED=1                                                     # .env or shell
```

All data lives outside the repo, under `~/similarity-data/` (`SIMILARITY_DATA_DIR`):

```
~/similarity-data/
├── postgres/                        database files of the similarity_db container
├── blobs/ab/cd/<sha256>.<ext>[.inl][.gz]  every unique file, stored ONCE across all crawls
├── captures/<capture_uid>/pages/    per-crawl snapshot links (NN_label.html.gz/.jpg/_full.jpg) for browsing
└── backups/                         pg_dump files from backup.sh
```

Backups: `crawler_engine/collector/backup.sh` (keeps the newest 14; cron line inside the script).

**Reading a stored file:** always use `read_blob(crawl_blob.path)` (`from crawler_engine.collector import
read_blob`). It decompresses `.gz` files and puts inline images back into `.inl` HTML, so it returns the
exact original bytes, whose SHA-256 is the blob's ID.

### How storage is kept small (all lossless unless noted)
| Measure | Effect |
|---|---|
| Content addressing (SHA-256) | identical files stored once across all crawls |
| **gzip** for text (HTML/JS/CSS/JSON…) when it saves >10% | text ~8× smaller (`encoding` = `gzip`) |
| **Inline images split out**: base64 `data:` images ≥ 4 KB inside HTML become their own image blobs; the HTML keeps a reference (`encoding` = `inline+gzip`) | a page with 2.75 MB of inline PNGs is no longer duplicated per snapshot; the images become hashable files |
| **JPEG** (quality 80) screenshots | ~3–5× smaller than PNG |
| **Soft-404 site files**: robots/sitemap/security.txt… answered with the site's HTML | not stored again (`body_note='soft_404_html'`, hash in `details`) |
| *(lossy)* **Polling cap**: max 3 different bodies per API endpoint per crawl | further copies keep their row + hash (`polling_cap`), not the bytes |
| *(lossy)* **Vendor beacons/SDKs**: Google Analytics, DoubleClick, Ads, Cloudflare Insights, Clarity, Hotjar, Yandex | URL + headers kept (IDs are in the URL), body not stored (`vendor_skipped`). Tag managers and pixel configs ARE stored, because they hold the IDs |
| *(lossy)* **Image cap 300 KB** | bigger images: metadata only (`too_large`) |

Measured on a live crawl of tswindd.cc: **26.0 MB of original content → 10.3 MB on disk**, with no
crawl slowdown (18.5 s with the collector off vs 18.7 s on).

| Variable | Default | Meaning |
|---|---|---|
| `COLLECTOR_ENABLED` | off | Master switch. When off, the package is not even imported |
| `SIMILARITY_DATA_DIR` | `~/similarity-data` | Root for blobs / captures / postgres / backups |
| `COLLECTOR_DATABASE_URL` | `postgresql://similarity:similarity@localhost:5434/similarity` | The collector's own DB (auto-creates DB + tables) |
| `COLLECTOR_MAX_BODY_MB` | `10` | Larger bodies: metadata only |
| `COLLECTOR_MAX_IMAGE_MB` | `0.3` | Larger images: metadata only |
| `COLLECTOR_MAX_BODIES_PER_ENDPOINT` | `3` | Polling cap: different API bodies stored per endpoint per crawl |
| `COLLECTOR_MAX_SNAPSHOTS` | `15` | Cap on automatic snapshots per session (home_clean/final are extra) |
| `COLLECTOR_DOM_POLL_S` | `2` | Page-change check interval per tab |
| `COLLECTOR_DOM_MIN_GAP_S` | `5` | Min seconds between page-change captures per tab |
| `COLLECTOR_MAX_DOM_CAPTURES` | `20` | Max page-change captures per session |
| `COLLECTOR_MAX_HOSTS` | `10` | Distinct page hosts that get TLS/IP/DNS/site-file capture |
| `COLLECTOR_BODY_TIMEOUT_S` | `10` | Wait for a response body before giving up |
| `COLLECTOR_HOME_CLEAN_DELAY_S` | `8` | Delay before a tab's popup-free `home_clean` snapshot |
| `COLLECTOR_FLUSH_INTERVAL_S` | `5` | Periodic DB flush |
| `COLLECTOR_NETWORK_LABEL` | empty | Which VPN / network / exit was used |
| `COLLECTOR_EXTERNAL_LOOKUPS` | `1` | Exit IP (api.ipify.org) + DNS/ASN over DNS-over-HTTPS (cloudflare-dns.com, Team Cymru). `0` = stdlib A/AAAA only |

## Schema (database `similarity`)

```
crawl_capture 1─┬─N crawl_host       per distinct page host: TLS / IP / ASN / DNS
                ├─N crawl_request ─┐  per request/response, websocket, download, source map, site file
                ├─N crawl_page ────┤  per snapshot
                ├─N crawl_ws_frame │  per WebSocket message
                └─N crawl_extra    │  whatever finish(extra=...) receives (today: forensic_store keys)
                                   └─N:1 crawl_blob  one row per unique file (sha256 = primary key)

domain_lookup   per domain (not per crawl): raw RDAP / crt.sh / Cert Spotter answers, filled by enrich.py
```

Column-by-column details are in `HOW_IT_WORKS.md` §8. Schema upgrades are **additive only**: a
column added to `models.py` later is created with `ALTER TABLE … ADD COLUMN` on the next run. Nothing
is ever dropped or changed.

## Enrichment job: per-domain facts (separate from crawls)

```bash
.venv/bin/python -m crawler_engine.collector.enrich                     # every host seen in crawl_host, if stale
.venv/bin/python -m crawler_engine.collector.enrich cricway.online x.cc  # specific domains
```

It fills the `domain_lookup` table in the same `similarity` database, one row per lookup, with the
raw JSON answer:

| source | Gives | Notes |
|---|---|---|
| `rdap` | registrar, registrant (often masked), registration/expiry dates | rdap.org → the registry |
| `crtsh` | every certificate ever issued for the domain + subdomains (history) | often overloaded (502); retried, then `error` and retried next run |
| `certspotter` | current certificates with issuer and key hashes | free without a key (~100 queries/hour); works when crt.sh is down |

- **Domains:** taken from `crawl_host.host` minus `www.`. A subdomain that isn't registered
  (`pay.x.com`) falls back to `x.com`. IP addresses are skipped.
- **Refresh:** a lookup is repeated once the last good one is older than
  `COLLECTOR_ENRICH_MAX_AGE_DAYS` (default 30). Each refresh adds a new row, so history is kept.
- **When to run it:** it never runs inside a crawl. Run it by hand or from cron after crawls.

## Page changes without navigation
Drawers, modals and support panels often open without changing the URL. Every 2 s the collector
reads two numbers from each tab (element count and text length; a read-only check). On a big change
(≥15%) that isn't a navigation, it saves the **HTML only** (`phase_label` `NN_domchange`): no
screenshot, no clicking, nothing left in the page. Limits: ≥5 s apart per tab, 20 per session,
identical HTML skipped.

## Never stored
- **Cookie values.** Set-cookie is reduced to names; cookies are stored as name + domain only.
- **Password / OTP typed into forms.** POST bodies and sent WebSocket frames keep field **names** only.
- **Auth tokens.** Any request header whose name contains auth/token/session/sign/key/secret/pass/otp/csrf/cookie is kept with value `null`. When a lost body is re-fetched, the original headers are reused in memory only.

## Known limits
- Response bodies, received WebSocket messages and URLs are stored as seen. They may echo the
  seed account's IDs or tokens. Blocklisting belongs to the similarity-check.
- A re-fetched body (`body_note='refetched'`) is a second copy fetched moments later. GETs whose
  URL looks state-changing (logout, claim, order, pay, …) are never re-fetched.
- NS/MX/TXT are asked for the host minus `www.`; there is no public-suffix list for deeper subdomains.
- TLS serial/SAN/issuer parsing uses `cryptography`. It is in the venv as a transitive dependency
  but not declared in requirements.txt.
- If a DB flush fails, that batch's rows are dropped with a warning (its blobs are retried).
  The crawl is unaffected.

## Test (no crawler, seed accounts, solvers or Postgres)

```bash
.venv/bin/python crawler_engine/collector/test_collector.py
# or against a throwaway Postgres DB:
COLLECTOR_DATABASE_URL=postgresql://similarity:similarity@localhost:5434/collector_test .venv/bin/python crawler_engine/collector/test_collector.py
```

It runs four sessions:
1. **Full:** popup tab, a drawer opened by a click, API polling, inline images, a soft 404; calls `finish()`.
2. **No task ID:** just closes the session, without `finish()`.
3. **Flood:** the page changes every 100 ms.
4. **Failing check:** the page-change check always throws.

It asserts every capture path, exact byte-for-byte recovery through `read_blob`, the size
reductions, the limits, and that no cookie value, password or token appears in the DB or in any
(decompressed) file. It also fails on any failed database write.

See `HOW_IT_WORKS.md` for a plain-language walkthrough, and `MERGE_NOTES.md` for the repo owner.
