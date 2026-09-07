"""Merge every run schema into `public` (the `default` run).

Runs inside ONE transaction. Pass --commit to keep it; without that it rolls back and only
reports what it would have done.

The three things that make this dangerous, and how each is handled:

* **account_id means a different account in each run.** It is a per-schema serial assigned in
  insertion order, so `public` id 1 is Shinchan9802 while `freshrun` id 1 is 8703889393.
  `channel_access.access_hash` is per account and meaningless to another one — merging on the
  raw id would produce rows that raise ChannelInvalidError, which reads exactly like the
  channel being deleted. Accounts are merged on `name` and every account_id is remapped.

* **Value tables use per-schema serials.** domains.id, urls.id and four others are referenced
  by the message_* link tables. Each is deduplicated on its natural key and every foreign key
  rewritten through the resulting map.

* **Column sets differ between schemas.** Runs created before a migration lack columns the
  others have. Every copy intersects the two column lists rather than assuming they match.
"""

import argparse
import sys

sys.path.insert(0, "/home/cdac/Desktop/Vedant-Cdac/telegram-channel-crawler")
import db_pg  # noqa: E402

TARGET = "public"
SOURCES = ["freshrun", "jalwa", "r_29th_jul", "vedant", "tashanwin", "ocr_trail"]

#: (value table, natural key column) -> the link tables and columns referencing its id.
VALUE_TABLES = {
    "domains": ("domain", [("message_domains", "domain_id")]),
    "urls": ("url", [("message_urls", "url_id")]),
    "crypto_wallets": ("address", [("message_crypto_wallets", "wallet_id")]),
    "emails": ("email", [("message_emails", "email_id")]),
    "phone_numbers": ("phone", [("message_phone_numbers", "phone_id")]),
    "upi_ids": ("upi_id", [("message_upi_ids", "upi_id_ref")]),
    "bots": ("username", [("channel_bots", "bot_id")]),
    "users": ("username", [("channel_users", "user_id")]),
}

#: Copied on their natural keys, conflicts skipped. Order matters only where a table is
#: referenced by a later one.
PLAIN_TABLES = [
    ("channel_aliases", "(channel_id, alias)"),
    ("channel_admins", "(channel_id, tg_user_id)"),
    ("channel_promotions", "(from_channel_id, ref_key, message_id)"),
    ("message_evidence", "(channel_id, message_id)"),
    ("message_media", "(channel_id, message_id, sha256)"),
    ("resolved_non_channels", "(identifier)"),
    ("domain_suppressions", "(domain)"),
    ("url_status", "(target)"),
    ("crawler_runs", "(name)"),
    ("observations", "(type, identifier, from_channel)"),
    ("edges", "(from_channel_id, ref_key, edge_type, message_id)"),
]


def columns(cur, schema, table):
    cur.execute("""SELECT column_name FROM information_schema.columns
                    WHERE table_schema=%s AND table_name=%s ORDER BY ordinal_position""",
                (schema, table))
    return [r[0] for r in cur.fetchall()]


def exists(cur, schema, table):
    cur.execute("""SELECT 1 FROM information_schema.tables
                    WHERE table_schema=%s AND table_name=%s""", (schema, table))
    return bool(cur.fetchone())


def common(cur, src, table, drop=()):
    """Columns present in both schemas, minus `drop` (serial ids we let the target assign)."""
    target_cols = set(columns(cur, TARGET, table))
    return [c for c in columns(cur, src, table)
            if c in target_cols and c not in drop]


def report(label, n):
    print(f"    {label:38} {n:>8}")


def merge_accounts(cur, src):
    """Merge on `name`, returning {src_account_id: target_account_id}.

    The landmine. See the module docstring.
    """
    cur.execute(f"SELECT account_id, name FROM {src}.accounts")
    src_rows = cur.fetchall()
    mapping = {}
    for account_id, name in src_rows:
        cur.execute(f"SELECT account_id FROM {TARGET}.accounts WHERE name = %s", (name,))
        row = cur.fetchone()
        if row:
            mapping[account_id] = row[0]
            continue
        cols = common(cur, src, "accounts", drop=("account_id",))
        collist = ", ".join(cols)
        cur.execute(
            f"INSERT INTO {TARGET}.accounts ({collist}) "
            f"SELECT {collist} FROM {src}.accounts WHERE account_id = %s "
            f"RETURNING account_id", (account_id,))
        mapping[account_id] = cur.fetchone()[0]
    return mapping


def merge_value_table(cur, src, table, natural_key):
    """Deduplicate on the natural key, returning {src_id: target_id}."""
    if not exists(cur, src, table):
        return {}
    # Every column, not just the key: crypto_wallets.wallet_type is NOT NULL, and any other
    # value table may grow a required column later. The id is dropped so the target assigns
    # its own, which is the whole reason a remap is needed.
    cols = common(cur, src, table, drop=("id",))
    collist = ", ".join(cols)
    cur.execute(f"""
        INSERT INTO {TARGET}.{table} ({collist})
        SELECT {collist} FROM {src}.{table} s
        ON CONFLICT ({natural_key}) DO NOTHING""")
    cur.execute(f"""
        SELECT s.id, t.id
          FROM {src}.{table} s
          JOIN {TARGET}.{table} t ON t.{natural_key} = s.{natural_key}""")
    return dict(cur.fetchall())


def copy_channels(cur, src):
    """Channels, freshest crawl winning where two runs disagree.

    Measured before the merge: only 3 of 135 cross-run channels genuinely disagree on a
    verdict, and in each case the runs saw different message windows — so neither is wrong and
    the later one is better informed.
    """
    cols = common(cur, src, "channels")
    collist = ", ".join(cols)
    updatable = [c for c in cols if c not in ("channel_id", "first_seen")]
    # COALESCE(EXCLUDED, existing) for everything, except the timestamps which take the
    # earliest/latest, and crawl_origin which keeps the strongest claim.
    sets = []
    for c in updatable:
        if c == "last_seen" or c == "last_crawled":
            sets.append(f"{c} = GREATEST(channels.{c}, EXCLUDED.{c})")
        elif c == "crawl_origin":
            sets.append(f"{c} = GREATEST(channels.{c}, EXCLUDED.{c})")
        else:
            sets.append(f"{c} = CASE WHEN EXCLUDED.last_crawled IS NOT NULL AND "
                        f"(channels.last_crawled IS NULL OR "
                        f"EXCLUDED.last_crawled >= channels.last_crawled) "
                        f"THEN COALESCE(EXCLUDED.{c}, channels.{c}) ELSE channels.{c} END")
    cur.execute(f"""
        INSERT INTO {TARGET}.channels ({collist})
        SELECT {collist} FROM {src}.channels
        ON CONFLICT (channel_id) DO UPDATE SET
            first_seen = LEAST(channels.first_seen, EXCLUDED.first_seen),
            {', '.join(sets)}""")
    return cur.rowcount


def copy_raw_messages(cur, src):
    """Messages, the more recently written copy winning.

    Measured: 8790 keys collide across runs and 7186 of those differ, but the differing fields
    are almost entirely volatile — `media` (57%, file references expire and are reissued),
    `views` (47%), `replies`, `reactions`. Text differs in 1 of 8716 and edit_date in 4. The
    later copy is the better record of all of those.
    """
    cols = common(cur, src, "raw_messages")
    collist = ", ".join(cols)
    cur.execute(f"""
        INSERT INTO {TARGET}.raw_messages ({collist})
        SELECT {collist} FROM {src}.raw_messages
        ON CONFLICT (channel_id, msg_id) DO UPDATE SET
            message_json = CASE WHEN EXCLUDED.created_at > raw_messages.created_at
                                THEN EXCLUDED.message_json ELSE raw_messages.message_json END,
            created_at   = GREATEST(raw_messages.created_at, EXCLUDED.created_at)""")
    return cur.rowcount


def copy_channel_access(cur, src, account_map):
    """Access hashes, with account ids remapped. Nothing here may use a raw source id."""
    if not account_map:
        return 0
    cols = common(cur, src, "channel_access")
    collist = ", ".join(f"s.{c}" if c != "account_id" else "m.dst" for c in cols)
    values = ", ".join(f"({k}, {v})" for k, v in account_map.items())
    cur.execute(f"""
        INSERT INTO {TARGET}.channel_access ({', '.join(cols)})
        SELECT {collist} FROM {src}.channel_access s
        JOIN (VALUES {values}) AS m(src, dst) ON m.src = s.account_id
        ON CONFLICT (channel_id, account_id) DO UPDATE SET
            access_hash   = COALESCE(EXCLUDED.access_hash, channel_access.access_hash),
            last_verified = GREATEST(channel_access.last_verified, EXCLUDED.last_verified)""")
    return cur.rowcount


def copy_link_table(cur, src, table, id_column, id_map):
    """A message_* link table, foreign keys rewritten through `id_map`."""
    if not exists(cur, src, table) or not id_map:
        return 0
    cols = common(cur, src, table)
    if id_column not in cols:
        return 0
    select = ", ".join(f"s.{c}" if c != id_column else "m.dst" for c in cols)
    values = ", ".join(f"({k}, {v})" for k, v in id_map.items())
    cur.execute(f"""
        INSERT INTO {TARGET}.{table} ({', '.join(cols)})
        SELECT {select} FROM {src}.{table} s
        JOIN (VALUES {values}) AS m(src, dst) ON m.src = s.{id_column}
        ON CONFLICT DO NOTHING""")
    return cur.rowcount


def copy_plain(cur, src, table, conflict, drop=()):
    if not exists(cur, src, table):
        return 0
    cols = common(cur, src, table, drop=drop)
    if not cols:
        return 0
    collist = ", ".join(cols)
    cur.execute(f"""
        INSERT INTO {TARGET}.{table} ({collist})
        SELECT {collist} FROM {src}.{table}
        ON CONFLICT {conflict} DO NOTHING""")
    return cur.rowcount


def copy_pending_tasks(cur, src):
    """Only outstanding work, not task history.

    A finished task in another run records that that crawl did something; it is not evidence
    and importing thousands of them would bury the live queue. Outstanding work is different —
    it is a channel nobody has looked at yet.
    """
    cols = common(cur, src, "crawl_tasks", drop=("task_id",))
    collist = ", ".join(cols)
    cur.execute(f"""
        INSERT INTO {TARGET}.crawl_tasks ({collist})
        SELECT {collist} FROM {src}.crawl_tasks s
         WHERE s.status IN ('PENDING', 'CLAIMED')
           AND NOT EXISTS (
               SELECT 1 FROM {TARGET}.crawl_tasks t
                WHERE t.task_type = s.task_type
                  AND t.status IN ('PENDING', 'CLAIMED')
                  AND (t.channel_id IS NOT DISTINCT FROM s.channel_id)
                  AND (lower(t.target_identifier) IS NOT DISTINCT FROM
                       lower(s.target_identifier)))""")
    return cur.rowcount


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--commit", action="store_true")
    args = parser.parse_args()

    with db_pg.get_db() as conn:
        conn.autocommit = False
        cur = conn.cursor()
        cur.execute("SET search_path TO public")

        before = {}
        for table in ("channels", "raw_messages", "domains", "urls", "message_domains",
                      "message_urls", "channel_access", "accounts", "observations", "edges"):
            cur.execute(f"SELECT count(*) FROM {TARGET}.{table}")
            before[table] = cur.fetchone()[0]

        for src in SOURCES:
            print(f"\n=== {src}")
            account_map = merge_accounts(cur, src)
            report("accounts mapped", len(account_map))

            id_maps = {}
            for table, (natural_key, _links) in VALUE_TABLES.items():
                id_maps[table] = merge_value_table(cur, src, table, natural_key)
            report("value ids mapped", sum(len(m) for m in id_maps.values()))

            report("channels", copy_channels(cur, src))
            report("raw_messages", copy_raw_messages(cur, src))
            report("channel_access", copy_channel_access(cur, src, account_map))

            moved = 0
            for table, (_nk, links) in VALUE_TABLES.items():
                for link_table, id_column in links:
                    moved += copy_link_table(cur, src, link_table, id_column, id_maps[table])
            report("link rows (remapped)", moved)

            plain = 0
            for table, conflict in PLAIN_TABLES:
                drop = ("obs_id",) if table == "observations" else \
                       ("id",) if table == "edges" else ()
                plain += copy_plain(cur, src, table, conflict, drop=drop)
            report("plain rows", plain)
            report("pending tasks", copy_pending_tasks(cur, src))

        print("\n=== target totals")
        print(f"    {'table':24} {'before':>10} {'after':>10} {'delta':>9}")
        for table, was in before.items():
            cur.execute(f"SELECT count(*) FROM {TARGET}.{table}")
            now = cur.fetchone()[0]
            print(f"    {table:24} {was:10} {now:10} {now - was:+9}")

        if args.commit:
            conn.commit()
            print("\nCOMMITTED")
        else:
            conn.rollback()
            print("\nrolled back — dry run only")


if __name__ == "__main__":
    main()
