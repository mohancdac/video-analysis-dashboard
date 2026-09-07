"""Harness for driving the launch panel under AppTest.

The panel alone, not the whole Investigation page: the case file needs six tables of live data
and the panel needs none, so mounting it on its own is what lets these tests run without
Postgres. `deps.launch` is replaced by the test.
"""

import streamlit as st

from crawler.domain.entities.analyst import Analyst, Role
from crawler.presentation.streamlit import context, launcher

role = st.query_params.get("r", "analyst")
if role != "none":
    st.session_state[context.ACTOR_KEY] = Analyst(
        analyst_id=1, username="probe",
        role=Role.ADMIN if role == "admin" else Role.ANALYST)

st.session_state[context.RUN_KEY] = "default"

channel = st.query_params.get("channel")
launcher.render("default", prefill=st.query_params.get("prefill", ""),
                channel_id=int(channel) if channel else None)
launcher.render_progress("default")
