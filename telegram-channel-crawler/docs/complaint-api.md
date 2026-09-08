# Complaint intake API integration guide


`docs/complaint-intake-plan.md` is the design record — why each decision was made. This is the
contract. Where the two disagree, the running code is right and both should be corrected.

- **Base URL** `https://<console host>/api` — on the current deployment,
  `https://10.244.0.203/api`
- **Transport** HTTPS only. The certificate is **self-signed**, so a client must be given the
  certificate or told to trust that host explicitly. Do not disable verification globally.
- **Auth** `Authorization: Bearer tgc_...` on every request
- **Encoding** JSON in, JSON out, UTF-8. The one exception is the report, which is HTML.
- **Results are also pushed.** Each channel is POSTed to the caller's own callback as it
  finishes, one per channel, with the report as a file part. Polling is unchanged and is the
  fallback. `docs/telegram-integration.md` §1 is the callback contract, and
  `docs/complaint-webhook-plan.md` is its design record.
- **Interactive schema** `GET /api/docs` (Swagger) and `GET /api/openapi.json`.
  `GET /api/reference` adds the permission each endpoint needs. All three need a credential.

**This file is the canonical copy.** A rendered version is published for the tracking-tool team
at <https://claude.ai/code/artifact/69241ad4-b059-4eec-b488-e4b68e5add88>. It is a *rendering*,
not a second document: change this file, then re-render. Two hand-maintained copies of one
contract drift, and the drift is invisible until an integrator follows the wrong one.

---

## 1. The exchange, in one picture

```
  tracking tool                        this system
       |                                    |
       |  POST /api/complaints              |  the number, and the channels it names
       |----------------------------------->|
       |  <-- 202 Accepted                  |  per target: its state, or why it was refused
       |                                    |
       |          (crawler accounts resolve, join, read and score, at ANALYST_REQUEST)
       |                                    |
       |  <-- POST .../telegram/callback    |  pushed, one per channel, as each finishes
       |  GET /api/complaints/4417          |  still readable, and the fallback
       |----------------------------------->|
       |  <-- 200                           |
       |                                    |
       |  GET /api/complaints/4417/channels/1234567890/report
       |----------------------------------->|
       |  <-- 200 text/html                 |  or 409, with the state it is waiting on
```

**202, not 200.** "Accepted" means recorded and queued. It never means the channel has been
read. A tool that treats 202 as done and asks for a report immediately will get a 409 for
every channel.

---

## 2. Getting a credential

### 2.1 What a credential is

A **service client**: a named, non-human caller with its own bearer token.

| | |
|---|---|
| Shape | `tgc_` followed by 43 URL-safe characters — 256 bits of randomness |
| Stored as | SHA-256 of the token. **The token itself is never stored** and cannot be shown again |
| Default lifetime | **365 days**, settable from 1 to 3650 at issue time |
| Identity in the logs | `svc:<name>` — for example `svc:complaint-tracker` |
| Name rules | 1 to 40 characters, lowercase letters, digits and hyphens, starting with a letter or digit |

The `tgc_` prefix is deliberate: a token that appears in a log, a ticket or a repository is
recognisable as a credential to revoke, rather than an opaque string nobody acts on.

### 2.2 Who may issue one

Only an **admin**. The capability is `service_client_manage`, and it is admin-only. An analyst
cannot issue, list or revoke a service credential.

### 2.3 Issuing one from the console (the normal way)

1. Sign in to the console as an admin.
2. Go to **Analysts**.
3. Find the **Service credentials** panel.
4. Enter:
   - **Name** — `complaint-tracker`. Use one name per calling system, not per environment;
     if staging and production must be told apart, issue two, `complaint-tracker-staging`
     and `complaint-tracker`.
   - **Description** — who owns it and how to reach them. Up to 500 characters. This is what
     somebody reads a year from now when deciding whether the credential is still needed.
   - **Lifetime** — days. Leave at 365 unless there is a reason.
5. Press issue. **The token appears once.** Copy it straight into the tracking tool's secret
   store. Closing the panel loses it, and the only remedy is to revoke and issue another.

### 2.4 Issuing one over the API

The same operation, for an admin who already holds a session or is scripting it.

```bash
curl -sS -X POST https://10.244.0.203/api/services \
  -H "Authorization: Bearer <an admin's token>" \
  -H "Content-Type: application/json" \
  -d '{"name": "complaint-tracker",
       "description": "CDAC complaint-tracking tool. Owner: <team>, <contact>.",
       "lifetime_days": 365}'
```

```json
{ "name": "complaint-tracker",
  "token": "tgc_S3vT1qk...redacted...",
  "expires_at": "2027-09-04T12:00:00",
  "note": "This token is shown once. It is not stored and cannot be shown again." }
```

**409** if that name is already in use. Revoke the old one first, or choose another name.

### 2.5 What the credential may do

Authorisation is not a property of the token. It is a property of the **role**, and every
service credential holds the same one. There is no per-token scope and no way to widen one.

A service token may:

| Capability | Endpoints |
|---|---|
| **File a complaint** | `POST /api/complaints` |
| **Read a complaint, and report on the channels it names** | `GET /api/complaints/{n}`, `GET /api/complaints/{n}/channels/{id}/report` |
| Read the channel roster and one channel | `GET /api/channels`, `GET /api/channels/{id}` and its evidence, posts, media, network |
| Reverse lookup | `GET /api/search` and the identifier listings |
| Ask whether a channel is still up | `POST /api/channels/{id}/recheck` |

A service token may **not**:

- Queue open-ended crawl work (`crawl_request`). Filing a complaint queues a **capped** list —
  at most 50 channels, each tied to a complaint number. That is why the narrow capability
  exists and the broad one stays withheld.
- Generate an arbitrary channel report (`report_generate`). A report is the document handed to
  a recipient, and those are issued by a named person. The complaint report is the exception,
  and it is **scoped**: it works only for a channel the complaint names.
- Set a verdict, launch an investigation, add a seed, manage accounts, or change any tunable.

**The scoping is the safeguard.** `GET /api/complaints/{n}/channels/{id}/report` returns
**404** for any channel that complaint does not name, so the credential cannot be turned into a
general report-generation credential by iterating channel ids.

### 2.6 Rotating and revoking

```bash
curl -sS -X POST https://10.244.0.203/api/services/complaint-tracker/revoke \
  -H "Authorization: Bearer <an admin's token>" \
  -H "Content-Type: application/json" \
  -d '{"reason": "annual rotation"}'
```

Revocation takes effect on the **next request** — there is no cache. To rotate without an
outage, issue `complaint-tracker-2`, deploy it, confirm traffic has moved, then revoke the old
one.

`GET /api/services` lists every credential ever issued, revoked ones included, with no token
material. Issuing and revoking are both written to the audit log, with who did it and when.
**The token is deliberately absent from the audit entry** — the same rule that keeps login
codes and API hashes out of every other one.

### 2.7 Authentication failures

| Status | Body | Means |
|---|---|---|
| **401** | `{"detail": "invalid or revoked credential"}` | The header is missing, malformed, unknown, revoked, deactivated or expired |
| **403** | `{"detail": "svc:name is not permitted to <action>"}` | The credential is good; the role does not hold that capability |

**401 is one message for five causes, on purpose.** Saying which one applied would tell an
attacker whether a guessed token exists. The real reason is in the audit log on this side; ask
an admin rather than inferring it from the response.

A **403** is never transient. Do not retry it.

---

## 3. `POST /api/complaints` — file, or add to, a complaint

### Request

```json
{ "complaint_number": 4417,
  "channels": ["@mahadev_book_official",
               "https://t.me/lotus_exch",
               "https://t.me/+IuLh62A9WFJkNzJl"],
  "note": "optional free text from the filing officer" }
```

| Field | Type | Rules |
|---|---|---|
| `complaint_number` | integer | **Positive.** Your sequence, 1..N. We record the number we are handed and never mint one |
| `channels` | array of strings | 1 to **50** per request. See §3.1 for accepted forms |
| `note` | string, optional | Up to 1000 characters. Kept from the **first** filing; later ones do not overwrite it |

**Sending the same `complaint_number` again adds channels to it.** That is the normal way a
complaint grows, not an error. `submissions` counts how many times it has been filed.

### 3.1 What a channel may be

Anything that resolves. Never a display title — "MERIT POKER" names nothing we can look up.

| Form | Example |
|---|---|
| Username | `@mahadev_book_official` or `mahadev_book_official` |
| Public link | `https://t.me/mahadev_book_official`, `telegram.me/...`, `telegram.dog/...` |
| Join link | `https://t.me/+IuLh62A9WFJkNzJl` or `t.me/joinchat/IuLh62A9WFJkNzJl` |
| In-app link | `https://t.me/c/2138301371/45` — the form Telegram's own "copy link" gives for a private channel |
| Bare channel id | `2138301371`, or `-1002138301371` in the bot-API form. Both land on the same channel |

An invite hash is **case-sensitive** and is not folded. A username is lowercased, because
Telegram treats usernames case-insensitively.

### Response — `202 Accepted`

```json
{ "complaint_number": 4417,
  "received_at": "2026-09-04T11:02:31",
  "submissions": 2,
  "counts": { "accepted": 2, "already_present": 1, "rejected": 0 },
  "targets": [
    { "raw": "@mahadev_book_official", "kind": "PUBLIC_USERNAME",
      "identifier": "mahadev_book_official", "channel_id": null,
      "state": "queued", "queued": true, "reason": null },
    { "raw": "https://t.me/+IuLh62A9WFJkNzJl", "kind": "PRIVATE_INVITE",
      "identifier": "IuLh62A9WFJkNzJl", "channel_id": null,
      "state": "queued", "queued": true, "reason": null },
    { "raw": "MERIT POKER", "kind": null, "identifier": null, "channel_id": null,
      "state": "rejected", "queued": false,
      "reason": "Could not parse 'MERIT POKER' — use @username, a username, or a t.me link." }
  ] }
```

| `counts` key | Means |
|---|---|
| `accepted` | Queued by this request |
| `already_present` | Named before, and already worked or being worked. **Not** queued again |
| `rejected` | We could not read the identifier. Nothing was queued. See `reason` |

**A channel we cannot parse is one `rejected` row, never a 400.** Rejecting the whole filing
because one line was malformed would lose the nine that were right. The filing officer's fix is
in `reason`, per target.

**`raw` is echoed back exactly as sent.** If we normalised an identifier wrongly, the original
text is the only way to see it, and your tool will quote its own string back at us.

**A target already present is not re-queued — except one at `failed`, which is.** That is the
only way a permanently failed resolve gets another attempt, so re-filing a complaint is the
documented remedy for a `failed` row.

### Errors

| Status | Body | Cause |
|---|---|---|
| **400** | `{"detail": "<sentence>"}` | A rule was broken: number not a positive integer, no channels, more than 50, note too long. **Nothing is recorded** — the complaint does not exist afterwards |
| **422** | FastAPI validation detail | The JSON is the wrong shape: a missing field, or `complaint_number` not a number at all |
| **401 / 403** | see §2.7 | |

The 400 body is a full sentence naming the limit and why it exists. Show it to the filing
officer; it is written for them.

---

## 4. `GET /api/complaints/{complaint_number}` — what a caller reads

### Response — `200 OK`

```json
{ "complaint_number": 4417,
  "filed_by": "svc:complaint-tracker",
  "received_at": "2026-09-04T11:02:31",
  "last_added_at": "2026-09-04T15:40:09",
  "submissions": 2,
  "note": "…",
  "counts": { "ready": 2, "crawling": 1, "queued": 1, "rejected": 1 },
  "targets": [
    { "raw": "@mahadev_book_official",
      "kind": "PUBLIC_USERNAME", "identifier": "mahadev_book_official",
      "channel_id": 1234567890,
      "state": "ready", "report_available": true, "needs_review": false,
      "rejected_reason": null,
      "title": "MAHADEV BOOK OFFICIAL", "username": "mahadev_book_official",
      "risk_score": 85, "classifier_result": "High Risk (Gambling)",
      "restricted": true,
      "restriction_reason": "all/law: This channel can’t be displayed because it violated local laws (India).",
      "status_state": "banned", "status_checked_at": "2026-09-02T09:14:00",
      "messages": 1204, "member_count": 41230,
      "last_crawled": "2026-09-04T14:55:02", "added_at": "2026-09-04T11:02:31" }
  ] }
```

`counts` holds only the states actually present, so your tool can decide whether to poll again
without walking `targets`.

**404** `{"detail": "no such complaint"}` — that number was never filed, or the filing was
refused with a 400.

### 4.1 The states

| `state` | Means | Your move |
|---|---|---|
| `rejected` | We could not read the identifier. Nothing queued | Fix the text and file it again. `rejected_reason` says what was wrong |
| `queued` | Accepted, waiting for a crawler | Keep polling |
| `resolving` | A crawler is identifying it right now | Keep polling |
| `crawling` | It resolved to a channel; the history has not been read yet | Keep polling |
| `ready` | A crawl of it completed. **A report can be issued** | Fetch the report |
| `not_a_channel` | It resolved to a user or a bot, or the handle does not exist | Terminal. Tell the filing officer |
| `unreachable` | Private, and no crawler account can read it — or the invite needs an admin's approval | Terminal until somebody joins. See `needs_review` |
| `failed` | The resolve was attempted and did not succeed | **Re-file the complaint** to try again |

`queued` and `resolving` are split deliberately: a complaint sitting at `queued` for a day is a
budget problem, and one at `resolving` is not.

**`ready` means "a crawl completed", not "we found messages".** A restricted channel serves an
empty history and is still a real finding — the report says it was taken down, which is often
exactly what the complaint asked. `messages` is beside the state so you can tell the two apart.

### 4.2 Reading the channel fields

`title`, `username`, `risk_score`, `classifier_result`, `restricted`, `restriction_reason`,
`status_state`, `messages`, `member_count` and `last_crawled` are `null` until the target
resolves to a channel.

**`risk_score` and `classifier_result` are the effective verdict**, which is the analyst's
where one exists and the classifier's otherwise. They are 0 and unassessed on a restricted
channel, because a channel that returns no messages gives nothing to score. A ban is not
scored as risk: it is a separate fact, in `restricted`.

**`status_state` is `"live"`, `"banned"` or `null`, and `null` is not "fine".** It means
nobody has run a liveness check on that channel. Roughly 5,300 of 5,700 channels are in that
state. Never render a missing value as up; the report says "not checked" for exactly this
reason.

`restriction_reason` is Telegram's own text, unedited — `all/law: …(India)`, `all/terms: …`,
`ios/appleterms: …`. The prefix before the colon is the category, and they are different
claims: local law is evidence of illegality, and an Apple storefront declining to display
something is not.

### 4.3 `needs_review`

`true` on an `unreachable` target the crawl set aside on its own judgement. Two things produce
it, and they are not the same: a channel that approves joins by hand, or a channel the
crawler's name filter judged out of scope.

**The second is a complaint quietly dropped**, so it is flagged rather than reported as a
settled fact. Surface it to an analyst; do not treat it as a final answer.

### 4.4 Polling

Nothing here pushes. There is no webhook and this machine makes no outbound connections.

- Poll a complaint **every 5 minutes** while any target is `queued`, `resolving` or `crawling`.
- Stop when every target is `ready` or terminal.
- Back off to hourly after 24 hours: throughput is capped at roughly **110 resolves per hour
  across the whole crawl**, so a large complaint genuinely takes hours.
- The endpoint is a plain read. Polling it does not cost crawl budget.

**How long to expect.** A public username usually resolves within minutes and is read within
the hour. A join link is slower and less certain: checking an invite is the most rate-limited
call Telegram offers, capped at five an hour across the whole system, and it can end at
`unreachable`.

---

## 5. `GET /api/complaints/{n}/channels/{channel_id}/report`

The channel report as **HTML**, served **inline** with no `Content-Disposition`, so it renders
in a browser tab rather than downloading.

Fetch it from your backend with your token, then serve or embed it for your own analysts. It is
one self-contained document — no external stylesheet, no webfont, no script, images inlined —
so it renders correctly from any origin and needs nothing from this host.

`channel_id` is the one from the status response. Never a username.

```bash
curl -sS https://10.244.0.203/api/complaints/4417/channels/1234567890/report \
  -H "Authorization: Bearer $TOKEN" -o report.html
```

| Status | Body | Means |
|---|---|---|
| **200** | `text/html; charset=utf-8` | The report |
| **404** | `{"detail": "complaint 4417 does not name channel 999"}` | Not named in that complaint. **This is the permission check**, not a lookup failure |
| **409** | `{"detail": {"state": "crawling", "message": "…"}}` | Named, but not read yet. Poll §4 until `report_available` is true |

**Check `report_available` before asking.** It is the same rule this endpoint applies, so
honouring it means never seeing a 409.

**There is never an empty report.** A document with every section empty cannot be told apart
from a channel that was investigated and found clean, and these documents get handed on.

The report states, in a fixed order that never changes between documents: identity and whether
the channel is still up, the assessment and who set it, the websites and identifiers found, the
attachments, the reference network, and a sample of messages. An empty section says it is
empty rather than disappearing — a missing section and an empty one mean different things.

The footer carries a document id, when it was generated, the format version, and
**`issued for complaint 4417`**. That last line is the record of why the document exists; it is
absent from a report an analyst generated here.

---

## 6. Timestamps

Every timestamp in a JSON body is ISO 8601 **with no timezone offset**, and is
**Asia/Kolkata (IST) local time** — `"2026-09-04T11:02:31"`.

Do not parse these as UTC. If your tool stores UTC, add the offset explicitly on the way in.

The one exception is inside the report HTML, where the generation time is UTC and says so.

---

## 7. Rate limits

There is no rate limit on filing, reading a complaint, or fetching a report. The protection is
the **50 channels per request** cap.

`POST /api/channels/{id}/recheck` — the only other write a service token may make — is limited
to **20 per hour per credential**, and answers **429** with `Retry-After` beyond that. It
spends the same crawler budget the analysts do.

---

## 8. A worked integration

```bash
BASE=https://10.244.0.203/api
TOKEN=tgc_...

# 1. File it.
curl -sS -X POST $BASE/complaints \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"complaint_number": 4417,
       "channels": ["@mahadev_book_official", "https://t.me/+IuLh62A9WFJkNzJl"],
       "note": "Filed by Cyber Cell, Hyderabad."}'
# -> 202, both targets "queued"

# 2. Poll until nothing is moving.
curl -sS $BASE/complaints/4417 -H "Authorization: Bearer $TOKEN"

# 3. For every target with report_available true, pull the report.
curl -sS $BASE/complaints/4417/channels/1234567890/report \
  -H "Authorization: Bearer $TOKEN" -o 4417-1234567890.html
```

### What your tool should store

- The complaint number, which is yours already.
- Per target: the `raw` you sent, and the `channel_id` once it appears. **The channel id is the
  key for the report**; a username can change and an invite hash is single-use.
- The last `state` seen, so a change is something you can show.

### What your tool should not assume

- That `channel_id` is known at filing time. It is `null` until the resolve lands, except for a
  bare id or an in-app link, where the number **is** the channel.
- That a target reaching `ready` is final. A later crawl can add to it. `last_crawled` moves.
- That absence of a report means the channel is clean. It means nobody has read it yet, which
  is a different claim entirely.

---

## 9. Contacts and change policy

New fields may be **added** to any response. Nothing existing is renamed or removed without
notice — treat unknown fields as ignorable rather than as an error.

The route table is pinned by a test that must be edited by hand, so an endpoint cannot appear
or vanish without somebody deciding it should.

Report a problem with a complaint number and the exact `raw` text sent. Both are stored on our
side and are what the audit log is searched by.
