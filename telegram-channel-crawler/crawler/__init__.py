"""Telegram channel crawler, organised in layers.

The dependency rule: inner layers know nothing about outer ones.

    presentation   the HTTP API and the console bundle it serves, CLI entry points
    adapters       Postgres repositories, Telethon, HTTP
    application    use cases — one per thing the system does
    domain         entities, extraction, classification, policy (stdlib only)

Nothing enforces this at runtime, so it is enforced in CI by import-linter
(`.importlinter` at the repo root, run with `lint-imports`). If a contract fails
the layering is wrong, not the contract.

The crawl worker is `presentation.cli.crawl_worker`: a composition root that binds a
Telegram client to the use cases in `crawler.application`, run with `python -m`.
`crawler.domain` and `crawler.application` may not import the flat top-level modules
(`config`, `account_manager`), so the core cannot pick up their coupling.
"""
