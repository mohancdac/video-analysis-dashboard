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

---

## 1. Read this first: we do not call you back

Your other services push. **This one does not.** There is no callback, no webhook, and this
machine makes no outbound network connections at all — deliberately, because it runs crawler
accounts against the channels it is investigating and must not be reachable outward from them.

Your `POST /ingestion/telegram/callback` endpoint is therefore never called by us.

**This does not mean changing your application.** Section 3 is a small adapter that runs beside
your tool, polls us, and posts into your own callback on localhost. Your dispatcher, your
`ExternalProcessingJob` rows, your storage and your download endpoint all stay exactly as they
are. The adapter is the only new piece, it is about sixty lines, and it is in this document.

Two things you get for free by doing it that way:

- Your callback endpoint stops being reachable from the network. Today it is protected only by
  knowledge of `(service, job_id, target_id)`, which is not a secret if a target id ever appears
  in your own UI or API — and a POST to it writes evidence into a complaint file.
- No new credential has to be minted, held or rotated on either box. You already hold ours.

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
       |  GET /api/complaints/{n}         |  polled; per-channel state
       |--------------------------------->|
       |  <-- 200                         |
       |                                  |
       |  GET .../channels/{id}/report    |  once that channel is ready
       |--------------------------------->|
       |  <-- 200, the report             |
```

**202 means recorded and queued. It never means the channel has been read.** A public handle is
usually readable within the hour. A private join link is slower and may never become readable:
checking an invite is the most rate-limited call Telegram offers, capped at five an hour across
this whole system.

---

## 3. The adapter

One worker, beside your app. It owns the mapping between your job model and ours.

### 3.1 What you store

When your dispatcher creates the Telegram batch, it already has a `job_id` and a `target_id`
per target. Add two columns, or a small side table:

| yours | ours |
|---|---|
| `job_id` | `complaint_number` — see 3.2 |
| `target_id` | `channel_id`, once we resolve it. Null until then |
| the target's raw text | `raw`, echoed back by us exactly as you sent it |

**`channel_id` is the key for the report.** Not the username: a channel renames, and an invite
hash is single-use.

### 3.2 The complaint number

We key on a **positive integer** you own. If your complaint id is a UUID, keep an integer
sequence beside it and send that; store the mapping on your side. We record the number we are
handed and never mint one.

One integer per complaint, not per job. Filing the same number again **adds** channels to it,
which is how a complaint grows.

### 3.3 Dispatch — one call for the whole Telegram batch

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
    """`targets` is [{"target_id": ..., "raw": "@channel_or_link"}, ...], at most 50.

    `fail_now` and `mark_dispatched` are yours -- they write your ExternalProcessingJob rows.
    """
    r = crawler.post(f"{CRAWLER}/complaints", timeout=30,
                     json={"complaint_number": complaint_number,
                           "channels": [t["raw"] for t in targets],
                           "note": note})
    r.raise_for_status()          # 202 on success
    body = r.json()

    by_raw = {t["raw"]: t["target_id"] for t in targets}
    for row in body["targets"]:
        target_id = by_raw[row["raw"]]
        if row["state"] == "rejected":
            # We could not read the identifier. Nothing was queued, and nothing ever will be.
            # Fail the job now with our reason -- it is written for the filing officer.
            fail_now(target_id, row["reason"])
        else:
            mark_dispatched(target_id, complaint_number)
    return body
```

**A channel we cannot parse is one `rejected` row, never a failed request.** Refusing the whole
filing because one line was malformed would lose the nine that were right.

### 3.4 Poll, and post into your own callback

```python
CALLBACK = "http://127.0.0.1:8000/ingestion/telegram/callback"

#: Our state -> what your callback should be told. None means "not finished, do not call back".
YOUR_STATUS = {
    "queued":       None,
    "resolving":    None,
    "crawling":     None,
    "ready":        "completed",
    "rejected":     "failed",
    "not_a_channel": "failed",
    "unreachable":  "failed",
    "failed":       "failed",
}

def poll_and_deliver(complaint_number: int):
    """`job_for` is yours: the ExternalProcessingJob for this complaint and raw target."""
    r = crawler.get(f"{CRAWLER}/complaints/{complaint_number}", timeout=30)
    if r.status_code == 404:
        return
    r.raise_for_status()

    for row in r.json()["targets"]:
        job = job_for(complaint_number, row["raw"])
        if job is None or job.is_finished:
            continue                       # already delivered; never deliver twice

        outcome = YOUR_STATUS[row["state"]]
        if outcome is None:
            continue                       # still moving

        if outcome == "failed":
            post_callback(job, status="failed",
                          error=row.get("rejected_reason") or f"channel is {row['state']}")
            continue

        doc = crawler.get(
            f"{CRAWLER}/complaints/{complaint_number}"
            f"/channels/{row['channel_id']}/report", timeout=120)
        if doc.status_code == 409:
            continue                       # not ready after all; try next tick
        doc.raise_for_status()
        post_callback(job, status="completed", file_bytes=doc.content)


def post_callback(job, *, status, file_bytes=None, error=None):
    files = {"file": (f"{job.target_id}.html", file_bytes,
                      "text/html")} if file_bytes else None
    requests.post(CALLBACK, timeout=60,
                  data={"job_id": job.job_id, "complaint_id": job.complaint_id,
                        "target_id": job.target_id, "status": status,
                        "url": job.raw, "error": error or ""},
                  files=files)
```

### 3.5 How often to poll

- Every **5 minutes** while any target is `queued`, `resolving` or `crawling`.
- Stop when every target has been delivered.
- Back off to hourly after 24 hours. Throughput here is capped at roughly **110 resolves an
  hour across the whole crawl**, so a large complaint genuinely takes hours.
- Polling costs us nothing. It is a plain database read and spends no Telegram budget.

---

## 4. Our states, and what each means for your job

Your model is binary — completed or failed. Ours has eight states, and three of them are "still
working". This table is the whole translation.

| our `state` | means | your job |
|---|---|---|
| `queued` | Accepted, waiting for a crawler | **do not call back** |
| `resolving` | A crawler is identifying it right now | **do not call back** |
| `crawling` | It resolved to a channel; the history is not read yet | **do not call back** |
| `ready` | A crawl completed. A report can be issued | `completed`, with the document |
| `rejected` | We could not read the identifier. Nothing was queued | `failed`, with `rejected_reason` |
| `not_a_channel` | It resolved to a user or a bot, or the handle does not exist | `failed` |
| `unreachable` | Private, and no crawler account can read it, or the invite needs an admin's approval | `failed`, but see 4.2 |
| `failed` | The resolve was attempted and did not succeed | `failed`, and **retryable** — see 4.3 |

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
  "channels": ["@mahadev_book_official", "https://t.me/+IuLh62A9WFJkNzJl"],
  "note": "optional, from the filing officer" }
```

| Field | Rules |
|---|---|
| `complaint_number` | Positive integer. Yours |
| `channels` | 1 to **50** per request |
| `note` | Up to 1000 characters. Kept from the first filing; later ones do not overwrite it |

```json
{ "complaint_number": 4417,
  "received_at": "2026-09-04T11:02:31",
  "submissions": 2,
  "counts": { "accepted": 1, "already_present": 1, "rejected": 0 },
  "targets": [
    { "raw": "@mahadev_book_official", "kind": "PUBLIC_USERNAME",
      "identifier": "mahadev_book_official", "channel_id": null,
      "state": "queued", "queued": true, "reason": null }
  ] }
```

`accepted` was queued by this request. `already_present` was named before and is **not** queued
again. `rejected` could not be read; `reason` says why.

**`raw` is echoed back exactly as you sent it.** If we normalised an identifier wrongly, your
original string is the only way to see it.

### 5.2 Poll a complaint

`GET /api/complaints/{complaint_number}` → **200**, or **404** if that number was never filed.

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

> **Open item.** Your storage and download path are built for DOCX. We render the identical
> report as a Word document from the same source, and adding `?format=docx` here is small. It is
> **not built yet** — say if you need it and it will be, rather than you converting HTML.
> Until then, serve what you store: your download endpoint currently labels every stored file as
> a Word document regardless of what arrived.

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

1. **DOCX.** Do you need `?format=docx` on the report, or will you store HTML? See 5.3.
2. **Complaint numbers.** Confirm you can supply a positive integer per complaint and keep the
   mapping to your own id.
3. **`needs_review`.** Decide where a machine-set-aside target goes in your tool. It should not
   be a silently closed job. See 4.2.
4. **The certificate.** Tell us where to send it, or which trust store to add it to.

---

## 11. Reporting a problem

Send the **complaint number** and the exact `raw` text you submitted. Both are stored here, and
they are what our audit log is searched by. A `channel_id` helps if you have one.

Interactive schema at `/api/docs` and `/api/openapi.json`; `/api/reference` adds the permission
each endpoint needs. All three need your credential.
