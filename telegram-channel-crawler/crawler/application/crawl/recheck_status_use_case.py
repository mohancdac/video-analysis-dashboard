"""Ask Telegram whether one channel is still up, and record every outcome.

Relocated from `worker.recheck_status` unchanged — pinned by
`tests/golden/recheck_status.*.json`. A separate task type because `fetch_history` builds an
InputPeerChannel whenever a hash is held, and an InputPeer carries no restriction data at all.
"""

from crawler.domain.errors import ChannelGone
from crawler.domain.policy import bans


async def recheck_status(*, repo, channel_id, check):
    """Record what one liveness check found and return its verdict.

    Every outcome is written, "still live" included: a check that found nothing changed is new
    information, because it moves the clock forward — and the clock is what lets a report say
    "still promoting as of the 7th" rather than "the database says live".

    `check()` returns the channel as a `ResolvedTarget` or raises `ChannelGone`.
    """
    try:
        found = await check()
    except ChannelGone as exc:
        # Not a ban. Telegram is not saying anything was violated, it is saying there is
        # nothing there, and only one of those is evidence of a takedown.
        repo.record_status_check(channel_id, "gone", str(exc),
                                 checked_by=bans.CHECKED_BY_CRAWL)
        print(f"[status] {channel_id}: gone ({exc.error_name})")
        return "gone"

    detail = found.restriction_detail
    state = "banned" if detail else "live"
    repo.record_status_check(channel_id, state, detail, checked_by=bans.CHECKED_BY_CRAWL)
    print(f"[status] {channel_id}: {state}" + (f" — {detail}" if detail else ""))
    return state
