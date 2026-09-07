"""Which nodes and edges a network canvas draws, given a filter and a rendering budget.

Pure and stdlib-only: the adapter runs the queries, this decides what is worth drawing. Both
consoles share it, so the same filter shows the same subgraph in each.
"""

from crawler.domain.policy import risk as risk_policy

#: Edge kinds the graph knows. `bot` is off by default -- this project analyses channels, and
#: person/bot nodes make the layout wobble without adding a channel-to-channel finding.
EDGE_KINDS = ("forward", "link", "mention", "whatsapp", "bot")
CHANNEL_EDGE_KINDS = ("forward", "link", "mention", "whatsapp")

#: What the browser can lay out before physics stalls. A cap, not a page: the tables and the
#: inspector still see every channel, and the response says how many were left out.
DEFAULT_LIMIT = 200
MAX_LIMIT = 800


def matches(channel, *, min_risk=0, search=""):
    """Whether a channel passes the canvas filters, on its **effective** risk.

    Effective, so a channel an analyst escalated appears at the threshold they set rather than
    the one the classifier last computed.
    """
    if risk_policy.effective(channel).score < (min_risk or 0):
        return False
    if not search:
        return True
    term = search.lower()
    return (term in str(channel.get("title") or "").lower()
            or term in str(channel.get("username") or "").lower())


def visible_nodes(channels, *, min_risk=0, search="", limit=DEFAULT_LIMIT):
    """`(drawn, total_matching)` — the highest-risk matching channels, largest breaking ties.

    Highest risk first because the cap has to drop something, and the channels worth looking
    at are the ones the whole tool exists to find. Member count breaks ties so the drawn set
    is stable between calls rather than reordering on every query.
    """
    matching = [c for c in channels if matches(c, min_risk=min_risk, search=search)]
    ranked = sorted(
        matching,
        key=lambda c: (risk_policy.effective(c).score, c.get("member_count") or 0,
                       -(c.get("channel_id") or 0)),
        reverse=True)
    return ranked[:max(0, limit)], len(matching)


def visible_edges(edges, node_ids, *, edge_types=CHANNEL_EDGE_KINDS, channels_only=True):
    """Edges whose kind is wanted and whose two ends are both being drawn.

    **An edge to a node that is not drawn is dropped, never drawn to a stub.** A stub carries
    no risk, no title and no way to open it, so a canvas full of them reads as a wide network
    when what it shows is the render cap.
    """
    wanted = set(edge_types or ())
    drawn = set(node_ids)
    out = []
    for edge in edges:
        if edge.get("edge_type") not in wanted:
            continue
        target = edge.get("target")
        if channels_only and not isinstance(target, int):
            continue
        if edge.get("from_channel_id") not in drawn:
            continue
        if isinstance(target, int) and target not in drawn:
            continue
        out.append(edge)
    return out


def node_kind(target, bot_usernames=()):
    """What a non-channel edge target is, for styling: "bot" or "reference"."""
    name = str(target)
    if name.startswith("bot:"):
        return "bot"
    return "bot" if name.lower() in set(bot_usernames) else "reference"
