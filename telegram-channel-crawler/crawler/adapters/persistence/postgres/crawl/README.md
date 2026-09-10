# `crawl/` — the seed registry

The `crawl` schema holds `seeds`. A seed is a permanent root of the crawl, so it must outlive
any one run.

| Module | Contents |
|---|---|
| `schema.py` | The DDL for `crawl.seeds`. |
| `seed_registry.py` | The registry: add a seed, record its result, list the seeds. |

## What a seed row holds

The identifier, the kind, who added it and when, how many times a person submitted it, the
status, the resolved channel ID, `last_error`, the campaigns and a note.

The count today is 277.

## WARNING: a terminal path must settle the seed

`SeedRegistry.mark_by_identifier` had one caller: the success path of `RESOLVE_ENTITY` in
the crawl worker. Nothing marked a seed when the resolve failed, when the target was a bot or a
person, or when the system never made a task.

The result was that **151 seeds showed "waiting" and not one of them was waiting.** Between
them they had 0 PENDING and 0 CLAIMED tasks. Each one had finished. Nobody told the registry.

The true results were:

| Count | Result |
|---|---|
| 106 | The resolve failed permanently. A dead handle, an expired invite, or not a channel. |
| 15 | A bot handle. `create_resolve_task_if_new` refuses a name that ends with "bot", so the system never made a task and nothing could settle the seed. |
| 12 | The system already held the channel or one of its old handles. |
| 11 | The target was a Telegram user, not a channel. |
| 7 | The invite was already joined, or policy skipped it. |

The 15 bot handles are the most interesting. Nothing could settle them, by construction. The
scheduler refused them correctly, and nothing closed the loop back to the seed.

The repairs:

- The worker settles a seed on each terminal path, with a reason. `settle_seed` catches
  its own errors, because the bookkeeping of a seed must never fail a crawl.
- `scripts/settle_seeds.py` filled in the old rows from evidence that the database already
  held. **A seed with no evidence stays as it is**, because "waiting" is the honest answer
  for a seed that nobody has tried.
- The Seeds page shows the column as **Why**, not as **Error**. Most of these are not errors.
  A bot handle, or a channel that the system already holds, is an ordinary result.
