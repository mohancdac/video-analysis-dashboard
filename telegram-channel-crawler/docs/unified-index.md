# The unified index

One searchable index across Telegram channels, websites and APKs. An analyst arrives with a
*thing* — a domain, a UPI ID, an APK, a wallet — and asks **who was pushing it, where, and
when**. Today that question can only be asked of one crawl run at a time, and only of Telegram.

This document is both the design and the **contract for producers**. The website index is fed
by a different team; everything they need to know is in *The producer contract* below.

## The one principle

**`intel` is an index, not a second copy of the evidence.**

It records that an entity emitted a selector, how often, over what period, and where to go and
look. It does **not** store messages, page bodies or APK contents — those stay with whoever
collected them, and the index points back.

This is the difference between a system that stays correct and one that drifts. Two copies of
the same evidence disagree eventually, and the copy an analyst exports is not necessarily the
one anybody is maintaining. The same reasoning is already why several adapters delegate to
`db_pg` rather than reimplementing it (see `CLAUDE.md`, *Migration state*).

Measured consequence: the entire index across all seven existing runs is **155,333
(entity, selector) pairs** — from 224,315 messages and 814 MB of collected evidence. The index
is roughly 0.2% the size of what it indexes, and that ratio is what keeps reverse lookup fast
as collection grows.

## The three tables

```
selectors     an identifier, normalized once, globally unique
entities      a thing that emits selectors: a channel, a website, an APK
observations  entity ──emitted──> selector, with provenance and both clocks
```

The **selector is the join**. A website and a Telegram channel are never declared to be "the
same thing" — they both emitted `yesspin1.com`, and that edge is the finding. This is what lets
three teams with completely different internal models feed one index without agreeing on
anything except identifiers.

```sql
CREATE SCHEMA intel;

CREATE TABLE intel.selectors (
    selector_id   bigserial PRIMARY KEY,
    kind          text        NOT NULL,   -- see the catalogue below
    value_norm    text        NOT NULL,   -- normalized HERE, never by the producer
    value_display text        NOT NULL,   -- a readable form for the UI
    first_seen    timestamptz NOT NULL DEFAULT now(),
    UNIQUE (kind, value_norm)
);

CREATE TABLE intel.entities (
    entity_id    bigserial PRIMARY KEY,
    kind         text        NOT NULL,   -- telegram_channel | website | apk
    key          text        NOT NULL,   -- stable natural key, assigned by the producer
    display_name text,
    link         text,                   -- where an analyst goes to look at it
    state        text        NOT NULL DEFAULT 'unknown',  -- alive | banned | dead | unknown
    state_at     timestamptz,
    risk_score   int,                    -- 0-100
    risk_scheme  text,                   -- WHICH scale produced it; see below
    source       text        NOT NULL,
    attrs        jsonb       NOT NULL DEFAULT '{}',
    UNIQUE (kind, key)
);

CREATE TABLE intel.observations (
    entity_id      bigint NOT NULL REFERENCES intel.entities,
    selector_id    bigint NOT NULL REFERENCES intel.selectors,
    source         text   NOT NULL,
    times          int    NOT NULL DEFAULT 1,
    first_at       timestamptz,               -- event time
    last_at        timestamptz,
    first_observed timestamptz NOT NULL,      -- observation time
    last_observed  timestamptz NOT NULL,
    raw_value      text,                      -- the spelling actually seen
    evidence       jsonb  NOT NULL DEFAULT '{}',
    campaign       text,
    PRIMARY KEY (entity_id, selector_id, source)
);

CREATE INDEX ON intel.observations (selector_id);   -- the reverse lookup
CREATE INDEX ON intel.selectors (value_norm);       -- search across kinds
```

## Two clocks, and why both

`first_at` / `last_at` are **event time** — when the channel posted, when the page was
published. `first_observed` / `last_observed` are **observation time** — when we looked.

Keeping only one makes a specific question unanswerable: *"nothing has promoted this site since
May — did they stop, or did we stop looking?"* Those are opposite conclusions and without
observation time they are indistinguishable.

It matters more because this is evidence handed onward. *"Checked on 14 August, still live and
still promoting"* is a claim that survives review. *"The database says live"* is not, because
the database cannot say when it last checked.

## `risk_score` is never comparable across sources

A Telegram risk score and a website risk score are different scales built by different teams for
different questions. Ranking a mixed result set by a bare `risk_score` column silently implies
they are comparable.

Hence `risk_scheme` — `telegram/v1`, `website/v2` — stored beside every score. A UI may sort
within a scheme and must not sort across schemes without saying so. If cross-source ranking is
ever needed, it is a deliberate mapping somebody owns, not an accident of a shared column name.

## Selector catalogue

`value_norm` is what joins. **Producers send the raw value; normalization happens on ingest**
— see the contract.

### Produced by the Telegram crawler today

| kind | distinct now | notes |
|---|---:|---|
| `domain` | 8,851 | `normalize_host`; the raw form is itself evidence — the live data contains ports, word joiners, emoji and both IDN spellings |
| `url` | 103,756 | full URL, kept because **referral codes live here** (`/register?ref=…`) |
| `wallet` | 9,560 | BTC / ETH / TRX / LTC, `wallet_type` in `attrs` |
| `tg_handle` | 1,817 | from `channel_aliases`; a handle survives renames |
| `email` | 55 | |
| `phone` | 47 | E.164 where derivable |
| `upi` | **4** | see below |
| `image_sha256` | 62 | content hash of a creative; already global in `media.objects` |

### The gap worth naming

**The most identifying selectors are the ones with almost no data.** A UPI ID names a bank
account; a domain names a rented server. There are 4 UPI IDs and 9,560 crypto wallets.

That is a collection gap, not an absence in the world — India-facing gambling operators take
payment through UPI constantly. The likely reason is that payment details are posted as **QR
code images**, which is precisely what the OCR pipeline's second reader was designed for
(`ocr_client/readers.py`, `CompositeReader`). QR decoding is therefore not a nice-to-have: it is
the most likely single unlock for payment-rail selectors, which are the strongest evidence this
system can produce.

### Expected from the website team

Ordered by how well they cluster operators, not by how easy they are to collect.

| kind | why it matters |
|---|---|
| `analytics_id` | Google Analytics / GTM / AdSense publisher ID. **The strongest signal on this list** — one ID across forty sites is one operator, and it is very hard to vary per site without breaking reporting |
| `tls_cert_sha256` | certificate reuse across hosts; SANs enumerate sibling domains for free |
| `favicon_sha256` | survives rebranding and domain churn |
| `ip_address` / `asn` | shared hosting is weak alone, strong combined |
| `nameserver` | operators reuse DNS providers and configurations |
| `whois_email` / `whois_org` | often privacy-protected, decisive when not |
| `merchant_id` | payment gateway identifier — the money, same class as `upi` |
| `image_sha256` | joins **directly** to Telegram creatives already stored |
| `js_bundle_sha256` | a shared build across sites is one codebase |
| `domain`, `url`, `upi`, `wallet`, `phone`, `email` | the shared core; same normalization |

### Expected from APK analysis

| kind | why it matters |
|---|---|
| `apk_cert_sha256` | **the operator fingerprint.** Same signing key is the same developer — stronger than any other APK signal and hard to fake |
| `package_name` | |
| `apk_sha256` | the binary itself |
| `image_sha256` | bundled assets join to Telegram creatives and website images |
| `domain`, `url`, `upi`, `wallet` | from strings, `network_security_config`, deep links |

APKs arrive **through Telegram** — these operators distribute their apps in-channel. Capturing
them is a widening of the existing media filter, not a new sourcing pipeline.

## Result fields

What a reverse lookup returns, whatever the source. The shared columns come **first and in this
order**; source-specific columns append *after* them, never between — the same rule
`presentation/streamlit/exports.py` already enforces for the channel CSV, and for the same
reason: analysts diff and concatenate these files.

| column | notes |
|---|---|
| `source` | `telegram` \| `website` \| `apk` |
| `entity_kind` | |
| `entity_key` | the stable key |
| `display_name` | title / site name / app label |
| `link` | where to go and look |
| `state` | `alive` \| `banned` \| `dead` \| `unknown` |
| `state_at` | when that was established |
| `matched_selectors` | which stored values matched the query, as spelled |
| `times` | sightings |
| `first_at` / `last_at` | **event** time — when it was promoted |
| `last_observed` | **observation** time — when we last looked |
| `risk_score` / `risk_scheme` | never sorted across schemes |
| `campaign` | provenance |

## The producer contract

Producers do **not** write to `intel` directly. They submit observations to an ingest endpoint,
for three reasons that are not negotiable:

1. **Normalization happens on our side.** If the website team lowercases a host and the crawler
   punycodes it, `дом.рф` and `xn--d1aqf.xn--p1ai` become two selectors and every cross-source
   join silently misses. The live data already contains both spellings. One implementation of
   `normalize_host` decides, for everyone.
2. **A rejected batch must be visible.** A direct writer that inserts malformed selectors
   produces an index that looks healthy and answers wrongly.
3. **Attribution.** Every observation carries the producer that supplied it.

The endpoint follows the OCR API already in production (`crawler/presentation/api/ocr_api.py`) —
Starlette behind nginx, a bearer token per producer, TLS terminated at the proxy.

```http
POST /intel/observations
Authorization: Bearer <producer token>

{
  "source": "website",
  "entity": {
    "kind": "website", "key": "yesspin1.com",
    "display_name": "YesSpin", "link": "https://yesspin1.com",
    "state": "alive", "risk_score": 82, "risk_scheme": "website/v1"
  },
  "observations": [
    {"kind": "analytics_id", "value": "UA-1234567-1",
     "first_at": "2026-03-02T00:00:00Z", "last_at": "2026-07-30T00:00:00Z",
     "observed_at": "2026-08-03T09:15:00Z", "times": 12,
     "evidence": {"page": "https://yesspin1.com/", "where": "gtag"}}
  ]
}
```

Rules for producers:

- **Send raw values.** Do not normalize, lowercase, punycode or strip. The raw spelling is
  evidence; a word joiner in a hostname is a deliberate evasion and we want to see it.
- **`key` must be stable.** It is the identity of the thing across every submission. A website
  keyed by its registrable domain must stay keyed that way when the page changes.
- **`observed_at` is required.** It is when *you* looked, and it is not the same as when the
  content was published. Submitting event time in this field makes the index lie about freshness.
- **Resubmission is expected and safe.** Ingest upserts: `times` accumulates, `first_at` keeps
  the earliest, `last_observed` moves forward.
- **Unknown selector kinds are rejected, not silently dropped**, and the response says which.
  A producer emitting a kind we do not model should find out immediately.

## Collapsing the run schemas

The index comes first and is purely additive, so it can be checked against the runs it was
built from while both still exist. Merging the collection tables is the irreversible half, and
these are the hazards found by measuring rather than by reading the schema.

### `account_id` means a different account in each run

The single worst landmine. Account ids are per-schema serials assigned in insertion order:

| run | id 1 | id 2 | id 3 |
|---|---|---|---|
| `public` | Shinchan9802 | — | 8703889393 |
| `freshrun` | **8703889393** | loopy_21 | Shinchan9802 |
| `ocr_trail` | Shinchan9802 | loopy_21 | 8703889393 |

`channel_access` holds 825 rows under `public`'s id 1 and 11 under `freshrun`'s id 1 — two
different accounts. Merging on `account_id` mixes them, and since **`access_hash` is per
account** (see `CLAUDE.md`) every mixed row raises `ChannelInvalidError`, which reads exactly
like the channel has been deleted. The corruption is silent and it looks like evidence.

**Merge accounts on `name`**, remap `channel_access.account_id` through that mapping, and verify
the row counts per account survive the move.

### `raw_messages` collides on 8,790 keys, and 82% of the collisions differ

Measured: 257,274 rows across the runs, 248,484 distinct `(channel_id, msg_id)`. Of the 8,790
colliding keys, 7,186 have different JSON — which looks alarming and is almost entirely benign.
The differing fields are `media` (57% — file references expire and are reissued), `views` (47%),
`replies`, `reactions`.

**Message text differs in 1 of 8,716, and `edit_date` in 4.** Those are real edits between
crawls, and the crawler currently keeps whichever copy it saw last with no record that anything
changed. Editing a link inside an existing message is a plausible evasion, so the merge should
keep the most recently observed version *and* preserve the prior one rather than silently
choosing.

### Everything keyed by a per-schema serial needs remapping

`domains.id`, `urls.id`, `crypto_wallets.id`, `emails.id`, `phone_numbers.id` and `upi_ids.id`
are all per-schema sequences, and every `message_*` link table references them. Merging means
deduplicating each value table on its normalized value and rewriting every foreign key. This is
mechanical but it is where a silent mismatch would be invisible — a remapped id pointing at the
wrong domain produces a confident wrong answer.

The projection is the check: `intel` was built from the runs *before* the merge, so the same
reverse lookups must return the same entities afterwards.

### Order

1. Build `intel` and verify against the run schemas — **done**, additive, reversible
2. Point the console's reverse lookup at `intel`
3. `pg_dump` (814 MB) before anything below this line
4. Merge accounts on `name`, then `channel_access` through the mapping
5. Merge the value tables and remap the link tables
6. Merge `channels` and `raw_messages`
7. Re-run the projection and diff against the pre-merge index
8. Point the crawler at the unified tables, writing `intel` directly
9. Drop the run schemas — last, and only once nothing reads them

## What stays where

| | |
|---|---|
| per-run schemas | crawl orchestration — tasks, accounts, `channel_access`, claims, priority. A worker's private scratchpad; `access_hash` is per account and must stay scoped |
| per-run schemas | collected evidence — `raw_messages`, `message_evidence`. The index points at these; it does not copy them |
| `intel` | the searchable index, all sources |
| `media` | blobs, content-addressed, already global |
| `registry` | analysts, sessions, audit |

Existing run schemas are **not migrated**. `intel` is projected from them, which means the
projection can be rebuilt and rerun without touching collected evidence — and if the projection
is wrong, nothing of value was lost. This is the same judgement `CLAUDE.md` records about not
finishing the `db_pg` split as a project: relocation of working code is where silent bugs come
from.
