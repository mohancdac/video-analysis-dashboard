"""One module per screen.

Each exposes `main()`, which `st.navigation` invokes. Moved here from `app.py` and
`pages/`; `pages/` had to go because Streamlit's directory auto-discovery competes with
`st.navigation`, and while it exists an analyst would still see the Control Center in the
sidebar regardless of role.

Two consequences of that move, both easy to get wrong:

- **No module-level `st.*` calls.** A view module is imported once and its `main()` is
  called on every rerun, so anything at module level runs exactly once — CSS injected there
  would appear on first load and then vanish. Each view holds its stylesheet as a `_CSS`
  constant and injects it inside `main()`.
- **`st.set_page_config` belongs to the entrypoint only.** Streamlit allows it once per
  session, from the script it starts with.
"""
