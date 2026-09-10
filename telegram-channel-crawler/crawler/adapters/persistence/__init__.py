"""Persistence adapters: Postgres. ClickHouse was removed on 2026-08-10.

Postgres is split per aggregate rather than per table — one module for the rows that must
change together, each named for the repository it holds. The split exists to keep storage,
scheduling policy and use cases apart: one module holding all three is what forces a domain
import inside a function body to dodge a cycle.
"""
