# Telegram channel service — integration guide for the complaint-tracking tool

**Self-contained.** Everything needed to integrate the Telegram half is here. You do not need
any other document from us.

This covers **Telegram channels only**. It is one of the services your tool dispatches to, and
it does not know about your web scraper or your web investigator.

- **Base URL** `https://10.244.0.203/api`
- **Auth** `Authorization: Bearer tgc_...` on every request
- **Certificate** self-signed. Your client must be given the certificate or told to trust that
  host. Do not disable verification globally.
- **Encoding** JSON in, JSON out. The report is a document, not JSON.
- **Callback** we POST each finished channel to
  `http://10.244.0.148:8000/api/v1/ingestion/telegram/callback`, multipart, with the report as
  a file part.

---

## 1. Read this first: we call you back, and we also still answer polling

Each channel is pushed to your callback **as it finishes**, one callback per channel. You do not
have to poll. `GET /api/complaints/{n}` stays exactly as it was, and is the fallback: if your
service is down while we are delivering, we retry for about five hours and then stop, and the
result is still readable by asking for it.

**What we send**, to `POST /api/v1/ingestion/telegram/callback`, as `multipart/form-data`:

| field | | |
|---|---|---|
| `complaint_number` | always | the integer you filed |
| `channel` | always | **exactly the string you filed**, not our normalised form |
| `status` | always | `completed` or `failed` |
| `file` | `completed` only | the report, as a file part: `text/html`, named `complaint-<n>-channel-<id>.html` |
| `error` | `failed` only | one sentence, written for a person |
| `job_id` | when you filed one | echoed back untouched |

Those field names were settled against your running service on 2026-09-08: a callback carrying
only `complaint_number` is refused with *"must include complaint_number and the channel URL we
submitted"*, and adding `channel` gets past validation to the complaint lookup.

**The report travels as a file part rather than a JSON string** so that the day you want PDF or
Word instead, only the part's filename and content type change. Nothing about the request shape
moves, and nothing at your end has to.

### 1.1 What we need from you

- **A 2xx means you have it.** We record the delivery and never send that channel again. Any
  other answer is a failure on our side and is retried.
- **Retries**: 1, 5, 15, 60 and 240 minutes, six attempts, then we stop and the delivery is
  shown in our console as given up on, with your status code and your error text. A person here
  can send it again from that screen.
- **A 4xx other than 429 is never retried.** Your validator refusing a body will refuse it
  identically for ever; retrying only delays somebody looking at it. So if you reject something
  you did want, tell us rather than waiting for it to arrive.
- **One callback per channel per complaint.** A second crawl of the same channel does not
  produce a second callback. If you re-dispatch, file it again with a new `job_id`.

### 1.2 Your callback is unauthenticated, and that is your decision

Every other endpoint on your service requires a bearer token. This one requires nothing, so
anyone who can reach your box can post a report against any complaint number they can guess, and
neither of us can tell that delivery from ours. We are the wrong side of that to fix.

We already send `Authorization: Bearer` whenever a token is configured here. Give us one and
enforce it, and this closes with a line in our `.env` and no code change on either side.

---

## 2. What this service does with a channel

You give us a channel. We work it through a queue and end in one of a few states.

```
  your target                       this service
       |                                  |
       |  POST /api/complaints            |  the complaint number, and the channels
       |--------------------------------->|
       |  <-- 202 Accepted                |  per channel: queued, already known, or refused
       |                                  |
       |     a crawler account resolves the handle or invite,
       |     joins if it must, reads the history, extracts
       |     identifiers, and scores the channel
       |                                  |
       |  <-- POST /ingestion/telegram/   |  one callback PER CHANNEL, as each finishes,
       |      callback                    |  carrying the report as a file part
       |                                  |
       |  GET /api/complaints/{n}         |  still available, and still the fallback
       |--------------------------------->|
       |  <-- 200                         |
```

**202 means recorded and queued. It never means the channel has been read.** A public handle is
usually readable within the hour. A private join link is slower and may never become readable:
checking an invite is the most rate-limited call Telegram offers, capped at five an hour across
this whole system.

---

## 3. What you store, and what you send us

### 3.1 What you store

| yours | ours |
|---|---|
| your complaint id | `complaint_number` -- a positive integer, see 3.2 |
| your `job_id` | send it per channel; we echo it back on the callback |
| your target row | matched by the **raw text you filed**, which is what the callback carries |
| `channel_id` | ours, appears once we resolve the target. Null until then |

**Match a callback on `complaint_number` + the channel string you filed.** That pair is what we
send, and it is a pair you already hold at dispatch time, so nothing has to be minted or looked
up.

### 3.2 The complaint number

We key on a **positive integer** you own. If your complaint id is a UUID, keep an integer
sequence beside it and send that; store the mapping on your side. We record the number we are
handed and never mint one.

One integer per complaint, not per job. Filing the same number again **adds** channels to it,
which is how a complaint grows.

### 3.3 Dispatch -- one call for the whole Telegram batch

```python
import os
import requests

CRAWLER = "https://10.244.0.203/api"

# One session, so the token and the certificate are configured once. Our certificate is
# self-signed: point `verify` at it rather than turning verification off.
crawler = requests.Session()
crawler.headers["Authorization"] = f"Bearer {os.environ['TELEGRAM_SERVICE_TOKEN']}"
crawler.verify = "/etc/ssl/certs/crawler-console.pem"


def dispatch_telegram_batch(complaint_number: int, targets: list[dict], note: str = ""):
    """`targets` is [{"job_id": ..., "raw": "@channel_or_link"}, ...], at most 50.

    `fail_now` and `mark_dispatched` are yours -- they write your own job rows.
    """
    r = crawler.post(f"{CRAWLER}/complaints", timeout=30,
                     json={"complaint_number": complaint_number,
                           "channels": [{"target": t["raw"], "job_id": t["job_id"]}
                                        for t in targets],
                           "note": note})
    r.raise_for_status()          # 202 on success
    body = r.json()

    for row in body["targets"]:
        if row["state"] == "rejected":
            # We could not read the identifier. Nothing was queued, and nothing ever will be,
            # so no callback is coming for this one. Fail it now, with our reason -- it is
            # written for the filing officer.
            fail_now(row["raw"], row["reason"])
        else:
            mark_dispatched(row["raw"], complaint_number)
    return body
```

A plain string is still accepted in `channels`: `["@mahadev_book_official"]` files the channel
with no job id, is crawled identically, and its callback simply carries no `job_id`.

**A channel we cannot parse is one `rejected` row, never a failed request.** Refusing the whole
filing because one line was malformed would lose the nine that were right.

### 3.4 Polling, if you want it

You do not need to poll. If you keep it as a safety net, `GET /api/complaints/{n}` is unchanged
and costs us nothing -- it is a plain database read and spends no Telegram budget. Every five
minutes while anything is unfinished is plenty: throughput here is capped at roughly **110
resolves an hour across the whole crawl**, so a large complaint genuinely takes hours.

Section 4 is the table your poller would need. It is the same mapping we apply before calling
you, so a polled answer and a callback can never disagree.

---

## 4. Our states, and what each means for your job

Your model is binary — completed or failed. Ours has eight states, and three of them are "still
working". This table is the whole translation.

| our `state` | means | what we send you |
|---|---|---|
| `queued` | Accepted, waiting for a crawler | **nothing yet** |
| `resolving` | A crawler is identifying it right now | **nothing yet** |
| `crawling` | It resolved to a channel; the history is not read yet | **nothing yet** |
| `ready` | A crawl completed. A report can be issued | `completed`, with the document |
| `rejected` | We could not read the identifier. Nothing was queued | `failed`, with `rejected_reason` |
| `not_a_channel` | It resolved to a user or a bot, or the handle does not exist | `failed` |
| `unreachable` | Private, and no crawler account can read it, or the invite needs an admin's approval | `failed`, but see 4.2 |
| `failed` | The resolve was attempted and did not succeed | `failed`, and **retryable**, see 4.3 |

`queued` and `resolving` are separate on purpose. A target sitting at `queued` for a day is a
budget problem on our side; one at `resolving` is not.

### 4.1 `ready` means a crawl completed, not that we found messages

A channel that Telegram has already taken down serves an **empty history** and is still a real
finding — the report says it was restricted, which is often exactly what the complaint asked.
`messages` sits beside the state so you can tell the two apart. Do not treat a low message count
as a failure.

### 4.2 `needs_review` — do not deliver this one as a plain failure

`needs_review: true` appears on an `unreachable` target that our crawl set aside on **its own
judgement**. Two different things produce it: a channel that approves join requests by hand, or
a channel our name filter judged out of scope.

**The second is a complaint quietly dropped by a machine.** Deliver it to a person, not to a
closed job. If your model has no third outcome, fail it and put the words in `error`:

```
"unreachable: set aside by the crawler's own filter. Needs a human decision."
```

### 4.3 Retrying a `failed` target

There is no retry endpoint. **Re-file the complaint** — post the same `complaint_number` with the
same channel. A target at `failed` is the one case we queue again; every other state is left
alone, because a resolve spent confirming what is already known comes out of the budget that
caps the whole crawl.

Your own `POST /external-jobs/{id}/retry` should call `dispatch_telegram_batch` again with just
that target.

---

## 5. Endpoints

### 5.1 File, or add to, a complaint

`POST /api/complaints` → **202 Accepted**

```json
{ "complaint_number": 4417,
  "channels": [
    { "target": "@mahadev_book_official", "job_id": "tg-8f73c2a1" },
    "https://t.me/+IuLh62A9WFJkNzJl"
  ],
  "note": "optional, from the filing officer" }
```

**Both forms are accepted and they mix in one list.** A plain string is a whole filing; the
object adds your `job_id`, which we echo back on that channel's callback. Neither changes how
the channel is crawled.

| Field | Rules |
|---|---|
| `complaint_number` | Positive integer. Yours |
| `channels` | 1 to **50** per request. A string, or `{"target": ..., "job_id": ...}` |
| `note` | Up to 1000 characters. Kept from the first filing; later ones do not overwrite it |

```json
{ "complaint_number": 4417,
  "received_at": "2026-09-04T11:02:31",
  "submissions": 2,
  "counts": { "accepted": 1, "already_present": 1, "rejected": 0 },
  "targets": [
    { "raw": "@mahadev_book_official", "kind": "PUBLIC_USERNAME",
      "identifier": "mahadev_book_official", "channel_id": null,
      "state": "queued", "queued": true, "reason": null,
      "job_id": "tg-8f73c2a1" }
  ] }
```

`accepted` was queued by this request. `already_present` was named before and is **not** queued
again. `rejected` could not be read; `reason` says why.

**`raw` is echoed back exactly as you sent it.** If we normalised an identifier wrongly, your
original string is the only way to see it.

### 5.2 Read a complaint

`GET /api/complaints/{complaint_number}` → **200**, or **404** if that number was never filed.

Unchanged, and no longer something you have to run on a timer: it is the fallback for a
callback that never landed, and the answer to "what is happening with 4417" when somebody asks.

```json
{ "complaint_number": 4417,
  "filed_by": "svc:complaint-tracker",
  "received_at": "2026-09-04T11:02:31",
  "submissions": 2,
  "counts": { "ready": 1, "crawling": 1 },
  "targets": [
    { "raw": "@mahadev_book_official",
      "kind": "PUBLIC_USERNAME", "identifier": "mahadev_book_official",
      "channel_id": 1234567890,
      "state": "ready", "report_available": true, "needs_review": false,
      "rejected_reason": null,
      "title": "MAHADEV BOOK OFFICIAL", "username": "mahadev_book_official",
      "risk_score": 85, "classifier_result": "High Risk (Gambling)",
      "restricted": true,
      "restriction_reason": "all/law: This channel can't be displayed because it violated local laws (India).",
      "status_state": "banned", "status_checked_at": "2026-09-02T09:14:00",
      "messages": 1204, "member_count": 41230,
      "last_crawled": "2026-09-04T14:55:02", "added_at": "2026-09-04T11:02:31" } ] }
```

`counts` holds only the states actually present, so you can decide whether to poll again without
walking `targets`.

### 5.3 The report

`GET /api/complaints/{n}/channels/{channel_id}/report`

| Status | Means |
|---|---|
| **200** | `text/html; charset=utf-8`. The report |
| **404** | That complaint does not name that channel. **This is the permission check**, not a lookup failure |
| **409** | Named, but not read yet. Body carries the state |

**Check `report_available` before asking.** It is the same rule this endpoint applies, so
honouring it means never seeing a 409.

The document is **HTML, self-contained** — no external stylesheet, no webfont, no script, images
inlined — so it renders from any origin and needs nothing from this host. It is served **inline**,
with no `Content-Disposition`, because it is meant to open in a tab.

**There is never an empty report.** A document with every section empty cannot be told apart from
a channel investigated and found clean, and these get handed on.

Fixed order, never varying between documents: identity and whether the channel is still up; the
assessment and who set it; websites and identifiers; attachments; the reference network; a sample
of messages. An empty section says it is empty rather than disappearing. The footer carries a
document id, the generation time, the format version, and `issued for complaint 4417`.

**`?format=docx` is available.** The same report as a Word document, rendered from the same
HTML, served as an attachment. `?format=html` is the default and is what the callback attaches
today. If you would rather receive Word, say so: it is the file part's filename and content
type and nothing else changes.

---

## 6. What a channel may be

Anything that resolves. **Never a display title** — "MERIT POKER" names nothing we can look up.

| Form | Example |
|---|---|
| Username | `@mahadev_book_official` or `mahadev_book_official` |
| Public link | `https://t.me/mahadev_book_official`, `telegram.me/...`, `telegram.dog/...` |
| Join link | `https://t.me/+IuLh62A9WFJkNzJl` or `t.me/joinchat/IuLh62A9WFJkNzJl` |
| In-app link | `https://t.me/c/2138301371/45` — what Telegram's "copy link" gives for a private channel |
| Bare channel id | `2138301371`, or `-1002138301371` in the bot-API form. Both land on the same channel |

An invite hash is **case-sensitive** and is not folded. A username is lowercased, because
Telegram treats usernames case-insensitively.

If your Work Item holds a display name rather than a link, it will come back `rejected`. Capture
a handle or a link at intake.

---

## 7. Reading the fields

Everything about the channel is `null` until the target resolves.

| Field | How to read it |
|---|---|
| `channel_id` | The key for the report. `null` until the resolve lands, except for a bare id or an in-app link, where the number **is** the channel |
| `risk_score`, `classifier_result` | The **effective** verdict: an analyst's where one exists, the classifier's otherwise. Both are 0 and unassessed on a restricted channel, which returns no messages to score |
| `restricted`, `restriction_reason` | Telegram's own text, unedited. The prefix before the colon is the category, and they are different claims: `all/law: ...(India)` is evidence of illegality; `ios/appleterms: ...` is a storefront declining to display something |
| `status_state` | `"live"`, `"banned"` or `null`. **`null` is not "fine"** — it means nobody ran a liveness check, which is true of about 5,300 of 5,700 channels. Never render a missing value as up |
| `messages` | How many posts we hold. Low is not failure; see 4.1 |

**Timestamps are ISO 8601 with no offset, in Asia/Kolkata (IST) local time** —
`"2026-09-04T11:02:31"`. Do not parse them as UTC. The one exception is inside the report HTML,
where the generation time is UTC and says so.

---

## 8. Errors

| Status | Cause | What to do |
|---|---|---|
| **400** | A rule was broken: the number is not a positive integer, no channels, more than 50, or the note is too long. **Nothing is recorded** | The body is a full sentence naming the limit. Show it to the filing officer |
| **422** | The JSON is the wrong shape | Fix the client |
| **401** | Credential missing, malformed, unknown, revoked, deactivated or expired | Ask us. One message covers five causes on purpose; do not guess which |
| **403** | Valid credential, capability not held | Never transient. Do not retry |
| **404** | Unknown complaint, or a channel that complaint does not name | See 5.2 and 5.3 |
| **409** | The channel is not read yet | Keep polling |

No rate limit on filing, polling or fetching a report. The protection is the 50-channels-per-request cap.

---

## 9. Your credential

An admin here issues it. You will be handed one string.

| | |
|---|---|
| Shape | `tgc_` then 43 URL-safe characters |
| Stored here as | SHA-256 only. **The token is never stored** and cannot be shown to you again |
| Default lifetime | 365 days |
| You appear in our logs as | `svc:complaint-tracker` |

**Put it in your secret store, not in your repository or your config file in git.** The `tgc_`
prefix exists so that a token appearing in a log or a ticket is recognisable as a credential to
revoke.

Revocation takes effect on the next request. To rotate without an outage, ask for a second
credential, deploy it, confirm your traffic has moved, then ask for the first to be revoked.

**What this credential may do:** file a complaint, read a complaint, and pull a report **for a
channel that complaint names**. It may not queue open-ended crawl work, generate a report for
any other channel, or write anything to the crawl. A report request for a channel outside the
complaint answers 404, so the credential cannot become a general report credential by iterating
channel ids.

---

## 10. Open items

Things that need a decision, not implementation guesses.

1. **Authentication on your callback.** It currently enforces nothing, and a POST to it writes
   evidence into a complaint file. Issue us a token and enforce it. See 1.2.
2. **HTML or Word on the callback?** We attach HTML today. Word is one line here. See 5.3.
3. **Complaint numbers.** Confirm you can supply a positive integer per complaint and keep the
   mapping to your own id.
4. **`needs_review`.** Decide where a machine-set-aside target goes in your tool. It should not
   be a silently closed job. See 4.2.
5. **The certificate.** Tell us where to send it, or which trust store to add it to.

---

## 11. Reporting a problem

Send the **complaint number** and the exact `raw` text you submitted. Both are stored here, and
they are what our audit log is searched by. A `channel_id` helps if you have one.

Interactive schema at `/api/docs` and `/api/openapi.json`; `/api/reference` adds the permission
each endpoint needs. All three need your credential.
