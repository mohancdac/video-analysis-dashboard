# How the similarity-check works — a plain-language walkthrough (phase 1)

This file explains what the similarity-check does, where it gets its data, what it stores, and
how it decides that two websites belong to the same owner or run the same software. You don't
need to read the code first. Sections point to the exact lines if you want to look.

---

## 1. The big idea

The collector ([../crawler_engine/collector/HOW_IT_WORKS.md](../crawler_engine/collector/HOW_IT_WORKS.md))
records everything a crawl sees: requests, bodies, snapshots, TLS, DNS. It does **not** compare
anything.

The similarity-check is the second half. It reads those recordings and answers one question for
every pair of websites: **are these two sites related, and how sure are we?**

```
COLLECTOR ──▶ DB "similarity", crawl_* tables  (read only)
                         │
                         ▼
             SIMILARITY-CHECK
               1. which WEBSITE is this crawl?       (identity rules, §4)
               2. pull PARAMETERS out of it           (extract.py, §5)
               3. score EVERY PAIR of websites        (score.py, §6)
                         │
                         ▼
             DB "similarity", features.* tables  (its own, rebuildable)
```

Think of it as a **detective with a card index**:
- Every crawl is a witness statement. The detective reads it and writes **index cards**: one per
  clue (a Google Tag Manager ID, a Telegram handle, a payment gateway, an identical JS file…).
- Each clue is written **once** in the index, with a list of every website it was found on.
- Two websites that share clues are compared. **Rare** shared clues count a lot; clues shared by
  many sites count little.
- It never touches the witness statements. Throw the index away, and it can be rebuilt from them.

---

## 2. The files in this folder

| File | What it is |
|---|---|
| [`__init__.py`](__init__.py) | Makes the folder a package |
| [`__main__.py`](__main__.py) | The commands: `run`, `watch`, `compare`, `show`, `rebuild` |
| [`models.py`](models.py) | The `features` schema: 6 tables |
| [`extract.py`](extract.py) | One crawl → its website + a set of `(kind, value)` parameters |
| [`score.py`](score.py) | One pair of websites → two scores, a tier and the evidence. Pure maths, no DB |
| [`pipeline.py`](pipeline.py) | Database glue: new crawls → websites/values; all pairs → `site_link` |
| [`test_similarity.py`](test_similarity.py) | Offline self-check (temp SQLite, fake crawls, no browser, no Postgres) |
| [`README.md`](README.md) | Short reference: commands, tables, parameter list |

Nothing in the crawler or the collector was changed for this.

---

## 3. How it is triggered

```bash
.venv/bin/python -m similarity_check run                  # process new crawls, rescore, list links
.venv/bin/python -m similarity_check watch 60             # the same every 60 s, forever
.venv/bin/python -m similarity_check compare reddy888.com # sister sites of one website + evidence
.venv/bin/python -m similarity_check compare reddy888.com --all --json
.venv/bin/python -m similarity_check show reddy888.com    # every parameter extracted for it
.venv/bin/python -m similarity_check rebuild              # wipe features.* and redo everything
```

- **`run`** ([`pipeline.run` — pipeline.py:112](pipeline.py#L112)): picks up every **finished**
  crawl (`crawl_capture.finished_at` set) that hasn't been processed, then rescores all pairs if
  anything new arrived.
- **`watch`** ([__main__.py:42](__main__.py#L42)) is the automatic trigger: it calls `run` in a
  loop. Start it next to the dashboard and every finished crawl is picked up within a minute.
- **`rebuild`** ([`pipeline.rebuild` — pipeline.py:119](pipeline.py#L119)): deletes all
  `features.*` rows and runs again. Use it after changing a rule in `extract.py` or `score.py`.
- A crawl is processed **once**: `site_capture` remembers it
  ([`process_new` — pipeline.py:60](pipeline.py#L60)).

---

## 4. Website identity: which website is this crawl?

A crawl is not a website. The same site can be crawled five times, under `www.`, a sub-domain,
or through a mirror that redirects. The rule ([`_site_for` — pipeline.py:20](pipeline.py#L20)):

```
crawl's first page URL ──▶ registrable domain  (reg_domain, extract.py:32)
      https://ult.reddy888.com/en/home?ref=x   →   reddy888.com
      https://www.shop.co.in/                  →   shop.co.in   (2-level suffix list, extract.py:24)

is it an alias?  ── yes ──▶ that alias's website
      │ no
is there a site with this domain? ── yes ──▶ that website
      │ no
      └──▶ new website row

page-0 document reached through redirects from OTHER domains  (extract.py:244)
      beta-mirror.org (302) → beta.org   ⇒  beta-mirror.org becomes an ALIAS of beta.org
      (skipped if beta-mirror.org is already a website of its own)
```

- **Never by name.** `reddy888.com` and `reddy999.com` are separate websites. Whether they're
  related is decided by the scores, never by how the URLs look.
- **Aliases are reversible.** Delete the `alias` row, run `rebuild`, and the mirror becomes its own
  website again.
- **Empty crawls** (the browser never loaded a page) are marked `empty` and skipped.

---

## 5. Extraction: what is pulled out of a crawl ([`extract` — extract.py:223](extract.py#L223))

Every clue becomes a `(kind, value)` pair, e.g. `("gtm", "GTM-KRX4TXC8")` or
`("cashier_host", "paygate.xyz")`. Each also remembers **where** it was found (`sources`: a blob
SHA-256, `"url"`, or `"multi:<sha>"`, see §5.4).

### 5.1 Infrastructure — from `crawl_host` ([extract.py:265](extract.py#L265))

Only the site's **own** hosts (its domain + aliases):

| Kind | What | Filter |
|---|---|---|
| `domain` | the site's own domain, aliases, and every name in its TLS certificate (SAN list) | — |
| `cert` | TLS certificate SHA-256 fingerprint | — |
| `ip` | server IP | dropped if the network is a big CDN (Cloudflare, Akamai, AWS, Google, Microsoft… `CDN_ASNS`, extract.py:59) |
| `ns` | the name-server set, sorted, as one value | — |
| `mx` | mail-server domain | Gmail/Outlook/Zoho dropped |
| `verify` | `google-site-verification=…` etc. from DNS TXT | — |

### 5.2 Network — from `crawl_request` ([extract.py:289](extract.py#L289))

```
for every request in the crawl
   ├─ third-party host (not the site's own, not a vendor) → "host"
   │     loaded on a deposit/wallet page?        → remembered for "cashier_host"
   │     carried a redacted auth header (value null)? → "auth_host"
   ├─ xhr/fetch, status < 400                   → "api"   e.g. GET /account/v2/books/{domain}/banners
   ├─ site's own HTML document headers          → "header" (non-standard names only)
   ├─ script/stylesheet body (not vendor)       → "bundle" = its SHA-256
   ├─ favicon body                              → "favicon" = its SHA-256
   └─ script / JSON / HTML / xhr body           → read it (read_blob) and look for identifiers (§5.4)
all request URLs together                       → look for identifiers (§5.4)
hosts seen ONLY on cashier pages, never elsewhere → "cashier_host"   (payment gateways)
```

- **Vendor hosts** (`VENDOR_DOMAINS`, extract.py:47) such as Google Analytics, Facebook,
  Cloudflare, Tawk, Intercom are never `host` evidence: thousands of unrelated sites use them.
  Their **account IDs** are still extracted, because the ID is what belongs to one operator.
- **`auth_host`** is the backend that received the logged-in user's token. The collector already
  replaced the token with `null`; the similarity-check only looks at the fact that it was there.
  It's the cleanest signal of a shared white-label platform.
- **API paths** are normalised ([`_api_path` — extract.py:164](extract.py#L164)): numeric/hex/long
  segments → `{id}`, domain-looking or brand-containing segments → `{domain}`. So two sites on the
  same software produce the **same** path strings.

### 5.3 Pages — from `crawl_page` ([extract.py:325](extract.py#L325))

| Kind | From | Filter |
|---|---|---|
| `global` | non-standard `window` names the collector recorded | random-looking names dropped (`RANDOM_NAME`, extract.py:111) |
| `cookie` | cookie **names** | random-looking names dropped |
| identifiers | rendered HTML of each unique snapshot | §5.4 |
| `verify` | `<meta name="google-site-verification" …>` and similar | — |
| `css_class` | every class name in the rendered HTML: the page's design vocabulary | generated names (`css-1x2y`, `sc-…`, `_abc`, hashes) dropped |
| `title` | home page title **with the brand word removed** | kept only if ≥ 3 words remain |
| `shot` | 64-bit **dHash** of the home page screenshot ([`dhash` — extract.py:149](extract.py#L149)) | — |

The home page is the `home_clean` snapshot if there is one, else the first `home` page, else the
first snapshot.

### 5.4 Identifiers ([`_ids_from` — extract.py:191](extract.py#L191))

Regular expressions over the text (`ID_PATTERNS`, extract.py:63):

| Kind | Looks like |
|---|---|
| `gtm` / `ga` / `gads` / `adsense` | `GTM-KRX4TXC8`, `G-ABC123XYZ9`, `UA-1234567-1`, `AW-123456789`, `ca-pub-…` (16 digits) |
| `fbpixel` / `tiktok` / `clarity` / `hotjar` | pixel and tag IDs from their loader snippets/URLs |
| `tawk` / `intercom` / `livechat` / `onesignal` / `sentry` / `firebase` | chat widget, push, error-tracking and Firebase project IDs |
| `telegram` / `whatsapp` | `t.me/<handle>`, `wa.me/<number>` (`share`, `proxy` … are not accounts) |
| `email` | addresses in **HTML and API responses only** (JS is full of library authors); `example.`, `sentry`, image-like names dropped |
| `upi` | `name@ybl`, `name@paytm`, `name@okaxis` … (Indian payment handles) |
| `wallet` | TRON `T…` addresses **with a valid Base58Check checksum** ([`is_tron_address` — extract.py:100](extract.py#L100)); EVM `0x…` (40 hex) |

Two filters protect against false clues:

- **Seed accounts** ([`load_seed_tokens` — extract.py:129](extract.py#L129)). The crawler logs in
  with its own accounts; those e-mails, phone numbers and usernames appear on every site it
  visited. They come from `rules/seed_accounts.csv` and any value containing one is dropped. Only
  the e-mail, mobile and username columns are read; the password column is never touched.
- **Platform files** (`MULTI_TENANT_IDS = 3`, extract.py:188). If **one file** contains 3 or more
  IDs of the same kind (e.g. 7 Facebook pixels in one shared JS bundle), it's a multi-brand
  platform config, not one operator's setup. Those IDs get the source `multi:<sha>`. When scored,
  sharing them proves **same software**, not **same owner** (§6.3).

---

## 6. Scoring: one pair of websites ([`score_pair` — score.py:68](score.py#L68))

### 6.1 Weights, groups and modes ([`KINDS` — score.py:16](score.py#L16))

Every kind has a **weight** (1–10: how hard it is to share by coincidence, from the framework PDF),
a **group** (which score it feeds) and a **mode** (how two sets of values are compared).

| Group · layer | Kinds | Weight | Mode |
|---|---|---|---|
| operator · financial | `wallet`, `upi` | 10 | any |
| | `cashier_host` | 8 | any |
| operator · identifier | `gtm` `ga` `gads` `adsense` `fbpixel` `tiktok` `clarity` `hotjar` `tawk` `intercom` `livechat` `sentry` `firebase` `onesignal` `verify` | 9 | any |
| operator · contact | `email`, `telegram`, `whatsapp` | 8 | any |
| operator · infrastructure | `domain` 9, `cert` 7, `ip` 7, `mx` 6, `ns` 5 | 5–9 | any |
| template · platform | `auth_host` 8 (any), `host` 5 (set) | | |
| template · code | `bundle` 7 (count), `api` 7 (set), `platform_id` 6 (any), `global` 3 (set) | | |
| template · look | `favicon` 3 (any), `css_class` 3 (set), `shot` 3 (fuzzy) | | |
| template · content/stack | `title` 2 (any), `cookie` 2 (set), `header` 2 (set) | | |

### 6.2 How one kind becomes a probability `p`

**Rarity** ([`rarity` — score.py:60](score.py#L60)): `min(1, 3 / number of websites that have this value)`.
A value on up to 3 websites keeps full strength (`RARE_SITES = 3`). On 6 websites it's worth half,
on 30 a tenth: an agency's GTM container or a big game provider is shared by many unrelated sites.

| Mode | Rule | Why |
|---|---|---|
| **any** | `p = weight/10 × rarity of the rarest shared value` | one shared Telegram handle or wallet is enough |
| **count** | `p = weight/10 × min(1, Σ rarity of shared values / 5)` | needs ~5 identical files; one shared copy of jQuery proves nothing |
| **set** | rarity-weighted overlap (IDF): `Σ idf(shared) / Σ idf(union)`, × `min(1, shared/5)` | for lists that are big by nature (API paths, class names, hosts) |
| **fuzzy** | `p = weight/10 × (1 − differing bits / 6)` between two 64-bit dHashes | 0 bits = identical screenshot, 6 or more = no evidence |

`idf(v) = log(1 + number of websites / websites that have v)`. A class name every site uses
(`container`) weighs almost nothing; a rare one (`bet-slip-drawer__odds`) weighs a lot.

### 6.3 Platform IDs move groups ([score.py:91](score.py#L91))

A shared operator ID whose source on **either** site is a `multi:` platform file is taken out of the
operator group. All such IDs together become **one** `platform_id` item in the template group
(`p = 0.6`, score.py:114). This stops a white-label platform's bundle — which lists every brand's
pixels — from making all its customers look like one owner.

### 6.4 Combining: two scores ([`combine` — score.py:120](score.py#L120))

Per group: `score = 1 − Π(1 − p)`.

- Several medium clues **add up**: two clues of 0.5 give 0.75, three give 0.875.
- It **never exceeds 1**, and one strong clue alone can carry it.

So each pair gets:
- **`operator_score`** — "same owner": IDs, contacts, payment handles, dedicated infrastructure.
- **`template_score`** — "same software": identical code, API shape, platform backend, look.

### 6.5 Tiers ([score.py:128-137](score.py#L128-L137))

| Tier | Rule |
|---|---|
| `likely_same_operator` | one operator **layer** has a clue ≥ 0.85, **or** two different layers each have one ≥ 0.6 |
| `possible_link` | `operator_score ≥ 0.5` |
| `same_template` | `template_score ≥ 0.5` (and no strong owner evidence) |
| `weak` | `template_score ≥ 0.2` or any operator evidence |
| `none` | nothing |

"Two layers" matters: a shared GTM (identifier) **and** a shared Telegram (contact) is much more
convincing than two GTM-like IDs from the same snippet.

### 6.6 Worked example

`alpha.com` and `beta.org`, 3 websites in total:

```
shared GTM-KRX4TXC8, on 2 sites       any:   0.9 × min(1, 3/2)=1        → p = 0.90   (operator · identifier)
shared cashier host gatewayx.io       any:   0.8 × 1                    → p = 0.80   (operator · financial)
3 identical JS files, each on 2 sites count: 0.7 × min(1, 3/5)          → p = 0.42   (template · code)
same auth_host                        any:   0.8 × 1                    → p = 0.80   (template · platform)

operator = 1 − (1−0.90)(1−0.80)           = 0.98
template = 1 − (1−0.42)(1−0.80)           = 0.884
tier: identifier layer 0.90 ≥ 0.85        → likely_same_operator
```

If that GTM container later shows up on 30 websites, its rarity drops to 0.1 and `p` to 0.09.
That's why **all pairs are rescored on every run** ([`rescore` — pipeline.py:95](pipeline.py#L95)).

---

## 7. Storage algorithms

| Step | Algorithm | Why |
|---|---|---|
| **Registrable domain** ([`reg_domain` — extract.py:32](extract.py#L32)) | last 2 labels, or last 3 if the last 2 are in `TWO_LEVEL_SUFFIXES` (`co.in`, `co.uk`, …); IPs unchanged | `www.`/sub-domains/paths never split one website |
| **Each value stored once** ([`_store_values` — pipeline.py:34](pipeline.py#L34)) | `value` table has `UNIQUE(kind, value)`; existing IDs looked up in chunks of 500, missing ones inserted | a graph stored as tables: two sites are connected through every `value` row they share |
| **Site ↔ value link** | `site_value` primary key `(site_id, value_id)`; re-seen values update `last_seen_at` / `last_capture_id`; `sources` merged, max 5 | history without duplicates |
| **Document frequency** | `Counter` over all `(kind, value)` pairs of all sites, rebuilt on every rescore | the rarity input |
| **All pairs** | `itertools.combinations` over all sites; `site_link` emptied and refilled in one transaction | thresholds only applied when *showing*, so nothing is lost when rarity changes |
| **Screenshot hash** ([`dhash` — extract.py:149](extract.py#L149)) | greyscale → 9×8 → 64 bits "pixel brighter than its right neighbour"; compared by XOR + popcount | same layout/colours → few bits differ; Pillow only, no new install |
| **TRON check** ([`is_tron_address` — extract.py:100](extract.py#L100)) | Base58 decode → 25 bytes, first byte `0x41`, last 4 = double-SHA-256 of the first 21 | random 34-char catalogue IDs match the regex but fail the checksum |
| **Scan limit** | at most 8 MB of each body is searched (`MAX_SCAN_BYTES`) | huge bundles don't stall a run |
| **Blobs** | read through the collector's `read_blob`, so gzip/inline-image storage is invisible | byte-identical originals |
| **Schema** ([`ensure_tables` — models.py:104](models.py#L104)) | `CREATE SCHEMA IF NOT EXISTS features` + `create_all`; on SQLite (tests) the tables go in the default schema | same DB engine as the collector, nothing to configure |

---

## 8. The database: schema `features` in `similarity`

Same container (`similarity_db`, port 5434) and database as the collector, separate **schema**.
The collector's `crawl_*` tables are only ever **read**.

### Relationships

```
                    ┌──────────┐
                    │   site   │  1 row per distinct website
                    └────┬─────┘
          ┌──────────────┼───────────────────┬─────────────────────┐
          ▼              ▼                   ▼                     ▼
       alias       site_capture         site_value ──▶ value     site_link
   other domains   crawls folded in     site ↔ clue    the clue   site_a ↔ site_b
   of this site    (crawl_capture.id)                  (once)     scores + evidence
```

### `site` — one row per distinct website ([models.py:32](models.py#L32))

| Column | Type | Meaning / example |
|---|---|---|
| `id` | int PK | |
| `domain` | text, unique | registrable domain: `reddy888.com` |
| `title` | text | latest home-page title |
| `first_seen_at` / `last_seen_at` | timestamptz | |

### `alias` — another domain that is the same website ([models.py:44](models.py#L44))

| Column | Type | Meaning / example |
|---|---|---|
| `domain` | text PK | `beta-mirror.org` |
| `site_id` | FK → site | |
| `reason` | text | `redirect` (or `manual`) |
| `created_at` | timestamptz | |

### `site_capture` — crawls already processed ([models.py:55](models.py#L55))

| Column | Type | Meaning / example |
|---|---|---|
| `capture_id` | int PK | `crawl_capture.id` (other schema, no FK) |
| `site_id` | FK → site, nullable | empty for `empty` crawls |
| `status` | text | `ok` / `empty` |
| `extractor_version` | text | `1` |
| `processed_at` | timestamptz | |

### `value` — one row per distinct clue ([models.py:67](models.py#L67))

| Column | Type | Meaning / example |
|---|---|---|
| `id` | int PK | |
| `kind` | text, indexed | `gtm`, `bundle`, `api`, `shot` … (§6.1) |
| `value` | text | `GTM-KRX4TXC8`, a SHA-256, `GET /api/{id}/balance`, `a3f09c1e5b7d2244` |

Unique on `(kind, value)`.

### `site_value` — which website has which clue ([models.py:77](models.py#L77))

| Column | Type | Meaning / example |
|---|---|---|
| `site_id`, `value_id` | PK | |
| `first_seen_at` / `last_seen_at` | timestamptz | |
| `last_capture_id` | int | the crawl that last saw it |
| `sources` | json | up to 5: blob SHA, `"url"`, or `"multi:<sha>"` (platform file) |

### `site_link` — every scored pair ([models.py:90](models.py#L90))

| Column | Type | Meaning / example |
|---|---|---|
| `site_a`, `site_b` | PK, `site_a < site_b` | |
| `template_score` / `operator_score` | float 0–1 | `0.884` / `0.98` |
| `tier` | text, indexed | §6.5 |
| `evidence` | json | `[{"kind":"gtm","group":"operator","layer":"identifier","p":0.9,"detail":["GTM-KRX4TXC8"]}, …]`, strongest first |
| `scored_at` | timestamptz | |

---

## 9. What it deliberately does NOT count

| Not evidence | Why |
|---|---|
| The crawl's own seed accounts | they appear on every site the crawler logged into |
| Vendor/CDN hosts as `host` | Google, Facebook, Cloudflare, Tawk… are used by everyone (their account IDs still count) |
| CDN IPs | thousands of unrelated sites share a Cloudflare IP |
| Gmail/Outlook/Zoho MX | same reason |
| E-mails inside JS | library authors' addresses |
| Random-looking globals, cookie and class names | build hashes and obfuscators, not design |
| IDs from multi-brand platform files as owner proof | they prove the software, not the owner (§6.3) |
| Similar URLs or brand names | identity and similarity are never decided by how a name looks |

---

## 10. The test ([test_similarity.py](test_similarity.py))

Fake crawls written straight into a temporary SQLite DB, with real blobs through the collector's
`_write_blob`. No browser, no Postgres.

- **`alpha.com`** (crawled twice) and **`beta.org`** (reached through the mirror `beta-mirror.org`)
  share a GTM container, a wallet, a cashier host, an account backend, 5 code files, a JS file with
  3 Facebook pixels, an API path and a title pattern.
- **`gamma.net`** shares nothing. One crawl loads no page at all.

It checks:
- two crawls of `alpha.com` = **one** website; the mirror is an **alias**; `find_site` works from a full URL
- the empty crawl is marked `empty`; a second `run` processes nothing
- the seed e-mail and username never become values
- the real TRON address is kept, the fake one (bad checksum) is dropped
- API path normalisation, title with brand removed, random globals dropped, Telegram, cashier host
- Cloudflare IPs never become `ip`
- the 3 pixels in one file are marked `multi:` and show up as `platform_id`, **not** `fbpixel`
- `alpha.com ↔ beta.org` = `likely_same_operator`, both scores > 0.9
- `alpha.com ↔ gamma.net` and `beta.org ↔ gamma.net` = `none`/`weak` with operator score 0
- all 3 pairs are stored; `rebuild` gives the same result; the CLI runs

---

## 11. Known limits (phase 1)

- **Public suffixes:** a short built-in list, not the full Public Suffix List. Add one to
  `TWO_LEVEL_SUFFIXES` if a site is mis-grouped.
- **All pairs, O(n²):** fine up to a few thousand websites. After that, score only pairs that share
  a value (inverted index on `site_value`) plus LSH for the screenshot hashes.
- **Not yet:** text fingerprints (terms/policy pages), logo image hashes, clusters. Those are phase 2.
- **Only as good as the crawl:** a crawl that never logged in has no `auth_host` or cashier data.

---

## 12. Quick look at the results

```bash
docker exec -it similarity_db psql -U similarity -d similarity
```

```sql
SELECT id, domain, title FROM features.site ORDER BY id;
SELECT a.domain, b.domain, l.tier, l.operator_score, l.template_score
FROM features.site_link l JOIN features.site a ON a.id = l.site_a JOIN features.site b ON b.id = l.site_b
WHERE l.tier <> 'none' ORDER BY l.operator_score DESC;
-- which websites share a given clue?
SELECT s.domain FROM features.value v JOIN features.site_value sv ON sv.value_id = v.id
JOIN features.site s ON s.id = sv.site_id WHERE v.kind = 'gtm' AND v.value = 'GTM-KRX4TXC8';
-- the most widely shared clues (low rarity)
SELECT v.kind, v.value, count(*) FROM features.site_value sv JOIN features.value v ON v.id = sv.value_id
GROUP BY 1, 2 ORDER BY 3 DESC LIMIT 20;
```

Or just: `.venv/bin/python -m similarity_check compare <domain>`.
