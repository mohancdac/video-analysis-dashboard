"""The two enrichment calls a crawl makes about the channel itself: its bio and its operators.

Relocated from `worker.fetch_channel_full` / `fetch_channel_admins` — pinned by
`tests/golden/channel_full.*.json` and `channel_admins.*.json`. Both are best-effort: a bio
and an admin list are bonus signals, never a reason to fail a crawl.
"""

from crawler.domain.errors import FloodWait


async def fetch_profile(*, repo, channel_id, already_fetched, get_full):
    """Record the subscriber count and bio. Returns the description when it learns one.

    `participants_count` and `about` live on ChannelFull, not Channel, and a resolve only ever
    sees a Channel — which is why every channel read 0 members with a blank description until
    this call existed. Issued once per channel, keyed on `full_fetched_at` rather than on the
    values: a channel legitimately having no bio must not look pending forever.

    `get_full()` returns `(about, members)` and raises `FloodWait` when rate-limited.
    """
    if already_fetched:
        return None
    try:
        about, members = await get_full()
    except FloodWait:
        # Out, so the pass reports it to the account's budget and backs off. It used to leave
        # as Telethon's own error, which is not a RetryableCrawlError — so it fell through the
        # catch-all, the task was retried, and neither of the two things a flood wait exists
        # to trigger happened.
        raise
    except Exception as exc:  # noqa: BLE001
        # Basic groups and revoked access land here. A bonus signal, never a crawl failure.
        print(f"[full] {channel_id}: not available ({type(exc).__name__})")
        return None

    repo.record_channel_full(channel_id, about, members)
    print(f"[full] {channel_id}: members={members if members is not None else '?'}, "
          f"bio={'yes' if about else 'no'}")
    return about


async def fetch_admins(*, repo, channel_id, get_admins):
    """Record a channel's owner and admins.

    `get_admins()` returns `(user_id, username, display_name, role)` tuples, or None when the
    list could not be read — which is the ordinary case for a public broadcast channel, and
    different from a channel that has none.
    """
    people = await get_admins()
    if people is None:
        return

    count = 0
    for user_id, username, display, role in people:
        try:
            repo.record_channel_admin(channel_id, user_id, username, display, role)
            count += 1
        except Exception:  # noqa: BLE001 - one bad entry must not lose the rest
            continue
    if count:
        print(f"[admins] {channel_id}: recorded {count} admin(s)/owner(s)")
