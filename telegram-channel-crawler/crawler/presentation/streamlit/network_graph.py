"""The interactive reference graph for the Investigation page's Network tab.

Draws the same `net` the page already loaded for the outbound/inbound text trees
(`views/investigation.py:load_network`) — no new query, no new store, no Neo4j. That function's
neighbourhood is already computed and capped in Python, so a graph database kept in sync with
every crawl would be a second `intel`-shaped staleness risk for what is only a rendering
concern. `pyvis` already ships in `requirements.txt` and is already used this way on the
Dashboard's whole-dataset canvas (`views/dashboard.py`); this is the same pattern scoped to one
channel's neighbourhood.

Split in two, mirroring `render_tree`/`node_html` in `views/investigation.py`:

- `_graph_data` / `_to_html` are pure — no `st.*` calls — so they are unit-testable without a
  Streamlit runtime and safe to call from anywhere.
- `render` is the thin Streamlit half. It is never cached: a cached function that draws a
  widget renders once and then vanishes on every cache hit, which is exactly the bug
  `tests/test_no_cached_widgets.py` exists to catch on `views/*.py` — this module sits beside
  that directory rather than in it, so the same discipline is kept by construction.
"""

import html as html_lib
import json

import streamlit as st
import streamlit.components.v1 as components
from pyvis.network import Network

from crawler.presentation.streamlit import evidence

#: Human labels for an edge's `edge_type`, shared with `node_html`'s tooltip text in
#: `views/investigation.py` — this module now owns the vocabulary, since it draws both the
#: text tree's meta text and the graph's edge tooltips.
EDGE_LABEL = {"link": "t.me link", "mention": "@mention", "invite": "private invite",
              "forward": "forwarded from", "bot": "bot", "whatsapp": "WhatsApp"}

#: Node fill/border, keyed by the css-class suffix `evidence.verdict_meta` returns
#: ("verdict-high" -> "high"). Same hex values as this page's `.rdot-*` / `.verdict-*` pills,
#: so the graph reads as the same system as the rest of the page rather than a new palette.
_RISK_COLOR = {
    "high": {"background": "#451a1a", "border": "#7f1d1d", "text": "#fca5a5"},
    "med": {"background": "#3b2c14", "border": "#78350f", "text": "#fde68a"},
    "low": {"background": "#142e23", "border": "#064e3b", "text": "#86efac"},
    "none": {"background": "#1e293b", "border": "#334155", "text": "#64748b"},
}

#: Edge color/dash by type, matching the Dashboard canvas's colour choices
#: (`views/dashboard.py:1296-1308`) so an analyst who has used that graph already reads this
#: one without learning a second vocabulary. `dashes` is a concrete array here rather than the
#: bare `True` the Dashboard uses for "mention" — vis-network's canvas renderer forwards it
#: straight to `CanvasRenderingContext2D.setLineDash()`, which requires an actual array and
#: throws `TypeError: ... cannot be converted to a sequence` on the literal boolean. That
#: throw happens mid-frame, before nodes are drawn, so the failure mode is not a missing dash
#: pattern — it is every node on the canvas silently never rendering, forever, which is
#: exactly what reached the page here. Confirmed with a headless-Chrome repro.
_EDGE_STYLE = {
    "forward": {"color": "#475569", "dashes": False},
    "link": {"color": "#334155", "dashes": [2, 4]},
    "mention": {"color": "#64748b", "dashes": [5, 5]},
    "whatsapp": {"color": "#16a34a", "dashes": [4, 4]},
    "bot": {"color": "#7c3aed", "dashes": [1, 3]},
}
_EDGE_STYLE_DEFAULT = {"color": "#64748b", "dashes": False}

_MAX_SECONDARY_PER_NODE = 8   # matches views/investigation.py:MAX_SECONDARY
_MAX_INBOUND = 30             # the text list is unbounded; a canvas is a different cost

#: Physics tuned to settle quickly and then freeze via JS, copied from the Dashboard canvas
#: (`views/dashboard.py:1139-1163`) rather than shared through an import between two
#: `views/`-adjacent modules — a small duplication of tuned constants, not a rule that drifts.
_PHYSICS_OPTIONS = {
    "physics": {
        "solver": "barnesHut",
        "barnesHut": {
            "gravitationalConstant": -8000,
            "centralGravity": 0.3,
            "springLength": 160,
            "springConstant": 0.04,
            "damping": 0.4,
            "avoidOverlap": 1.0,
        },
        "maxVelocity": 30,
        "minVelocity": 0.75,
        "timestep": 0.4,
        "adaptiveTimestep": True,
        "stabilization": {"enabled": True, "iterations": 150, "updateInterval": 25, "fit": True},
    }
}

#: Injected after the graph settles: freezes physics, adds a reset button, and turns a click
#: on a resolved node into a navigation to that channel's own case file — the graph's
#: equivalent of `node_html`'s `href="?channel={target_id}"` link. Only `channel:`-prefixed
#: node ids (resolved channels) navigate; `ref:`-prefixed (unresolved) nodes are inert, same
#: as an unresolved reference in the text tree, which renders unlinked.
_CLICK_SCRIPT = """
<script type="text/javascript">
if (typeof network !== 'undefined') {
    network.on("click", function(params) {
        if (params.nodes && params.nodes.length > 0) {
            var nodeVal = String(params.nodes[0]);
            if (nodeVal.indexOf("channel:") === 0) {
                var cleanId = nodeVal.replace("channel:", "");
                try {
                    var parentUrl = new URL(window.parent.location.href);
                    parentUrl.searchParams.set("channel", cleanId);
                    window.parent.location.href = parentUrl.toString();
                } catch (e) {}
            }
        }
    });
    network.on("stabilizationIterationsDone", function() {
        network.setOptions({ physics: false });
    });
    setTimeout(function() { try { network.setOptions({ physics: false }); } catch (e) {} }, 6000);

    var btn = document.createElement("button");
    btn.innerHTML = "⌂ Reset View";
    btn.style.position = "absolute";
    btn.style.top = "15px";
    btn.style.left = "15px";
    btn.style.zIndex = "9999";
    btn.style.padding = "6px 12px";
    btn.style.background = "#1e293b";
    btn.style.color = "#cbd5e1";
    btn.style.border = "1px solid #334155";
    btn.style.borderRadius = "4px";
    btn.style.cursor = "pointer";
    btn.style.fontFamily = "sans-serif";
    btn.style.fontSize = "12px";
    btn.onclick = function() { network.fit(); };
    document.body.appendChild(btn);
}
</script>
</body>
"""


def _risk_band(node):
    """"high"/"med"/"low"/"none" for a channel row, or "none" for an unresolved reference.

    Reuses `evidence.verdict_meta` — the one existing classification rule — rather than a
    third copy of the "High"/"Medium"/"Low" substring match already duplicated between
    `risk_dot` (this page) and `verdict_meta` (`evidence`) itself.
    """
    if not node:
        return "none"
    css_class, _icon, _msg = evidence.verdict_meta(node.get("classifier_result"))
    return css_class.removeprefix("verdict-")


def _group(edges, *, exclude_target=None):
    """Group edges by target-or-ref-key, unioning edge types and summing counts.

    The same shape `render_tree` groups its branches into — computed independently here
    rather than imported, since importing from `views/investigation.py` would run the
    dependency backwards (that module imports this one, not the other way round).
    """
    groups = {}
    for e in edges:
        target_id = e.get("target_id")
        if exclude_target is not None and target_id == exclude_target:
            continue
        key = target_id or f"?{(e.get('ref_key') or '').lower()}"
        g = groups.setdefault(key, {"target_id": target_id, "ref_key": e.get("ref_key"),
                                     "types": set(), "cnt": 0})
        g["types"].add(e.get("edge_type"))
        g["cnt"] += e.get("cnt") or 0
    return groups


def _graph_data(net, channel_id, ch, show_secondary, limit):
    """(nodes: dict[id, dict], edges: list[dict], truncated_inbound: int).

    Three node kinds, matching what `node_html` already distinguishes: resolved+crawled,
    resolved+not-yet-crawled, and an unresolved reference (a handle seen but never resolved to
    a channel). `nodes`/`edges` are plain dicts — no pyvis object here — so this half stays
    testable without importing pyvis at all.
    """
    nodes = {}
    edges = []
    channel_nodes = net.get("nodes") or {}

    def node_id(target_id, ref_key):
        return f"channel:{target_id}" if target_id else f"ref:{(ref_key or '?').lower()}"

    def add_node(target_id, ref_key, *, is_center=False):
        nid = node_id(target_id, ref_key)
        if nid in nodes:
            return nid
        info = channel_nodes.get(target_id) if target_id else None
        if is_center:
            label = ch.get("title") or ch.get("username") or "This channel"
            sub = ch.get("username")
            band = _risk_band(ch)
            crawled = True
        elif info:
            label = info.get("title") or info.get("username") or f"channel {target_id}"
            sub = info.get("username")
            band = _risk_band(info)
            crawled = (info.get("status") or "").upper() == "DONE"
        else:
            # target_id set but missing from net["nodes"] is a data edge case (the channel
            # should have been fetched alongside it); ref_key is None for a true unresolved
            # reference. Either way the node id above already reflects what it actually is.
            label = ref_key or (f"channel {target_id}" if target_id else "?")
            sub = None
            band = "none"
            crawled = False
        nodes[nid] = {
            "id": nid, "label": label, "sub": sub, "band": band,
            "resolved": bool(target_id) or is_center, "crawled": crawled, "center": is_center,
        }
        return nid

    center = add_node(channel_id, None, is_center=True)

    branches = _group(net.get("out") or [], exclude_target=channel_id)
    ordered = sorted(branches.values(), key=lambda b: (-b["cnt"], str(b["ref_key"])))[:limit]
    for b in ordered:
        nid = add_node(b["target_id"], b["ref_key"])
        edges.append({"from": center, "to": nid, "types": b["types"], "cnt": b["cnt"]})
        if show_secondary and b["target_id"]:
            kids = _group(net.get("secondary", {}).get(b["target_id"], []),
                          exclude_target=channel_id)
            for kid in sorted(kids.values(), key=lambda k: -k["cnt"])[:_MAX_SECONDARY_PER_NODE]:
                knid = add_node(kid["target_id"], kid["ref_key"])
                edges.append({"from": nid, "to": knid, "types": kid["types"], "cnt": kid["cnt"]})

    inbound = {}
    for r in net.get("in") or []:
        src = r.get("from_channel_id")
        b = inbound.setdefault(src, {"types": set(), "cnt": 0})
        b["types"].add(r.get("edge_type"))
        b["cnt"] += r.get("cnt") or 0
    ranked_inbound = sorted(inbound.items(), key=lambda kv: -kv[1]["cnt"])
    for src, b in ranked_inbound[:_MAX_INBOUND]:
        nid = add_node(src, None)
        edges.append({"from": nid, "to": center, "types": b["types"], "cnt": b["cnt"]})
    truncated = max(0, len(ranked_inbound) - _MAX_INBOUND)

    return nodes, edges, truncated


def _to_html(nodes, edges, *, height="500px"):
    """The graph as a self-contained HTML document, ready to embed. No `st.*` calls."""
    net = Network(height=height, width="100%", bgcolor="#0b1220", font_color="#cbd5e1",
                  directed=True)
    net.set_options(json.dumps(_PHYSICS_OPTIONS))

    for node in nodes.values():
        colors = _RISK_COLOR[node["band"]]
        label = node["label"][:22] + ("…" if len(node["label"]) > 22 else "")
        if node["sub"]:
            label += f"\n@{node['sub']}"
        tooltip_lines = [html_lib.escape(node["label"])]
        if node["sub"]:
            tooltip_lines.append(f"@{html_lib.escape(node['sub'])}")
        if not node["resolved"]:
            tooltip_lines.append("unresolved reference")
        elif not node["crawled"]:
            tooltip_lines.append("not yet crawled")
        node_kwargs = {}
        if node["resolved"] and not node["crawled"]:
            # A dashed border for "known channel, not read yet". Only ever *added* as a
            # kwarg, never passed as `shapeProperties=False` for the common case — vis-network
            # forwards that option to a canvas call expecting a real array, and a bare `False`
            # crashes it mid-frame, before any node has been drawn. Confirmed with a
            # headless-Chrome repro: every node on the canvas silently disappeared, forever.
            node_kwargs["shapeProperties"] = {"borderDashes": [4, 3]}
        net.add_node(
            node["id"], label=label, title="\n".join(tooltip_lines),
            color={"background": colors["background"], "border": colors["border"],
                   "highlight": {"background": colors["background"], "border": colors["border"]}},
            borderWidth=3 if node["center"] else (1 if not node["resolved"] else 2),
            borderWidthSelected=4,
            size=26 if node["center"] else (16 if node["resolved"] else 12),
            shape="dot" if node["resolved"] else "diamond",
            font={"size": 13 if node["center"] else 11, "color": colors["text"],
                  "face": "sans-serif"},
            **node_kwargs,
        )

    for edge in edges:
        types = sorted(t for t in edge["types"] if t)
        style = _EDGE_STYLE.get(types[0], _EDGE_STYLE_DEFAULT) if types else _EDGE_STYLE_DEFAULT
        label = " / ".join(EDGE_LABEL.get(t, t) for t in types)
        net.add_edge(
            edge["from"], edge["to"],
            title=f"{label} ×{edge['cnt']}" if label else f"×{edge['cnt']}",
            value=max(1, min(5, edge["cnt"])),
            color=style["color"], dashes=style["dashes"], arrows="to",
        )

    doc = net.generate_html(notebook=False)
    return doc.replace("</body>", _CLICK_SCRIPT)


def render(net, channel_id, ch, *, show_secondary=True, limit=25, height=520):
    """Draw the graph view: a subheader, a caption, and the embedded canvas.

    Same `net` the outbound/inbound text trees already use, and the same `show_secondary` /
    `limit` controls that govern them — one pair of knobs for both views rather than a second
    set that can drift out of sync with the text.
    """
    st.subheader("\U0001f578 Graph view")
    nodes, edges, truncated = _graph_data(net, channel_id, ch, show_secondary, limit)
    caption = ("Same references as the lists below, drawn as a graph. Click a resolved node "
               "to open it; drag to rearrange.")
    if truncated:
        caption += (f" **{truncated} more inbound channel{'s' if truncated != 1 else ''} not "
                    f"drawn** — see the full inbound list below.")
    st.caption(caption)
    html_doc = _to_html(nodes, edges, height=f"{height}px")
    components.html(html_doc, height=height, scrolling=False)


__all__ = ["EDGE_LABEL", "render"]
