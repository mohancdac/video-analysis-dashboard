# `crawler/adapters/persistence/` — the databases

| Directory | Contents |
|---|---|
| [`postgres/`](postgres/) | The operational store and the four global schemas. Everything is here. |

**Postgres is the only store.** Do not add a second one without a measurement that shows
Postgres cannot do the work. A store that is configured but not running answers every read
with an empty list, and an empty list renders as "nothing found" — which is the same thing a
correct search says, so nobody sees the difference.
Reverse Lookup answers a search across 350,000 selectors in about 0.3 seconds.
