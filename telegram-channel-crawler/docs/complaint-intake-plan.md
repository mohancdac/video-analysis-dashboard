# Complaint intake: the plan

**Status: stages 1-5 built, 2026-09-04. The API is complete and can be integrated against.**
Stage 6 (the console page) and stage 7 (ratchets and docs) remain. Decisions settled
2026-09-04 are marked **[settled]**. Follow this document; amend it when reality disagrees
rather than working around it.

Two things reality disagreed about, both recorded at §8:
the report use case does not go through `generate_channel_report`, and the request limits are
not stated on the pydantic model.

A complaint-tracking tool outside this system sends a complaint number and the Telegram
channels named in it. We accept, queue them, and later serve a report per channel. Analysts
work from the same complaints inside the console.

---

## 0. Settled decisions

| | |
|---|---|
| **Targets** | Always resolvable: a public username, or a join link. Never a display title. **[settled]** |
| **Complaint number** | A plain positive integer, 1..N, assigned by their tool. **[settled]** |
| **Priority** | `ANALYST_REQUEST` (30). **[settled]** — see §6 for what this costs |
| **Callers** | One service client. **[settled]** |
| **Delivery** | The tool polls. No webhook, no outbound network from this machine. **[settled]** |
| **Retention** | Complaints never expire. Channels can be added to one at any time. **[settled]** |
| **Report format** | **HTML**, served inline so it opens in a browser tab. **[settled]** — see §4.3 |
| **Analyst review flag** | Not needed. The states describe what the crawl has done; nobody marks a target reviewed. **[settled]** |
| **Retrying a failure** | Re-filing the complaint re-queues anything at `failed`; an analyst can also force one. **[settled]** — see §4.4 |
| **Reaching the report** | Their backend fetches the HTML with its token and shows it to their own analysts. Plain bearer auth; no signed URLs. **[settled]** |

**The consequence of the settled target rule:** parsing is `domain/extraction/seeds.parse_target`,
which already exists and already handles handles, `t.me` links, `t.me/+invite`, in-app
`t.me/c/<id>` links and raw ids. No new parser, no title matching, no fuzzy lookup. Anything it
refuses is rejected at intake with its own error text.

**The consequence of "analysts work from complaints too":** the console page is a **work
queue**, not a register. It is where an analyst finds what to look at next, which makes it the
Seeds page's successor for day-to-day work rather than a reporting sidebar.

---

## 1. The exchange

```
  tool                              this system
   |                                     |
   |  POST /api/complaints               |  {"complaint_number": 4417, "channels": [...]}
   |------------------------------------>|
   |  <-- 202 Accepted                   |  per target: state and, if rejected, why
   |                                     |
   |            (workers resolve, fetch and score, at ANALYST_REQUEST)
   |                                     |
   |  GET /api/complaints/4417           |  polled; per-channel state and verdict
   |------------------------------------>|
   |  <-- 200                            |
   |                                     |
   |  GET /api/complaints/4417/channels/{id}/report?format=pdf
   |------------------------------------>|
   |  <-- 200 the document, or 409 not ready yet
```

**202, not 200.** "Okay" means recorded and queued, never done. A 200 invites the tool to ask
for a report immediately, receive nothing, and record that we hold nothing on the channel.

**The acceptance is per target, not per request.** A complaint naming ten channels where three
are unparseable says so on the way in. Accepting everything and failing silently later turns
our parsing problem into their mystery.

**Sending the same complaint number again adds channels to it.** That is the normal way a
complaint grows, not an error. A target already present is returned with its current state and
is not re-queued — **except one at `failed`, which is re-queued** (§4.4).

---

## 2. Schema

A new **`complaints` schema**, global, beside `registry`, `intel`, `media` and `crawl`.

Not in `public`, for the reason `crawl.seeds` is not: a complaint is a statement from outside
about the world. It does not stop being true when the dataset is reset, and reconstructing
"which channels did complaint 4417 name" from live data fails exactly when a channel has since
been banned and dropped from the corpus.

```sql
CREATE SCHEMA IF NOT EXISTS complaints;

CREATE TABLE IF NOT EXISTS complaints.cases (
    complaint_number  BIGINT PRIMARY KEY CHECK (complaint_number > 0),
    filed_by          TEXT NOT NULL,      -- svc:<name>, from the token; never from the body
    received_at       TIMESTAMP NOT NULL DEFAULT NOW(),
    last_added_at     TIMESTAMP NOT NULL DEFAULT NOW(),
    submissions       INT  NOT NULL DEFAULT 1,
    note              TEXT
);

CREATE TABLE IF NOT EXISTS complaints.targets (
    complaint_number  BIGINT NOT NULL REFERENCES complaints.cases(complaint_number),

    -- Exactly what they sent, before normalisation. An identifier we normalised wrongly is
    -- unrecoverable without it, and their tool will quote its own string back at us.
    raw_text          TEXT NOT NULL,

    kind              TEXT,          -- PUBLIC_USERNAME | PRIVATE_INVITE | CHANNEL_ID
    identifier        TEXT,          -- normalised; NULL when parse_target refused it
    channel_id        BIGINT,        -- written when the resolve lands
    rejected_reason   TEXT,          -- set only at intake, and only for an unparseable target
    added_at          TIMESTAMP NOT NULL DEFAULT NOW(),
    PRIMARY KEY (complaint_number, raw_text)
);

CREATE INDEX IF NOT EXISTS complaints_targets_channel_idx
    ON complaints.targets (channel_id) WHERE channel_id IS NOT NULL;
```

Three things about this table are deliberate:

**`filed_by` comes from the bearer token, never from a field in the body.** A caller naming
itself is a caller that can name somebody else.

**There is no `state` column.** State is derived on read from live data — see §3. A stored
state is a second copy of a fact the queue and the channel row already hold, and it goes stale
the moment a worker finishes something. The one exception is `rejected_reason`, which records
a decision made at intake that nothing downstream can reconstruct: we never queued it.

**`(complaint_number, raw_text)` is the key**, so re-filing is idempotent per target and a
channel named twice in one complaint is one row.

### The queue is not duplicated

A complaint target is a human-named target, so it enters the crawl through
**`SeedRepository.queue` plus `SeedRegistry.remember`**, exactly as the Seeds page and the
Investigation launcher do. `complaints.targets` records the complaint's view of it and nothing
more.

This is not a style preference. `tests/test_launch_investigation.py` already walks the AST of
both existing callers to pin that there is one implementation, because a copy that omitted
`upsert_observation` once made a live invite hash resolve as a username and die on
`No user has "iulh62a9wfjknzjl" as username`. A third caller must not repeat it, and the same
test will be extended to cover this one.

---

## 3. State, derived rather than stored

`domain/policy/complaints.py` owns the vocabulary and the rule. The adapter gathers facts; the
policy decides — the split `frontier.py` uses everywhere.

| state | means | terminal |
|---|---|---|
| `rejected` | `parse_target` refused it. Nothing was queued. | yes |
| `queued` | accepted, waiting for a worker | no |
| `resolving` | a worker holds the resolve | no |
| `crawling` | resolved to a channel; history not read yet | no |
| `ready` | a crawl of it has completed; a report can be issued | no (a re-crawl can follow) |
| `not_a_channel` | resolved to a user or a bot | yes |
| `unreachable` | private and no account can read it, or the invite needs approval | yes, until somebody joins |
| `failed` | the resolve was attempted and did not succeed | no, retryable |

```python
def state_for(*, parsed, channel, open_task, settled_reason):
    """One target's state. Every argument is a plain value the adapter looked up."""
```

**`ready` is `channels.last_crawled IS NOT NULL`, not "has messages".** A restricted channel
returns an empty history and is still a real finding — the report's "Still up?" row says it was
taken down, which is what the complaint wanted to know. Gating on message count would report a
banned channel as not ready for ever. The status payload carries `messages` beside the state so
the tool can see the difference.

**A resolve that is still pending and a resolve nobody has started look the same to the tool
and must not.** `queued` and `resolving` are split because a complaint sitting at `queued` for a
day is a budget problem, and one at `resolving` is not.

---

## 4. The API

### 4.1 `POST /api/complaints` — file, or add to, a complaint

```json
{ "complaint_number": 4417,
  "channels": ["@mahadev_book_official", "https://t.me/+IuLh62A9WFJkNzJl"],
  "note": "optional, from the filing officer" }
```

**202 Accepted**

```json
{ "complaint_number": 4417,
  "received_at": "2026-09-04T11:02:31",
  "submissions": 2,
  "counts": {"accepted": 1, "already_present": 1, "rejected": 0},
  "targets": [
    {"raw": "@mahadev_book_official", "kind": "PUBLIC_USERNAME",
     "identifier": "mahadev_book_official", "state": "queued", "channel_id": null},
    {"raw": "https://t.me/+IuLh62A9WFJkNzJl", "kind": "PRIVATE_INVITE",
     "identifier": "IuLh62A9WFJkNzJl", "state": "ready", "channel_id": 1234567890}
  ] }
```

Limits, and each one has a reason:

- **50 channels per request.** A complaint naming five hundred would consume days of the
  resolve budget, which is the crawl's only bottleneck. More than fifty is a conversation.
- **`complaint_number` is a positive integer** and nothing else. Their tool assigns it; we do
  not invent a format and we do not validate one we made up.
- **`note` at 1000 characters.**

400 for a malformed body. **Never 400 for an unparseable channel** — that is a per-target
`rejected`, and rejecting the whole filing because one line was wrong loses the nine that
were right.

### 4.2 `GET /api/complaints/{n}` — what the tool polls

Per target: `raw`, `kind`, `identifier`, `state`, `channel_id`, and once resolved the headline
verdict — `title`, `username`, `risk_score`, `classifier_result`, `status` (liveness),
`messages`, `last_crawled`, and `report_available`.

Plus `counts` by state, so the tool can decide whether to poll again without walking the list.

### 4.3 `GET /api/complaints/{n}/channels/{id}/report`

The channel report as **HTML, served inline** so it opens in a browser tab.

- **404** if that channel is not named in complaint `n`. The scoping is the permission (§5).
- **409** with the current state if the target is not `ready`. Never an empty report.
- Otherwise `Content-Type: text/html`, and an audit row carrying the complaint number.

**Inline, not an attachment.** The console's report route sets `Content-Disposition:
attachment`, which makes a browser save the file rather than render it. This route must not:
the whole point is a tab. Same HTML string the PDF is printed from, so the two carry the same
sections in the same order.

**Their backend fetches this with its token and shows the HTML to their own analysts.
[settled]** So it is an ordinary bearer-authenticated GET and nothing more.

Worth recording why the alternative was declined: a link handed to a person opens in a browser
that sends no `Authorization` header, so serving that would have meant short-lived signed URLs
— more surface here, and a credential landing in browser history and in their access logs.
Their credential now never reaches a browser at all.

### 4.4 Retrying a failure

A resolve retries a few times inside the queue and, past `MAX_QUEUE_ATTEMPTS`, ends `FAILED`.
Nothing then tries again. Left alone, the complaint stays permanently incomplete and the only
sign is one row reading `failed`.

Two ways back, both cheap:

- **Re-filing the complaint re-queues it.** Their tool already re-sends a complaint to add
  channels, so this costs them nothing. It is the reason the "already present, not re-queued"
  rule has an exception: a target at `failed` IS re-queued, and the response says so.
- **An analyst forces one from the console**, without waiting for the tool.

Deliberately not a periodic sweep: a channel that failed five times will usually fail again,
and a sweep spends the resolve budget finding that out on a schedule nobody is watching.

### 4.5 `GET /api/complaints` — the register, console-side

Newest first: number, who filed it, when, counts by state, how much is worked.

---

## 5. Permissions

Three new Actions in `domain/policy/permissions.py`:

| Action | Granted to | For |
|---|---|---|
| `COMPLAINT_FILE` | `SERVICE`, `ANALYST` | record a complaint and queue its channels |
| `COMPLAINT_READ` | `SERVICE`, `ANALYST` | read a complaint; pull a report for a channel **it names** |
| `VIEW_COMPLAINTS` | `ANALYST` | the console page |

**Why not grant the existing `CRAWL_REQUEST` and `REPORT_GENERATE` to services instead.**
Both are withheld from services today with written reasons, and both survive:

- `CRAWL_REQUEST` queues open-ended work against a shared, ban-prone budget. `COMPLAINT_FILE`
  queues a capped list, every item attributable to a complaint number.
- `REPORT_GENERATE` is withheld because a report is the document handed to a recipient, and
  `FORMAT_VERSION` exists so two reports on the same channel stay comparable — those are issued
  by a named person. A complaint report is issued for a named reason instead: the complaint,
  which is on the document and in the audit row.

**Granted to analysts as well as to the service token**, because the complaint-tracking tool
is operated by analysts. A filing has a person behind it either way, and the token is them
reaching us through their own tool rather than a machine acting on its own account. Granting it
to the machine and withholding it from the human driving the machine would have been a rule
about which window they used, and it would have broken the older and more useful invariant
that a service is a strict subset of a person.

**The scoping is the safeguard, not a convenience.** `COMPLAINT_READ` can only produce a report
for a channel the complaint names, so the token cannot become a general report-generation
credential. A test will assert exactly that: a report request for a channel outside the
complaint returns 404 and never reaches the renderer.

---

## 6. What ANALYST_REQUEST costs, written down

Complaint channels are queued at `frontier.ANALYST_REQUEST` (30) **[settled]**. Two effects,
and the second is the one to watch:

1. They are claimed before everything else. Correct — somebody filed a complaint.
2. **`crawl_origin` is inherited.** A channel read at 30 queues everything it discovers at
   **27**, ahead of all ~6,600 pending resolves sitting at 10. A complaint's neighbourhood is
   therefore crawled before the existing backlog, decaying 30 → 27 → 24 → … over seven hops.

That is the right shape for a complaint and it is not free: a large complaint pushes routine
crawling back by roughly its own size in resolves. Worth a second look if complaints ever
arrive faster than the ~110 resolves/hour the accounts allow. The 50-per-request cap is the
first line of defence.

---

## 7. Console page

`/complaints`, gated by `VIEW_COMPLAINTS`. **A work queue, not a register** — analysts take
their channels from complaints, so this is where the day starts.

**List.** Complaint number, filed when, counts by state, a progress bar of worked against
named. Sorted by outstanding work, not by number: the useful order is "what still needs
attention".

**Detail.** Every channel named, with state, risk badge, liveness, message count, and the raw
text as filed beside what we resolved it to. Rows link to the case file. Rejected targets get
their own panel with reasons, because that is the half the filing officer has to fix.

Reuses `ChannelTable`, `RiskBadge`, `LivenessPill` and `Tabs` — no new components expected.

---

## 8. Stages

Each ships independently and leaves the suite green.

| # | Stage | Deliverable | Done when |
|---|---|---|---|
| 1 | **Schema and repository** | `adapters/persistence/postgres/complaints/{schema,cases}.py` | tables created; a case and its targets round-trip |
| 2 | **Domain policy** | `domain/policy/complaints.py` — states, transitions, caps | `state_for` tested exhaustively with plain calls, no database |
| 3 | **Permissions** | three Actions, service and analyst grants | guard tests assert a refusal reaches no repository |
| 4 | **Use cases** | `application/complaint_intake.py` — `file_complaint`, `complaint_status`, `complaint_report` | queueing goes through `SeedRepository`; AST test extended to three callers |
| 5 | **Routes** | `presentation/api/routes/complaints.py`, mounted | ~~202/200/404/409 all exercised against the live database~~ — **done**, see below; HTML served inline, not as an attachment |
| 6 | **Console page** | `web/src/pages/Complaints.tsx` + nav entry | list and detail render; `test_console_covers_the_api` stays at GAPS = 0 |
| 7 | **Ratchets and docs** | route counts, API reference, `deploy/README.md`, CLAUDE.md note | full suite green, `lint-imports` 6/6 |

Stages 1–5 are the working API; the tool can integrate against it before stage 6 exists.

### Tests each stage owes

- **Guards.** Every use case refuses an unauthorised caller *before* touching a repository, and
  the test asserts `calls == []`. A check that fires after the write is decoration.
- **Scoping.** A report for a channel outside the complaint is 404 and never reaches the
  renderer. Mutation-tested by removing the check.
- **Not-ready.** A target that is not `ready` returns 409 and no document bytes.
- **Idempotency.** Filing the same complaint twice adds no duplicate target and no second
  queue entry, and bumps `submissions`.
- **One queueing path.** The AST test that already pins `SeedRepository.queue` as the single
  implementation is extended to this caller.
- **State.** `state_for` over every combination of parsed/channel/task/settled.
- **Re-file retries a failure.** Filing a complaint whose target is at `failed` queues it
  again; filing one at `ready` or `queued` does not. Mutation-tested, because the two branches
  differ by one condition and getting it wrong is silent either way — a missed retry leaves a
  complaint incomplete for ever, and a needless one spends the scarcest budget the crawl has.
- **Inline, not attachment.** The report response carries no `Content-Disposition: attachment`,
  or their tab downloads a file instead of showing a page.

---

## 9. Still open

Nothing. Every question is settled; §0 is the record. Amend this document if reality
disagrees rather than working around it.

---

## 9. What stage 5 built, and where it left the plan

Four routes, mounted after `control` and before the SPA catch-all. `POST /api/complaints`
(202), `GET /api/complaints` (the register), `GET /api/complaints/{n}` (what the tool polls),
and `GET /api/complaints/{n}/channels/{id}/report` (HTML, inline).

**The report does not go through `generate_channel_report`.** That function's first line is
`require(actor, Action.REPORT_GENERATE)`, which a service deliberately does not hold — §5.
`application/complaint_intake.complaint_report` builds the same HTML from the same
`build_report_html`, under `COMPLAINT_READ` scoped to the complaint, and audits it with the
complaint number. The format is not a second definition; the permission and the audit row are
what differ.

It takes `build_case` as a **callable**, not a case file. Assembling one is a dozen queries
and a contact sheet, and the scoping refusal has to land before any of it runs — a gate that
fires once the work is done is decoration. `test_a_report_for_a_channel_outside_the_complaint_is_404`
patches `build_case` to raise, so a future rearrangement that assembles first fails loudly.

**The document now says why it exists.** `_provenance` gained an `issued_for` line, rendered
only when something set it. `FORMAT_VERSION` is unchanged: the line is absent from an ordinary
report, so two reports on the same channel still carry the same sections in the same order and
remain comparable, which is the question that number answers.

**The request limits are not on the pydantic model**, and this was a deliberate reversal. The
first version wrote `max_length=MAX_CHANNELS_PER_REQUEST` on the field as well as checking it
in the use case — two copies of one rule, which is the exact defect stage 4's mutation testing
had just found in the report gate. It also answered the wrong thing: pydantic refuses an
over-long list with a schema error, where the use case says which limit was passed and that it
exists because the resolve budget caps the whole crawl. The model now states the shape and
nothing else; every limit is refused at 400 with its reason.

**`POST /api/complaints` is the second write a service token may make**, after the liveness
recheck. Both ratchets that pin that set were edited consciously — `SERVICE_MAY_WRITE` in
`tests/test_api.py` and `SERVICE_WRITABLE` in `tests/test_api_reference.py`.

### Verification

Seven mutations, all of which fired: 202 → 200; the report served as an attachment; a
not-ready channel answering 200 with an empty document; a channel outside the complaint
answering 403 instead of 404; the report no longer naming its complaint; the status dropping
the text as filed; and targets queued at `DISCOVERED` instead of `ANALYST_REQUEST`.

Route ratchets moved 99 → 102 paths and 107 → 111 operations. `test_console_covers_the_api`
GAPS went **0 → 2**, the first rise since it reached zero, and the reason is written into that
file: the API ships a stage ahead of its page because the complaint-tracking tool integrates
against the API and does not wait for a screen. Stage 6 takes it back to 0.

### One thing that could not be verified here

The plan asked for 202/200/404/409 **against the live database**. `tests/test_complaint_api.py`
holds both halves: the HTTP contract driven with the complaint store stubbed, which runs
everywhere, and the same exchange end to end against `TEST_DB_DSN`. The second half **skipped**
— there is no test database on this machine and the `crawler` role cannot create one
(`permission denied to create database`). This is not specific to complaints: every
database-backed test in the suite is skipping for the same reason, 121 of them.

    sudo -u postgres createdb -O crawler telegram_crawler_test

is all it needs; the DSN then resolves by default and the twelve skipped tests run. The
contract tests were written stub-first precisely so the status codes another team writes a
client against are not checked only where a database happens to exist.
