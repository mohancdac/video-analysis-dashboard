# `intel/` — the search index

The `intel` schema is the index that the Reverse Lookup page reads. It is a **projection**.
It holds no evidence of its own.

| Module | Contents |
|---|---|
| `schema.py` | The DDL: `selectors`, `entities`, `observations`. |
| `intel_projection.py` | Build `intel` from the tables of the run. |
| `intel_lookup_repository.py` | Reverse lookup over any selector kind. |
| `intel_website_lookup_repository.py` | The website lookup, answered from `intel`. |

The design note is [`docs/unified-index.md`](../../../../../docs/unified-index.md).

## The shape

Three tables join on the **selector**, and not on the entity.

```
selectors      one row for each normalised identifier (a domain, a wallet, a phone number)
entities       one row for each thing that has identifiers (a Telegram channel, a website)
observations   one row for "this entity used this selector, at this time"
```

A Telegram channel, a website and an APK meet through the thing that they share. They do not
meet through a resolution of entities. This is the reason for the shape: a person can join on
a UPI ID with confidence. A person cannot join two channels because they look similar.

Current size: 322,124 selectors and 393,248 observations.

## WARNING: a projection needs something to rebuild it

The projection stopped for three days. `project_run("default")` raised
`no such run schema: 'default'`. The move to one dataset put `default` inside `public`, but
`_safe_schema` looked for a schema with the name of the *run*.

Nothing else rebuilt the index. The Reverse Lookup page answered each question from a frozen
copy. That copy was missing **33% of the domains, 25% of the URLs, 41% of the phone numbers
and 42% of the channels**.

**Nothing about the use of the page could show this.** A value that the index does not hold
and a value that the crawl never collected both give the same result: nothing. A user found
it, because the user knew one phone number that had to be there.

The repairs:

- Resolution now goes through `db_pg.schema_for_run`. That is the one definition of where a
  run lives. `tests/test_intel_projection.py` holds it in place.
- A worker rebuilds the index every `INTEL_REFRESH_SECONDS` (900 by default). It takes a
  `pg_try_advisory_lock`, so only one of the three workers does the work and the others
  continue to crawl. A full projection takes 15 to 19 seconds.
- `scripts/refresh_intel.py` covers the remaining cases.

**A rebuild that a person must remember is a rebuild that stops.** That is the property that
failed. The SQL was correct.

## A kind that you declare but never project is worse than no kind

The page offers the kind. The lookup returns nothing. That looks the same as an honest miss.
`image_sha256` was in this state for some weeks.

To add a selector kind, do these four steps:

1. Add the constant and the normalisation rule to `domain/policy/selectors.py`.
2. Teach `detect()` to recognise the kind when a person pastes it.
3. Project the kind in `intel_projection.py`, in `_SELECTOR_SOURCES`.
4. Check if the Reverse Lookup page needs a control. A person cannot type a hash from memory,
   so images and APKs get an upload box.

`tests/test_intel_projection.py` asserts that `projection._SELECTOR_SOURCES` and
`sightings._MESSAGE_SOURCES` cover the same kinds. A kind in one and not the other is either
indexed with no path back to its messages, or the opposite.

## The projection carries the effective verdict

`intel_projection.py` reads `effective_risk_score` and `effective_classifier_result`. It does not
read the columns of the classifier. It also writes `risk_source` and `risk_set_by` into
`attrs`.

The reason: an analyst who raises the risk of a channel must see that change on the Reverse
Lookup page. Before this, the escalation stopped at the page where the analyst typed it.
