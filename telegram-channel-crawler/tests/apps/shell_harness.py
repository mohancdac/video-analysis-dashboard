"""Harness for driving the sidebar run selector under AppTest.

Not the real app.py: rendering a view would pull thousands of channels out of Postgres, and
the picker is what these tests are about.
"""

import streamlit as st

from crawler.domain.entities.analyst import Analyst, Role
from crawler.presentation.streamlit import context, shell

role = st.query_params.get("r", "analyst")
if role != "none":
    st.session_state[context.ACTOR_KEY] = Analyst(
        analyst_id=1, username="probe",
        role=Role.ADMIN if role == "admin" else Role.ANALYST)

# Lets a test start the session already pointing at a given run — including one that no
# longer exists.
preselected = st.query_params.get("run")
if preselected:
    st.session_state[context.RUN_KEY] = preselected

picked = shell.render_run_selector(context.current_actor())
st.write(f"run:{picked}")
