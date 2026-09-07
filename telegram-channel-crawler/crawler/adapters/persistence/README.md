# `crawler/adapters/persistence/` — the databases

| Directory | Contents |
|---|---|
| [`postgres/`](postgres/) | The operational store and the four global schemas. Everything is here. |

**Postgres is the only store.** ClickHouse was in the system until 2026-08-10, in the flat
module `db_ch.py`. The server was never started, and the setting `USE_CLICKHOUSE` had the
default value `"true"`, so each read gave an empty list. The Dashboard showed that empty list
as a search result and called it a PostgreSQL fallback. There was no fallback.

Do not add a second store here without a measurement that shows Postgres cannot do the work.
Reverse Lookup answers a search across 350,000 selectors in about 0.3 seconds.
