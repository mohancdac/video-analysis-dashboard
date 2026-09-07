"""The in-process backend: opens a connection and calls the use case directly.

What Streamlit has always done, behind the interface. No HTTP, no serialization.
"""

from crawler.application import universal_search
from crawler.presentation.client import wire
from crawler.presentation.client.base import Client
from crawler.presentation.streamlit import deps


class LocalClient(Client):
    """Answers from the database in this process."""

    def __init__(self, run):
        self._run = run

    def stats(self):
        with deps.crawl_stats(self._run) as crawl:
            snapshot = crawl.snapshot()
        with deps.intel_lookup(self._run) as (index, _audit):
            kinds = index.counts_by_kind()
        with deps.sightings(self._run) as sight:
            with_text, stored = sight.ocr_coverage()
        return wire.plain({
            "dataset": self._run, "channels": snapshot["channel_stats"],
            "risk": dict(snapshot["risk_dist"]), "entities": snapshot["entity_counts"],
            "selectors_by_kind": kinds,
            "images": {"stored": stored, "with_readable_text": with_text},
        })

    def find_channels(self, query):
        term = (query or "").strip()
        with deps.channels(self._run) as repo:
            rows = (repo.by_id(int(term.lstrip("-"))) if term.lstrip("-").isdigit()
                    else repo.search(term.lstrip("@")))
        return [wire.channel_to_json(r) for r in rows]

    def channel(self, channel_id):
        with deps.channels(self._run) as repo:
            row = repo.detail(channel_id)
        return wire.channel_detail_to_json(row) if row else None

    def channel_evidence(self, channel_id):
        with deps.channel_evidence(self._run) as repo:
            sites = repo.websites(channel_id)
            iocs = repo.iocs(channel_id)
            images = repo.images(channel_id)
        return {
            "domains": wire.plain(sites["domains"]), "urls": wire.plain(sites["urls"]),
            "wallets": wire.plain(iocs["wallets"]), "upi_ids": wire.plain(iocs["upi_ids"]),
            "phones": wire.plain(iocs["phones"]), "emails": wire.plain(iocs["emails"]),
            "images": [{"sha256": i["sha256"], "mime": i["mime"],
                        "size_bytes": i["size_bytes"], "posted_times": i["posted_times"],
                        "also_channels": i["also_channels"], "ocr_text": i["ocr_text"],
                        "ocr_state": i["ocr_state"]} for i in images],
        }

    def channel_messages(self, channel_id, *, limit=100, offset=0):
        with deps.messages(self._run) as repo:
            total = repo.count_for_channel(channel_id)
            rows = repo.recent(channel_id, limit + offset)[offset:]
        return [{"message_id": r["message_id"], "date": wire.iso(r["message_date"]),
                 "text": r["raw_text"], "has_media": r["has_media"]} for r in rows], total

    def channel_network(self, channel_id, *, include_bots=False):
        with deps.graph(self._run) as repo:
            out = repo.out_edges([channel_id], include_bots)
            resolved = repo.resolve_refs([e["ref_key"] for e in out])
            for edge in out:
                edge["target_id"] = (edge["to_channel_id"]
                                     or resolved.get((edge["ref_key"] or "").lower()))
            out = [e for e in out if e["target_id"] != channel_id]
            inbound = [r for r in repo.inbound_edges(channel_id)
                       if r["from_channel_id"] != channel_id]
            ids = {e["target_id"] for e in out if e["target_id"]}
            ids |= {r["from_channel_id"] for r in inbound if r["from_channel_id"]}
            nodes = repo.nodes(ids)
        return {
            "outbound": [{"ref_key": e["ref_key"], "edge_type": e["edge_type"],
                          "target_id": e["target_id"], "count": e["cnt"],
                          "first_seen": wire.iso(e["first_seen"]),
                          "last_seen": wire.iso(e["last_seen"])} for e in out],
            "inbound": [{"from_channel_id": r["from_channel_id"],
                         "edge_type": r["edge_type"], "count": r["cnt"],
                         "first_seen": wire.iso(r["first_seen"]),
                         "last_seen": wire.iso(r["last_seen"])} for r in inbound],
            "nodes": {k: wire.channel_to_json(v) for k, v in nodes.items()},
        }

    def iocs(self, kind, *, limit=100, offset=0, search=None):
        with deps.ioc_rollup(self._run) as repo:
            rows, total = repo.by_kind(kind, limit=limit, offset=offset, search=search)
        return wire.plain(rows), total

    def search(self, actor, text, *, kind=None, include_subdomains=True,
               include_message_text=False):
        """Round-tripped through the wire format on purpose.

        Without it the local path returns tuples where the HTTP path returns lists, and a
        view that happened to depend on the difference would work on one backend and not the
        other — which is the failure this whole interface exists to rule out. It costs one
        serialize of about 20KB against a search that takes ~350ms.
        """
        with deps.universal_search(self._run) as (index, sightings, audit):
            found = universal_search.search(
                actor, self._run, text, index=index, sightings=sightings, kind=kind,
                include_subdomains=include_subdomains,
                include_message_text=include_message_text, audit=audit)
        return wire.search_from_json(wire.search_to_json(found))
