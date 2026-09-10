#!/usr/bin/env python3
"""Re-extract phone numbers from every message already crawled.

The rule that used to find phones required a `+` glued to contiguous digits, so it missed
every number a human actually typed and never looked at `MessageEntityPhone` at all. This
replays `domain/extraction/phones.extract` over the stored `raw_messages` and writes what it
finds into `phone_numbers` / `message_phone_numbers`, the same tables the crawl writes, so
the intel projection and the Reverse Lookup page pick it up with no further change.

Reads `raw_messages` rather than `message_evidence` because the entity list — Telegram's own
`MessageEntityPhone` spans, the largest single source — only exists in the stored JSON.

    .venv/bin/python scripts/rescan_phones.py --dry-run          # report, write nothing
    .venv/bin/python scripts/rescan_phones.py                    # write to `default`
    .venv/bin/python scripts/rescan_phones.py --run freshrun

Idempotent: every insert is ON CONFLICT, so re-running after more crawling only adds what is
new. Nothing is deleted — a number the old rule found and this one does not is left alone,
because this is evidence and removing it needs a human decision, not a heuristic's silence.
"""

import argparse
import os
import sys
from collections import Counter, defaultdict

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from crawler.adapters.persistence.postgres import schema
from crawler.adapters.persistence.postgres.connection import run_connection
from crawler.domain.extraction import phones as P  # noqa: E402

BATCH = 5000


def iter_messages(conn):
    """(channel_id, message_id, text, entities) for every stored message with a body.

    A server-side cursor: `default` alone holds 276k messages and materialising their JSON
    client-side is gigabytes.
    """
    cur = conn.cursor(name="rescan_phones")
    cur.itersize = BATCH
    cur.execute("""SELECT channel_id, msg_id,
                          message_json->>'message',
                          message_json->'entities'
                     FROM raw_messages
                    WHERE message_json->>'message' IS NOT NULL
                      AND message_json->>'message' <> ''""")
    try:
        yield from cur
    finally:
        cur.close()


def link_urls_from(entities):
    """Link targets that never appear in the visible text.

    A `textUrl` entity renders as "Click here" and hides its href, which is where
    `+15798177049` lives in three channels and in none of their message bodies.
    """
    urls = []
    for entity in entities or ():
        if isinstance(entity, dict) and entity.get("url"):
            urls.append(entity["url"])
    return urls


def rescan(run, *, dry_run=False, limit=None):
    conn_ctx = run_connection(run)
    with conn_ctx as conn:
        conn.autocommit = False
        if not dry_run:
            schema.ensure_phone_source(conn)

        by_source = Counter()
        numbers = defaultdict(set)          # e164 -> channels
        pairs = []                          # (channel_id, message_id, e164, source)
        scanned = 0

        for channel_id, message_id, text, entities in iter_messages(conn):
            scanned += 1
            if limit and scanned > limit:
                break
            hits = P.extract(text, entities=entities or (),
                             link_urls=link_urls_from(entities))
            for hit in hits:
                by_source[hit.source] += 1
                numbers[hit.e164].add(channel_id)
                pairs.append((channel_id, message_id, hit.e164, hit.source))

        print(f"scanned {scanned} messages in run {run!r}")
        print(f"  {len(numbers)} distinct numbers across "
              f"{len({c for chans in numbers.values() for c in chans})} channels")
        for source in P.SOURCE_CONFIDENCE:
            if by_source[source]:
                print(f"    {source:16s} {by_source[source]:>6} hits")

        shared = {n: c for n, c in numbers.items() if len(c) > 1}
        print(f"  {len(shared)} numbers appear in more than one channel")
        for number, chans in sorted(shared.items(), key=lambda kv: -len(kv[1]))[:10]:
            print(f"      [{len(chans)} ch] {number}")

        with conn.cursor() as cur:
            cur.execute("SELECT count(*) FROM phone_numbers")
            before = cur.fetchone()[0]

        if dry_run:
            print(f"\n  phone_numbers holds {before} today; DRY RUN, nothing written.")
            conn.rollback()
            return

        written = 0
        with conn.cursor() as cur:
            for channel_id, message_id, number, source in pairs:
                cur.execute("INSERT INTO phone_numbers (phone) VALUES (%s) "
                            "ON CONFLICT (phone) DO NOTHING", (number,))
                cur.execute("SELECT id FROM phone_numbers WHERE phone = %s", (number,))
                row = cur.fetchone()
                if not row:
                    continue
                cur.execute(
                    "INSERT INTO message_phone_numbers "
                    "  (channel_id, message_id, phone_id, source) VALUES (%s, %s, %s, %s) "
                    "ON CONFLICT (channel_id, message_id, phone_id) DO UPDATE "
                    "  SET source = COALESCE(EXCLUDED.source, message_phone_numbers.source)",
                    (channel_id, message_id, row[0], source))
                written += 1
            cur.execute("SELECT count(*) FROM phone_numbers")
            after = cur.fetchone()[0]
        conn.commit()
        print(f"\n  wrote {written} message->phone links; "
              f"phone_numbers {before} -> {after} (+{after - before})")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", default="default")
    parser.add_argument("--dry-run", action="store_true",
                        help="report what would be found and write nothing")
    parser.add_argument("--limit", type=int, help="stop after N messages (for a smoke test)")
    args = parser.parse_args()
    rescan(args.run, dry_run=args.dry_run, limit=args.limit)


if __name__ == "__main__":
    main()
