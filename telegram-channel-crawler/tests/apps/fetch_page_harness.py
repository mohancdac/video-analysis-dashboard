"""Harness for driving the Fetch page under AppTest.

The whole page, unlike `launcher_harness.py` which mounts only the panel: the queue overview
is the part that is new here, and it is `fetch.main` that decides whether to draw it.
`deps.launch` is replaced by the test.
"""

import streamlit as st

from crawler.domain.entities.analyst import Analyst, Role
from crawler.presentation.streamlit import context
from crawler.presentation.streamlit.views import fetch

st.session_state[context.ACTOR_KEY] = Analyst(analyst_id=1, username="probe", role=Role.ANALYST)
st.session_state[context.RUN_KEY] = "default"

fetch.main()
