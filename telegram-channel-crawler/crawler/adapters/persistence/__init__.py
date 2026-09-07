"""Persistence adapters: Postgres. ClickHouse was removed on 2026-08-10.

Postgres is split per aggregate rather than per table — one module for the rows that must
change together. The 1,868-line `db_pg` module is the counterexample this structure
exists to avoid: storage, scheduling policy, and several use cases in one file, to the
point that `reclassify_run` had to import the domain from inside a function body to dodge
an import cycle.
"""
