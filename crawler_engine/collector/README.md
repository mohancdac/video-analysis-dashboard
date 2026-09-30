# Similarity collector

Passive capture of the raw material the crawler sees but currently discards, stored so a
later similarity phase can derive parameters from it (analytics IDs, bundle hashes, DOM
hashes, favicon hash, TLS/ASN overlap, ...). **This phase stores only; it does no extraction,
comparison or scoring.**

The collector only listens and reads. It never clicks, navigates or waits on the crawl, and
every operation is wrapped: a failure is logged at debug/warning level and the crawl continues.

## Enable

```bash
COLLECTOR_ENABLED=1        # off by default; when off the package is not even imported
```

Optional knobs (environment / `.env`, which api.py already loads):

| Variable | Default | Meaning |
|---|---|---|
| `COLLECTOR_DATABASE_URL` | empty | Separate DB for captured data. Empty = database `crawl_similarity_db` on the same server as `DATABASE_URL` (auto-created). SQLite project DB → `./crawl_similarity.db` |
| `COLLECTOR_OUTPUT_ROOT` | `outputs` | Files go to `{root}/{task_id}/collector/` |
| `COLLECTOR_MAX_BODY_MB` | `10` | Larger bodies: URL + headers + size only |
| `COLLECTOR_MAX_SNAPSHOTS` | `15` | Cap on automatic HTML + screenshot snapshots |
| `COLLECTOR_NETWORK_LABEL` | empty | Free text: which VPN / network / exit was used |
| `COLLECTOR_EXTERNAL_LOOKUPS` | `1` | Exit IP (api.ipify.org, via the browser) and ASN (whois.cymru.com). `0` disables both third-party calls |

The collector does nothing when `task_id` is `None` (e.g. `python crawler.py <url>`).

## What is captured

| What | Where |
|---|---|
| Every response on the main page and every popup/background tab: full URL, method, resource type, status, content-type, response headers, redirect chain | `crawl_request` |
| Bodies of document / script / stylesheet, and xhr/fetch with JSON or text content-type. Deduped by SHA-256, ≤ 10 MB, 10 s read timeout | `bodies/<sha256>.<ext>` + `crawl_request.body_sha256` |
| Fonts, images, media: URL + headers + size only (no bytes) | `crawl_request` |
| WebSocket URLs | `crawl_request` (`resource_type='websocket'`) |
| Snapshot on every new main-frame URL (including SPA `#/route` changes) + a `final` one at crawl end: rendered HTML (`page.content()`), raw HTML (first document response), title, URL, 1920×1080 viewport screenshot, document response headers, cookie **names + domains** | `pages/NN_<label>.html/.png` + `crawl_page` |
| robots.txt, sitemap.xml, /.well-known/security.txt, PWA manifest, favicon | `special/<sha256>.<ext>` + `crawl_request` (`resource_type='site:…'`) |
| TLS leaf cert (SHA-256 fingerprint, issuer, subject, serial, SANs, validity) + Playwright security details | `crawl_capture.tls` |
| Server IP, ASN, DNS A/AAAA, final URL, main redirect chain | `crawl_capture` |
| Run context: task_id, domain, input/final URL, start/finish time, network label, exit IP, user agent, viewport, every WARNING+ log line emitted during the crawl (= failed phases) and collector errors | `crawl_capture` |
| `forensic_store`: one row per top-level key, payload stored as-is | `crawl_forensic` |

### Never stored
- Cookie values: `set-cookie` headers are reduced to cookie names, and cookies are stored as name + domain only.
- Request bodies (POST data with the seed password or OTP): request bodies are never read.
- Request headers (`Authorization` / bearer tokens live there): not stored. `authorization`, `proxy-authorization` and `cookie` are also dropped from response headers.

### Known limits
- Response bodies and URLs are stored as seen. A login API's JSON response, or a URL query string, may contain session tokens for the seed account. They are not filtered in this phase.
- DNS is A/AAAA only. NS/MX/TXT need `dnspython`, which is not installed.
- TLS serial/SAN/issuer parsing uses `cryptography`. It is in the venv as a transitive dependency but not declared in requirements.txt. Without it, only the fingerprint and Playwright's issuer/validity are recorded.
- If one DB flush fails, that batch of rows is dropped with a warning. The crawl is unaffected.

## Storage flow
Rows are buffered in memory and written in one transaction per snapshot and at crawl end. All
disk and DB work runs in `asyncio.to_thread`.

The captured data lives in its **own database**, kept apart from the video-analysis DB. It has its
own `Base`, engine and session in `models.py`. By default it is `crawl_similarity_db` on the same
Postgres server as the project's `DATABASE_URL`, i.e. the same Docker container. It borrows only
the host, port and credentials from `DATABASE_URL`. On first flush the collector runs
`CREATE DATABASE` if the database is missing, then `create_all` for its four tables. The
video-analysis DB is never written to.

## Useful queries for the similarity phase

```sql
-- Sites sharing an identical JS/CSS bundle
SELECT r.body_sha256, array_agg(DISTINCT c.clean_domain)
FROM crawl_request r JOIN crawl_capture c USING (task_id)
WHERE r.resource_type IN ('script','stylesheet') AND r.body_sha256 IS NOT NULL
GROUP BY 1 HAVING count(DISTINCT c.clean_domain) > 1;

-- Same favicon / TLS cert / server IP across domains
SELECT body_sha256, count(*) FROM crawl_request WHERE resource_type = 'site:favicon' GROUP BY 1;
SELECT tls->>'sha256', array_agg(clean_domain) FROM crawl_capture GROUP BY 1;
```

## Test (no crawler, seed accounts, solvers or Postgres)

```bash
.venv/bin/python crawler_engine/collector/test_collector.py
```

It serves local pages and runs attach → auto snapshots → finish against SQLite in a temp
dir. It asserts rows, files, SHA-256 dedup, redirect chain, the websocket, site files, and that
the cookie value and POSTed password appear nowhere in the DB or on disk.
