"""Communities in a channel's neighbourhood, by Louvain over the weighted reference graph.

An adapter rather than a policy: it needs `networkx`, and `crawler.domain` imports nothing but
the standard library.
"""

import networkx as nx
from networkx.algorithms.community import louvain_communities

#: Fixed, so the same data gives the same partition on every call. An investigator comparing
#: two sessions must not see the cluster silently regroup.
SEED = 42

EMPTY = {"community": [], "communities": [], "density": 0.0, "mutual": [], "size": 0}


def ego_weights(rows, resolve, node_ids):
    """`[(from, to, weight)]` for references *between* the given channels only.

    The induced subgraph. A reference out of the neighbourhood says nothing about how tightly
    this group is wired together, which is the only question the clustering answers.
    """
    inside = set(node_ids)
    weights = {}
    for row in rows:
        target = row["to_channel_id"] or resolve.get((row["ref_key"] or "").lower())
        if target in inside and target != row["from_channel_id"]:
            key = (row["from_channel_id"], target)
            weights[key] = weights.get(key, 0) + row["cnt"]
    return [(a, b, w) for (a, b), w in weights.items()]


def cluster(channel_id, edges):
    """The channel's community, the whole partition, its density and the mutual pairs.

    `density` near 1.0 means everyone in the cluster references everyone else -- a tightly run
    group rather than a loose chain of shout-outs. A mutual pair is far stronger than a
    one-way shout-out: both operators know each other.
    """
    if not edges:
        return dict(EMPTY)
    graph = nx.Graph()
    for a, b, weight in edges:
        if graph.has_edge(a, b):
            graph[a][b]["weight"] += weight
        else:
            graph.add_edge(a, b, weight=weight)
    if channel_id not in graph:
        graph.add_node(channel_id)

    communities = louvain_communities(graph, weight="weight", seed=SEED)
    mine = next((sorted(c) for c in communities if channel_id in c), [channel_id])
    sub = graph.subgraph(mine)
    directed = {(a, b) for a, b, _ in edges}
    return {
        "community": mine,
        "communities": [sorted(c) for c in communities],
        "density": nx.density(sub) if sub.number_of_nodes() > 1 else 0.0,
        "mutual": sorted({tuple(sorted((a, b))) for a, b in directed if (b, a) in directed}),
        "size": graph.number_of_nodes(),
    }
