"""The `registry` schema: global, cross-run, and eventually cross-platform.

Holds analysts, the audit log, and later the entity and case registries. Deliberately
contains **no foreign keys into any run schema** — the link to crawl data is a soft
`(platform, entity_key)` tuple. That keeps the option of moving the registry to its own
database behind a single connection string, and lets it describe platforms whose schema
does not exist yet (APK, web, iOS).

Split per aggregate from the start. `db_pg` grew to 1,868 lines because storage,
scheduling policy and several use cases all landed in one module; a single `registry.py`
covering six tables would repeat that.
"""
