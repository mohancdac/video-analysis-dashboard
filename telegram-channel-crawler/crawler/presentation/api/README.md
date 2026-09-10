# `crawler/presentation/api/` — the HTTP surfaces

| Module | Contents |
|---|---|
| `ocr_api.py` | The HTTP API that an OCR desktop talks to. Starlette. |
| `app.py` | The application object and the routers mounted on it. **Defines no route itself.** |
| `routes/meta.py` | health, stats, fetch options, the API reference |
| `routes/auth.py` | login, password, logout, me |
| `routes/channels.py` | the roster, one channel, its evidence, posts, media, network, peers, recheck |
| `routes/corpus.py` | one identifier kind, the reverse lookup, message and OCR search, domain suppression |
| `routes/seeds.py` | adding a seed, launching an investigation |
| `routes/queue.py` | cancel, release, stop, repoint, and the whole-queue sweeps |
| `routes/analysts.py` | analyst accounts and sister-project credentials |
| `routes/operations.py` | workers and their log tails, Telegram accounts, crawl tuning, whole-run re-score |
| `routes/reports.py` | the channel report and the CSV exports — bytes, not JSON |
| `routes/progress.py` | where a task or a launch has got to; polled, not re-run |
| `reference.py` | the generated schema, plus the guard derived for each endpoint |
| `security.py` | the bearer token to actor step, and the two rate limits |
| `responses.py` | paging and timestamp rendering |
| `wire.py` | a row's JSON form, defined once so the response shape has one definition |
| `deps.py` | the composition root: one connection per request |
| `spa.py` | the built React console, served at `/` from this same process |

## One router per resource

Split by **what a caller asks about**, not by verb, so the read and the write of one resource
sit together: Stage B's risk override belongs beside the GET that shows the score it overrides,
not in a `writes.py` at the other end of the package.

`app.py` was 619 lines and 18 routes when this split happened, with Stage B about to add
roughly twenty more. That is the size of the Control Center view, which
`docs/web-frontend-plan.md` names as the worst page to replace. `test_app_py_defines_no_routes`
walks the AST and fails on a route decorator in `app.py`, and
`test_every_route_module_is_mounted` fails on a router nobody included — an unmounted path and
a path that was never written both 404, so nothing about calling the API would reveal it.

**This is organisation, not layering.** The four contracts in `.importlinter` are about the
direction of imports, and they said the same thing before and after. What the split buys is a
file somebody can read.

Helpers extracted for the routers carry **public** names — `security.actor`, `responses.page` —
following `report_layout.py`. A leading underscore means module-private, and a `_name` imported
across modules is a contradiction.

*Note:* on FastAPI 0.141 `app.routes` holds `_IncludedRouter` wrappers rather than the flat
route list, so walking it finds two paths instead of eighteen. Read `app.openapi()["paths"]`
instead; a test asserting over `app.routes` passes for the wrong reason.

## Two kinds of caller, one header

A `tgc_` bearer token is a sister project. Anything else shaped like a token is an analyst
holding a session opened at `/api/auth/login` — the same kind of session the console keeps in
its cookie, minted by the same use case, so an admin ending somebody's sessions ends their API
one too.

`deps.actor_for` is where the two paths meet, and **the order of its two branches is not
arbitrary**. A service credential is 47 URL-safe characters, so it satisfies the session shape
test as well; a session token never satisfies the service one. Testing for the `tgc_` prefix
first is what keeps them apart. Reversed, every sister project would be looked up as a session,
match nothing, and be refused with a 401 that says only "invalid credential".

The analyst is **re-read from `registry.analysts` on every request**, never cached in the
session row, so a deactivation or a demotion takes effect on the next call rather than whenever
the holder happens to sign out. Verified live: deactivating an analyst mid-session refused the
next request and revoked the session with `revoked_why = 'deactivated'`.

Neither principal is audited for merely authenticating. Both happen on every request, and a log
with a row per request is one nobody reads; `sign_in` covers the decision that matters. Where an
action *is* recorded, a person carries their `analyst_id` and a machine carries NULL with a
`svc:` username — the FK stays NULL because an audit row naming a service as though it were
staff is worse than no row at all.

**A temporary password gets no session.** `authenticate` reports `must_change_password` and
leaves acting on it to the caller. Issuing the token anyway would hand out a full-power session
that never has to change the password, which is the whole of what the flag is for.
`POST /api/auth/password` is the way out and needs no session — it verifies the current password
itself — and it revokes every other session the analyst holds, because a password change that
leaves the old sessions alive is not a password change.

## The rule both follow

Transport only. Request parsing, one use-case call, a response. A rule written in a handler
applies to callers who came through that handler and to nobody else, which is why every
decision lives in `crawler/application/` and `crawler/domain/policy/`.

## Two apps, two ports, one nginx

Both bind to loopback and are proxied under a path, so they inherit the TLS the console
already terminates. Tokens cross the wire on every call.

| App | Port | Path | Unit |
|---|---|---|---|
| OCR pull API | 8600 | `/ocr/` | `deploy/telegram-crawler-ocr-api.service` |
| Sister-project API | 8601 | `/api/` | `deploy/telegram-crawler-api.service` |

They are separate processes on purpose. The OCR API is spoken to by machines on the LAN that
this team administers; the sister-project API is spoken to by other teams. Different
audiences, different credentials, and a fault in one should not stop the other.

## The write surface

52 paths, 39 of them writes. Every one is `require()`d inside its use case, and
`test_every_write_refuses_a_service_credential` **discovers** the write surface from the
generated schema rather than listing it — a hand-kept list is one a new endpoint gets forgotten
from, and the forgotten endpoint is the one nobody checked. It also asserts the refusal never
reached a repository method: a guard that fires after the write is decoration.

The one write a service may make is `POST /api/channels/{id}/recheck`. Granted deliberately —
"is this channel still up?" cannot be read from stored data, because `bans.status` returns
`unchecked` until somebody looks, so serving the stored value would answer a liveness question
with silence.

**A 422 reaches an authenticated-but-unauthorised caller before the 403**, because FastAPI
validates the body while it solves dependencies. That is not the leak it looks like: an
*unauthenticated* caller gets 401 whatever the body, and `/api/openapi.json` publishes the
schema to anyone. It does mean a test probing the guard has to send a body that parses, or it
passes on the 422 and proves nothing.

### Two traps in the wiring

**`tasks` means two different repositories.** `queue_actions` calls `task`, `cancel_task`,
`release_claim`, `request_stop` and `set_task_params` — those live on `InvestigationRepository`.
`queue_admin` calls `retry_failed` and `clear_pending` — those live on `TaskQueueRepository`.
Both take the argument as `tasks`, so wiring the wrong one type-checks, reads correctly, passes
every test that uses a permissive fake, and fails only when somebody presses Cancel. It was
found by running against the live database; `test_each_dependency_carries_the_methods_its_use_case_calls`
now catches it from the source instead.

**The Telegram login flow is stateful and the state is a process global.**
`account_manager._pending` holds a live Telethon client between `login/begin` and `login/code`,
so a login started through the API can only be finished through the API — not from the console,
which is a different process, and not from a second uvicorn worker. **The deploy unit must stay
single-worker** for those four endpoints to work at all. The code and the 2FA password travel in
a POST body and never a query string, because a query string is written to the nginx access log.

Workers are the opposite and safe: `process_manager` tracks them by **pidfile** in `run/`, so
one started through the API is visible to the console exactly as one started from the Control
Center is.

## Documents and uploads

`GET /api/channels/{id}/report?format=json|html|pdf|docx`. **All four come from one HTML
string** — `generate_channel_report(..., renderer=...)` — so a PDF and a Word file are the same
report differing only in what a recipient can do with them. `html` carries the contact sheet;
only `json` omits it, matching the console's JSON download, which never carried it. A report
that dropped a section depending on its container would not be comparable with itself.

`REPORT_GENERATE` stays withheld from services: this is the document handed to a recipient,
`FORMAT_VERSION` exists so two reports on the same channel are comparable, and those are issued
by a named person. The audit row records the format, the byte count and the section counts —
never the body, which would be a second copy of the evidence.

Serving these needed three things to stop living inside the Investigation view, since a report
that only one screen can build is not a report the API can serve:

| moved to | what |
|---|---|
| `application/channel_case.py` | `build_case_file`, `classify_media`, `file_flag`, `reason_text`, `reasons_norm` — assembly over already-loaded rows, so no I/O |
| `application/exports.py` | the fourteen-column channel CSV |
| `adapters/thumbnails.py` | the contact sheet, which opens blobs and decodes images |

Each old location keeps the name as an alias, following `channel_report`'s `_table =
layout.table`, so every console call site reads exactly as it did.

**Uploads.** `POST /api/search/image` and `/api/search/apk` take a multipart file, hash it in
1MB chunks up to `MAX_UPLOAD_BYTES`, and search the digest. The file is never stored, unpacked
or executed — an APK is measured, not opened. Chunked rather than read whole so a caller cannot
make the process hold a gigabyte before the size check runs, and an empty upload is a 400 rather
than the hash of nothing, which is a real constant and would look like an honest miss. Both are
POSTs because they carry a file, not because they change anything, so a service credential is
allowed exactly as it is for the reverse lookup they are a form of. Each answer states that it
matched the **exact file** — these operators rebuild APKs per affiliate with the referral code
baked in, so a miss is weaker evidence of "unrelated" than it looks.

### A literal suffix must not sit behind a `{param}`

`/api/iocs/wallets.csv` matches `/api/iocs/{kind}` as the literal string `wallets.csv`, so the
JSON route answered first, reported an unknown kind, and the CSV was unreachable — and which one
won depended on the order the routers were mounted in. The CSVs live under `/api/exports/`
instead, and `test_no_path_is_shadowed_by_another_router_s_parameter` fails on any path a
parameter would swallow whole.

## Progress

`GET /api/tasks/{id}/progress` and `GET /api/launches/{launch_id}`. The console shows progress by
re-executing the page every two seconds; over HTTP that is a poll, and these are what it polls.
The response carries `poll_after_seconds` so a client behaves like the page rather than choosing
its own cadence and looking different for no reason.

SSE was considered and not built: it is one more thing to keep alive behind nginx, which here
carries no WebSocket of its own.

**Follow the launch, not the task the launch returned.** A launch against an unknown handle is
one row that becomes two or three — resolve, then possibly join, then fetch — so following only
the first reports the job finished at the moment before the actual work starts. `finished` is
true only when every step is. Verified live against launch `552daf919cca`: resolve DONE, fetch
still running, launch `finished: false`.

Three claims the answer refuses to make, each of which the obvious version makes by accident:

- **`fraction` is null when there is no denominator.** A resolve is one API call with no total.
  A bar that fills to an invented 100% and sits there says the work finished.
- **`claimed` is not `running`.** A worker sets a task CLAIMED before it does anything, and a
  process that dies between the two leaves a row that looks busy forever.
- **Silence is reported as silence.** Past `STALE_AFTER_SECONDS` the answer says how long it has
  been quiet instead of repeating the last count as though it were current. `progress_at` comes
  from the **database's** clock, never a worker's payload: three workers have three clocks, and
  "no update for four minutes" is exactly the reading that must not come from the machine that
  has gone quiet.

And one it does make, because "queued" alone was the failure: `waiting_reason` says *why* a
PENDING row is not moving — pinned to an account at its resolve cap, at the stricter invite cap,
or with no `channel_access` row for the channel. **A pin cannot fall back**, so the queue is
behaving exactly as designed and the row says nothing; the explanation has to be derived from the
roster. That rule left `launcher.py` for `domain/policy/waiting.py`, verified by a differential
over **11,520 (task, roster) pairs — 2,215 of them producing a reason — with zero mismatches**.
`adapters/crawl_budget.with_caps` supplies the ceilings, because the domain may import neither
`account_manager` nor `config`.

## What the sister-project API deliberately does not expose

- **`run`.** Pinned to `default` and on its way out. Publishing it would turn a private
  concept into a contract with other teams.
- **Anything that writes.** The `SERVICE` role holds seven of thirty-four actions. An analyst
  holds eighteen; the eleven they hold that a service does not are precisely what a console is
  for, and every one of them writes or steers the crawl.
- **The report.** `REPORT_GENERATE` produces the document handed to a recipient; those carry
  a person's name.

`POST /api/channels/{id}/recheck` is the one endpoint that spends the crawl's resolve budget.
It is capped per **caller** by `domain/policy/api_limits.py`, because the crawl's own budget is
per crawler account and has no per-caller accounting. Keyed on `username` rather than an id:
the two principals number themselves independently, so service 3 and analyst 3 would otherwise
share a bucket.

`/api/auth/login` and `/api/auth/password` are paced separately, per source address.
`credentials.verify_password` stretches with scrypt at ~32 ms a go, so an unpaced sign-in is CPU
anybody can spend without holding a credential at all. That is the other half of the per-account
lockout in `authenticate`, not a duplicate of it: the lockout stops guessing at one password,
this stops the same guess being sprayed across a hundred usernames. `X-Forwarded-For` is trusted
**only** when the peer is loopback, because the only thing on loopback here is our own nginx —
trusted unconditionally it would let a caller pick their own bucket, and ignored entirely it
would put every analyst behind the proxy in one bucket and lock the console out after ten
attempts by anybody.

## Endpoints

| | |
|---|---|
| `/api/health` | unauthenticated; also the health check |
| `/api/auth/login` | POST; username + password → a session token |
| `/api/auth/password` | POST; replace a password, given the current one. No session needed |
| `/api/auth/logout` | POST; end the session the bearer token names |
| `/api/auth/me` | who the caller is, and what they may do |
| `/api/stats` | corpus denominators — how much of each kind exists |
| `/api/channels` | the roster, filtered and paged; `?q=` searches instead |
| `/api/channels/{id}` | one channel, with its risk provenance |
| `/api/channels/{id}/evidence` | websites, identifiers, images it posted |
| `/api/channels/{id}/messages` | the stored posts |
| `/api/channels/{id}/media` | attachment descriptors |
| `/api/channels/{id}/network` | what it points at, who points back |
| `/api/channels/{id}/peers` | what it shares with named peers |
| `/api/channels/{id}/recheck` | POST; queue a liveness check, rate limited |
| `/api/iocs/{kind}` | one identifier kind across the corpus, paged |
| `/api/search` | the reverse lookup, every kind at once |
| `/api/messages/search` | substring search over message text |
| `/api/images/search` | substring search over OCR text |

Everything that can be large is paged, capped at `MAX_PAGE`, and returns the total the
filter matched beside the slice. 366,533 URLs and 1,275,737 messages are not a response
body, and a caller shown twenty of six hundred has to be told which it is.

## Docs

`/api/docs` serves the generated OpenAPI page; `/api/openapi.json` is the schema a sister
project generates a client from.

`allowed_actions` on `/api/auth/me` is a courtesy for a UI deciding what to draw, exactly as
`nav.specs_for` is in the console. **It is not the enforcement point.** `require()` inside each
use case is, and a client that never calls this must still be refused.


## Documenting the surface

`GET /api/reference` serves what a sister project needs to write a client: FastAPI's own
generated schema, and one thing it cannot derive.

**FastAPI documents everything a signature carries and nothing a guard does.** Paths,
parameters, bodies and responses all come from the code that serves them, so they cannot go
stale. Who may *call* an endpoint does not: `require(actor, Action.X)` lives inside the use
case, which is a rule the signature never sees, so every route looks alike in the generated
document. A caller reading it would conclude a service token can start a fetch.

`reference.py` derives that half by reading the source of each handler and following it into
the use case it calls. A table listing the guard per route was rejected: it is a second copy of
a rule, and the copy is what goes stale when somebody changes the use case.

**The derivation is checked by measurement, not by review.** `tests/test_api_reference.py`
calls every route with a principal holding no permissions and every repository replaced by an
object that raises on use. A route that refuses names its own action, so it proves its own
guard. Measured 2026-08-31: 46 of 89 operations could be made to refuse, **all 46 agreed, and
none conflicted**. The rest are inconclusive rather than unchecked — a handler that opens a
repository before calling its use case reaches the stub first, so the guard never fires. The
count is pinned, so a refactor that quietly reduces what can be measured fails the suite.

That sweep found two real defects. `guard_for` cached on `__qualname__`, and two routers both
name their listing handler `listing`, so `/api/crawlers` was served the guard belonging to
`/api/seeds` — a confident wrong answer. And the console's endpoint list kept its own order of
the routers, guessed from the module names rather than the OpenAPI tags, so every group it did
not recognise scored `-1` from `indexOf` and silently sorted to the top.

**Why not FastAPI's own `/api/docs`.** It is still mounted and still useful from a developer's
machine, but it is not what a sister project should be pointed at:

- Swagger UI loads its script and stylesheet from `cdn.jsdelivr.net`. The host has no
  internet, which is also why `tailwind.config.js` ships no webfont. The page renders blank.
- It takes no credential. `/api/reference` does, so the shape of every administrative write is
  not readable by anyone who can reach the port.
- It cannot say who may call anything, which is the half above.
