# Replacing Streamlit with a web front end — the plan

Written 2026-08-25, on branch `api-migration`, after Stages 0–4 of the FastAPI migration
landed. Everything below is measured against the tree at commit `f10a6a4`; the numbers are
there so a later reader can tell what has moved.

---

## 1. Where this starts from

The layering work is done and it did the hard part.

| | |
|---|---|
| Views holding SQL | **0** — all three cleared, `.importlinter` keeps them that way |
| Streamlit imported below `presentation/` | **none** — domain, application, adapters are clean |
| Repositories | 12 modules, split by aggregate |
| Use cases | 22 modules, each starting with `require(actor, Action.X)` |
| API endpoints | 14, read-only |
| Client façade | `client.for_run()` — in-process and HTTP backends, 62 operations verified identical |

So the question is not "can the logic be reached without Streamlit" — it can. The question is
what the API does not yet serve, and what Streamlit is doing that HTTP does not do for free.

**Presentation is 9,761 lines**, of which the views are:

| page | lines | gate |
|---|---|---|
| Investigation | 2,346 | `VIEW_INVESTIGATION` |
| Dashboard | 1,506 | `VIEW_DASHBOARD` |
| Control Center | 1,500 | `VIEW_CONTROL_CENTER` |
| Reverse Lookup | 943 | `WEBSITE_REVERSE_LOOKUP` |
| Fetch | 449 | `CRAWL_REQUEST` |
| Analysts | 215 | `ANALYST_MANAGE` |
| Seeds | 174 | `SEED_ADD` |

plus `launcher.py` (820) which the Investigation and Fetch pages share.

---

## 2. The four real gaps

### 2.1 The API cannot authenticate a person

This is the largest one and it blocks everything else.

`api/deps.actor_for` resolves a bearer token through `service_admin.authenticate`, which
returns a `ServiceClient`. There is no path for an analyst. The permission table:

| principal | actions of 34 |
|---|---|
| service | 7 |
| analyst | 18 |
| admin | 34 |

The eleven an analyst holds that a service does not are precisely what a console is for:
`channel_risk_override`, `case_record`, `case_update_own`, `report_generate`,
`channel_refetch`, `channel_rescore`, `crawl_request`, `task_cancel`, `task_repoint`,
`task_stop`, `task_release`.

Every piece needed already exists — `application/authenticate.py`,
`application/session_control.py`, `domain/policy/sessions.py`, `registry.analyst_sessions` —
but all of it is wired only into `presentation/streamlit/login.py`.

### 2.2 The API exposes 2 of 22 use cases, and writes none

Only `universal_search` and `investigation_actions` (the recheck path) are reachable. **Every
write is new surface.**

### 2.3 Three interaction patterns Streamlit hides

- **~20 `st.download_button` sites** — the channel CSV, PDF/DOCX reports, JSON case files,
  IOC CSVs, the OCR client zip. Each becomes an endpoint returning bytes and a content type.
- **2 `st.file_uploader` sites** in Reverse Lookup — image and APK hash lookup. Needs
  multipart and a size cap; `ocr_api.py`'s `MAX_BODY_BYTES` is the existing model.
- **~50 `st.spinner` / `st.progress` / `st.rerun` sites**, 22 in Control Center alone. A
  running fetch shows progress today by re-running the script. Over HTTP that is polling or
  SSE — and `crawl_tasks.progress` / `progress_at` already exist for it, written from the
  database's clock precisely so "no update for four minutes" does not come from the machine
  that went quiet.

### 2.4 Per-user state has no home outside Streamlit

70 `session_state` references across 5 modules. `context.py` centralises the analyst identity
correctly; the rest — the parked search result, the launch panel's in-flight selection, the
Control Center's confirmation flags — is per-browser state a SPA owns client-side. Mostly
deletion, but it needs a decision per site.

---

## 3. The decision to make before Stage A

**Which front end.** This is not mine to pick, and it changes the shape of Stages C–E.

| option | fits because | costs |
|---|---|---|
| **React/Vue SPA** | The API is already JSON and OpenAPI-described; a generated client is free. Best fit for the graph, the tables and the upload boxes. | A build step, a node toolchain on a LAN-deployed box, and a second language in the repo. |
| **HTMX + server-rendered templates** | No build step, no JS toolchain, stays Python. Progress polling is natural. Closest thing to how Streamlit already behaves. | The network graph and the interactive tables are the weak spot; `pyvis` output would need re-homing. |
| **Keep Streamlit, flip it to HTTP** | Zero UI work. Stage 4 already proved it: Reverse Lookup runs over the API at 352 ms vs 342 ms local. | Does not solve what people dislike about Streamlit; the reruns remain. |

Recommendation: **HTMX** if the goal is maintainability and the team is Python-only;
**React** if the goal is a genuinely different UI and someone will own the front end. The
staging below is the same either way until Stage D.

---

## 4. The stages

Each is independently useful and independently revertable. Nothing here requires the next
stage to have started.

### Stage A — analyst authentication on the API — **done 2026-08-25**

**Why first:** unblocks every write, and is wiring rather than new logic.

1. `POST /api/auth/login` — username + password → `session_control.open_session`, returns the
   session token. Rate-limit it; `credentials.py` already stretches with scrypt at ~32 ms.
2. `POST /api/auth/logout` → `session_control.close_session`.
3. `GET /api/auth/me` → the actor and `allowed_actions`, so a UI can hide what would be refused.
4. `api/deps.actor_for` accepts **either** principal: a `tgc_` prefix is a service token, a
   43-char urlsafe token is an analyst session. Both already hash the same way
   (`sessions.hash_token`); `service_tokens.looks_like_token` already discriminates on prefix.
5. The analyst path must re-read the analyst from the database on every request, as
   `login.py` does, so a deactivation takes effect immediately rather than at next sign-out.

**Done when:** an analyst token reaches `require(actor, Action.CHANNEL_RISK_OVERRIDE)` and is
allowed, a service token for the same endpoint is refused, and both are audited with the
right identity — `analyst_id` set for a person, NULL with `svc:` for a machine.

**Traps:** the session has two clocks (`IDLE_SECONDS` 12 h, `ABSOLUTE_SECONDS` 7 d) and both
are checked on restore. Do not skip `touch`, or every session dies at the idle boundary.

**What it turned out to also need**, none of it visible from here:

- **A temporary password must get no session.** `authenticate` reports `must_change_password`
  and leaves acting on it to the caller. Issuing the token anyway hands out a full-power
  session that never has to change the password — the whole of what the flag is for. So
  login refuses with 403 and `POST /api/auth/password` is the way out, needing no session
  because it verifies the current password itself. It revokes the analyst's other sessions:
  a password change that leaves the old ones alive is not a password change.
- **The branch order in `actor_for` is load-bearing.** A `tgc_` credential is 47 URL-safe
  characters and satisfies the session shape test too; a session token never satisfies the
  service one. Reversed, every sister project is looked up as a session and refused —
  correctly-looking, entirely wrong reason. Pinned by a test.
- **`_rate_limit` was keyed on `principal.service_id`,** which an Analyst does not have. Now
  keyed on `username`, which the `svc:` prefix keeps collision-free.
- **Sign-in needs its own pacing.** scrypt at ~32 ms is CPU anybody can spend without a
  credential, and the per-account lockout never sees a guess sprayed across many usernames.
  `X-Forwarded-For` is trusted only from loopback — unconditionally, a caller picks their own
  bucket; ignored, every analyst behind nginx shares one and ten attempts lock out the lot.

**The routers were split out before Stage B, not after.** `app.py` held all 18 routes in 619
lines and Stage B adds roughly twenty more; splitting 619 lines is cheap and splitting 1,500 is
not. It is organisation rather than layering — the import contracts said the same thing on both
sides — and it is verified as a pure relocation: the generated OpenAPI schema is identical
before and after, every path, method, parameter, body schema and description, with only the
`tags` that group the docs page added. That diff caught a real defect on the first pass, a line
slice that had dropped `new_password` off the `PasswordChange` model.

**Verified**, beyond 30 unit tests: five mutations (branch order, the temporary-password
refusal, the XFF guard, session revocation on password change, the login limit) each break
exactly the test that claims to cover them; and the whole flow was run against the live
registry inside a rolled-back transaction — sign in, `/api/auth/me`, a real corpus read at
10,754 channels for both principals, `touch` moving `last_seen_at`, an audit row carrying
`analyst_id` for a person and NULL + `svc:` for a machine, and a mid-session deactivation
refusing the next request and revoking with `revoked_why = 'deactivated'`.

### Stage B — the write endpoints — **done 2026-08-25**

Expose the use cases the console actually spends its day on, in this order:

1. `investigation_actions` — `set_channel_risk`, `clear_channel_risk`, `request_refetch`,
   `rescore_channel`, `suppress_domains`, `unsuppress_domains`
2. `queue_actions` — cancel, repoint, release, stop
3. `add_seed`, `launch_investigation`
4. `channel_report` / `search_report` (see Stage C — they return bytes)
5. `worker_control`, `telegram_accounts`, `crawl_settings`, `reclassify`, `queue_admin`
6. `analyst_admin`, `service_admin`

Handlers stay transport-only: parse, one call, respond. `NotAuthorized` → 403 via the handler
already registered. Domain errors (`InvestigationActionError`, `ServiceAdminError`,
`InvalidOverride`) → 400/404 with the message, which is written for a person.

**Done when:** every use case an analyst can invoke from a page has an endpoint, and
`tests/test_api.py` asserts a service token is refused on each write.

**Done.** 52 paths, 39 writes. Items 1, 2, 3, 5 and 6; item 4 (the reports) is Stage C, since
those return bytes. The refusal test **discovers** the write surface from the generated schema
rather than listing it, and asserts `calls == []` on the repositories — a guard that fires after
the write is decoration.

**Two bugs the work turned up**, neither visible from a reading:

- **`tasks` names two different repositories.** `queue_actions` needs
  `InvestigationRepository`; `queue_admin` needs `TaskQueueRepository`. Both take the argument
  as `tasks`, so the wrong one type-checks, reads correctly, and passes every test using a
  permissive fake — it fails only when somebody presses Cancel. Found by running against the
  live database. `test_each_dependency_carries_the_methods_its_use_case_calls` now reads the
  methods each use case calls out of its source and checks the repository has them.
- **`repoint_task` takes no `reason`.** The handler was passing one, which the refusal test
  caught as a `TypeError`. The field is gone from the model rather than accepted and dropped:
  promising a caller that an explanation is recorded when none is, is worse than not offering it.

**Verified live**, in rolled-back transactions: an override lands in `manual_*` and never over
the classifier's own columns, `effective_risk_score` resolves the two in Postgres, the audit row
carries the previous value and the analyst id, a service credential is refused and changes
nothing, clearing twice is a 409 rather than a silent success, a seed queues at `ADMIN_SEED` (20)
and registers as a nomination, and a cancelled task cannot be cancelled again. 21 checks, nothing
persisted.

### Stage C — files — **done 2026-08-25**

1. **Downloads.** `GET /api/channels/{id}/report?format=pdf|docx|html|json`,
   `GET /api/exports/channels.csv`, `GET /api/iocs/{kind}.csv`. `channel_report` already
   separates format from renderer (`generate_channel_report(..., renderer=...)`), so this is
   plumbing. Keep `FORMAT_VERSION` on the document.
2. **Uploads.** `POST /api/search/image` and `/api/search/apk` — multipart, size-capped,
   hashed server-side. Detection is sniffed from bytes, never from the declared type.

**Done when:** a report downloaded through the API is byte-identical to the one the console
produces for the same channel. That is a differential and should be run as one.

**Done, and it was run as one.** For a real high-risk channel — 300 messages, 72 images, 3
domains — the two case files are identical section for section, and the rendered HTML is
**byte-identical at 649,187 characters**. Over HTTP the only differences are `generated_by`,
`generated_at` and the `document_id` derived from them, which are the three fields that are
*meant* to differ: two reports on the same channel must be distinguishable and referable to.

The plan called this "plumbing". It was not, quite: a report that only a Streamlit page can
build is not one the API can serve, so three things had to leave the Investigation view first —
`build_case_file` / `classify_media` / `file_flag` / `reason_text` / `reasons_norm` to
`application/channel_case.py`, the channel CSV to `application/exports.py`, and the contact
sheet to `adapters/thumbnails.py`. Each old location keeps the name as an alias, so no console
call site changed.

**Three bugs the differential found**, none of which any unit test would have:

- **The JSON report crashed on a datetime.** The console uses
  `json.dumps(case, default=str)`; the API used `JSONResponse`, which does not. Two serialisers
  would also have produced two files disagreeing about every timestamp.
- **`html` was being served without its contact sheet**, making it a different report from the
  PDF it shares a source string with.
- **`/api/iocs/{kind}.csv` was unreachable**, shadowed by `/api/iocs/{kind}` matching
  `wallets.csv` whole — and which won depended on router mount order. Moved under
  `/api/exports/` and pinned by a test.

### Stage D — progress without reruns — **done 2026-08-25**

`GET /api/tasks/{id}/progress` returning `progress`, `progress_at`, `last_error`, `status`.
Poll it. SSE only if polling proves inadequate — it is one more thing to keep alive behind
nginx, and nginx here already cannot use HTTP/2 because Streamlit needs `Upgrade`.

**Done when:** a launched fetch shows the same progression through the API that the launch
panel shows today.

**Done.** `GET /api/tasks/{id}/progress` and `GET /api/launches/{launch_id}` — the chain, not
the task the launch returned, since following only the first reports the job finished at the
moment before the work starts. Polling, not SSE, for the reason given above. Verified live
against 40 real queue rows: every field the panel derives matches what the endpoint serves,
including the waiting reason; and against launch `552daf919cca`, whose resolve was DONE while its
fetch still ran, so `finished` was correctly false.

**It needed more than the plan allowed for.** The plan listed four fields; what the panel
actually shows is the progress *policy* plus a waiting reason that lived in `launcher.py` and
read `account_manager` directly. Serving only the four fields would have made the API say
"queued" where the console says "pinned to an account at its invite cap" — which is exactly the
unhelpful answer that rule was written to replace. So `waiting.reason_for` moved to
`domain/policy/waiting.py` and the cap reading to `adapters/crawl_budget.py`, verified by a
differential over **11,520 (task, roster) pairs, 2,215 producing a reason, zero mismatches**.

### Stage E — the front end itself — **started 2026-08-27**

Page by page, in this order — cheapest and most self-contained first:

**Framework decided: React + TypeScript + Tailwind**, in `web/`, served by nginx beside the
API so the browser sees one origin. Tokens live once in `tailwind.config.js`, and Tailwind's
default palette is *replaced* rather than extended — `bg-red-500` does not exist, so reaching
for a colour outside the design is a build error rather than a drift. The design is at
`design/` (canvas: *Crawler Console Design System*).

**0. Login — done.** Not on the original list, because the plan assumed auth was Stage A's
whole story. It was not: the console had a screen, and the API had no equivalent of it.

The session moved to an **HttpOnly, SameSite=Strict cookie** on its own name — strictly better
than the console's, which Streamlit must write from JavaScript because it has no server-side
cookie API. `SameSite=Strict` removes CSRF from all 39 writes rather than defending them one at
a time. The header still beats the cookie, so a sister project's bearer credential is never
shadowed by whatever the same browser is carrying, and `Secure` follows `X-Forwarded-Proto`
rather than the hop to loopback — the deployment where it matters most is exactly the one where
the request object says `http`.

The temporary-password refusal also gained a machine-readable `reason`. A screen branching on
prose breaks the first time somebody improves the wording, and the improvement looks harmless.

Verified against a running server with a cookie jar, which is what a browser is: cold load 401,
sign-in sets the cookie with the right flags and none on plain HTTP, the cookie alone
authenticates, sign-out clears it, an unknown username and a wrong password give identical
words, a temporary password gets **no cookie at all**, the change flow separates 400 from 401,
and a mid-session `is_active = false` refuses **the very next request**.

1. ~~**Seeds** (174 lines)~~ — **done.** 311 real seeds render; the registry answers *who asked
   for this, when, how many times, and what became of it*.
2. ~~**Analysts** (215)~~ — **done.** Proves role-gated UI: an analyst gets 403 on the listing
   and the screen says so rather than showing a blank table.

   **Both are admin screens**, which the ordering by size did not anticipate: an ordinary
   analyst can use *neither*, so signing in shows them a screen naming where their work still
   lives. Landing them on a refusal would have read as the new console being broken for them.
   **Reverse Lookup is the first screen an analyst actually gains** — worth considering as the
   next one rather than continuing by size.
3. ~~**Reverse Lookup** (943)~~ — **done, and taken out of order.** The first screen an
   ordinary analyst gains, which the size ordering had put third behind two admin screens.
   Verified live: nine sections including empty ones, both kinds of empty distinguishable
   (33,859 websites vs 7 UPI IDs), tiers on every row, and a capped channel list carrying its
   true count — 12 shown of 676. Report download is not wired yet.
4. **Fetch** (449) + `launcher.py` (820) — proves progress and the pinned-account rules.
5. **Dashboard** (1,506) — the graph is the hard part.
6. **Investigation** (2,346) — largest, and last because everything else de-risks it.
7. **Control Center** (1,500) — most admin surface, least analyst impact.

For each page: flip it onto `client.for_run` first, run it over HTTP with the Streamlit
version still working, and only then build the replacement. **That order is the whole point
of Stage 4** — a gap found while a working page exists to compare against is a bug report; the
same gap found after the rewrite is an outage.

### Stage F — retirement

Delete a view only when its replacement has been used for real work. Then `shell.py`,
`nav.py`, `context.py`, `deps.py`, `launcher.py` and `LocalClient` go with the last one, and
`client.for_run` collapses to the HTTP backend.

---

## 5. Rules that carry over

These cost something to learn and none of them are Streamlit-specific.

- **Authorization lives in the use case, never the handler.** A rule written in a route
  applies to callers who came through that route and to nobody else.
- **Provenance travels with the value.** `wire.channel_to_json` already attaches
  `risk_source` / `risk_set_by`; any new serializer must too. "The model said 12, we say 85"
  is the finding, and half of it is not.
- **Unchecked is not live.** `bans.status` returns `unchecked` when nobody has looked.
- **An empty section states which kind of empty it is.** The search report exists to report
  absence; a UI that renders only the hits loses that.
- **Never put a credential in an audit entry**, and never a second copy of evidence.
- **`run` stays out of every URL and payload.** It is pinned to `default` and on its way out.
- **New `Action`s are admin-only by default**, and every guard test asserts the refusal never
  reached the repository (`calls == []`).

---

## 6. Sizing, honestly

Stages A–D are a few days each and are worth doing **regardless of which front end wins** —
they make the API complete, and a complete API is what makes Streamlit replaceable rather
than merely wrapped.

Stage E is the large one: ~9,700 lines of view code, and the replacement will not be smaller.
It produces no new finding for an analyst. That is the trade to be deliberate about.

Set against it: **85.5% of crawl budget currently lands on channels that turn out
irrelevant** (3,063 Low Risk + 1,483 Crypto of 5,314 crawled, against 433 High Risk), with
3,562 resolves queued. A human-named target yields 84.4% against a crawl-discovered one's
6.5%. None of Stage E moves that number.

Both are worth doing. They should not be done at the same time.
