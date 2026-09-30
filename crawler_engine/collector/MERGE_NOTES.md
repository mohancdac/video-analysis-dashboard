# Merge notes — similarity collector

## What this adds
A self-contained package, `crawler_engine/collector/`, that passively records network
traffic, HTML, screenshots, served site files and TLS/IP facts during a crawl, and stores
them for a later cross-site similarity phase. See `README.md` in the same folder.

## Files
**New** (all inside `crawler_engine/collector/`):
`__init__.py`, `collector.py`, `models.py`, `settings.py`, `test_collector.py`, `README.md`, `MERGE_NOTES.md`

**Modified**: `crawler_engine/runner.py` only. It gets two marked blocks and nothing else:

```python
        await Stealth().apply_stealth_async(page)

        # === similarity-collector (added) : START ===
        _collector = None
        if os.environ.get("COLLECTOR_ENABLED", "").strip().lower() in ("1", "true", "yes", "on"):
            from crawler_engine.collector import attach as _collector_attach
            _collector = await _collector_attach(page, context, task_id, clean_domain, url)
        # === similarity-collector (added) : END ===

        logging.info(f"Navigating to {normalized_url}...")
```

```python
        except Exception as e:
            logging.warning(f"Failed to persist crawler forensics: {e}")

        # === similarity-collector (added) : START ===
        if _collector:
            await _collector.finish(forensic_store)
        # === similarity-collector (added) : END ===

        logging.info("Crawler finished all phases. Flushing video buffer (2s)...")
```

## Enabling
Set `COLLECTOR_ENABLED=1` in the environment or `.env`. The other options are listed in README.md.

## With the flag off
- The `if` is false, so `crawler_engine.collector` is never imported (verified).
- No listeners are registered and `_collector` stays `None`, so the second block is skipped.
- Crawl behaviour, timing and output are unchanged.

## Not touched
- `handle_payment_response` and `forensic_store` population. The collector adds its own
  `page.on("response")`, `context.on("page")`, `websocket` and `framenavigated` listeners next to
  them, and only reads `forensic_store` once, after it is final.
- `database.py` / `models.py` and the video-analysis database. The collector writes to its
  own database and only reads the `DATABASE_URL` string, to reuse the same server and credentials.
- FastAPI app, routes, startup, middleware, the event loop, requirements.txt, Docker files.
- `benchmark_manager.py`. It runs its own separate crawl and is not instrumented.

## Separate database
Tables: `crawl_capture`, `crawl_request`, `crawl_page`, `crawl_forensic`. They live in their **own
database**, not in `video_analysis_db`.

- **Where:** by default, database `crawl_similarity_db` on the same server as `DATABASE_URL` (the
  same Docker Postgres container). Override the whole URL with `COLLECTOR_DATABASE_URL`.
- **Creation:** automatic. On first write the collector runs `CREATE DATABASE` if the database is
  missing, then `create_all` for its four tables. No `init_db.py` or Docker change is needed.
- **Permissions:** the Postgres user needs `CREATEDB` for the auto-create. The default `postgres`
  user has it. Otherwise create the database once by hand.
- **Linking:** `task_id` equals `video_tasks.id` by value. There is no foreign key, because the two
  are separate databases.

## Runtime cost
- One extra listener task per response.
- Bodies are hashed and written off the event loop.
- Each snapshot (at most 15 by default) takes about 0.3–1 s of browser time, running in parallel
  with the crawl.
- `finish()` waits at most about 5 s for in-flight captures.
- The site-level lookups (robots, TLS, DNS, ASN, exit IP) run once, in the background.

## Third-party calls (when `COLLECTOR_EXTERNAL_LOOKUPS=1`, the default)
- `api.ipify.org`, through the browser, to get the exit IP.
- `whois.cymru.com:43` for the ASN of the target's server IP.

Set it to `0` to turn both off.
