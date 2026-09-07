# `crawler/adapters/persistence/postgres/` — the repositories

The split is by aggregate, not by table. A repository wraps one connection. It does not own
that connection.

## The modules at this level

| Module | Contents |
|---|---|
| `connection.py` | Connections with an explicit scope. Each caller names its run. |
| `tasks.py` | The crawl queue. Counts, recent tasks, failures, and the administrative writes. |
| `investigation.py` | The analyst actions on the Investigation page, the manual risk columns, the suppression list, the fetch history and the backup claims. |
| `channels.py` | The channel roster. Reads only. Every read resolves the analyst override through the generated `effective_*` columns. |
| `messages.py` | Stored messages for one channel: the count, the window, and the attachments on them. Reads only. |
| `channel_evidence.py` | What one channel posted: websites, financial and contact identifiers, images, and what it shares with its peers. Reads only. |
| `graph.py` | The reference graph: edges out, edges in, ref-key resolution, node rows, whole-run aggregation. Reads only. |
| `ioc_rollup.py` | Whole-run IOC rollups for the Dashboard. Reads only. |
| `crawl_stats.py` | The Control Center's monitoring counts for one run, in one read. Reads only. |
| `seeds.py` | Put a seed target into the queue. |
| `accounts.py` | The Telegram accounts of the crawler. These are phone numbers, not analyst logins. Also who can read a given channel, because `channel_access` is keyed by account. |
| `websites.py` | Which channels promoted a website. |
| `sightings.py` | Where a selector was posted: the message, not the count. |

## The four global schemas

| Directory | Schema | Contents |
|---|---|---|
| [`registry/`](registry/) | `registry` | The analysts, the sessions, the audit log, the sister-project credentials. |
| [`intel/`](intel/) | `intel` | The search index across each source. |
| [`media/`](media/) | `media` | One row for each blob, plus the OCR state and the desktop roster. |
| [`crawl/`](crawl/) | `crawl` | The permanent seed registry. |

These four are global on purpose. They are not one schema for each run. The text in an image
does not change with the crawl that found the image, and an analyst does not belong to a run.

## Why `connection.py` exists

Four operations opened their own connection before, with no run parameter. They acted on the
run that the process variable `_ACTIVE_RUN` held at that moment.

Streamlit serves each browser session from one process. An analyst who looked at one run
could therefore clear the queue of a different run.

Now the caller passes the connection, and `run_connection` needs its run. The schema is
always something that a caller selected deliberately.

## A repository must be able to read what it writes

Two of these were half a repository until 2026-08-10, and the missing half was in `db_pg`:

- `WebsiteLookupRepository` could read `url_status` and could not write it. The page showed a
  verdict that this repository had no way to record.
- `InvestigationRepository` could suppress a domain and remove the suppression, and could not
  list what was suppressed.

Seven read models moved in from `db_pg` that day, each with exactly one caller, each into the
repository that already owned its aggregate. A differential ran the old function and the new
method over the same connection: 22 comparisons over live data, and each result was equal.

Watch for this shape. A repository that can change a thing that it cannot read back is a
repository that a page must go around.

## Some adapters send the work to `db_pg`, on purpose

`SeedRepository` sends the work to `create_resolve_task_if_new`. `InvestigationRepository`
sends the work to `request_refetch`.

Those functions hold rules that the crawler needs: the task priority, and the check for a
fetch that is already open. Two copies of a rule become different with time. Leave them as
they are until the correct repository exists.

## `sightings.py`

This module reads **back** from a selector that matched, into the message tables of the run.
It answers the question "which message contained this domain".

`intel.observations.evidence` exists for exactly this pointer. It is `{}` on each of the
393,248 rows. The system considered a fill of that column and rejected the idea. The index is
not a second copy of the evidence, the message IDs would need a new projection after each
crawl, and the join costs 0.13 seconds.

`sightings.py` matches the **normalised** value in the index against the serial IDs in the
link tables. It filters the raw column first with `ILIKE` and normalises only the rows that
pass. A measurement across nine (query, kind) pairs and 31,000 value IDs showed no loss, and
this method is 7 times faster than a normalisation of all 132,763 URLs.

## One function puts a human-chosen target into the queue

`SeedRepository.queue`. The Seeds page and the Investigation launch panel both use it. They
are different only in the `origin` and in whether a fetch window travels with the task.

`InvestigationRepository.queue_resolve` for a short time did this itself and called
`create_resolve_task_if_new` directly. The copy had **one line less**: it did not write the
observation. That line tells `worker.resolve_is_invite` if a target is an invite hash or a
public handle. Without it, the worker estimates from the shape of the string, and an invite
hash of 16 characters looks the same as a usual username. A request from an analyst failed with
`No user has "iulh62a9wfjknzjl" as username`, which reads as "the channel is not there".

Two copies of one rule, one line different. Thus: no copy.
