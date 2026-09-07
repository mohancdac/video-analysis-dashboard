"""The Streamlit UI.

Views render and collect input; they call use cases rather than containing rules. Per-user
state lives in `context.py`, never in a module global — Streamlit serves every browser
session from one Python process, so a module global is shared by everyone connected.
"""
