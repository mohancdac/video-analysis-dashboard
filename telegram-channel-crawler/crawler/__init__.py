"""Telegram channel crawler, organised in layers.

The dependency rule: inner layers know nothing about outer ones.

    presentation   the HTTP API and the console bundle it serves, CLI entry points
    adapters       Postgres repositories, Telethon, HTTP
    application    use cases — one per thing the system does
    domain         entities, extraction, classification, policy (stdlib only)

Nothing enforces this at runtime, so it is enforced in CI by import-linter
(`.importlinter` at the repo root, run with `lint-imports`). If a contract fails
the layering is wrong, not the contract.

Migration is in progress: the flat top-level modules (db_pg, worker, app, ...) are
still authoritative for everything not yet moved in here. `crawler.domain` and
`crawler.application` are forbidden from importing them, so the core stays clean
while the outer layers move across gradually.
"""
