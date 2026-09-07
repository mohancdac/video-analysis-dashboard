"""Application layer: one module per use case — a thing the system does.

A use case orchestrates. It takes the actor plus its dependencies, enforces the rules
that must hold for *every* caller, and delegates the actual work to domain policy and
to repositories.

This is where authorization belongs. A permission check in a Streamlit view protects
that view; the same check in a use case protects every caller of it, including the CLI
scripts and whatever view gets written next month.

May import `crawler.domain`. May not import adapters, Streamlit, psycopg2, telethon, or
the legacy top-level modules.
"""
