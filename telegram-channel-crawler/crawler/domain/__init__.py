"""Domain layer: what the system is about, independent of how it is stored or shown.

Hard rule, checked in CI: **stdlib imports only**. No psycopg2, no telethon, no
streamlit, no requests, and none of the legacy top-level modules. If something in here
needs data from outside, it takes it as an argument or declares a port in
`crawler.domain.ports` for an adapter to implement.

The payoff is that everything here is testable with plain function calls — no database,
no network, no Streamlit session.
"""
