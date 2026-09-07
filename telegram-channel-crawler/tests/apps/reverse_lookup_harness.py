"""Harness for driving the Reverse Lookup page under AppTest.

Not the real `app.py`: the login gate and the run selector are covered by their own tests, and
the repository is stubbed by the test so this needs no Postgres.
"""

import streamlit as st

from crawler.domain.entities.analyst import Analyst, Role
from crawler.presentation.streamlit import context
from crawler.presentation.streamlit.views import reverse_lookup

role = st.query_params.get("r", "analyst")
if role != "none":
    st.session_state[context.ACTOR_KEY] = Analyst(
        analyst_id=1, username="probe",
        role=Role.ADMIN if role == "admin" else Role.ANALYST)

st.session_state[context.RUN_KEY] = st.query_params.get("run", "freshrun")

reverse_lookup.main()
