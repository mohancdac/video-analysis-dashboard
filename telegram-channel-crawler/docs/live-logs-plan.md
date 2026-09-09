# Watching the whole system run: what to build, and what not to

**Status: assessment, nothing built.** The ask was "every activity, every API call and
response, in separate terminals, admin only, so any failure can be diagnosed."

The short answer: **most of it already exists in three places and is not on one screen.** The
part that does not exist -- request and response *bodies* -- is the part that must not be built
as asked, because it would put credentials and evidence in a log.

---

## 1. What is already recorded

Measured 2026-09-09 on the live box.

| Stream | Where | Volume | Reaches the console? |
|---|---|---|---|
| Every HTTP request: IP, method, path, status, bytes, referer | `/var/log/nginx/access.log`, rotated daily, 4 kept | **121 requests today** | no |
| API errors and tracebacks | `journalctl -u telegram-crawler-api` | 0 in 7 days | no |
| Crawl activity per account | `run/crawler_worker_<session>.log` | ~2,000 lines/worker/day | **yes** -- Control Center |
| OCR readers | `run/ocr_local_<n>.log` | ~280 KB | **yes** |
| Result delivery | `journalctl -u complaint-dispatch` | 966 lines/7 days | no |
| Who did what, and to what | `registry.audit_log` | 1,556 rows, 5 actions yesterday | partly |
| Why a task failed | `crawl_tasks.last_error` / `progress` | per task | yes, on the task |

**The system is not quiet, it is scattered.** Four of these seven are already tailed by a
component built for exactly this (`web/src/components/LogTail.tsx`).

## 2. The one real gap, and one flag that closes half of it

`deploy/telegram-crawler-api.service` runs uvicorn with `--log-level warning`. That suppresses
its access log, which is why the unit journal holds 26 lines a day and none of them is a
request. Dropping to `info` gives, in journald, with no code:

- every request with its status and duration,
- every unhandled exception with its traceback and the path that caused it.

That is the difference between "nothing is recorded" and "everything except bodies".

## 3. What must NOT be logged, and why the ask has to change shape

"All responses received" means bodies. Bodies here carry:

- `Authorization: Bearer tgc_...` on every service call, and the session cookie on every
  console call;
- login codes and 2FA passwords, which pass through `/api/telegram-accounts/.../login/*`;
- `api_hash` for a crawler account;
- the evidence itself -- message text, phone numbers, a whole channel report.

`CLAUDE.md` states the rule this breaks: **never put a credential in an audit entry**, and
never a second copy of the evidence in a log. A body log is that rule with a different file
name. Redaction by field name is not an answer either: it is a list somebody has to maintain,
and the day it is wrong is the day a token is written to disk in clear.

**So: metadata always, bodies never.** Method, path, status, duration, actor, request id --
enough to reconstruct what happened and who did it, never enough to leak what was in it.

## 4. What to build (the version worth building)

### 4.1 One `X-Request-Id`, threaded

A middleware that mints a request id, puts it in the response header, and includes it in the
audit row for anything that writes. That is the only new *concept*, and it is what turns three
separate logs into one story: nginx line, journald traceback, audit row, all carrying the same
id.

~30 lines. It is also the only piece here that a person diagnosing a failure genuinely cannot
work around today.

### 4.2 A Diagnostics tab in the Control Center, admin only

Reuses `LogTail` and the offset-tailing contract `/api/workers/{session}/log` already
implements -- polling, not streaming, for the reasons written at that component: an analyst
leaves this open for hours, and a stream holds a connection per open panel per viewer.

Four panes, because these are four different questions:

| Pane | Source | The question it answers |
|---|---|---|
| **API traffic** | nginx access log | who is calling what, and what came back |
| **API faults** | `journalctl -u telegram-crawler-api -p warning` | what broke, with the traceback |
| **Delivery** | `journalctl -u complaint-dispatch` | did results reach the tracking tool |
| **Crawl** | the existing worker tails | what the accounts are doing |

One new endpoint, `GET /api/diagnostics/{stream}/log`, with the same `offset` / `rotated` /
`skipped` / `missing` contract the worker log already uses. **The stream name is matched
against a fixed table, never turned into a path** -- the same rule `worker_log` follows, and
the reason it is safe today.

Reading `journalctl` needs no privilege change: `vedant` is in `adm`, which is also what makes
the nginx log readable. If that ever stops being true, the answer is a group, not a `sudo`.

### 4.3 Admin only, in the use case

`Action.VIEW_DIAGNOSTICS`, admin-only by default like every new action, checked in the use case
rather than in the route. Not because the pages are secret, but because these logs carry IP
addresses, analyst usernames and channel identifiers, and that is a different audience from an
analyst working a case file.

## 5. What NOT to build

- **A log database.** 121 requests a day. `grep` over a rotated file answers every question a
  table would, and a table is a schema, a retention policy and a migration.
- **Streaming (SSE/WebSocket).** Polling is already proven here and survives a laptop sleeping.
  h2 is off in nginx for the Streamlit console, which is exactly the kind of interaction a
  streaming endpoint would have to be checked against.
- **Structured JSON logs and a shipper.** For one box and one operator, this is infrastructure
  for a problem nobody has.
- **Request/response bodies.** See §3.

## 6. Is it worth it

**Partly, and the cheap half is worth more than the expensive half.**

- `--log-level info` and reading the nginx log: **20 minutes**, and it closes most of "we
  cannot see what happened".
- The request id: **half a day**, and it is the piece that cannot be reconstructed later.
- The Diagnostics tab: **a day**, mostly reuse.
- Everything in §5: **weeks**, and it makes the system harder to reason about, not easier.

Against that, the failures actually met in the last month were: a systemd unit with a stale
path, a service killed by its own restart, an unauthenticated callback, a percent-encoded link
refused, a join that never matched a lowercased identifier. **Every one was diagnosed from
`journalctl` and a database query in under ten minutes.** None of them would have been found
faster by a live log terminal; three of them were found faster by reading the code.

That is the honest case: build §4.1 and §4.2 because a person on call at 3am should not have to
know which of seven files to open. Do not build a logging platform for a system that serves a
hundred requests a day.

## 7. Stages

| # | Stage | Done when |
|---|---|---|
| 1 | uvicorn at `--log-level info` | requests and tracebacks appear in `journalctl -u telegram-crawler-api` |
| 2 | `X-Request-Id` middleware, id in the audit row | one id ties a nginx line to a traceback to an audit row |
| 3 | `Action.VIEW_DIAGNOSTICS`, admin only | an analyst is refused in the use case, not hidden in the nav |
| 4 | `GET /api/diagnostics/{stream}/log` | fixed stream table; a name outside it is 404, never a path |
| 5 | The Control Center tab, four panes | a failure is diagnosable without ssh |
| 6 | Docs | `deploy/README.md` says which stream answers which question |
