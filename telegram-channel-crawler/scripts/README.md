# `scripts/` — the one-time passes

Each script here reads data that the system already holds and writes a correction. **No
script deletes evidence.** Each one is safe to run more than one time.

**Each script has a `--dry-run` option. Use it first.** The script writes, reports what
changed, and then rolls the transaction back.

| Script | Purpose |
|---|---|
| `refresh_intel.py` | Build the `intel` index again from what the crawl has collected. |
| `settle_seeds.py` | Give each stuck seed the result that it already had. |
| `backfill_task_errors.py` | Give a failed task a reason, where the database still knows one. |
| `rescan_phones.py` | Extract the phone numbers again from each message that the system holds. |

## `refresh_intel.py`

```bash
.venv/bin/python scripts/refresh_intel.py --dry-run
.venv/bin/python scripts/refresh_intel.py
```

A worker rebuilds the index every `INTEL_REFRESH_SECONDS` (900 by default). This script
covers the cases that the worker does not: no worker is running, a person changed a
normalisation rule, or an operator prefers cron.

A full projection takes 14 to 19 seconds.

## `settle_seeds.py`

151 seeds showed "waiting" and not one of them was waiting. Between them they had 0 PENDING
and 0 CLAIMED tasks.

This script reads the evidence that the database already holds, in this order of authority: a
known channel, then the kind in the skip list, then the status of the last task, then the
rule for a bot handle.

**A seed with no evidence stays as it is.** "Waiting" is the honest answer for a seed that
nobody has tried.

## `backfill_task_errors.py`

338 failed tasks carried no reason. 238 of them are `RESOLVE_ENTITY` tasks whose target is in
the skip list with `kind='dead'`. That entry comes from exactly one place in the code, so it
is proof that the task ended in the permanent-failure handler.

The text that this script writes says **in itself** that a person reconstructed it. The
timestamp is `finished_at`, not the present time. If it used the present time, each old
failure would look like it happened this afternoon.

The 100 `FETCH_HISTORY` failures stay empty. Nothing records why a fetch failed, and "unknown
error" written as a reason stops a person from looking.

## `login.py`

```bash
.venv/bin/python scripts/login.py
```

An interactive Telethon login for a new account. It asks for the code on stdin, so
it must be run by a person at a terminal — a worker cannot answer that prompt.

## `merge_runs.py` — moved

It merged each run schema into `public` and dropped the others. That work is complete and it
cannot meaningfully run again, so it moved to [`orphaned/`](../orphaned/) on 2026-08-25 with
the rest of the per-run machinery. The warning it carries went with it, and it is the reason
the file was kept rather than deleted:

> **`account_id` means a different account in a different run.** In `freshrun` ID 1 and in
> `public` ID 3 were the same phone number — an exact swap. Any future copy between schemas
> must remap the account IDs, or every `access_hash` goes to the wrong account, quietly.
