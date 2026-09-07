"""Export the evidence-preserving crawl graph to GraphML, CSVs, and Discovered Channels lists inside outputs/ directory."""

import csv
import json
import os
import shutil
import sys
import networkx as nx

import config
import db_pg
from db_pg import get_db


def channel_node_id(channel_id):
    return f"channel:{channel_id}"


def export(output_dir=None, run=None):
    # Bind to a run (default: the UI-selected active run) so we read its schema and
    # write to its own outputs/<run>/ folder.
    run = run or db_pg.load_active_run()
    db_pg.set_active_run(run)

    if not output_dir:
        output_dir = getattr(config, "OUTPUT_DIR", None) or run

    if not output_dir.startswith("outputs"):
        target_dir = os.path.join("outputs", output_dir)
    else:
        target_dir = output_dir

    os.makedirs(target_dir, exist_ok=True)
    os.makedirs("docs", exist_ok=True)

    with get_db(run=run) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT channel_id, username, title, description, member_count,
                       niche_match, status, language, risk_score, classifier_result,
                       classifier_reasons
                FROM channels
                """
            )
            channels_rows = cur.fetchall()

            # Private channels have no @username; their invite is the only working link.
            invite_hashes = db_pg.channel_invite_hashes(conn)

            messages_by_channel = {}
            cur.execute(
                "SELECT channel_id, message_id, message_date, raw_text, has_media FROM message_evidence"
            )
            msg_rows = cur.fetchall()
            for c_id, m_id, m_date, text, media in msg_rows:
                if c_id not in messages_by_channel:
                    messages_by_channel[c_id] = []
                messages_by_channel[c_id].append({
                    "message_id": m_id,
                    "message_date": m_date,
                    "raw_text": text,
                    "has_media": media
                })
    
            cur.execute(
                """
                SELECT
                    e.from_channel_id,
                    e.ref_key,
                    COALESCE(e.to_channel_id, r.channel_id) AS resolved_channel_id,
                    e.edge_type,
                    COUNT(*) AS weight,
                    MIN(e.message_date) AS first_seen,
                    MAX(e.message_date) AS last_seen
                FROM edges e
                LEFT JOIN observations r ON r.identifier = e.ref_key
                GROUP BY e.from_channel_id, e.ref_key, COALESCE(e.to_channel_id, r.channel_id), e.edge_type
                """
            )
            edges = cur.fetchall()

    graph = nx.MultiDiGraph()
    known_node_ids = set()
    crawled_channels = []
    pending_channels = []
    unresolved_mentions = []

    for row in channels_rows:
        c_id, username, title, description, members, niche, status, language, risk_score, classifier_result, classifier_reasons = row
        node_id = channel_node_id(c_id)
        known_node_ids.add(node_id)
        
        msgs = messages_by_channel.get(c_id, [])
        
        tme_link = db_pg.tme_link(username, invite_hashes.get(c_id))
        reasons_str = " | ".join(classifier_reasons) if isinstance(classifier_reasons, list) else (classifier_reasons or "")
        
        node_attrs = {
            "channel_id": c_id,
            "username": username or "",
            "tme_link": tme_link,
            "title": title or "",
            "description": description or "",
            "member_count": members or 0,
            "niche_match": int(niche or 0),
            "status": status or "",
            "language": language or "Unknown",
            "risk_score": risk_score or 0,
            "classifier_result": classifier_result or "Unclassified",
            "classifier_reasons": reasons_str,
            "linked_domains": "",
            "evidence_count": len(msgs)
        }
        
        graph.add_node(node_id, **node_attrs)
        if status and status.upper() == "DONE":
            crawled_channels.append(node_attrs)
        else:
            pending_channels.append(node_attrs)

    for from_id, ref_key, resolved_id, edge_type, weight, first_seen, last_seen in edges:
        source_node = channel_node_id(from_id)
        if source_node not in known_node_ids:
            graph.add_node(
                source_node,
                channel_id=from_id,
                username="",
                tme_link=db_pg.tme_link(None, invite_hashes.get(from_id)),
                title=f"Channel {from_id}",
                description="",
                member_count=0,
                niche_match=0,
                status="source_not_crawled",
                language="Unknown",
                risk_score=0,
                classifier_result="Unclassified",
                classifier_reasons="",
                linked_domains="",
                evidence_count=0
            )

        target_node = channel_node_id(resolved_id) if resolved_id else ref_key
        if target_node not in graph:
            is_bot = ref_key.startswith("bot:")
            uname = ref_key[4:] if is_bot else (ref_key.replace("username:", "") if ref_key.startswith("username:") else "")
            t_link = f"https://t.me/{uname}" if uname else ""

            disc_attrs = {
                "channel_id": resolved_id or "",
                "username": uname,
                "tme_link": t_link,
                "title": f"@{uname} (bot)" if is_bot else ref_key,
                "description": "",
                "member_count": 0,
                "niche_match": 0,
                "status": "bot" if is_bot else "discovered_not_crawled",
                "language": "Unknown",
                "risk_score": 0,
                "classifier_result": "Unclassified",
                "classifier_reasons": "",
                "linked_domains": "",
                "evidence_count": 0
            }
            graph.add_node(target_node, **disc_attrs)
            unresolved_mentions.append({
                "mention_text": ref_key,
                "found_in_channel_id": from_id
            })

        graph.add_edge(
            source_node,
            target_node,
            edge_type=edge_type,
            weight=weight,
            evidence_count=weight,
            first_seen=str(first_seen) if first_seen else "",
            last_seen=str(last_seen) if last_seen else "",
            reference=ref_key,
        )

    # Output file paths
    graphml_path = os.path.join(target_dir, "graph.graphml")
    nodes_csv_path = os.path.join(target_dir, "nodes.csv")
    edges_csv_path = os.path.join(target_dir, "edges.csv")
    crawled_csv_path = os.path.join(target_dir, "1_crawled_channels.csv")
    pending_csv_path = os.path.join(target_dir, "2_pending_channels.csv")
    unresolved_csv_path = os.path.join(target_dir, "3_unresolved_mentions.csv")

    # 1. Export GraphML
    nx.write_graphml(graph, graphml_path)

    # 2. Export nodes.csv
    with open(nodes_csv_path, "w", newline="", encoding="utf-8") as node_file:
        writer = csv.writer(node_file)
        writer.writerow([
            "node_id", "channel_id", "username", "tme_link", "title", "member_count",
            "niche_match", "status", "language", "risk_score",
            "classifier_result", "classifier_reasons", "linked_domains", "evidence_count", "description"
        ])
        for n, attrs in graph.nodes(data=True):
            writer.writerow([
                n,
                attrs.get("channel_id", ""),
                attrs.get("username", ""),
                attrs.get("tme_link", ""),
                attrs.get("title", ""),
                attrs.get("member_count", 0),
                attrs.get("niche_match", 0),
                attrs.get("status", ""),
                attrs.get("language", "Unknown"),
                attrs.get("risk_score", 0),
                attrs.get("classifier_result", "Unclassified"),
                attrs.get("classifier_reasons", ""),
                attrs.get("linked_domains", ""),
                attrs.get("evidence_count", 0),
                attrs.get("description", "")
            ])

    # 3. Export edges.csv
    with open(edges_csv_path, "w", newline="", encoding="utf-8") as edge_file:
        writer = csv.writer(edge_file)
        writer.writerow([
            "from_node", "to_node", "reference", "edge_type", "weight", "evidence_count", "first_seen", "last_seen"
        ])
        for u, v, attrs in graph.edges(data=True):
            writer.writerow([
                u,
                v,
                attrs.get("reference", ""),
                attrs.get("edge_type", ""),
                attrs.get("weight", 1),
                attrs.get("evidence_count", 1),
                attrs.get("first_seen", ""),
                attrs.get("last_seen", "")
            ])

    # 4. Export Crawled Channels
    with open(crawled_csv_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow([
            "channel_id", "username", "tme_link", "title", "member_count",
            "risk_score", "classifier_result", "classifier_reasons",
            "linked_domains", "evidence_message_count", "language", "niche_match", "description"
        ])
        for item in crawled_channels:
            writer.writerow([
                item.get("channel_id", ""), item.get("username", ""), item.get("tme_link", ""),
                item.get("title", ""), item.get("member_count", 0), item.get("risk_score", 0),
                item.get("classifier_result", ""), item.get("classifier_reasons", ""),
                item.get("linked_domains", ""), item.get("evidence_count", 0),
                item.get("language", ""), item.get("niche_match", 0), item.get("description", "")
            ])

    # 5. Export Pending Channels
    with open(pending_csv_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow([
            "channel_id", "username", "tme_link", "title", "member_count", "status", "niche_match", "description"
        ])
        for item in pending_channels:
            writer.writerow([
                item.get("channel_id", ""), item.get("username", ""), item.get("tme_link", ""),
                item.get("title", ""), item.get("member_count", 0), item.get("status", ""),
                item.get("niche_match", 0), item.get("description", "")
            ])

    # 6. Export Unresolved Mentions
    with open(unresolved_csv_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["mention_text", "found_in_channel_id"])
        for item in unresolved_mentions:
            writer.writerow([
                item.get("mention_text", ""), item.get("found_in_channel_id", "")
            ])

    # Copy crawled for easy access in docs
    shutil.copy(crawled_csv_path, "docs/crawled_channels.csv")

    print(f"Exported {graph.number_of_nodes()} nodes, {graph.number_of_edges()} evidence edges to run folder: [{target_dir}]")
    print(f"Files written inside '{target_dir}/': 1_crawled_channels.csv, 2_pending_channels.csv, 3_unresolved_mentions.csv, graph.graphml, nodes.csv, edges.csv")


if __name__ == "__main__":
    out_arg = sys.argv[1] if len(sys.argv) > 1 else None
    export(out_arg)
