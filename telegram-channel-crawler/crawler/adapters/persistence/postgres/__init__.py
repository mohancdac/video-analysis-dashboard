"""Postgres adapters, split per aggregate rather than per table.

Two connection scopes, both from `connection.py`: `run_connection(run)` for one crawl
dataset, `registry_connection()` for the global registry. Neither has an ambient default.
"""
