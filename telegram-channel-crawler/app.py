"""Entrypoint.

Deliberately thin: page config, the login gate, a role-appropriate page list, run it. The
dashboard that used to live in this file is now
`crawler/presentation/streamlit/views/dashboard.py`, alongside the two pages that were in
`pages/'.
"""

import streamlit as st

st.set_page_config(
    page_title="Telegram Channels Network crawling Dashboard",
    layout="wide",
    initial_sidebar_state="expanded",
)

from crawler.presentation.streamlit import login, nav, shell  # noqa: E402

# Streamlit only accepts set_page_config before any other st.* call, and importing these
# modules pulls in the views. Hence the deliberate import-after-config and the noqa.

actor = login.gate()
if actor is None:
    st.stop()

login.render_account_sidebar()

# The dataset picker is shell chrome, not an admin control: viewing any run is
# analyst-permitted, and it used to live only in the admin-only Control Center — so an
# analyst had no way to switch at all.
shell.render_run_selector(actor)

pages = nav.pages_for(actor)
if not pages:
    st.error("Your account has no pages assigned. Ask an admin to check your role.")
    st.stop()

st.navigation(pages).run()
