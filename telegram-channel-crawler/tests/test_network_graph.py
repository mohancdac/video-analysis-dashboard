"""The Network tab's graph view: the same `net` the text trees already use, drawn as a graph.

Plain function calls against `_graph_data`/`_to_html`, no database and no Streamlit runtime —
same style `test_fetch_window.py` uses for its policy module. `render()` itself is a thin
Streamlit wrapper around these two and is not covered here, same as `render_tree`/`node_html`
in `views/investigation.py` have no direct test today.
"""

import json

from crawler.presentation.streamlit import network_graph as ng

CHANNEL_ID = 1
CH = {"channel_id": CHANNEL_ID, "title": "Center Channel", "username": "center",
      "classifier_result": "High Risk (Gambling)"}


def _edge(from_id, target_id, ref_key, edge_type, cnt=1):
    return {"from_channel_id": from_id, "target_id": target_id, "ref_key": ref_key,
            "edge_type": edge_type, "cnt": cnt}


def _in_edge(from_channel_id, edge_type, cnt=1):
    return {"from_channel_id": from_channel_id, "edge_type": edge_type, "cnt": cnt}


def _net(**overrides):
    base = {"out": [], "in": [], "secondary": {}, "nodes": {}}
    base.update(overrides)
    return base


# --------------------------------------------------------------------------- the empty case
def test_an_empty_neighbourhood_still_draws_the_centre():
    nodes, edges, truncated = ng._graph_data(_net(), CHANNEL_ID, CH, True, 25)
    assert list(nodes) == [f"channel:{CHANNEL_ID}"]
    assert nodes[f"channel:{CHANNEL_ID}"]["center"] is True
    assert edges == []
    assert truncated == 0
    # Must not raise building the HTML for a single-node graph either.
    assert "channel:1" in ng._to_html(nodes, edges)


# ------------------------------------------------------------------------------- outbound
def test_a_resolved_outbound_reference_becomes_a_channel_node():
    net = _net(out=[_edge(CHANNEL_ID, 2, None, "forward", cnt=3)],
              nodes={2: {"title": "Target", "username": "tgt", "status": "DONE",
                         "classifier_result": "Low Risk / Clean"}})
    nodes, edges, _ = ng._graph_data(net, CHANNEL_ID, CH, True, 25)
    assert "channel:2" in nodes
    assert nodes["channel:2"]["resolved"] is True
    assert nodes["channel:2"]["crawled"] is True
    assert nodes["channel:2"]["band"] == "low"
    assert edges == [{"from": "channel:1", "to": "channel:2", "types": {"forward"}, "cnt": 3}]


def test_an_unresolved_outbound_reference_is_a_ref_node_not_a_channel_node():
    net = _net(out=[_edge(CHANNEL_ID, None, "some_handle", "mention", cnt=1)])
    nodes, edges, _ = ng._graph_data(net, CHANNEL_ID, CH, True, 25)
    assert "ref:some_handle" in nodes
    assert nodes["ref:some_handle"]["resolved"] is False
    assert edges[0]["to"] == "ref:some_handle"


def test_a_channel_citing_itself_is_not_a_self_loop():
    """Channels sign nearly every post with their own handle. `render_tree` drops that; the
    graph must too, or the centre node grows a self-edge that means nothing."""
    net = _net(out=[_edge(CHANNEL_ID, CHANNEL_ID, "center", "mention", cnt=214)])
    nodes, edges, _ = ng._graph_data(net, CHANNEL_ID, CH, True, 25)
    assert edges == []
    assert list(nodes) == [f"channel:{CHANNEL_ID}"]


def test_a_resolved_but_uncrawled_target_is_flagged():
    net = _net(out=[_edge(CHANNEL_ID, 3, None, "link", cnt=1)],
              nodes={3: {"title": "Pending", "status": "PENDING", "classifier_result": None}})
    nodes, _edges, _ = ng._graph_data(net, CHANNEL_ID, CH, True, 25)
    assert nodes["channel:3"]["crawled"] is False
    assert nodes["channel:3"]["band"] == "none"


def test_outbound_branches_beyond_the_limit_are_dropped():
    out = [_edge(CHANNEL_ID, i, None, "link", cnt=1) for i in range(2, 12)]
    node_table = {i: {"title": f"c{i}", "status": "DONE"} for i in range(2, 12)}
    nodes, edges, _ = ng._graph_data(_net(out=out, nodes=node_table), CHANNEL_ID, CH, True,
                                     limit=5)
    assert len(edges) == 5
    assert len({n for n in nodes if n != f"channel:{CHANNEL_ID}"}) == 5


def test_secondary_level_is_skipped_when_show_secondary_is_false():
    net = _net(out=[_edge(CHANNEL_ID, 2, None, "forward", cnt=1)],
              nodes={2: {"title": "Target", "status": "DONE"}},
              secondary={2: [_edge(2, 5, None, "mention", cnt=1)]})
    nodes, edges, _ = ng._graph_data(net, CHANNEL_ID, CH, False, 25)
    assert "channel:5" not in nodes
    assert len(edges) == 1


def test_secondary_level_is_capped_per_primary():
    kids = [_edge(2, i, None, "mention", cnt=1) for i in range(100, 120)]
    net = _net(out=[_edge(CHANNEL_ID, 2, None, "forward", cnt=1)],
              nodes={2: {"title": "Target", "status": "DONE"}},
              secondary={2: kids})
    nodes, edges, _ = ng._graph_data(net, CHANNEL_ID, CH, True, 25)
    secondary_edges = [e for e in edges if e["from"] == "channel:2"]
    assert len(secondary_edges) == ng._MAX_SECONDARY_PER_NODE


# -------------------------------------------------------------------------------- inbound
def test_inbound_sources_point_at_the_centre():
    net = _net(nodes={9: {"title": "Source", "status": "DONE"}})
    net["in"] = [_in_edge(9, "mention", cnt=2)]
    nodes, edges, truncated = ng._graph_data(net, CHANNEL_ID, CH, True, 25)
    assert "channel:9" in nodes
    assert edges == [{"from": "channel:9", "to": "channel:1", "types": {"mention"}, "cnt": 2}]
    assert truncated == 0


def test_inbound_is_capped_and_the_overflow_is_counted_not_dropped_silently():
    inbound = [_in_edge(100 + i, "mention", cnt=1) for i in range(ng._MAX_INBOUND + 7)]
    net = _net()
    net["in"] = inbound
    nodes, edges, truncated = ng._graph_data(net, CHANNEL_ID, CH, True, 25)
    assert len(edges) == ng._MAX_INBOUND
    assert truncated == 7


def test_multiple_edge_types_from_one_source_collapse_into_one_edge():
    net = _net()
    net["in"] = [_in_edge(9, "mention", cnt=1), _in_edge(9, "forward", cnt=2)]
    nodes, edges, _ = ng._graph_data(net, CHANNEL_ID, CH, True, 25)
    assert len(edges) == 1
    assert edges[0]["types"] == {"mention", "forward"}
    assert edges[0]["cnt"] == 3


# --------------------------------------------------------------------------------- render
def test_to_html_embeds_the_click_navigation_script():
    net = _net(out=[_edge(CHANNEL_ID, 2, None, "forward", cnt=1)],
              nodes={2: {"title": "Target", "status": "DONE"}})
    nodes, edges, _ = ng._graph_data(net, CHANNEL_ID, CH, True, 25)
    doc = ng._to_html(nodes, edges)
    assert "searchParams.set(\"channel\"" in doc
    assert "channel:2" in doc


def test_no_edge_style_passes_a_bare_boolean_true_for_dashes():
    """vis-network forwards `dashes` straight to `CanvasRenderingContext2D.setLineDash()`,
    which throws on the literal boolean `true` (it needs an actual array). That throw fires
    mid-frame, before any node is drawn, so the whole canvas silently loses every node forever
    — confirmed live: a "mention" edge styled with `dashes: True` reproduced exactly that."""
    for edge_type, style in ng._EDGE_STYLE.items():
        assert style["dashes"] is not True, f"{edge_type} uses a bare True for dashes"


def test_every_edge_type_survives_to_html_without_raising():
    """One outbound edge per known type, rendered together — the regression path for the
    `setLineDash` crash, which only showed up once a styled edge actually reached the canvas."""
    out = [_edge(CHANNEL_ID, 100 + i, None, edge_type, cnt=1)
           for i, edge_type in enumerate(ng._EDGE_STYLE)]
    node_table = {100 + i: {"title": f"c{100 + i}", "status": "DONE"}
                 for i in range(len(ng._EDGE_STYLE))}
    nodes, edges, _ = ng._graph_data(_net(out=out, nodes=node_table), CHANNEL_ID, CH, True, 25)
    doc = ng._to_html(nodes, edges)
    for edge_type, style in ng._EDGE_STYLE.items():
        assert json.dumps(style["dashes"]) in doc
