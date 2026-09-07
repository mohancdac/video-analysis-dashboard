"""Adapters: everything that talks to something outside this process.

Postgres repositories, the Telethon client, HTTP link checking, process
control. Adapters depend inward on domain and application; nothing inner depends on
them.

Two distinct kinds live here, and they are not the same shape:

- **Repositories** serve the write side. They deal in aggregates (a Channel and the rows
  that must change with it) and are what use cases are given.
- **Query services / read models** serve the read side. They return flat rows shaped for
  one screen, joining across whatever tables that takes. Forcing a dashboard through
  aggregate repositories would mean loading thousands of aggregates to render a table.

Keeping them separate is intentional, not a shortcut.
"""
