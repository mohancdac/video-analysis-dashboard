# Merge notes — similarity collector

## What this adds
A self-contained plugin package, `crawler_engine/collector/`. It attaches to a Playwright
browser session and passively records network traffic, HTML, screenshots, WebSocket messages,
downloads, served site files and TLS/IP/DNS facts. It stores them in **its own database and
folder** for a separate similarity-check component. It imports nothing from the crawler.
See `README.md` in the same folder.

## Files
**New** (all inside `crawler_engine/collector/`):
`__init__.py`, `collector.py`, `models.py`, `settings.py`, `enrich.py`, `test_collector.py`, `test_enrich.py`,
`docker-compose.yml` (its own Postgres), `backup.sh`, `README.md`, `HOW_IT_WORKS.md`, `MERGE_NOTES.md`

**Modified**: `crawler_engine/runner.py` only. It gets two marked blocks and nothing else.

Block 1, right after the browser context is created and before the first page:

```python
        context = await browser.new_context(
            ...
        )

        # === similarity-collector (added) : START ===
        _collector = None
        if os.environ.get("COLLECTOR_ENABLED", "").strip().lower() in ("1", "true", "yes", "on"):
            from crawler_engine.collector import attach as _collector_attach
            _collector = await _collector_attach(context, task_id=task_id)
        # === similarity-collector (added) : END ===

        page = await context.new_page()
```

Block 2 is optional. It adds a last snapshot and stores `forensic_store`; without it, the
collector still saves on context close:

```python
        except Exception as e:
            logging.warning(f"Failed to persist crawler forensics: {e}")

        # === similarity-collector (added) : START ===
        if _collector:
            await _collector.finish(extra=forensic_store)
        # === similarity-collector (added) : END ===
```

The same one-line `attach(context, …)` can be added to any other crawler, for example
`benchmark_manager.py` with `source="benchmark"`. That isn't done here, to keep the diff to one file.

## With the flag off (the default)
- `crawler_engine.collector` is never imported (verified).
- No listeners are registered, and no database or container is needed.
- Crawl behaviour, timing and output are unchanged.

## Enabling
1. `docker compose -f crawler_engine/collector/docker-compose.yml up -d` starts a separate
   container, `similarity_db`, on `127.0.0.1:5434`. Its data is kept in `~/similarity-data/postgres`.
2. `COLLECTOR_ENABLED=1` in `.env`.

## Not touched
- **Your database:** `video_analysis_db`, `database.py`, `models.py`. The collector has its own
  engine, session and `Base`, and never connects to your DB.
- **Your docker-compose.yml:** the collector's container is in its own compose file.
- **The `outputs/` folder:** collector files go to `~/similarity-data/`.
- **Crawl logic:** `handle_payment_response`, how `forensic_store` is filled, `crawler_engine.credentials`.
  The collector adds its own listeners next to yours and imports no crawler module.
- **App and dependencies:** FastAPI app, routes, startup, middleware, the event loop, requirements.txt.

## Its tables (database `similarity`, created automatically)
`crawl_capture`, `crawl_host`, `crawl_request`, `crawl_page`, `crawl_ws_frame`, `crawl_extra`,
`crawl_blob`, plus `domain_lookup` (filled by the separate `enrich.py` job, never during a crawl).

`crawl_capture.task_id` equals `video_tasks.id` by value. It's optional, and there is no foreign
key, because they are separate databases.

## Runtime cost
- **In the browser:** one extra listener task per response. Bodies are hashed and written off the
  event loop, and the DB is flushed every 5 s in a worker thread. Snapshots take about 0.3–1 s of
  browser time each (15 at most by default) and run in parallel with the crawl.
- **Page-change check:** every 2 s per tab, a read-only check of the element count and text
  length (a few milliseconds). On a big change it saves the HTML only, at most once per 5 s per
  tab and 20 times per crawl.
- **Re-fetches:** a lost GET body is re-fetched at most once, and at most 200 per crawl.
- **At the end:** `finish()` or a context close waits at most about 5 s for in-flight captures.
- **Measured on a live site (tswindd.cc):** the same scripted crawl took 18.5 s with the collector
  off and 18.7 s with it on (within normal variation). It stored 26.0 MB of content as 10.3 MB on disk.

## Outside calls (when `COLLECTOR_EXTERNAL_LOOKUPS=1`, the default)
All sent through the crawl's browser session:
- `api.ipify.org` for the exit IP
- `cloudflare-dns.com` DNS-over-HTTPS for DNS records and for the Team Cymru ASN records

Set it to `0` to use local A/AAAA lookups only.

The separate enrichment job (`python -m crawler_engine.collector.enrich`, run by hand or from cron) calls
`rdap.org`, `crt.sh` and `api.certspotter.com`. It is never run automatically and never during a crawl.
