"""Run exactly one queued task, then stop. The one-shot path.

Relocated from `worker.run_single_task` unchanged — pinned by `tests/golden/run_task.*.json`.
An analyst pressing "fetch more" wants that one channel pulled now, not a full pass that
drains the queue and spends the account's resolve budget on unrelated work.
"""

import traceback

from crawler.domain.errors import (
    FloodWait,
    PermanentCrawlError,
    RetryableCrawlError,
    error_reason,
)
from crawler.domain.policy import progress as progress_policy


def unknown_task_reason(task_type):
    """Why a task type nothing handles is failed rather than completed.

    Shared by both dispatchers so the two cannot drift: an operator reading `last_error` sees
    the same sentence whichever path hit it, and the sentence names the actual cause — this
    process is older than the row, so a restart is the fix.
    """
    return (f"unknown task type {task_type!r} -- this worker is running code older than "
            f"whatever queued it")


async def run_task(*, repo, session_name, account_id, task_id, handlers,
                   default_retry_delay=None):
    """Claim `task_id`, run its handler, and record how it ended. True only on a clean run.

    `handlers` maps a task type to an async callable taking the `ClaimedTask`. A type with no
    handler fails the task permanently rather than completing it quietly — this worker is
    running code older than whatever queued the row, and pretending otherwise loses the work.
    """
    claim = repo.claim(task_id, account_id)
    if not claim:
        print(f"[{session_name}] Task {task_id} is not claimable by this account "
              f"(already taken, finished, or no read access to the channel). Nothing to do.")
        return False

    print(f"[{session_name}] One-shot: {claim.task_type} (Channel {claim.channel_id}, "
          f"Target {claim.target_identifier})")
    # Named, not just "started". The account is half of what an analyst chose, and a panel
    # that says which one picked the job up is the only place the choice can be confirmed to
    # have been honoured — `assigned_to` holds an account id, which nobody reading a page knows.
    repo.record_progress(task_id, progress_policy.report(
        progress_policy.CLAIMED, note=f"running on {session_name}"))
    try:
        handler = handlers.get(claim.task_type)
        if handler is None:
            print(f"[{session_name}] Unknown task type: {claim.task_type}")
            repo.fail(task_id, retry=False, reason=unknown_task_reason(claim.task_type))
            return False
        await handler(claim)
        repo.link_promotions()
        repo.complete(task_id)
        print(f"[{session_name}] One-shot task {task_id} finished.")
        return True
    except PermanentCrawlError as exc:
        repo.fail(task_id, retry=False, reason=error_reason(exc))
        print(f"[{session_name}] One-shot task {task_id} failed permanently: {exc}")
    except RetryableCrawlError as exc:
        # Left PENDING for a normal worker to retry; a one-shot process must not sit sleeping
        # off a flood wait the analyst cannot see.
        repo.fail(task_id, retry=True, reason=error_reason(exc))
        if isinstance(exc, FloodWait):
            repo.report_flood_wait(account_id, exc.delay_seconds or default_retry_delay)
        print(f"[{session_name}] One-shot task {task_id} hit a retryable error "
              f"({exc}); left queued for a normal worker.")
    except Exception as exc:  # noqa: BLE001
        traceback.print_exc()
        repo.fail(task_id, retry=True, reason=error_reason(exc))
        print(f"[{session_name}] One-shot task {task_id} errored: {exc}")
    return False
