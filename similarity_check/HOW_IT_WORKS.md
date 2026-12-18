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
| [`tlds.txt`](tlds.txt) | IANA list of every top-level domain: tells a real domain (`beta2.vip`) from code (`config.json`) |

Nothing in the crawler or the collector was changed for this.

---

## 3. How it is triggered

**Automatically, after every dashboard crawl.** When `crawl_and_record` returns in `api.py` (both the
`/crawl` flow and the OG-PRATS `/api/v1/investigate` flow), the collector has already saved the crawl.
`start_similarity_check(task_id)` then runs [`on_crawl_finished` — pipeline.py:179](pipeline.py#L179)
in a background thread, so the video/OCR processing doesn't wait for it and never fails because of it:

```
crawl finishes ──▶ run()                         new crawl → its website → scored against ALL websites
                                                  (seconds; the UI can show it now)
               ──▶ enrich.py for its hosts        RDAP / crt.sh / Cert Spotter (network, minutes)
               ──▶ new lookups? process the crawl again with its certificate history, rescore
```

The result is served by `GET /tasks/{id}/similarity` ([`task_report` — pipeline.py:219](pipeline.py#L219))
and shown in the task's **Similar Sites** tab (`frontend/src/components/tabs/SimilarityTab.tsx`):
website and aliases, best owner and software match, the similar websites with verdict, both scores
and the evidence (click a row), and every owner/software clue. `status` while waiting: `crawling` →
`pending` → `ready` (or `empty` / `no_capture` when the collector was off).

A crawl that fails half-way is saved by the collector too; it's picked up by the next crawl's run.

**By hand:**

```bash
.venv/bin/python -m similarity_check run                  # process new crawls, rescore, list links
.venv/bin/python -m similarity_check run --enrich         # the same, after looking up their certificate history
.venv/bin/python -m similarity_check watch 60             # run --enrich every 60 s, forever
.venv/bin/python -m similarity_check compare reddy888.com # sister sites of one website + evidence
.venv/bin/python -m similarity_check compare reddy888.com --all --json
.venv/bin/python -m similarity_check show reddy888.com    # every parameter extracted for it
.venv/bin/python -m similarity_check rebuild              # wipe features.* and redo everything
.venv/bin/python -m similarity_check alias luckytwo.com luckyone.com  # confirm a `mirror` pair (§4)
```

- **`run`** ([`pipeline.run` — pipeline.py:144](pipeline.py#L144)): picks up every **finished**
  crawl (`crawl_capture.finished_at` set) that hasn't been processed, then rescores all pairs if
  anything new arrived.
- **`watch`** calls `run --enrich` in a loop: for crawls not started from the dashboard (CLI,
  benchmark). Don't run it next to the dashboard hook; the two could process the same crawl at once.
- **`rebuild`** ([`pipeline.rebuild` — pipeline.py:151](pipeline.py#L151)): deletes all
  `features.*` rows and runs again. Use it after changing a rule in `extract.py` or `score.py`.
  Aliases you confirmed by hand (`reason = manual`) are kept.
- **`--enrich`** ([`enrich_pending` — pipeline.py](pipeline.py)) runs the collector's `enrich.py`
  (RDAP, crt.sh, Cert Spotter: network calls, can take minutes) for the hosts of crawls not processed
  yet. It never runs inside a crawl. Plain `run` and the test stay offline. For crawls processed
  before this existed: `python -m crawler_engine.collector.enrich`, then `rebuild`.
- A crawl is processed **once**: `site_capture` remembers it
  ([`process_new` — pipeline.py:82](pipeline.py#L82)).

---

## 4. Website identity: which website is this crawl?

A crawl is not a website. The same site can be crawled five times, under `www.`, a sub-domain,
or through a mirror that redirects. The rule ([`_site_for` — pipeline.py:29](pipeline.py#L29)):

```
crawl's first page URL ──▶ registrable domain  (reg_domain, extract.py:34)
      https://ult.reddy888.com/en/home?ref=x   →   reddy888.com
      https://www.shop.co.in/                  →   shop.co.in   (2-level suffix list, extract.py:26)

is it an alias?  ── yes ──▶ that alias's website
      │ no
is there a site with this domain? ── yes ──▶ that website
      │ no
      └──▶ new website row

new ALIASES, from proof only  (extract.py:342)
   HTTP redirect     page-0 document: beta-mirror.org (302) → beta.org     ⇒ beta-mirror.org
   JS / meta-refresh crawl_capture.first_url = gamma-old.net, but the first   ⇒ gamma-old.net
                     snapshot (2 s later) is already on gamma.net
   never             link shorteners (bit.ly, t.co, linktr.ee… SHORTENERS) and vendors
   skipped if        that domain is already a website of its own

MIRRORS, from strong hints  (score.py, tier "mirror")
   same first-party JS/CSS build (full bundle score) + same favicon + same title pattern or
   near-identical home screenshot (≤ 2 of 64 bits)   ⇒  shown as "mirror", NOT merged
   you confirm: `alias <mirror> <site>`  ⇒  alias with reason "manual", everything rebuilt
```

- **Never by name.** `reddy888.com` and `reddy999.com` are separate websites. Whether they're
  related is decided by the scores, never by how the URLs look.
- **Alias vs mirror.** An *alias* is a mirror we are **sure** of: it's merged into the same website.
  A `mirror` pair is one we only *suspect*: white-label siblings share the build too, so a person
  confirms it. Every alias is a mirror; a mirror becomes an alias on proof or confirmation.
- **Aliases are reversible.** Delete the `alias` row, run `rebuild`, and the mirror becomes its own
  website again.
- **Empty crawls** (the browser never loaded a page) are marked `empty` and skipped.

---

## 5. Extraction: what is pulled out of a crawl ([`extract` — extract.py:321](extract.py#L321))

Every clue becomes a `(kind, value)` pair, e.g. `("gtm", "GTM-KRX4TXC8")` or
`("cashier_host", "paygate.xyz")`. Each also remembers **where** it was found (`sources`: a blob
SHA-256, `"url"`, or `"multi:<sha>"`, see §5.4).

### 5.1 Infrastructure — from `crawl_host` ([extract.py:366](extract.py#L366))

Only the site's **own** hosts (its domain + aliases):

| Kind | What | Filter |
|---|---|---|
| `domain` | the site's own domain, aliases, and every name in its TLS certificate (SAN list) | — |
| `cert` | TLS certificate SHA-256 fingerprint | — |
| `ip` | server IP | dropped if the network is a big CDN (Cloudflare, Akamai, AWS, Google, Microsoft… `CDN_ASNS`, extract.py:64) |
| `ns` | the name-server set, sorted, as one value | — |
| `mx` | mail-server domain | Gmail/Outlook/Zoho dropped |
| `verify` | `google-site-verification=…` etc. from DNS TXT | — |

**Certificate history** (`_cert_history`, from `domain_lookup`, filled by `enrich.py`):

| Kind | What | Filter |
|---|---|---|
| `domain` | every domain that **ever** shared a certificate with this site (crt.sh, Cert Spotter) | certificates naming ≥ 20 domains, or `cloudflaressl.com` (shared hosting certs), skipped |
| `cert` | SHA-256 of every certificate (Cert Spotter) | same |
| `pubkey` | SHA-256 of the certificate's public key: the **same private key** on two sites | same |

### 5.2 Network — from `crawl_request` ([extract.py:391](extract.py#L391))

```
for every request in the crawl
   ├─ third-party host (not the site's own, not a vendor) → "host"
   │     loaded on a deposit/wallet page?        → remembered for "cashier_host"
   │     carried a redacted auth header (value null)? → "auth_host"
   ├─ xhr/fetch, status < 400                   → "api"   e.g. GET /account/v2/books/{domain}/banners
   ├─ site's own HTML document headers          → "header" (non-standard names only)
   ├─ script/stylesheet body (not vendor)       → "bundle" = its SHA-256
   ├─ favicon body                              → "favicon" = its SHA-256
   └─ script / JSON / HTML / xhr body           → read it (read_blob) and look for identifiers (§5.4),
                                                  named domains ("mention", §5.5) and "tech" (scripts)
all request URLs together                       → look for identifiers (§5.4)
hosts seen ONLY on cashier pages, never elsewhere → "cashier_host"   (payment gateways)
```

- **Vendor hosts** (`VENDOR_DOMAINS`, extract.py:49) such as Google Analytics, Facebook,
  Cloudflare, Tawk, Intercom are never `host` evidence: thousands of unrelated sites use them.
  Their **account IDs** are still extracted, because the ID is what belongs to one operator.
- **`auth_host`** is the backend that received the logged-in user's token. The collector already
  replaced the token with `null`; the similarity-check only looks at the fact that it was there.
  It's the cleanest signal of a shared white-label platform.
- **API paths** are normalised ([`_api_path` — extract.py:200](extract.py#L200)): numeric/hex/long
  segments → `{id}`, domain-looking or brand-containing segments → `{domain}`. So two sites on the
  same software produce the **same** path strings.

### 5.3 Pages — from `crawl_page` ([extract.py:431](extract.py#L431))

| Kind | From | Filter |
|---|---|---|
| `global` | non-standard `window` names the collector recorded | random-looking names dropped (`RANDOM_NAME`, extract.py:147) |
| `cookie` | cookie **names** | random-looking names dropped |
| identifiers | rendered HTML of each unique snapshot | §5.4 |
| `verify` | `<meta name="google-site-verification" …>` and similar | — |
| `css_class` | every class name in the rendered HTML: the page's design vocabulary | generated names (`css-1x2y`, `sc-…`, `_abc`, hashes) dropped |
| `tech` | React, Next.js, Vue, Angular, WordPress, Stomp, socket.io… (`TECH_PATTERNS`, from `patterns.py`) | weak: millions of sites use React; rarity does the rest |
| `title` | home page title **with the brand word removed** | kept only if ≥ 3 words remain |
| `shot` | 64-bit **dHash** of the home page screenshot ([`dhash` — extract.py:185](extract.py#L185)) | — |

The home page is the `home_clean` snapshot if there is one, else the first `home` page, else the
first snapshot.

### 5.4 Identifiers ([`_ids_from` — extract.py:227](extract.py#L227))

Regular expressions over the text (`ID_PATTERNS`, extract.py:68):

| Kind | Looks like |
|---|---|
| `gtm` / `ga` / `gads` / `adsense` | `GTM-KRX4TXC8`, `G-ABC123XYZ9`, `UA-1234567-1`, `AW-123456789`, `ca-pub-…` (16 digits) |
| `fbpixel` / `tiktok` / `clarity` / `hotjar` | pixel and tag IDs from their loader snippets/URLs |
| `tawk` / `intercom` / `livechat` / `onesignal` / `sentry` / `firebase` | chat widget, push, error-tracking and Firebase project IDs |
| `telegram` / `whatsapp` | `t.me/<handle>`, `wa.me/<number>` (`share`, `proxy` … are not accounts) |
| `email` | addresses in **HTML and API responses only** (JS is full of library authors); `example.`, `sentry`, image-like names dropped |
| `yandex` `linkedin` `segment` `mixpanel` `heap` `amplitude` `hubspot` `drift` `clicky` `marketo` | account IDs from their loader snippets (taken from `patterns.py`; its presence-only patterns name a tool, not an owner, so they were left out) |
| `upi` | `name@ybl`, `name@paytm`, `name@okaxis` … (Indian payment handles) |
| `wallet` | TRON `T…` addresses **with a valid Base58Check checksum** ([`is_tron_address` — extract.py:136](extract.py#L136)); EVM `0x…` (40 hex) |

Two filters protect against false clues:

- **Seed accounts** ([`load_seed_tokens` — extract.py:165](extract.py#L165)). The crawler logs in
  with its own accounts; those e-mails, phone numbers and usernames appear on every site it
  visited. They come from `rules/seed_accounts.csv` and any value containing one is dropped. Only
  the e-mail, mobile and username columns are read; the password column is never touched.
- **Platform files** (`MULTI_TENANT_IDS = 3`, extract.py:224). If **one file** contains 3 or more
  IDs of the same kind (e.g. 7 Facebook pixels in one shared JS bundle), it's a multi-brand
  platform config, not one operator's setup. Those IDs get the source `multi:<sha>`. When scored,
  sharing them proves **same software**, not **same owner** (§6.3).

### 5.5 Named domains — `mention` (`_named_domains` / `_mentions`)

Mirror and backup domains are often **written into the site's code or API answers**
(`["beta2.vip","beta3.vip"]`, because the same build runs on every mirror). Every script, JSON/API
answer and rendered HTML is searched for domains:

```
//host.tld/…   or   "host.tld"   (a whole quoted string)
   → last label must be a real TLD in tlds.txt        "beta2.vip" ✅   "config.json" ❌
   → unquoted code never matches                     this.data, e.next (DATA, NEXT are TLDs!) ❌
   → minus the site's own domains and vendors
   → "mention" value, e.g. ("mention", "beta2.vip")
```

- **Noisy on purpose, harmless by design.** Real crawls give 40–1,200 per site, including junk like
  `hh.mm`. A mention only **scores** when it is the `domain` of **another crawled website** (§6), and
  junk never is. The list is also a to-crawl list: `show <site>` lists the domains it names.
- **Platform lists.** A file naming ≥ 30 domains (`MULTI_MENTIONS`) is a white-label platform's list of
  all its brands, so its mentions get `multi:` like platform IDs: same software, not same owner. On
  the real data, reddy888.com and khelking.buzz both name cricway.online inside such a list.

---

## 6. Scoring: one pair of websites ([`score_pair` — score.py:78](score.py#L78))

### 6.1 Weights, groups and modes ([`KINDS` — score.py:17](score.py#L17))

Every kind has a **weight** (1–10: how hard it is to share by coincidence, from the framework PDF),
a **group** (which score it feeds) and a **mode** (how two sets of values are compared).

| Group · layer | Kinds | Weight | Mode |
|---|---|---|---|
| operator · financial | `wallet`, `upi` | 10 | any |
| | `cashier_host` | 8 | any |
| operator · identifier | `gtm` `ga` `gads` `adsense` `fbpixel` `tiktok` `clarity` `hotjar` `tawk` `intercom` `livechat` `sentry` `firebase` `onesignal` `verify` | 9 | any |
| operator · contact | `email`, `telegram`, `whatsapp` | 8 | any |
| operator · infrastructure | `domain` 9, `pubkey` 8, `cert` 7, `ip` 7, `mx` 6, `ns` 5 | 5–9 | any |
| operator · mention | `mention`: one site's code/answers name the **other** site's domain | 8 | cross |
| template · platform | `auth_host` 8 (any), `host` 5 (set) | | |
| template · code | `bundle` 7 (count), `api` 7 (set), `platform_id` 6 (any), `global` 3 (set) | | |
| template · look | `favicon` 3 (any), `css_class` 3 (set), `shot` 3 (fuzzy) | | |
| template · content/stack | `title` 2 (any), `cookie` 2 (set), `header` 2 (set), `tech` 2 (set) | | |

### 6.2 How one kind becomes a probability `p`

**Rarity** ([`rarity` — score.py:70](score.py#L70)): `min(1, 3 / number of websites that have this value)`.
A value on up to 3 websites keeps full strength (`RARE_SITES = 3`). On 6 websites it's worth half,
on 30 a tenth: an agency's GTM container or a big game provider is shared by many unrelated sites.

| Mode | Rule | Why |
|---|---|---|
| **any** | `p = weight/10 × rarity of the rarest shared value` | one shared Telegram handle or wallet is enough |
| **count** | `p = weight/10 × min(1, Σ rarity of shared values / 5)` | needs ~5 identical files; one shared copy of jQuery proves nothing |
| **set** | rarity-weighted overlap (IDF): `Σ idf(shared) / Σ idf(union)`, × `min(1, shared/5)` | for lists that are big by nature (API paths, class names, hosts) |
| **cross** | `p = 0.8` if site A names a `domain` of site B (or B names A); from a `multi:` platform list → `platform_id` instead | only this pair direction matters, rarity doesn't apply |
| **fuzzy** | `p = weight/10 × (1 − differing bits / 6)` between two 64-bit dHashes | 0 bits = identical screenshot, 6 or more = no evidence |

`idf(v) = log(1 + number of websites / websites that have v)`. A class name every site uses
(`container`) weighs almost nothing; a rare one (`bet-slip-drawer__odds`) weighs a lot.

### 6.3 Platform IDs move groups ([score.py:110](score.py#L110))

A shared operator ID whose source on **either** site is a `multi:` platform file is taken out of the
operator group. All such IDs together become **one** `platform_id` item in the template group
(`p = 0.6`, score.py:133). This stops a white-label platform's bundle — which lists every brand's
pixels — from making all its customers look like one owner.

### 6.4 Combining: two scores ([`combine` — score.py:139](score.py#L139))

Per group: `score = 1 − Π(1 − p)`.

- Several medium clues **add up**: two clues of 0.5 give 0.75, three give 0.875.
- It **never exceeds 1**, and one strong clue alone can carry it.

So each pair gets:
- **`operator_score`** — "same owner": IDs, contacts, payment handles, dedicated infrastructure.
- **`template_score`** — "same software": identical code, API shape, platform backend, look.

### 6.5 Tiers ([score.py:147-160](score.py#L147-L160))

| Tier | Rule |
|---|---|
| `mirror` | full `bundle` score **and** shared `favicon` **and** (shared `title` **or** screenshot ≤ 2 bits apart): probably one website on two domains (§4) |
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
**Re-crawls.** A website crawled again a month later keeps every value it ever had. Owner clues (IDs,
wallets, certificates…) keep their whole history: a wallet shared in January still links two sites. The
`set` kinds (`api`, `css_class`, `host`, `global`, `cookie`, `header`, `tech`) are scored only from the
website's **latest** crawl (`LATEST_ONLY`, pipeline.py), because after a redesign the old and new values
would pile up and dilute every overlap. The old values stay in the DB.

That's why **all pairs are rescored on every run** ([`rescore` — pipeline.py:127](pipeline.py#L127)).

---

## 7. Storage algorithms

| Step | Algorithm | Why |
|---|---|---|
| **Registrable domain** ([`reg_domain` — extract.py:34](extract.py#L34)) | last 2 labels, or last 3 if the last 2 are in `TWO_LEVEL_SUFFIXES` (`co.in`, `co.uk`, …); IPs unchanged | `www.`/sub-domains/paths never split one website |
| **Each value stored once** ([`_store_values` — pipeline.py:43](pipeline.py#L43)) | `value` table has `UNIQUE(kind, value)`; existing IDs looked up in chunks of 500, missing ones inserted | a graph stored as tables: two sites are connected through every `value` row they share |
| **Site ↔ value link** | `site_value` primary key `(site_id, value_id)`; re-seen values update `last_seen_at` / `last_capture_id`; `sources` merged, max 5 | history without duplicates |
| **Document frequency** | `Counter` over all `(kind, value)` pairs of all sites, rebuilt on every rescore | the rarity input |
| **All pairs** | `itertools.combinations` over all sites; `site_link` emptied and refilled in one transaction | thresholds only applied when *showing*, so nothing is lost when rarity changes |
| **Screenshot hash** ([`dhash` — extract.py:185](extract.py#L185)) | greyscale → 9×8 → 64 bits "pixel brighter than its right neighbour"; compared by XOR + popcount | same layout/colours → few bits differ; Pillow only, no new install |
| **TRON check** ([`is_tron_address` — extract.py:136](extract.py#L136)) | Base58 decode → 25 bytes, first byte `0x41`, last 4 = double-SHA-256 of the first 21 | random 34-char catalogue IDs match the regex but fail the checksum |
| **Scan limit** | at most 8 MB of each body is searched (`MAX_SCAN_BYTES`) | huge bundles don't stall a run |
| **Blobs** | read through the collector's `read_blob`, so gzip/inline-image storage is invisible | byte-identical originals |
| **Schema** ([`ensure_tables` — models.py:107](models.py#L107)) | `CREATE SCHEMA IF NOT EXISTS features` + `create_all`; on SQLite (tests) the tables go in the default schema | same DB engine as the collector, nothing to configure |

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

### `site_parameters` — a **view**: every website with every parameter

`site` + `site_value` + `value` joined, so DB tools show one readable table
(`domain, kind, value, first_seen_at, last_seen_at, last_capture_id, sources`). Created by `ensure_tables`.

```sql
SELECT * FROM features.site_parameters WHERE domain = 'reddy888.com' ORDER BY kind;
```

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
- **`gamma.net`** shares nothing. It's reached by a JavaScript redirect from `gamma-old.net`, and
  crawled again after a "redesign" (new class names). One crawl loads no page at all; one is still running.
- **`luckyone.com`** and **`luckytwo.com`**: same 5 JS files, favicon and title, no redirect between them.

It checks:
- two crawls of `alpha.com` = **one** website; the mirror is an **alias**; `find_site` works from a full URL
- `gamma-old.net` (JavaScript redirect) is an alias; `bit.ly` (alpha's second crawl started there) is not
- gamma's scored class names are only the new ones; the old ones are still in the DB
- the empty crawl is marked `empty`; a second `run` processes nothing
- the seed e-mail and username never become values
- the real TRON address is kept, the fake one (bad checksum) is dropped
- API path normalisation, title with brand removed, random globals dropped, Telegram, cashier host
- Cloudflare IPs never become `ip`
- the 3 pixels in one file are marked `multi:` and show up as `platform_id`, **not** `fbpixel`
- named domains: `beta.org`, `alpha-backup.vip` and `//cdn.alpha-assets.com` found; `this.data` / `e.next` not
- Yandex ID and `next_js` tech found
- certificate history: `beta-old.net`, `beta-promo.org` and the public key kept; the Cloudflare
  shared cert and the 26-domain cert, which both name `gamma.net`, ignored
- the `site_parameters` view has one row per site/value
- `alpha.com ↔ beta.org` = `likely_same_operator`, both scores > 0.9, with `mention` evidence
- `beta.org ↔ gamma.net`: beta's 35-domain platform list names gamma.net → `platform_id` only, operator 0
- `alpha.com ↔ gamma.net` = `none`/`weak` with operator score 0
- all 10 pairs are stored; `luckyone ↔ luckytwo` = `mirror`, `alpha ↔ beta` is not (no shared favicon)
- `task_report`: `ready` with beta.org on top for alpha's task, `no_capture`, `crawling`
- `on_crawl_finished` re-processes with (faked) enrich results, and only logs when enrich crashes
- `alias luckytwo.com luckyone.com` merges them (5 → 4 websites); the manual alias survives `rebuild`
- `rebuild` gives the same result; the CLI runs

---

## 11. Known limits (phase 1)

- **Public suffixes:** a short built-in list, not the full Public Suffix List. Add one to
  `TWO_LEVEL_SUFFIXES` if a site is mis-grouped.
- **All pairs, O(n²):** fine up to a few thousand websites. After that, score only pairs that share
  a value (inverted index on `site_value`) plus LSH for the screenshot hashes.
- **Not yet:** text fingerprints (terms/policy pages), logo image hashes, clusters. Those are phase 2.
- **Alias detection** still misses mirrors that neither redirect nor share build + favicon + title.
  Not built yet: the site's own mirror list as an alias (only scored, as `mention`), the same platform
  brand ID, and canonical / `og:url` / manifest `start_url` pointing at another domain.
- **Process-local lock:** the dashboard hook and `watch` in another process can overlap; use one.
- **Only as good as the crawl:** a crawl that never logged in has no `auth_host` or cashier data.

---

## 12. Quick look at the results

```bash
docker exec -it similarity_db psql -U similarity -d similarity
```

```sql
SELECT id, domain, title FROM features.site ORDER BY id;
SELECT kind, value FROM features.site_parameters WHERE domain = 'reddy888.com' ORDER BY kind;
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
