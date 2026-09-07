"""A minimal Streamlit app for driving the login gate under AppTest.

Deliberately not the real `app.py`: the point is to exercise the gate on its own, before
the entrypoint is restructured, so the login tests do not also depend on the dashboard
loading 2000 channels out of Postgres.

`tests/test_login_gate.py` replaces `login.registry_scope` with a fake before running this,
so no database is involved.
"""

import streamlit as st

from crawler.presentation.streamlit import context, login

actor = login.gate()

if actor is None:
    st.stop()

login.render_account_sidebar()

st.title("Signed in")
st.write(f"actor:{actor.username}")
st.write(f"role:{actor.role.value}")
st.write(f"run:{context.selected_run()}")
