# `orphaned/` — scripts nothing imports and nothing runs on a schedule

Moved here on 2026-08-25 rather than deleted. Each ran at least once and may still hold a
technique worth keeping; none is reachable from the console, the worker or any service unit.

| File | What it did | Why it is here |
|---|---|---|
| `merge_runs.py` | Merged every per-run schema into `public` for the single-dataset move. | Done, and it cannot meaningfully run again. Kept for the record of **how** it was verified: 251,019 messages and 2,136 channels against an independently computed union, rehearsed in a rolled-back transaction. It also documents the `account_id` remapping landmine — the same phone number was id 1 in `freshrun` and id 3 in `public`, an exact swap, so any future cross-schema copy has to remap or it silently mis-attributes every `access_hash`. |
| `export_graph.py` | Wrote the channel graph out as CSV/JSON. | Nothing imports it and the console exports the same data. Depended on `db_pg.set_active_run`, which no longer exists. |
| `backfill_channel_full.py` | Backfilled `GetFullChannel` bios and member counts. | A one-off that has run. Also depended on `set_active_run`. |
| `settle_known_resolves.py` | Marked resolve tasks settled where the target was already known. | The only script referenced in no document anywhere. |

## Before running anything here

These are not maintained and two of them called APIs that have since been removed. Read the
file first, and dry-run inside a transaction you roll back — the rule the live `scripts/`
follow and these predate.

Nothing in `crawler/` may import from this directory; `.importlinter` has no contract for it
because there is nothing here to import.
