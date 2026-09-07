"""The Investigation page must not change channel on its own.

Reported by an analyst as "the channel just gets changed automatically". It did, and the cause
was that the browse dropdown was keyed on a label carrying the channel's risk score, which
three crawler workers rewrite continuously (19 channels in a ten-minute sample). Each time the
option list was rebuilt — every 30 seconds, when its cache expired — a re-scored channel's old
label was no longer among the options, so Streamlit fell back to `index=0`: the highest-risk
channel. Somebody reading a case file was moved to a different one, silently.

These drive the picker under AppTest with the channel list supplied through a query param, so a
test can re-score a channel between reruns and assert the selection survived — which is the
only way to reproduce the original failure.
"""

import json
import pathlib

import pytest
from streamlit.testing.v1 import AppTest

from crawler.presentation.streamlit.views import investigation

HARNESS = str(pathlib.Path(__file__).parent / "apps" / "channel_picker_harness.py")


def channel(cid, risk, title=None, username=None):
    return {"channel_id": cid, "risk_score": risk,
            "title": title or f"Channel {cid}", "username": username or f"ch{cid}"}


#: Highest risk first, the order `load_channel_index` returns.
THREE = [channel(11, 90, "Mahadev Book"), channel(22, 60, "Rummy King"),
         channel(33, 10, "Crypto Chat")]


@pytest.fixture
def picker(monkeypatch):
    """An AppTest over the picker, with channel lookup replaced."""
    def build(channels=THREE, matches=None):
        monkeypatch.setattr(investigation, "find_channels",
                            lambda run, text: list(matches or []))
        app = AppTest.from_file(HARNESS, default_timeout=30)
        app.query_params["channels"] = json.dumps(channels)
        return app
    return build


def value_of(app, name):
    """`CHANNEL_ID=...` and friends, written by the harness."""
    for element in app.markdown:
        if element.value.startswith(f"{name}="):
            return element.value.split("=", 1)[1]
    return None


# ------------------------------------------------------------------ the reported bug
def test_a_rescore_does_not_move_the_analyst_to_another_channel(picker):
    """The exact failure. Open the third channel, let the crawler re-score it, rerun.

    Before the fix the option label changed from "10/100 · Crypto Chat (@ch33)" to
    "85/100 · ...", Streamlit could not find the remembered string, and the selection fell back
    to index 0 — the highest-risk channel.
    """
    app = picker().run()
    app.selectbox(key="inv_browse").select(33).run()
    assert value_of(app, "CHANNEL_ID") == "33"

    rescored = [channel(11, 90, "Mahadev Book"), channel(22, 60, "Rummy King"),
                channel(33, 85, "Crypto Chat")]          # the crawler re-scored it
    app.query_params["channels"] = json.dumps(rescored)
    app.run()

    assert value_of(app, "CHANNEL_ID") == "33", "a re-score moved the analyst off their channel"


def test_a_reorder_does_not_move_the_analyst_either(picker):
    """`load_channel_index` sorts by risk, so a re-score also reorders the list. Selection is by
    id, so the row moving is not the row changing."""
    app = picker().run()
    app.selectbox(key="inv_browse").select(33).run()

    reordered = [channel(33, 99, "Crypto Chat"), channel(11, 90, "Mahadev Book"),
                 channel(22, 60, "Rummy King")]
    app.query_params["channels"] = json.dumps(reordered)
    app.run()

    assert value_of(app, "CHANNEL_ID") == "33"


def test_a_channel_renamed_by_the_crawler_keeps_the_selection(picker):
    """Titles are mutable too — `upsert_channel` rewrites them on every resolve."""
    app = picker().run()
    app.selectbox(key="inv_browse").select(22).run()

    renamed = [channel(11, 90), channel(22, 60, "RUMMY KING 👑 OFFICIAL"), channel(33, 10)]
    app.query_params["channels"] = json.dumps(renamed)
    app.run()

    assert value_of(app, "CHANNEL_ID") == "22"


# ------------------------------------------------------------------ the URL and the box
def test_the_url_opens_the_channel_it_names(picker):
    """What a click on a network-graph node does. It writes `?channel=`, and the box has to
    follow it — `value=` beside `key=` meant it did not, after the first render."""
    app = picker(matches=[channel(22, 60, "Rummy King")])
    app.query_params["channel"] = "22"
    app.run()
    assert value_of(app, "TYPED") == "22"
    assert value_of(app, "CHANNEL_ID") == "22"


def test_the_dashboards_selected_node_param_is_honoured_too(picker):
    """The Dashboard canvas writes `selected_node` rather than `channel`."""
    app = picker(matches=[channel(11, 90, "Mahadev Book")])
    app.query_params["selected_node"] = "11"
    app.run()
    assert value_of(app, "CHANNEL_ID") == "11"


def test_typing_survives_a_rerun_that_did_not_navigate(picker):
    """The other half of the `value=`/`key=` trap: a rerun must not wipe what somebody typed."""
    app = picker(matches=[channel(22, 60, "Rummy King")]).run()
    app.text_input(key="inv_query").set_value("@rummyking").run()
    assert value_of(app, "TYPED") == "@rummyking"
    app.run()
    assert value_of(app, "TYPED") == "@rummyking"


# ------------------------------------------------------------------ the remaining paths
def test_a_single_match_needs_no_disambiguation(picker):
    app = picker(matches=[channel(22, 60, "Rummy King")]).run()
    app.text_input(key="inv_query").set_value("rummy").run()
    assert value_of(app, "CHANNEL_ID") == "22"
    # No "pick one" control at all — an unambiguous answer must not ask a question.
    assert not [s for s in app.selectbox if s.key == "inv_match"]


def test_several_matches_offer_a_choice_keyed_on_id(picker):
    app = picker(matches=[channel(22, 60, "Rummy King"), channel(33, 10, "Rummy Club")]).run()
    app.text_input(key="inv_query").set_value("rummy").run()
    assert value_of(app, "CHANNEL_ID") in {"22", "33"}
    app.selectbox(key="inv_match").select(33).run()
    assert value_of(app, "CHANNEL_ID") == "33"


def test_an_unknown_handle_is_offered_to_the_launch_panel_not_refused(picker):
    app = picker(matches=[]).run()
    app.text_input(key="inv_query").set_value("@nobody_has_seen_this").run()
    assert value_of(app, "UNKNOWN") == "True"
    assert value_of(app, "CHANNEL_ID") == "None"


def test_an_empty_dataset_selects_nothing_rather_than_raising(picker):
    app = picker(channels=[]).run()
    assert value_of(app, "CHANNEL_ID") == "None"
