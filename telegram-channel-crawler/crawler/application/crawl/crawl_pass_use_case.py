"""One crawl pass: claim work within budget, run it, record how it went, repeat.

Relocated from `worker.main`'s loop unchanged — pinned by `tests/golden/crawl_pass.*.json`.
Startup and shutdown stay in the worker: a Telegram client, this account's credentials and the
runtime file are not decisions, they are wiring.
"""

import random
import traceback

from crawler.domain.errors import (
    FloodWait,
    PermanentCrawlError,
    RetryableCrawlError,
    error_reason,
)
from crawler.domain.extraction import seeds as seed_kinds
from crawler.domain.policy import progress as progress_policy

from crawler.application.crawl.run_task_use_case import unknown_task_reason

#: Cycles of nothing-to-do before a pass gives up, at one minute each.
MAX_IDLE_CYCLES = 20


async def run_crawl_pass(*, repo, seeds, session_name, account_id, handlers,
                         resolve_cap, invite_cap, max_channels, max_flood_sleep,
                         default_retry_delay, request_delay, sleep, refresh_index,
                         track=lambda task_id: None, max_idle_cycles=MAX_IDLE_CYCLES):
    """Work the queue until it is empty, the budget is spent, or `max_channels` is reached.

    `track(task_id)` is told which task is in flight, and told None when it is not. The caller
    hands a still-claimed task back on shutdown: a CLAIMED row with no process behind it
    blocks its own replacement, and nothing recovers it until the six-hour lease expires.

    `handlers` maps a task type to an async callable taking the `ClaimedTask`.
    """
    processed = 0
    idle_cycles = 0
    while processed < max_channels:
        # Self-imposed resolve rate cap: a new resolution only while this account is under its
        # budget for the rolling hour. Fetching already-resolved channels is cheap and
        # flood-safe, and continues regardless.
        used = repo.resolves_in_last_hour(account_id)
        used_invites = repo.invite_checks_in_last_hour(account_id)
        allow_resolve = used < resolve_cap
        allow_invite = used_invites < invite_cap
        claim = repo.claim_next(account_id, allow_resolve=allow_resolve,
                                allow_invite=allow_invite)
        if not claim:
            # Budget spent but resolves are waiting: pause, stay alive, and resume when the
            # rolling hour frees a slot. Fetches flow back in as new channels get resolved.
            if (not allow_resolve or not allow_invite) and repo.has_pending_resolves():
                idle_cycles += 1
                if idle_cycles > max_idle_cycles:
                    print(f"[{session_name}] Resolve budget spent and no other work for a "
                          f"while — stopping.")
                    break
                print(f"[{session_name}] Resolve cap reached (resolves {used}/{resolve_cap}/hr, "
                      f"invites {used_invites}/{invite_cap}/hr), no fetch work pending — "
                      f"waiting 60s for a slot ({idle_cycles}/{max_idle_cycles}).")
                await sleep(60)
                continue
            print(f"[{session_name}] No ready queue items, stopping.")
            break
        idle_cycles = 0

        track(claim.task_id)
        print(f"[{session_name}] Executing: {claim.task_type} (Channel {claim.channel_id}, "
              f"Target {claim.target_identifier})")
        repo.record_progress(claim.task_id, progress_policy.report(
            progress_policy.CLAIMED, note=f"running on {session_name}"))

        try:
            handler = handlers.get(claim.task_type)
            if handler is None:
                # **Failed, not completed.** This printed and then fell through to
                # `complete`, so a task type this worker does not recognise was marked DONE:
                # the row left the queue, nothing ran, and nothing anywhere recorded that.
                # The one-shot dispatcher always failed it; the loop did not, and the loop is
                # the path a rolling restart takes — a worker still on old code drains every
                # new-type row it claims. Retry is False because a newer worker re-queues from
                # the source, not from a row this one has mangled.
                print(f"[{session_name}] Unknown task type: {claim.task_type}")
                repo.fail(claim.task_id, retry=False,
                          reason=unknown_task_reason(claim.task_type))
            else:
                await handler(claim)

                # Loop-breaker: a RESOLVE_ENTITY that "succeeds" without leaving the target
                # resolved will be re-promoted by the scheduler on the very next tick, forever.
                # This bug class has bitten twice — private invites, then bot handles — so the
                # invariant is enforced centrally rather than trusting every branch to be
                # terminal.
                if claim.task_type == "RESOLVE_ENTITY" and claim.target_identifier:
                    if not repo.is_identifier_settled(claim.target_identifier):
                        repo.mark_non_channel(claim.target_identifier, "unresolved_noop")
                        _settle(seeds, claim.target_identifier, seed_kinds.NOT_A_CHANNEL,
                                "resolved without producing a crawlable channel")
                        print(f"[{session_name}]  [loop-guard] {claim.target_identifier} "
                              f"resolved to nothing crawlable — skip-listed so it is not "
                              f"re-queued.")

                repo.complete(claim.task_id)
                print(f"[{session_name}]  [ok]")
                # Cheap: returns immediately unless the interval has elapsed AND this worker
                # wins the advisory lock.
                refresh_index()
        except PermanentCrawlError as exc:
            repo.fail(claim.task_id, retry=False, reason=error_reason(exc))
            # A resolve that permanently fails is remembered so it is never re-resolved on a
            # later pass — this is where most wasted API budget came from.
            if claim.task_type == "RESOLVE_ENTITY" and claim.target_identifier:
                repo.mark_non_channel(claim.target_identifier, "dead")
                # And tell the seed registry. Only the success path did, so a seed whose
                # resolve failed sat at "waiting" forever with nothing to say why — 101 of 151
                # in the live data. Matches nothing when it was not a seed.
                seeds.mark_by_identifier(claim.target_identifier, seed_kinds.FAILED,
                                         error=str(exc)[:400])
            print(f"[{session_name}]  [failed] {exc}")
        except RetryableCrawlError as exc:
            repo.fail(claim.task_id, retry=True, reason=error_reason(exc))
            # isinstance, not a substring of the message. This was
            # `"flood wait" in str(exc).lower()`, which stops detecting a flood the moment
            # anyone rewords the error — and missing one means retrying against an account
            # Telegram has just limited.
            is_flood = isinstance(exc, FloodWait)
            delay = exc.delay_seconds or default_retry_delay
            if is_flood:
                repo.report_flood_wait(account_id, delay)
            # Do not freeze the worker for a long flood wait. Short waits are slept off; a long
            # one ends the pass cleanly with the task still PENDING.
            if is_flood and delay > max_flood_sleep:
                print(f"[{session_name}]  Flood wait {delay}s exceeds cap ({max_flood_sleep}s) "
                      f"— stopping pass; task {claim.task_id} left PENDING.")
                break
            print(f"[{session_name}]  [retry in {delay}s] {exc}")
            await sleep(delay)
        except Exception as exc:  # noqa: BLE001
            traceback.print_exc()
            repo.fail(claim.task_id, retry=True, reason=error_reason(exc))
            print(f"[{session_name}]  [retry] Unknown error: {exc}")

        # Backup claims are recorded against a raw handle, before it is known whether it is a
        # channel. Re-joined here so a successor that has since resolved shows up linked on the
        # watchlist instead of as a loose string.
        repo.link_promotions()
        # Scheduler tick: promote what this task discovered into new resolve tasks (deduped).
        # Discovery and scheduling stay separate.
        repo.schedule_new_targets()

        track(None)
        processed += 1
        # Randomised so the cadence looks less robotic.
        lo, hi = request_delay
        if hi < lo:
            lo, hi = hi, lo
        await sleep(random.uniform(lo, hi))


def _settle(seeds, identifier, status, reason):
    """Best-effort: a seed's bookkeeping must never be the thing that fails a crawl."""
    try:
        seeds.mark_by_identifier(identifier, status, error=reason)
    except Exception as exc:  # noqa: BLE001
        print(f"      [seed] could not record outcome for {identifier}: {exc}")
