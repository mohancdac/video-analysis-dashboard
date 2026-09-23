"""One-time maintenance commands, run deliberately by an Admin.

Nothing here is wired into application startup or any background job --
each module is executed on purpose, via `python -m`, and every one of
them defaults to a dry run.
"""
