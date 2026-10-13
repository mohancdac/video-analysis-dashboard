# similarity-check (phase 1)

Takes the crawls the collector stored, works out which **website** each crawl belongs to, extracts
**parameters** from it, and scores **every pair of websites** for "same owner" and "same software".
It only *reads* the collector's `crawl_*` tables; everything it writes goes to the `features` schema
in the same `similarity` database, and can be rebuilt from scratch at any time.

## Commands

```bash
.venv/bin/python -m similarity_check run                  # process new crawls, rescore, list links
.venv/bin/python -m similarity_check run --enrich         # first look up certificate history (enrich.py, network)
.venv/bin/python -m similarity_check watch 60             # automatic: run --enrich every 60 s, forever
.venv/bin/python -m similarity_check compare reddy888.com # sister sites of one website + evidence
.venv/bin/python -m similarity_check compare reddy888.com --all --json
.venv/bin/python -m similarity_check show reddy888.com    # every parameter extracted for it
.venv/bin/python -m similarity_check rebuild              # wipe features.* and redo (after rule changes)
.venv/bin/python -m similarity_check alias <mirror> <site> # confirm a `mirror` pair: merge it into <site>
.venv/bin/python similarity_check/test_similarity.py      # offline test (temp SQLite, no Postgres)
```

**Automatic:** every crawl started from the dashboard (`/crawl`, `/api/v1/investigate`) runs the
similarity check in a background thread when the crawl ends (`pipeline.on_crawl_finished`); the result
is `GET /tasks/{id}/similarity` and the task's **Similar Sites** tab. `watch` is for crawls started
elsewhere. The crawler and the collector are not changed for this.

## Files

| File | What it does |
|---|---|
| `models.py` | the `features` schema (tables below) |
| `extract.py` | one crawl → website domain + aliases + `(kind, value)` parameters |
| `score.py` | one pair of websites → template score, operator score, tier, evidence (pure, no DB) |
| `pipeline.py` | DB glue: new crawls → sites/values; all pairs → `site_link` |
| `__main__.py` | the commands above |

## Tables (`features` schema)

| Table | One row per | Notes |
|---|---|---|
| `site` | distinct website | registrable domain, e.g. `reddy888.com` (`ult.reddy888.com` → `reddy888.com`) |
| `alias` | other domain of the same website | from redirects; delete a row + `rebuild` to undo |
| `site_capture` | processed crawl | `ok` or `empty` (crawl never loaded a page); stops double processing |
| `value` | distinct parameter value | e.g. `(gtm, GTM-KRX4TXC8)` - stored **once**, however many sites have it |
| `site_value` | website ↔ value | first/last seen, last crawl, and `sources` (which file it was found in) |
| `site_parameters` | (view) website + parameter | one readable table for DB tools |
| `site_link` | pair of websites | **every** pair is stored with both scores, tier and evidence |

Sites and values form a graph: two sites are connected through every value they share.

## Website identity (no URL-text guessing)

- The same registrable domain is one website: `www.`, sub-domains, paths and query strings are ignored.
- A domain that redirected into the site during the crawl becomes an **alias**.
- Anything else is a *separate* website, and similarity is decided by the scores, never by the name.

## Parameters extracted

| Group | Kind | Weight | From |
|---|---|---|---|
| operator · financial | `wallet` (TRON with checksum check, EVM), `upi` | 10 | API responses, rendered HTML |
| | `cashier_host` | 8 | hosts loaded **only** on deposit/wallet pages (payment gateways) |
| operator · identifiers | `gtm` `ga` `gads` `adsense` `fbpixel` `tiktok` `clarity` `hotjar` `tawk` `intercom` `livechat` `sentry` `firebase` `onesignal` `verify` | 9 | request URLs, JS, HTML, DNS TXT |
| operator · contacts | `email` (HTML/API only - JS is full of library authors), `telegram`, `whatsapp` | 8 | |
| operator · infrastructure | `domain` (names in the TLS certificate), `cert`, `ip` (non-CDN only), `mx`, `ns` | 5-9 | `crawl_host` |
| template · platform | `auth_host`: backend that received the logged-in user's token | 8 | request header *names* |
| | `host`: other non-vendor hosts used | 5 | |
| template · code | `bundle` (identical JS/CSS files), `api` (paths, IDs/domains replaced) | 7 | |
| | `platform_id`: operator IDs from a multi-brand file (see below) | 6 | |
| | `global` (window variables, random names dropped) | 3 | |
| template · look | `css_class` (the page's class-name vocabulary), `shot` (screenshot dHash), `favicon` | 3 | |
| template · content/stack | `title` (with the brand removed), `cookie` names, custom `header` names, `tech` | 2 | |
| operator · mention | `mention`: a domain named in code/API/HTML (real TLD per `tlds.txt`) that is **another crawled site's** domain | 8 | scripts, JSON, HTML |
| operator · infrastructure | `pubkey`, plus certificate-history `domain`/`cert` | 7-9 | `domain_lookup` (enrich.py) |

**Filters.** Seed-account e-mails, phones and usernames (`rules/seed_accounts.csv`, password
column never read) never become values. Analytics/ads/CDN/chat-vendor hosts are never `host`
evidence, though their account IDs still are. Cloudflare/Akamai/AWS IPs are never `ip` evidence.

**Platform files.** If one file contains 3 or more IDs of one kind (e.g. 7 Facebook pixels in a
shared JS bundle), it is a multi-brand platform config. Sharing those IDs proves the same software,
not the same owner, so they count as `platform_id` (template) instead of operator evidence.

## Scoring (framework PDF, section 4)

- Each shared parameter gives `p = weight/10 × strength`:
  - **any** kinds (IDs, contacts, hosts): one shared value is enough; strength = rarity. A value on
    up to 3 websites keeps full weight and fades after that (`RARE_SITES`).
  - **count** (`bundle`): needs about 5 identical files for full strength. One shared library proves nothing.
  - **set** (`api`, `host`, `global`, `css_class`, `cookie`, `header`): overlap weighted by rarity (IDF).
  - **fuzzy** (`shot`): 64-bit hash, 0 differing bits = full, 6 or more = nothing.
- Per group, `score = 1 − Π(1 − p)` (saturating: several medium signals add up, never above 1).
- **Tiers:**

| Tier | Rule |
|---|---|
| `mirror` | same build + same favicon + same title/screenshot: probably ONE website; confirm with `alias` |
| `likely_same_operator` | one operator signal ≥ 0.85, or two operator layers ≥ 0.6 |
| `possible_link` | operator score ≥ 0.5 |
| `same_template` | template score ≥ 0.5, no strong owner evidence |
| `weak` / `none` | stored, but hidden unless `--all` |

All pairs are rescored on every run, because rarity changes as websites are added. Set-type kinds
(api, class names, hosts, …) are scored from each website's latest crawl only; owner clues keep history.

## Known limits (phase 1)

- Two-level public suffixes come from a short built-in list (`TWO_LEVEL_SUFFIXES`); add one if a site is mis-grouped.
- All pairs are compared, which is fine up to a few thousand sites; after that, use an inverted index and LSH.
- No text fingerprints (terms/policy pages), image hashes of logos, or clusters yet: those are phase 2.
- Evidence is only as good as the crawl. A crawl that never logged in has no `auth_host`/cashier data.
