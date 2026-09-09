"""Presentation: the HTTP API, the console it serves, and the CLI entry points.

Handlers parse a request and call one use case; they do not contain rules. In particular,
hiding a screen from an analyst is navigation, not authorization -- the check that actually
protects a destructive operation lives in its use case, where every caller meets it.

The console itself is a browser application under `web/`, built to static files and served by
`api/spa.py`. There are no views in Python: Streamlit was retired on 2026-09-09.
"""
