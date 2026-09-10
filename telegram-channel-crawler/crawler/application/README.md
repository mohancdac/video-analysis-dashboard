# `crawler/application/` — the use cases

There is one module for each thing that the system does. **Each guarded operation is here.**

**This layer does no input and no output of its own.** It receives repositories as keyword
arguments. It never opens a connection. Contract 3 in `.importlinter` makes this check.

To build a string is not input or output. `channel_report_use_case.py` composes HTML here, and this is
correct.

## The 18 modules

### The analyst does these

| Module | Purpose |
|---|---|
| `investigation_actions_use_case.py` | Re-fetch a channel, re-score it, set the risk, check the status. |
| `channel_report_use_case.py` | The channel report. One fixed format, each time. |
| `search_report_use_case.py` | The search report. What a person asked, what came back, what did not. |
| `report_layout.py` | The layout parts that both reports share. |
| `universal_search_use_case.py` | One search across each selector kind, down to the message. |
| `lookup_selector_use_case.py` | Reverse lookup on one selector. |
| `reverse_lookup_use_case.py` | From a website to the channels that promoted it. |
| `add_seed_use_case.py` | Add a seed channel. |

### The admin does these

| Module | Purpose |
|---|---|
| `analyst_admin_use_case.py` | Create a login, deactivate it, change a role, reset a password. |
| `telegram_accounts_use_case.py` | Manage the Telegram accounts that the crawler uses. |
| `worker_control_use_case.py` | Start and stop the workers. |
| `queue_admin_use_case.py` | Retry the failed tasks. Clear the pending queue. |
| `crawl_settings_use_case.py` | Change the crawl knobs. |
| `reclassify_use_case.py` | Score each channel again from the stored evidence. |
| `run_admin_use_case.py` | The run lifecycle: create, reset, clone, delete. |
| `ocr_service_use_case.py` | What an OCR desktop can do, and what happens when it does. |

### The system does these

| Module | Purpose |
|---|---|
| `authenticate_use_case.py` | Sign in. |
| `session_control_use_case.py` | Open, restore and end a sign-in session. |

## The shape of a use case

```python
def set_risk(actor, run, channel_id, *, classification, score, reason,
             investigation, audit=None):
    require(actor, Action.CHANNEL_RISK_OVERRIDE)   # first line, always
    score, reason = risk.validate(classification, score, reason)
    before = investigation.risk_row(channel_id)
    investigation.set_manual_risk(channel_id, classification, score, reason, actor.username)
    if audit:
        audit.record(actor, Action.CHANNEL_RISK_OVERRIDE, ...)
```

Four properties are necessary:

1. **`require` is the first line.** It comes before any check of the input. A caller without
   permission must get "not permitted". The caller must not get a parse error, because that
   suggests the operation was otherwise possible.
2. **The dependencies are keyword arguments.** `*, investigation, audit=None`. The use case
   never opens a connection. `presentation/api/deps.py` builds them.
3. **The audit log receives the result, and also the refusals.** For anything that replaces a
   value, record the old value together with the new one.
4. **A test proves that the refusal does not reach the repository.** A check that happens
   after the delete is decoration. Each guard test asserts `calls == []`.

> **WARNING: Never put a credential into an audit record.** Login codes, 2FA passwords and
> `api_hash` all go through these modules. They are absent from each `detail` field on
> purpose. Record *if* an account has its own API credentials. Do not record what they are.
>
> The same rule is true for a report. An audit row records that the system made a document.
> It does not hold a second copy of the evidence in that document.

## The reports have one definition

`channel_report_use_case.py` owns the format of the channel report. `search_report_use_case.py` owns the format
of the search report. `report_layout.py` owns the parts that both use: the table, the field
list, the section and the empty marker.

The layout was extracted, not copied. Two sets of parts become different, and the difference
is invisible, because the tables only stop matching between documents that a person compares.

**A section is never moved and never removed.** An empty section says that it is empty. A
missing section and an empty section mean different things to a person who works through a
stack of reports.

`FORMAT_VERSION` is printed on the document. Increase it when a change to the layout makes
two reports impossible to compare. The channel report is at 2.1.

**PDF and Word are renderers, not reports.** `generate_channel_report(..., renderer=...)`
builds the HTML one time. `ChromePdfRenderer` and `DocxRenderer` turn that HTML into a file.
A Word writer that walked the case file by itself would be a second definition of the format,
and the two would become different.

## The search report exists to report absence

A search that looked at nine kinds and found nothing in seven of them is a finding. A
document that lists only the hits looks the same as a document from a search that never
looked at those kinds.

Therefore each section appears. An empty section says that it is empty. A section that the
search **did not look at** says that instead, which is a much weaker claim. The document
carries the query, the person who ran it, the time, the dataset, and how many indexed values
existed at that moment.

## `launch_investigation_use_case.py` — to read one channel that a person names

One request that becomes two or three queue rows: identify the channel, join it if it is
private, then read it. The analyst describes the **fetch**. If Telegram must identify the
channel first, the description travels on the resolve and the worker copies it to the fetch
that the resolve creates (`worker.followup_params`). Without this, a request with careful
settings becomes a usual 300-message pass, and nothing shows that it changed.

**There is no new `Action`.** Two that exist are exactly correct, and analysts have both:
`CHANNEL_REFETCH` for the fetch, which each launch ends with, and `CRAWL_REQUEST` for the
resolve before it. The second check occurs only on the path that resolves. A third Action
would put a capability that analysts already have behind a name that no person gave them.

**To name an account is a schedule decision, not a new capability.** Each account already
crawls for an analyst. To select one decides which hourly budget pays and which account gets
more exposure to a ban. The system records the choice. To refuse it would stop an analyst who
knows that only account 3 joined a private channel.

A numeric channel id that the dataset does not know is refused, with the reason. A resolve
cannot help: `get_entity` on a bare id needs an access key that Telegram issues for each
account, and no account here has one. The failure reads as "the channel is gone", which is not
true, so the system does not put work in the queue that can only fail.

Each launch carries a `launch` id. The tasks keep it as they move from resolve to join to
fetch, and the page uses it to follow the full chain. A join on the channel id cannot work,
because a resolve has no channel id — that is the thing that it exists to learn.

### A launched target is a nomination, not a seed

Two different questions, and one table was answering both.

`crawl_tasks` says if the system works on something now. `crawl.seeds` says **who asked for
it, when, how many times, and what became of it**. The registry stays after the run ends and
after Telegram removes the channel — which is the moment that a history from live data is not
possible to make.

Before this, only the Seeds page wrote to the registry. Thus a channel that an analyst
investigated looked the same as a channel that no person ever named.

A launch now records the nomination. It also reports a nomination from before: "asha nominated
this target on 06 Aug". Two analysts who name the same channel is the least expensive
corroboration that the system has.

**The priority does not change.** A seed goes into the queue at `ADMIN_SEED` (20) and steers
the crawl. A launch stays at `ANALYST_REQUEST` (30), which is higher and has a different
meaning: a person waits on a page now. To record who asked and to select a priority are two
decisions. To make them one decision would turn a single question from an analyst into a
permanent crawl root, because `load_seeds` puts each QUEUED row of the registry back into the
queue at **each worker start**.
