"""Backfill subscriber counts and channel bios for already-crawled channels.

Neither field was ever captured: participants_count and `about` live on ChannelFull, but the
crawler only ever held a Channel (from resolving a username) or a ChatInviteAlready, and the
old code read the fields off the wrong object and wrote 0/"" over them. worker.fetch_channel_full
now fills them going forward; this fills the rows that were crawled before that fix.

Separate from the crawler on purpose: it costs one API call per channel and reads no messages,
so it can be paced independently and stopped at any point. Progress is committed per channel,
so re-running only picks up what is still missing.

    python backfill_channel_full.py --run freshrun --session vedant_session
    python backfill_channel_full.py --run default --session vedant_session --limit 200 --delay 2.5
"""

import argparse
import asyncio

from telethon import TelegramClient, errors
from telethon.tl.functions.channels import GetFullChannelRequest
from telethon.tl.types import InputPeerChannel

import account_manager
import db_pg as db


def pending_channels(conn, account_id, limit, refresh):
    """Channels missing a member count (or bio), most-interesting first.

    Ordered by risk so a partial run still enriches the channels that matter most.

    The access_hash is scoped to account_id on purpose: a hash is only valid for the account
    that obtained it, so borrowing another account's hash raises ChannelInvalidError.
    """
    # Keyed on full_fetched_at, not on the values: a channel with no bio has description NULL
    # forever, so a value-based predicate would re-request it on every pass.
    where = "TRUE" if refresh else "c.full_fetched_at IS NULL"
    with conn.cursor() as cur:
        cur.execute(f"""
            SELECT c.channel_id, c.username, c.title,
                   (SELECT ca.access_hash FROM channel_access ca
                     WHERE ca.channel_id = c.channel_id AND ca.account_id = %s
                       AND ca.access_hash IS NOT NULL LIMIT 1)
            FROM channels c
            WHERE {where}
              AND COALESCE(c.status, '') <> 'RESTRICTED'
            ORDER BY COALESCE(c.risk_score, 0) DESC, c.channel_id
            LIMIT %s
        """, (account_id, limit))
        return cur.fetchall()


async def backfill(session_name, run, limit, delay, refresh):
    db.set_active_run(run)
    api_id, api_hash = account_manager.get_credentials(session_name)
    client = TelegramClient(session_name, api_id, api_hash)
    await client.connect()
    if not await client.is_user_authorized():
        raise RuntimeError(f"Session '{session_name}' is not authorized. Log it in via the worker first.")

    me = await client.get_me()
    print(f"[{session_name}] Logged in as {me.username or me.id}; run='{run}'")

    with db.get_db(run) as conn:
        conn.autocommit = True
        account_id = db.get_or_create_account(conn, me.username or str(me.id), session_name)
        targets = pending_channels(conn, account_id, limit, refresh)
        print(f"{len(targets)} channel(s) to enrich (delay {delay}s ≈ {len(targets) * delay / 60:.1f} min)\n")

        done = failed = 0
        for i, (channel_id, username, title, access_hash) in enumerate(targets, 1):
            label = f"@{username}" if username else f"id:{channel_id}"
            # Prefer the stored access_hash: it needs no extra resolve call. A public
            # @username works without one; a private channel with neither is unreachable.
            if access_hash is not None:
                peer = InputPeerChannel(channel_id, access_hash)
            elif username:
                peer = username
            else:
                print(f"[{i}/{len(targets)}] {label}: skipped (no access_hash and no username)")
                failed += 1
                continue

            try:
                full = await client(GetFullChannelRequest(peer))
            except errors.FloodWaitError as exc:
                print(f"[{i}/{len(targets)}] FLOOD WAIT {exc.seconds}s — stopping. "
                      f"Re-run later to continue from here.")
                break
            except Exception as exc:
                print(f"[{i}/{len(targets)}] {label}: {type(exc).__name__}: {exc}")
                failed += 1
                await asyncio.sleep(delay)
                continue

            fc = getattr(full, "full_chat", None)
            about = (getattr(fc, "about", None) or "").strip() or None
            members = getattr(fc, "participants_count", None)
            # Metadata-only write: stamps full_fetched_at and never touches crawl state.
            db.record_channel_full(conn, channel_id, about, members)
            done += 1
            print(f"[{i}/{len(targets)}] {label}: members={members if members is not None else '?'}"
                  f" bio={'yes' if about else 'no'}  ({title or ''})"[:120])
            await asyncio.sleep(delay)

    await client.disconnect()
    print(f"\nEnriched {done}, failed/skipped {failed}.")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--session", required=True, help="session name from the account roster")
    ap.add_argument("--run", default="default", help="run/schema to backfill (default: default)")
    ap.add_argument("--limit", type=int, default=100, help="max channels this pass (default: 100)")
    ap.add_argument("--delay", type=float, default=2.0, help="seconds between calls (default: 2.0)")
    ap.add_argument("--refresh", action="store_true",
                    help="re-fetch every channel, not just those missing data")
    args = ap.parse_args()
    asyncio.run(backfill(args.session, args.run, args.limit, args.delay, args.refresh))
