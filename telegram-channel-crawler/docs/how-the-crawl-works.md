# How the crawl works

Written 2026-08-31 against the live `default` dataset. Every number here was measured, not
estimated, and the query that produced each one is named so it can be re-run.

This document answers two questions in code, not in theory:

1. **What the Telegram layer actually does** — which MTProto calls are made, in what order,
   and what each one costs.
2. **How a new channel gets into the queue** — from a string in a message to a crawled
   channel, including where the `access_hash` comes from at every step.

For the layering, the schemas and the invariants, read `CLAUDE.md`. This is the narrative that
runs through them.

---

## 1. The shape of it

```
  worker.py main()                  one process per Telegram account
      │
      ├── claim_next_task()         one row out of crawl_tasks, ordered by origin then type
      │
      ├── RESOLVE_ENTITY  ─────►  a string becomes a channel_id + access_hash
      ├── JOIN_CHANNEL    ─────►  an invite or private channel becomes readable
      ├── FETCH_HISTORY   ─────►  messages are read, evidence stored, references found
      └── RECHECK_STATUS  ─────►  is it still up?
      │
      ├── schedule_new_targets()    references found → new RESOLVE_ENTITY rows
      └── sleep 1.5-4.5s            randomised, so the cadence is not robotic
```

One worker process runs per Telegram account. **Four are running now**, against five
configured accounts. They share one Postgres database and coordinate **only** through
`crawl_tasks` — `FOR UPDATE ... SKIP LOCKED` in the claim query means two workers never take
the same row, and there is no other lock, queue or message bus anywhere in the system.

### Live, as of 2026-08-31

| | |
|---|---|
| channels known / crawled | 11,126 / 5,538 |
| tasks done | 5,821 fetches, 4,971 resolves, 22 joins, 10 status rechecks |
| tasks pending | 3,947 resolves, 2 fetches |
| tasks failed | 248 resolves |
| references observed | 98,431 public handles, 6,306 invites, 191 WhatsApp links |
| edges drawn | 354,210 link, 197,304 mention, 183,366 bot, 80,952 forward, 27,470 invite |
| `channel_access` rows | 6,026 across 5,802 distinct channels and 5 accounts |
| skip-list | 1,512 entries: 770 dead, 438 user, 102 invite-member, 94 bot, 85 invite-skipped, 17 invite-join-queued, 6 other |
| `intel` index | ~772,000 selectors over ~946,000 observations, rebuilt by whichever worker wins the advisory lock |

---

## 2. The Telegram layer

### One module knows what MTProto is

`crawler/adapters/telegram/telethon_source.py` is the only file in the codebase that imports
Telethon for reading. Everything above it works with `RawMessage` values and domain errors, so
a `FloodWaitError` becomes a `FloodWait`, a `ChannelPrivateError` becomes a `ChannelPrivate`,
and a `Message` becomes a frozen value object. The port it implements —
`crawler/domain/ports/message_source.py` — is written **without the word Telegram in it**.

That seam earns its keep because the live implementation is slow, rate-limited, and will get
an account banned if exercised carelessly. Tests run against a fake.

### The five calls the crawl makes

Only five MTProto operations are used, and they cost very differently:

| Call | Where | Cost |
|---|---|---|
| `client.get_entity(handle)` | `resolve_entity` | **Rate-limited.** This is `ResolveUsername`. The scarce one. |
| `CheckChatInviteRequest(hash)` | `resolve_entity` | **The most ban-prone call here.** Its own sub-budget. |
| `ImportChatInviteRequest(hash)` / `JoinChannelRequest` | `join_channel` | Ban-prone. Changes account state. |
| `client.iter_messages(peer, limit)` | `fetch_history` | Cheap. 100 messages per round trip. |
| `GetFullChannelRequest(peer)` | `fetch_channel_full` | One per channel. |

Plus `client.download_media(...)`, one transfer **per attachment**, and
`get_participants(filter=Admins)`, which is best-effort and usually refused by broadcast
channels.

### The one fact that governs everything: `access_hash` is per account

Telegram addresses a channel as `(channel_id, access_hash)`. **The hash is issued to the
account that resolved it.** Account A's hash for a channel is meaningless to account B — it
raises `ChannelInvalidError`, which reads like the channel has been deleted rather than like a
permissions mistake.

So `channel_access` is keyed `(channel_id, account_id)`:

```sql
CREATE TABLE channel_access (
    channel_id BIGINT NOT NULL,
    account_id INT NOT NULL REFERENCES accounts(account_id),
    access_hash BIGINT,
    capability TEXT DEFAULT 'UNKNOWN',   -- READABLE | MEMBER | JOIN_REQUIRED | BLOCKED
    join_method TEXT, join_blocked_reason TEXT,
    PRIMARY KEY (channel_id, account_id)
);
```

Live: 6,026 rows over 5,802 channels — so roughly 200 channels are addressable by more than
one account, and the rest by exactly one. Per account: 1,534 / 1,720 / 1,777 / 519 / 476.
**Every row has a hash.** 5,786 are `READABLE`, 133 `JOIN_REQUIRED`, 104 `MEMBER`, 3
`BLOCKED`.

Two consequences a briefing should carry:

- **An account can only fetch channels it personally resolved.** This, not raw speed, is why
  per-account throughput diverges so sharply.
- **A pinned task is invisible to every other account.** When an analyst names the crawler for
  a job, `claim_next_task` gates on `params->>'account_id'`. Pin it to an account with no
  `channel_access` row and the task waits forever, PENDING, with no error — the queue behaving
  exactly as designed. The Fetch panel now shows read access and remaining budget on every
  account label for this reason.

### The three pacing mechanisms

They are separate and stack:

1. **Per-account resolve budget.** `resolves_in_last_hour(account_id)` against
   `account_manager.get_rate_limit(session)`, which is **set per account**, not globally.
   Read from the live workers on 2026-08-31:

   | Account | Session | Cap | Running |
   |---|---|---:|---|
   | Shinchan9802 | `crawler_session3` | 40/hr | yes |
   | 8703889393 | `crawler_session2` | 50/hr | yes |
   | 8864194046 | `sjhi_account` | 20/hr | yes |
   | 8841307383 | `doremon_crawler` | 20/hr | yes |
   | loopy_21 | `vedant_session` | 10/hr | **no** — the session is not authorized |

   **130 resolves/hour in total**, against 3,947 pending resolve tasks. `config.RESOLVES_PER_HOUR`
   (10) is only the fallback for an account with no cap of its own. The cap is read **once at
   worker startup**, so an edit applies to the next start rather than the running process — the
   worker publishes what it is actually running with to `run/<session>.runtime.json` and the
   Control Center flags the drift, because until that file existed a worker on a stale budget
   was indistinguishable from a correctly configured one.
2. **Invite sub-budget.** `INVITE_CHECKS_PER_HOUR`, **5/hour on every account**, inside the
   resolve budget. It must never exceed its parent, or it is a cap that never binds and reads
   as protection that is not there.
3. **Inter-call delay.** `random.uniform(1.5, 4.5)` seconds after every task.

When the budget is spent, `claim_next_task` is called with `allow_resolve=False`, which drops
every `RESOLVE_ENTITY` from the WHERE clause. Fetching and joining known channels continue —
those are cheap and flood-safe. If nothing but resolves is left, the worker sleeps 60s and
retries, up to 20 times, then ends the pass cleanly.

A `FloodWaitError` is translated to `FloodWait(seconds + 1)`. **The +1 is deliberate**:
Telegram's figure is a floor, and returning at exactly the boundary has been observed to earn
a second, longer wait. A short wait is slept off; one over `MAX_FLOOD_SLEEP_SECONDS` ends the
pass and leaves the task PENDING.

---

## 3. From a string in a message to a crawled channel

This is the part to walk a boss through. Six stages.

### Stage 1 — Extraction: finding the reference

In `fetch_history`, for every message read:

```python
enriched_t = msg.text_for_extraction
for obs_type, identifier, edge_type in extract_refs(enriched_t):
    ...
```

`extract_refs` (`crawler/domain/extraction/extractors.py`) runs four patterns:

| Pattern | Produces | Edge |
|---|---|---|
| `TME_LINK_RE` — `t.me/name` | `PUBLIC_USERNAME` | `link` |
| `MENTION_RE` — `@name` | `PUBLIC_USERNAME` | `mention` |
| `INVITE_LINK_RE` — `t.me/+hash` or `t.me/joinchat/hash` | `PRIVATE_INVITE` | `invite` |
| `WHATSAPP_LINK_RE` — `wa.me/...` | `WHATSAPP_LINK` | `whatsapp` |

Two details that are load-bearing:

**`text_for_extraction`, not `text`.** The visible message text is stored as evidence;
extraction runs over the text *plus* URLs hidden in inline buttons and `text_url` entities.
On gambling channels almost every post carries a "PLAY NOW" button whose href is the actual
target. This is not a curiosity: the only WhatsApp contact number reachable in three channels
exists solely inside a `textUrl` href. Storing the enriched form instead would show an analyst
a message the channel never posted, so the two are kept separate.

**Bots are diverted before the pipeline.** A Telegram bot username always ends in `bot`, so
`is_bot_username` routes those to `record_channel_bot` and a `bot:` edge, and they never
consume a resolve. 183,366 bot edges — that is a lot of resolves not spent.

Everything found becomes two rows: an **observation** (`type`, `identifier`, `from_channel`,
`channel_id` NULL until resolved) and an **edge**. Nothing is queued here. Discovery and
scheduling are deliberately separate.

### Stage 2 — The frontier: deciding what is worth an API call

Once per loop tick, `db_pg.schedule_new_targets` gathers every unresolved observation with one
query, then hands the decision to `crawler/domain/policy/frontier.py`. **The query gathers
facts; the policy decides.** The policy has no database and is unit-tested exhaustively.

Two gates, in order.

**Gate one, the niche gate.** A reference is only followed if it was named by a channel whose
`effective_classifier_result` is in the expandable set (risk ≥ 30). Note `effective_`, not
`classifier_result`: an analyst escalating a channel to High Risk is not adjusting a display
value, it is declaring that channel's references worth API budget. Reading the classifier's own
column here meant an escalation changed nothing the crawler did — measured 2026-08-07 as 15
channels holding 16 references shut.

**Gate two, the priority rule.** In this order:

| Test | Priority | Why |
|---|---|---|
| Named as a backup/successor | 3 | Named once, and time-critical: by the time a second channel cites it, the original is banned. |
| Private invite | 1 | Checked early so a corroborated invite cannot jump a cheap public handle. |
| Shared as a `t.me` link | 3 | A deliberate share. One call, no join. |
| Cited by ≥ 2 channels | 2 | Several channels agree it is a real hub. |
| Is a seed | 2 | A human chose it. |
| **Otherwise** | **DEFER** | A one-off bare `@mention`. Wait for a second sighting. |

**Public handles outrank private invites** because an invite needs a `CheckChatInvite` — the
trigger of every multi-hour flood wait in the logs — followed by a join.

**A bare one-off @mention is deferred, not queued.** Promoting on first sighting was tried and
reverted: one High-Risk channel that trades Telegram handles produced 35 junk targets on its
own (`aaaa`, `bbbb`, `john`, `winter`).

**What that costs, measured live today** by running `frontier.decide` over all 56,048
unresolved candidates:

| Outcome | Count | Share |
|---|---:|---:|
| Dropped by the niche gate | 42,257 | 75.4% |
| Deferred, single bare mention | 6,851 | 12.2% |
| Queued at 3 (link / successor) | 3,780 | 6.7% |
| Queued at 2 (corroborated / seed) | 2,130 | 3.8% |
| Queued at 1 (private invite) | 1,030 | 1.8% |

**87.6% of discovered references never become work.** That is the frontier doing its job. At
the current 130 resolves/hour, queueing all 56,048 would take **18 days of nothing but
resolving** and would earn flood waits throughout; the 6,940 that survive are about 53 hours.

### Stage 3 — Deduplication: `create_resolve_task_if_new`

A survivor still has to get past four checks before a task exists:

1. Ends in `bot` → never queued.
2. Already a `channels.username` → skip.
3. Already a `channel_aliases.alias` → skip.
4. Already an `observations` row resolved to exactly one known channel → skip.

Check 4 exists because **an invite hash is neither a username nor an alias**, so the first
three never match one, and every invite the crawl re-encountered was queued again — a
`CheckChatInvite` at 5/hour spent to learn a channel id already on file. Five hashes settled
from stored data were observed being re-created by the workers within minutes, so the backlog
refilled as fast as it was cleared. The `HAVING count(*) = 1` is an ambiguity guard: an
identifier mapping to two channels is exactly the disagreement a resolve should settle.

There is also a **skip-list**, `resolved_non_channels`, which is what stops a dead handle
costing an API call on every pass. It is terminal by design and holds 1,512 entries. That
terminality is also its hazard: a wrong entry is permanent, which is how one live channel
behind a good invite became unreachable — the invite was queued without its kind, read as a
username, and the permanent-error path wrote `dead`. `frontier.SETTLED_REASONS` now gives each
kind its own words, and an analyst launching an investigation may overrule it.

### Stage 4 — Resolution: where the `access_hash` comes from

`worker.resolve_entity`. This is the only place a hash is minted for a public channel.

**Public handle path:**

```python
entity = await client.get_entity(target_identifier)      # the rate-limited call
...
access_hash = getattr(entity, "access_hash", None)
db.upsert_channel_access(conn, entity.id, account_id, access_hash, capability='READABLE')
db.create_task(conn, entity.id, "FETCH_HISTORY", origin=frontier.inherits(origin), params=followup)
```

The `Channel` object Telegram returns **carries the hash directly**. It is written against
this account and this account only. Along the way the same call also records:

- whether the entity is a `User` (438 so far, skip-listed), a **bot** (94, recorded but never
  crawled), or something else entirely (6);
- the restriction state, on **both** outcomes — a restriction can be lifted, and a one-way flag
  would keep a recovered channel on the banned list forever. This is the only place a re-resolve
  refreshes it, attributed to `bans.CHECKED_BY_CRAWL` so a crawl by-product is not mistaken for
  an analyst's deliberate check;
- `crawl_origin`, so the tier propagates.

**`description` and `member_count` are written as `None`, not `""` and `0`.** Resolving a
username returns a `Channel`, which carries neither — `participants_count` is only on
`ChannelFull`. Passing empty placeholders wrote over real values, because the upsert only
preserves on NULL.

**Invite path.** `CheckChatInviteRequest(hash)` returns one of two things:

- `ChatInviteAlready` — this account is already a member. The full chat, **with its
  `access_hash`**, is attached. Record it at `capability='MEMBER'` and queue the fetch.
- `ChatInvite` — not a member. **Telegram returns no channel id at all.** So there is nothing to
  record, and if the invite is on-niche and does not need manual approval, a `JOIN_CHANNEL` task
  is queued keyed by the bare hash.

The invite hash is marked handled **immediately** in both cases. Before that, the observation
was left unresolved, so the scheduler re-checked the same invite every tick — an infinite
`CheckChatInvite` loop, and the cause of the multi-hour flood bans in the logs.

**The loop-breaker.** After any `RESOLVE_ENTITY` completes, the dispatcher checks
`is_identifier_settled`. If the target is neither resolved nor skip-listed, it is skip-listed as
`unresolved_noop`. This invariant is enforced centrally rather than trusted to every branch,
because the bug class has bitten twice — first private invites, then bot handles, where
`@spying` alone burned 10 resolves.

### Stage 5 — Joining, for what a resolve cannot reach

`join_channel` runs `ImportChatInviteRequest(hash)` or `JoinChannelRequest(handle)`. **The join
response carries the real chat, with its id and hash** — which for an invite-hash join is the
first time the channel id is known at all, since the task's own `channel_id` was NULL. It is
recorded at `capability='MEMBER'` with `join_method`, the channel row gets its title and member
count, and a fetch is queued.

A `ChannelPrivate` during a *fetch* routes the same way: write `JOIN_REQUIRED` and queue a join
rather than retrying a read that can only keep failing. 133 channels sit in that state.

**A crawler account cannot borrow a membership.** An analyst who joined a channel in their own
Telegram app has joined it as a different account, and Telegram issues the key per account. The
console says so rather than leaving "queued" to stand as the whole answer.

### Stage 6 — Fetching, and the fourth way a hash arrives

`fetch_history` opens with:

```sql
SELECT access_hash FROM channel_access WHERE channel_id = %s AND account_id = %s
```

With a hash it builds `InputPeerChannel(channel_id, access_hash)` and makes **no resolve call
at all**. Without one it falls back to `get_entity(channel_id)`, which costs one.

**This is why a ban recorded at resolve time is never refreshed by a re-crawl.** An
`InputPeer` carries no restriction data whatsoever, so a channel banned *after* its first
resolve looked fine indefinitely. `RECHECK_STATUS` exists as a separate task type for exactly
this, and it cannot reuse `RESOLVE_ENTITY` — `create_resolve_task_if_new` deliberately refuses
any identifier that already resolves to a known channel, and that refusal is what stops the
resolve→fetch loop.

Then messages arrive through the port, 100 per round trip, and each one is:

1. counted for progress (before filtering — a count of survivors would read as a stall);
2. checked against the analyst's window (`fetch_window.accepts`);
3. stored as evidence (`upsert_message_evidence`) and as raw JSON (`record_raw_message`);
4. downloaded, if it has an attachment and the window asks for files;
5. mined for IOCs (`extract_entities`) — domains, URLs, wallets, UPI ids, phones, emails;
6. mined for successor claims (`detect_promotion_context`);
7. mined for channel references (`extract_refs`, Stage 1) — back to the top of the loop.

**The fourth hash source is a forward.** `msg.forwarded_from_channel_id` comes straight off the
message header at **zero API cost**, and `handle_forward_source` reads the source channel off
the entity Telegram already attached to the message (`message.forward.get_chat()`) rather than
calling `get_entity(src_id)` — which would spend a rate-limited resolve per channel and fails
outright for sources this account cannot address. If that object carries an `access_hash`, it
is stored and a fetch is queued directly, **skipping the resolve pipeline entirely**. 80,952
forward edges.

### The classifier, and when it must not run

`fetch_history` ends by running `extractors.analyze_channel` over the messages it just read and
writing the verdict. That is right for an ordinary pass and **wrong for a filtered one**: a
read of forty pictures would replace a verdict drawn from a whole history, so a channel would
get *safer* the more precisely somebody looked at it. `fetch_window.is_representative` is
False for a search, a media type, and the text/attachment split, and `may_rescore` additionally
refuses to score an empty read when messages are already stored — an empty list scores
"Unclassified" at 0/100 and would erase a real verdict.

`download_media` is deliberately **not** narrowing. Skipping transfers changes which bytes are
stored, never which messages are read, and the messages are the classifier's entire input.
Measured on `@mad_apes_call`, where 2,118 of 2,120 stored posts carry an attachment: 150
messages took **132s with downloads and 2.3s without — 58x**.

---

## 4. Ordering: what gets done first

`claim_next_task` is one statement with `FOR UPDATE ... SKIP LOCKED`:

```sql
ORDER BY
    t.origin DESC,                       -- who asked: ANALYST_REQUEST 30 > ADMIN_SEED 20 > DISCOVERED 10
    (CASE t.task_type
        WHEN 'FETCH_HISTORY'  THEN 100   -- the goal, and cheap
        WHEN 'RECHECK_STATUS' THEN 75    -- one call, only ever created by a person
        WHEN 'JOIN_CHANNEL'   THEN 50
        ELSE 0 END) + t.priority DESC,   -- resolves, ranked by the frontier's evidence
    t.created_at ASC
LIMIT 1
```

**Origin dominates.** Before that column existed, a seed an admin typed in entered at priority
0 and sat behind every pending task — the opposite of what pressing "add seed" implies.

**Origin decays by hop.** `inherited_origin` subtracts `ORIGIN_DECAY = 3`, so a seed's halo runs
20 → 17 → 14 → 11 → merged, about four hops; an analyst request runs 30 → 27 → … → 10, seven
hops. Full inheritance would make everything `ADMIN_SEED` within a few hops, since a seed's
reachable network in a gambling graph is effectively the whole connected component. Resetting
to `DISCOVERED` instead — what happened before this existed — crawls the seed and then abandons
it, sending its neighbours to the back of a queue thousands deep.

---

## 4a. What the crawl is doing right now, and a caveat

Read straight out of the four running workers' logs on 2026-08-31, the frontier is deep in a
**Russian-language poker** neighbourhood — `@pokerchronics`, `@gipsyteamrussia`,
`@worldpokerdealsRU`, `@straddle_poker_club`. Almost every forward is logged as
`skipped by niche filter`, so the niche gate is holding, but the channels being *fetched* got
there because a Medium or High Risk source named them.

This is worth saying out loud in a briefing rather than leaving somebody to find it: the crawl
is following gambling as a subject, and the corpus's centre of mass has drifted away from the
India-facing betting networks the project exists to map. It is a **seeding and gating**
question, not a bug — `EXPAND_MIN_RISK` is 30, so Medium Risk channels expand, and poker
channels score Medium. Raising it to 60 restricts expansion to High Risk (Gambling) only; that
is one config change and its effect is measurable before it is committed.

The corroborating number is the one already in `CLAUDE.md`: **~87% of crawl budget lands on
channels that turn out irrelevant.** Targeting is worth more than throughput here.
---

## Where to read the code

| | |
|---|---|
| `crawler/domain/ports/message_source.py` | What the crawl needs from Telegram, stated without Telegram. |
| `crawler/adapters/telegram/telethon_source.py` | The only module that knows what MTProto is. |
| `crawler/domain/extraction/extractors.py` | `extract_refs`, `extract_entities`, `analyze_channel`. |
| `crawler/domain/policy/frontier.py` | Which references are worth an API call, and in what order. |
| `crawler/domain/policy/fetch_window.py` | What one fetch is asked to read, and whether it may re-score. |
| `worker.py` | `resolve_entity`, `join_channel`, `fetch_history`, and the loop. |
| `db_pg.py` | `schedule_new_targets`, `create_resolve_task_if_new`, `claim_next_task`. |
