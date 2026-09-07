"""Presentation: Streamlit views and CLI entry points.

Views render and collect input. They call use cases; they do not contain rules. In
particular, hiding an admin page from an analyst is navigation, not authorization — the
check that actually protects a destructive operation lives in its use case.
"""
