"""Harness for driving the Investigation page's channel picker under AppTest.

The picker alone, not the whole page: the case file needs six tables of live data and the
picker needs one list, so mounting it on its own is what lets these tests run without Postgres.
`find_channels` is replaced by the test.

The channel list is passed in as JSON through a query param so a test can change the risk
scores between reruns — which is the whole point, because a re-score is what used to move the
analyst to a different channel.
"""

import json

import streamlit as st

from crawler.domain.entities.analyst import Analyst, Role
from crawler.presentation.streamlit import context
from crawler.presentation.streamlit.views import investigation

st.session_state[context.ACTOR_KEY] = Analyst(analyst_id=1, username="probe", role=Role.ANALYST)
st.session_state[context.RUN_KEY] = "default"

channels = json.loads(st.query_params.get("channels", "[]"))

channel_id, typed, unknown = investigation.pick_channel("default", channels)

# Written where a test can read them off the rendered page.
st.write(f"CHANNEL_ID={channel_id}")
st.write(f"TYPED={typed}")
st.write(f"UNKNOWN={unknown}")
