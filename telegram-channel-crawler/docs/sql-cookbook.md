# SQL that answers the usual questions

For pgAdmin, or for `psql`. **Connect as `crawler_ro`** — see [`deploy/README.md`](../deploy/README.md).

Each query here was run against the live database as that role. The time beside each one is
what it took on 5,800 channels and 550,000 messages, so you know which ones are instant and
which ones make you wait.

> **CAUTION: read `effective_risk_score`, not `risk_score`.**
> `risk_score` is what the classifier computed. `effective_risk_score` is what the team
> stands behind: an analyst's override where one exists, the classifier's value otherwise.
> Postgres computes it, so it is always correct. The same is true for
> `effective_classifier_result`. A query against the raw column shows the model's opinion and
> quietly ignores the 16 channels a person corrected by hand.

---

## 1. How large is everything

```sql
SELECT 'channels known' AS metric, count(*)::text AS value FROM channels
UNION ALL SELECT 'channels crawled', count(*)::text FROM channels WHERE last_crawled IS NOT NULL
UNION ALL SELECT 'messages kept',    count(*)::text FROM message_evidence
UNION ALL SELECT 'high risk (>=60)', count(*)::text FROM channels WHERE effective_risk_score >= 60
UNION ALL SELECT 'aims at India',    count(*)::text FROM channels WHERE targets_india
UNION ALL SELECT 'restricted',       count(*)::text FROM channels WHERE restricted
UNION ALL SELECT 'tasks pending',    count(*)::text FROM crawl_tasks WHERE status = 'PENDING'
UNION ALL SELECT 'stored files',     count(*)::text FROM media.objects;
```
*0.07 s*

## 2. The worst channels

```sql
SELECT c.effective_risk_score AS risk, c.effective_classifier_result AS verdict,
       c.username, c.title, c.member_count,
       (SELECT count(*) FROM message_evidence m WHERE m.channel_id = c.channel_id) AS messages,
       c.targets_india, c.last_crawled::date
  FROM channels c
 WHERE c.effective_risk_score >= 60
 ORDER BY c.effective_risk_score DESC, c.member_count DESC NULLS LAST
 LIMIT 50;
```
*0.01 s*

## 3. The channels Telegram removed

```sql
SELECT c.username, c.title, c.effective_risk_score AS risk,
       c.restriction_reason, c.status_checked_at::date AS checked
  FROM channels c
 WHERE c.restricted
 ORDER BY c.effective_risk_score DESC
 LIMIT 50;
```
*0.002 s*

`restriction_reason` starts with a category: `all/law` is a jurisdiction acting,
`ios/appleterms` is a storefront declining to display. They are not the same finding.

## 4. Where an analyst overruled the classifier

```sql
SELECT c.username, c.title,
       c.classifier_result AS model_said,  c.risk_score        AS model_score,
       c.manual_classifier_result AS analyst_said, c.manual_risk_score AS analyst_score,
       c.manual_risk_by, c.manual_risk_reason, c.manual_risk_at::date
  FROM channels c
 WHERE c.manual_classifier_result IS NOT NULL
 ORDER BY c.manual_risk_at DESC;
```
*0.003 s. 16 rows today.*

This is the one query that reads the raw columns on purpose. "The model said 12, we say 85"
is the finding, and you need both halves to review it.

## 5. Is a channel still there

```sql
SELECT COALESCE(status_state, 'not checked') AS state, count(*) AS channels,
       max(status_checked_at)::date AS latest_check
  FROM channels
 GROUP BY 1
 ORDER BY channels DESC;
```
*0.004 s*

> **CAUTION: "not checked" is not "live".** 5,421 of 5,883 channels have never been checked.
> A channel with no row here may be up, gone, or banned. Nobody has looked.

---

# Indicators

## 6. The most shared websites

```sql
SELECT d.domain, count(*) AS mentions, count(DISTINCT md.channel_id) AS channels
  FROM message_domains md
  JOIN domains d ON d.id = md.domain_id
 GROUP BY d.domain
HAVING count(DISTINCT md.channel_id) > 1
 ORDER BY channels DESC, mentions DESC
 LIMIT 40;
```
*0.36 s*

The top of this list is `t.me`, `youtube.com` and similar. Those are platforms, not evidence.
Query 7 is the one that finds operators.

## 7. Shared infrastructure — the question worth asking

```sql
SELECT d.domain,
       count(DISTINCT md.channel_id) AS channels,
       string_agg(DISTINCT COALESCE('@' || c.username, c.channel_id::text), ', ') AS who
  FROM message_domains md
  JOIN domains d ON d.id = md.domain_id
  JOIN channels c ON c.channel_id = md.channel_id
 WHERE c.effective_risk_score >= 60
 GROUP BY d.domain
HAVING count(DISTINCT md.channel_id) >= 3
 ORDER BY channels DESC
 LIMIT 25;
```
*0.13 s*

**Three high-risk channels that push the same website are usually one operator.** This is the
strongest link the data gives you, and it is stronger than a shared word or a similar name.

## 8. Which channels push a given website

```sql
SELECT c.username, c.title, c.effective_risk_score AS risk,
       count(*) AS mentions,
       min(me.message_date)::date AS first_seen,
       max(me.message_date)::date AS last_seen
  FROM message_domains md
  JOIN domains d ON d.id = md.domain_id
  JOIN channels c ON c.channel_id = md.channel_id
  LEFT JOIN message_evidence me
         ON me.channel_id = md.channel_id AND me.message_id = md.message_id
 WHERE d.domain ILIKE '%rummy%'          -- change this
 GROUP BY c.username, c.title, c.effective_risk_score
 ORDER BY mentions DESC
 LIMIT 30;
```
*0.03 s*

> **CAUTION: `%` and `_` are wildcards in `ILIKE`.** A search for `100%` matches everything
> that starts with `100`. Escape them, or use `=` for an exact domain.

## 9. Payment identifiers

```sql
SELECT 'upi' AS kind, u.upi_id AS value, count(DISTINCT mu.channel_id) AS channels
  FROM message_upi_ids mu JOIN upi_ids u ON u.id = mu.upi_id_ref
 GROUP BY u.upi_id
 UNION ALL
SELECT 'wallet', w.wallet_type || ': ' || w.address, count(DISTINCT mw.channel_id)
  FROM message_crypto_wallets mw JOIN crypto_wallets w ON w.id = mw.wallet_id
 GROUP BY w.wallet_type, w.address
 ORDER BY channels DESC
 LIMIT 30;
```
*0.14 s*

A UPI ID in more than one channel is the same operator collecting money. This is usually the
best evidence in the dataset.

## 10. Phone numbers, and how each was found

```sql
SELECT p.phone, count(*) AS mentions, count(DISTINCT mp.channel_id) AS channels,
       string_agg(DISTINCT mp.source, ', ') AS found_by
  FROM message_phone_numbers mp
  JOIN phone_numbers p ON p.id = mp.phone_id
 GROUP BY p.phone
 ORDER BY channels DESC, mentions DESC
 LIMIT 30;
```
*0.003 s*

`found_by` says which rule found the number. A `whatsapp_link` is a stronger claim than a
number found loose in text. `NULL` means the row predates the column.

## 11. The same picture in many channels

```sql
SELECT mm.sha256, count(DISTINCT mm.channel_id) AS channels, count(*) AS posts
  FROM message_media mm
 GROUP BY mm.sha256
HAVING count(DISTINCT mm.channel_id) > 2
 ORDER BY channels DESC
 LIMIT 20;
```
*0.20 s*

One creative in ten channels is one marketing operation.

---

# Messages

## 12. Find a phrase

```sql
SELECT c.username, me.message_date::date, left(me.raw_text, 160) AS text
  FROM message_evidence me
  JOIN channels c ON c.channel_id = me.channel_id
 WHERE me.raw_text ILIKE '%casino%'      -- change this
 ORDER BY me.message_date DESC
 LIMIT 50;
```
*0.94 s. This one reads every message, so it is the slowest here.*

> **CAUTION: this does not search the text inside images.** OCR text is in
> `media.objects.ocr_text` and never in `raw_text`. The Reverse Lookup page searches both.

---

# The crawl

## 13. What the queue is doing

```sql
SELECT task_type, status, count(*) AS tasks,
       count(*) FILTER (WHERE last_error IS NOT NULL) AS with_a_reason
  FROM crawl_tasks
 GROUP BY task_type, status
 ORDER BY task_type, status;
```
*0.002 s*

## 14. Why tasks failed

```sql
SELECT t.task_type, t.last_error, count(*) AS tasks, max(t.last_error_at)::date AS latest
  FROM crawl_tasks t
 WHERE t.status = 'FAILED'
 GROUP BY t.task_type, t.last_error
 ORDER BY tasks DESC
 LIMIT 25;
```
*0.002 s*

Most of these are not incidents. A dead handle, an expired invite, or an identifier that was
never a channel is an ordinary result, and the crawl is right to stop.

## 15. How fast the crawl moves

```sql
SELECT last_crawled::date AS day, count(*) AS channels_crawled
  FROM channels
 WHERE last_crawled IS NOT NULL
 GROUP BY day
 ORDER BY day DESC
 LIMIT 14;
```
*0.002 s*

## 16. Who references whom

```sql
SELECT src.username AS from_channel, e.edge_type, e.ref_key AS to_channel, count(*) AS times
  FROM edges e
  JOIN channels src ON src.channel_id = e.from_channel_id
 WHERE src.effective_risk_score >= 60
 GROUP BY src.username, e.edge_type, e.ref_key
 ORDER BY times DESC
 LIMIT 30;
```
*0.07 s*

## 17. The seeds and what became of them

```sql
SELECT status, count(*) AS seeds,
       string_agg(identifier, ', ' ORDER BY identifier) AS examples
  FROM crawl.seeds
 GROUP BY status
 ORDER BY seeds DESC;
```
*0.002 s*

---

# The console itself

## 18. What analysts did

```sql
SELECT a.at::timestamp(0) AS at, a.username, a.action, a.outcome, a.target_key
  FROM registry.audit_log a
 ORDER BY a.at DESC
 LIMIT 40;
```
*0.005 s*

## 19. Who does what

```sql
SELECT a.username, a.action, count(*) AS times, max(a.at)::date AS latest
  FROM registry.audit_log a
 GROUP BY a.username, a.action
 ORDER BY times DESC
 LIMIT 25;
```
*0.004 s*

## 20. The OCR queue

```sql
SELECT ocr_state, count(*) AS blobs, pg_size_pretty(sum(size_bytes)) AS bytes
  FROM media.objects
 GROUP BY ocr_state
 ORDER BY blobs DESC;
```
*0.02 s*

## 21. What uses the disk

```sql
SELECT schemaname || '.' || relname AS table_name,
       pg_size_pretty(pg_total_relation_size(relid)) AS size,
       n_live_tup AS approx_rows
  FROM pg_stat_user_tables
 ORDER BY pg_total_relation_size(relid) DESC
 LIMIT 20;
```
*0.02 s*

---

# Notes that will save you time

**A stored domain is not a clean hostname.** The column holds what the URL parser produced:
`local.adspower.com:50325` keeps its port, `viviearn.com🌪` has an emoji, and `дом.рф` and
`xn--mdium-bsa.com` are the same name in two forms. Use `ILIKE`, not `=`, unless you know the
exact stored form.

**An album caption is on one message only.** The other messages in the album have empty text.
A count of "messages with text" must group by `grouped_id`, or a channel looks image-only when
it is not.

**`crawl_tasks` holds an identifier, not a name.** A pending task has `channel_id` NULL and
only `target_identifier`. The title and the member count arrive when the channel resolves.

**The four other schemas are global.** `crawl`, `intel`, `media` and `registry` are not part
of the dataset. Write the schema name: `media.objects`, not `objects`.

**`intel` is a copy.** It is an index that a worker rebuilds every 15 minutes. For a question
about what the crawl holds, query `public`. Use `intel` for a search across kinds.
