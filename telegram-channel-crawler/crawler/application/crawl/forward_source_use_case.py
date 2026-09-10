"""Resolve a forwarded-from channel once, store its access_hash, queue it for crawl.

Relocated from `worker.handle_forward_source` unchanged — pinned by
`tests/golden/forward_source.*.json`. A forward is the strongest relationship signal the
crawl gets, so the source is crawled rather than only drawn as a graph edge.
"""

from crawler.domain.entities import resolution


async def handle_forward_source(*, repo, src_id, account_id, get_chat, name_gate):
    """Queue the forwarded source, or explain why not. Best-effort throughout.

    `get_chat()` returns a `ResolvedTarget` and is read off the entity Telegram already
    attached to the message — going back through `get_entity(src_id)` would spend a
    rate-limited resolve per channel and fails outright for sources this account cannot
    address directly.
    """
    if not repo.channel_needs_fetch(src_id):
        return
    try:
        found = await get_chat()
    except Exception as exc:  # noqa: BLE001 - keep the edge and move on
        print(f"[forward] {src_id}: get_chat failed ({type(exc).__name__})")
        return
    if found.kind != resolution.CHANNEL:
        return

    niche = 1 if name_gate(found.title, "") else 0
    repo.record_forwarded_channel(found.channel_id, found.username, found.title, niche)
    if not niche:
        print(f"[forward] {found.channel_id} (@{found.username}) skipped by niche filter")
        return

    if found.access_hash:
        repo.record_readable_access(found.channel_id, account_id, found.access_hash)
        repo.queue_fetch(found.channel_id)
        print(f"[forward] queued FETCH_HISTORY for forwarded source {found.channel_id} "
              f"(@{found.username})")
    elif found.username:
        repo.queue_resolve(found.username)
