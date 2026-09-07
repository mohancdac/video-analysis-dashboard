"""One queue row, rendered as an answer rather than as a row.

Shared by `routes/progress.py` and `routes/queue.py` so the same task cannot explain itself
one way on the progress panel and another on the queue. Every judgement is `domain/policy/`'s.
"""

from crawler.domain.policy import clock
from crawler.domain.policy import progress as progress_policy
from crawler.domain.policy import waiting
from crawler.presentation.api.responses import iso


def of(task, fleet, *, now, readers=None, is_invite=False, join_candidates=(),
       uptimes=None):
    """One queue row as an answer: where it is, whether it has gone quiet, and why it waits.

    Four claims it refuses to make: `fraction` is null with no denominator, CLAIMED is not
    running, a stale row says so rather than repeating its last count, and a claim older than
    the process holding it is `orphaned`, not progress.
    """
    state = progress_policy.of(task, now=now)
    wait = waiting.reason_for(task, fleet, readers=readers, is_invite=is_invite,
                              join_candidates=join_candidates)
    orphan = waiting.orphaned_claim(
        task, now=now, age_seconds=clock.age_seconds,
        worker_uptime=(uptimes or {}).get(str(task.get("assigned_to"))))
    wait = wait or orphan
    return {
        "task_id": task["task_id"],
        "task_type": task.get("task_type"),
        "channel_id": task.get("channel_id"),
        "target": task.get("target_identifier"),
        "status": task.get("status"),
        "stage": state.stage,
        "stage_label": progress_policy.STAGE_LABEL.get(state.stage, state.stage),
        "stage_index": state.index,
        "done": state.done,
        "total": state.total,
        # Null whenever the total is unknown, which is the common case and not a failure: a
        # resolve is one API call with no denominator.
        "fraction": state.fraction,
        "description": state.describe(),
        "note": state.note,
        "finished": state.is_finished,
        # From the database's own clock, never the worker's: three workers have three clocks,
        # and "no update for four minutes" is exactly the reading that must not come from the
        # machine that has gone quiet.
        "progress_at": iso(state.at),
        "age_seconds": state.age_seconds,
        "stalled": progress_policy.is_stalled(state, now=now),
        "last_error": task.get("last_error"),
        "last_error_at": iso(task.get("last_error_at")),
        "retry_count": task.get("retry_count"),
        "assigned_to": task.get("assigned_to"),
        "orphaned": bool(orphan),
        "waiting_reason": wait.reason,
        "waiting_because": wait.message.strip(),
        "created_at": iso(task.get("created_at")),
        "started_at": iso(task.get("started_at")),
        "finished_at": iso(task.get("finished_at")),
    }


def enrich(repo, accounts, tasks):
    """Attach read access, the accounts one join away, and invite-ness per row, in one pass.

    JOIN_REQUIRED is fetched alongside the readers: `for_channel` filters it out by default,
    and an answer built only from readers says "nobody can read this" and names no remedy.
    """
    readers, joiners, out = {}, {}, []
    for task in tasks:
        channel_id = task.get("channel_id")
        if channel_id is not None and channel_id not in readers:
            readers[channel_id] = [a["account_id"] for a in accounts.for_channel(channel_id)]
            joiners[channel_id] = [
                dict(a) for a in accounts.for_channel(
                    channel_id, capabilities=("MEMBER", "READABLE", "JOIN_REQUIRED"))
                if (a.get("capability") or "") == "JOIN_REQUIRED"]
        out.append((
            task,
            readers.get(channel_id),
            joiners.get(channel_id) or (),
            task.get("task_type") == "RESOLVE_ENTITY"
            and repo.is_invite(task.get("target_identifier")),
        ))
    return out
