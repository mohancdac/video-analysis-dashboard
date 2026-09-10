"""Find channels advertised as somebody's *backup / successor* in already-crawled messages.

A gambling channel that expects to be banned names its replacement in advance — "backup
channel @xyz", "if this one gets deleted join @xyz". That replacement is the most valuable
target in the dataset and the pipeline is structurally blind to it: it is empty today, so it
scores Low/Unassessed and drops out of the risk views, and it is usually named once as a bare
@mention, which schedule_new_targets defers for lack of corroboration. When the ban lands,
traffic moves there and the trail is gone.

This script reads the phrase around every reference in the messages already stored in
Postgres. Pure database work — no Telegram API calls — so it can be re-run freely, including
after the phrase lists change.

    .venv/bin/python scripts/detect_backups.py --run default --dry-run
    .venv/bin/python scripts/detect_backups.py --run default
    .venv/bin/python scripts/detect_backups.py --run default --min-confidence 0.75

Moved from the repository root, where it predated `scripts/`. It has no live callers — the
Dashboard only tells an analyst to run it by hand — so this is a pure file move alongside its
siblings here (`rescan_phones.py`, `refresh_intel.py`), with no behavioural change.
"""

import argparse
import os
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from crawler.adapters.persistence.postgres import schema
from crawler.adapters.persistence.postgres.channel_repository import ChannelRepository
from crawler.adapters.persistence.postgres.crawl_history_repository import CrawlHistoryRepository
from crawler.adapters.persistence.postgres.connection import run_connection
from crawler.domain.extraction import extractors  # noqa: E402


def scan(run, dry_run=False, min_confidence=0.0, verbose_samples=15):
    """Scans every stored message for backup/successor claims. Returns the list of hits."""
    hits = []
    with run_connection(run) as conn:
        schema.ensure_channel_promotions(conn)
        with conn.cursor(name="backup_scan") as cur:   # server-side cursor: 300k+ rows
            cur.itersize = 5000
            cur.execute("""
                SELECT channel_id, message_id, message_date, raw_text
                FROM message_evidence
                WHERE raw_text <> ''""")
            scanned = 0
            for channel_id, message_id, message_date, raw_text in cur:
                scanned += 1
                for hit in extractors.detect_promotion_context(raw_text):
                    if hit["confidence"] < min_confidence:
                        continue
                    hits.append((channel_id, message_id, message_date, hit))

        if not dry_run:
            for channel_id, message_id, message_date, hit in hits:
                CrawlHistoryRepository(conn).record_promotion(channel_id, message_id, hit, message_date)
            linked = ChannelRepository(conn).link_promotions()
        else:
            linked = 0

    report(run, scanned, hits, dry_run, linked, verbose_samples)
    return hits


def report(run, scanned, hits, dry_run, linked, samples):
    kinds = Counter(h[3]["promo_kind"] for h in hits)
    keywords = Counter(h[3]["keyword"] for h in hits)
    targets = {h[3]["identifier"] for h in hits}
    promoters = {h[0] for h in hits}
    strong = [h for h in hits if h[3]["promo_kind"] == "backup"]

    print(f"\n[{run}] scanned {scanned:,} stored messages")
    print(f"  {len(hits):,} promotion claims  ->  {len(targets):,} distinct target channels "
          f"named by {len(promoters):,} channels")
    for kind, n in kinds.most_common():
        print(f"    {kind:16s} {n:,}")
    if not dry_run:
        print(f"  stored; {linked:,} claims linked to an already-known channel")
    else:
        print("  DRY RUN — nothing written")

    print("\n  top phrases:")
    for kw, n in keywords.most_common(12):
        print(f"    {n:5,}  {kw}")

    def show(label, group):
        print(f"\n  sample {label} (of {len(group):,}):")
        seen, shown = set(), 0
        for channel_id, message_id, _date, hit in sorted(group, key=lambda h: -h[3]["confidence"]):
            if hit["identifier"] in seen:
                continue
            seen.add(hit["identifier"])
            shown += 1
            if shown > samples:
                break
            print(f"    @{hit['identifier']}  conf={hit['confidence']}  "
                  f"phrase={hit['keyword']!r} d={hit['distance']}w "
                  f"{'before' if hit['before'] else 'after'}")
            print(f"      from channel {channel_id} msg {message_id}: {hit['snippet'][:190]}")

    show("explicit-backup claims", strong)
    show("weaker successor hints", [h for h in hits if h[3]["promo_kind"] == "successor_hint"])


def summarize_watchlist(run, min_confidence=0.6, limit=25):
    """Prints the resulting watchlist: who is advertised, by whom, and is it empty right now."""
    with run_connection(run) as conn:
        rows = ChannelRepository(conn).backup_watchlist(min_confidence)
    print(f"\n[{run}] backup watchlist — {len(rows)} channels advertised as a successor "
          f"(confidence >= {min_confidence})")
    print(f"  {'target':28s} {'promoters':>9s} {'promoter risk':>13s} {'msgs stored':>11s}  status")
    for r in rows[:limit]:
        status = r["target_status"] or ("NOT CRAWLED" if not r["to_channel_id"] else "?")
        print(f"  @{(r['ref_key'] or '')[:27]:27s} {r['promoters']:>9} "
              f"{(r['top_promoter_risk'] or 0):>13} {(r['target_messages'] or 0):>11}  {status}")
    if len(rows) > limit:
        print(f"  … and {len(rows) - limit} more")
    uncrawled = [r for r in rows if not r["target_messages"]]
    print(f"\n  {len(uncrawled)} of {len(rows)} have NO stored messages — empty or never "
          f"crawled. These are the ones that go live when a ban lands.")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run", default="default", help="run/schema to scan (default: default)")
    ap.add_argument("--dry-run", action="store_true", help="report findings without storing")
    ap.add_argument("--min-confidence", type=float, default=0.0,
                    help="ignore claims below this confidence (default: 0.0, store everything)")
    ap.add_argument("--samples", type=int, default=15, help="how many sample claims to print")
    args = ap.parse_args()
    scan(args.run, args.dry_run, args.min_confidence, args.samples)
    if not args.dry_run:
        summarize_watchlist(args.run)
