"""Which nodes and edges a canvas draws. Plain function calls — no database."""

import pytest

from crawler.domain.policy import graph_view


def channel(cid, score=0, members=0, title="", username=""):
    return {"channel_id": cid, "risk_score": score, "member_count": members,
            "title": title, "username": username, "classifier_result": "Low Risk / Clean"}


def edge(src, target, kind="mention"):
    return {"from_channel_id": src, "target": target, "edge_type": kind, "ref_key": str(target)}


# ------------------------------------------------------------------- which nodes
def test_the_cap_keeps_the_highest_risk_and_says_how_many_it_dropped():
    """A canvas that silently draws the top 200 of 4,000 looks like a small network rather
    than a capped view of a large one."""
    drawn, total = graph_view.visible_nodes(
        [channel(i, score=i) for i in range(10)], limit=3)
    assert [c["channel_id"] for c in drawn] == [9, 8, 7]
    assert total == 10


def test_ties_break_on_members_so_the_drawn_set_is_stable():
    drawn, _ = graph_view.visible_nodes(
        [channel(1, score=50, members=10), channel(2, score=50, members=999)], limit=1)
    assert drawn[0]["channel_id"] == 2


def test_the_filter_reads_the_effective_score_not_the_classifier_s():
    """A channel an analyst escalated must appear at the threshold they set."""
    escalated = {**channel(1, score=5),
                 "manual_classifier_result": "High Risk (Gambling)", "manual_risk_score": 85}
    assert graph_view.matches(escalated, min_risk=60)
    assert not graph_view.matches(channel(2, score=5), min_risk=60)


@pytest.mark.parametrize("term,expected", [("bet", True), ("BET", True), ("nope", False)])
def test_search_matches_a_title_or_a_handle(term, expected):
    row = channel(1, title="Daily BETS", username="tips")
    assert graph_view.matches(row, search=term.lower()) is expected


# ------------------------------------------------------------------- which edges
def test_an_edge_to_a_node_that_is_not_drawn_is_dropped_not_stubbed():
    """A stub carries no risk, no title and no way to open it, so a canvas full of them reads
    as a wide network when what it shows is the render cap."""
    kept = graph_view.visible_edges([edge(1, 2), edge(1, 99)], {1, 2})
    assert [e["target"] for e in kept] == [2]


def test_channels_only_drops_every_unresolved_target():
    edges = [edge(1, 2), edge(1, "some_handle"), edge(1, "bot:helper")]
    assert len(graph_view.visible_edges(edges, {1, 2}, channels_only=True)) == 1
    assert len(graph_view.visible_edges(edges, {1, 2}, channels_only=False)) == 3


def test_an_unwanted_edge_kind_is_dropped():
    edges = [edge(1, 2, "forward"), edge(1, 2, "bot")]
    kept = graph_view.visible_edges(edges, {1, 2}, edge_types=("forward",))
    assert [e["edge_type"] for e in kept] == ["forward"]


def test_bot_edges_are_off_by_default():
    """This project analyses channels; bot nodes make the layout wobble without adding a
    channel-to-channel finding."""
    assert "bot" in graph_view.EDGE_KINDS
    assert "bot" not in graph_view.CHANNEL_EDGE_KINDS


@pytest.mark.parametrize("target,kind", [
    ("bot:helper", "bot"), ("SomeBot", "bot"), ("random_handle", "reference"),
])
def test_a_non_channel_target_is_typed_for_styling(target, kind):
    assert graph_view.node_kind(target, bot_usernames={"somebot"}) == kind
