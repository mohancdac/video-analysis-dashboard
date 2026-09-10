"""Join a channel by invite hash or public handle, then queue the read.

Relocated from `worker.join_channel` unchanged — pinned by
`tests/golden/join_channel.*.json`. The join response is the authoritative source of the
channel id, which for an invite-hash join was NULL on the task until now.
"""

from crawler.domain.errors import (
    AlreadyJoined,
    PermanentCrawlError,
    RetryableCrawlError,
)
from crawler.domain.entities import resolution
from crawler.domain.extraction import extractors
from crawler.domain.policy import progress as progress_policy

from crawler.application.crawl.resolve_entity_use_case import followup_params, is_invite_target


async def join_target(*, repo, task_id, channel_id, target_identifier, account_id, join):
    """Join `target_identifier` and queue its fetch.

    `join(is_invite, invite_hash)` performs the request and returns the joined channel as a
    `ResolvedTarget`, or None when the response carried no chat. It raises `AlreadyJoined`
    when this account is a participant already, `RetryableCrawlError` for a flood wait, and
    anything else for a refusal.
    """
    if not target_identifier:
        raise PermanentCrawlError("No target identifier provided for JOIN_CHANNEL")

    repo.record_progress(task_id, progress_policy.report(
        progress_policy.JOINING, note=f"joining {target_identifier}"))
    followup = followup_params(repo, task_id)

    is_invite = is_invite_target(repo, target_identifier)
    match = extractors.INVITE_LINK_RE.fullmatch(target_identifier)
    invite_hash = (match.group(1) if match else target_identifier) if is_invite else None

    try:
        joined = await join(is_invite, invite_hash)
        # Three outcomes, and each says a different thing. A settled outcome is still an
        # outcome: this path completes the task successfully either way, so the one that
        # queues nothing has to say why rather than leaving "Finished" to stand as the answer.
        if joined is None:
            print(f"[join] {target_identifier}: the response carried no chat; "
                  "nothing to record")
        elif joined.kind != resolution.CHANNEL:
            print(f"[join] {target_identifier}: joined a {joined.type_name}, which this "
                  "account cannot read; not recorded as a membership")
        else:
            repo.record_membership(joined.channel_id, account_id,
                                   access_hash=joined.access_hash, capability="MEMBER",
                                   join_method="join_task")
            repo.record_joined_channel(
                joined.channel_id, joined.username, joined.title,
                member_count=joined.member_count, is_broadcast=joined.is_broadcast,
                visibility="PUBLIC" if joined.username else "PRIVATE")
            repo.queue_task(joined.channel_id, "FETCH_HISTORY", params=followup)

    except AlreadyJoined:
        # Nothing can be recorded without a channel id, and an invite-hash join has none until
        # the response arrives. It completes cleanly regardless: the hash is already marked
        # handled, so it will not be re-checked.
        if channel_id is not None:
            repo.record_membership(channel_id, account_id, capability="MEMBER")
            repo.queue_task(channel_id, "FETCH_HISTORY", params=followup)
        else:
            print(f"[join] already a participant of invite {target_identifier}; "
                  "no channel id to record")
    except RetryableCrawlError:
        # Ordered before the catch-all deliberately. Inline, the `FloodWaitError` clause came
        # first and won; here the flood wait arrives already translated, so without this it
        # falls into the refusal branch below and the task is **blocked instead of retried** —
        # a transient rate limit turned into a channel nobody reads again.
        raise
    except Exception as exc:  # noqa: BLE001 - a refusal is recorded, not raised
        if channel_id is not None:
            repo.record_membership(channel_id, account_id, capability="BLOCKED",
                                   blocked_reason=str(exc))
        repo.block_task(task_id)
