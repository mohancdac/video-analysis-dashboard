"""The queue as a person reads it, and what they may do to a row in it.

Cancel, release, stop and repoint, the two admin sweeps, and the two reads the Fetch screen is
built on: **what every crawler already has waiting**, and **the jobs people are waiting on**.

Those two reads are separate on purpose and must never be summed. A pin is exclusive --
`claim_next_task` gates on `params.account_id` -- so an unpinned task is claimable by any
account holding read access on its channel, and pool depth says nothing about how long a
pinned job will wait. Adding them would produce one confident number that answers neither
question.
"""

from datetime import datetime, timezone

from fastapi import APIRouter, Body, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from crawler.adapters import crawl_fleet
from crawler.application import queue_actions_use_case as queue_actions, queue_admin_use_case as queue_admin
from crawler.application.queue_actions_use_case import QueueActionError
from crawler.domain.policy import clock
from crawler.domain.policy.permissions import Action, require
from crawler.presentation.api import deps, security, task_state
from crawler.presentation.api.responses import iso

#: One router, no prefix. The task actions and the whole-queue sweeps sit under different
#: paths (`/api/tasks/...` and `/api/queue/...`), and a second router in this module would be
#: invisible to `test_every_route_module_is_mounted`, which looks for exactly one.
router = APIRouter(tags=["queue"])


class Reason(BaseModel):
    """Why a task was interfered with. Recorded on the row, so it outlives the request."""

    reason: str = Field(default="", max_length=500)


class Repoint(BaseModel):
    """Which crawler should take this task, or none of them.

    `account_id` omitted releases the pin back to the pool. Its own field rather than a magic
    value, because "give it to nobody in particular" and "give it to account 0" would
    otherwise be the same request.

    No `reason`: `repoint_task` does not take one. A field accepted here and dropped on the
    floor would promise the caller an explanation is being recorded when none is.

    **`int | None`, never `int = None`.** Pydantic v2 reads the second as a required int that
    happens to default to None, and rejects an explicit null with a 422 -- so the release, the
    one operation that can ONLY be spelled as a null, was unreachable over HTTP.
    """

    account_id: int | None = None


def _refusal(exc):
    """A queue refusal as the right status code.

    404 for a task that is not there, 409 for one whose state forbids the change -- already
    done, already cancelled, claimed by a worker. Both are the caller's to act on and they
    call for different actions, so collapsing them into one code would lose the distinction.
    """
    return HTTPException(status_code=404 if "not in the queue" in str(exc) else 409,
                         detail=str(exc))


@router.post("/api/tasks/{task_id}/cancel")
async def cancel(task_id: int, body: Reason = Body(default=Reason()),
                 principal=Depends(security.actor)):
    """Withdraw a pending task."""
    try:
        with deps.queue() as (tasks, audit):
            return queue_actions.cancel_task(principal, deps.RUN, task_id,
                                             reason=body.reason, tasks=tasks, audit=audit)
    except QueueActionError as exc:
        raise _refusal(exc)


@router.post("/api/tasks/{task_id}/release")
async def release(task_id: int, body: Reason = Body(default=Reason()),
                  principal=Depends(security.actor)):
    """Take a claimed task back off the worker holding it and return it to PENDING."""
    try:
        with deps.queue() as (tasks, audit):
            return queue_actions.release_task(principal, deps.RUN, task_id,
                                              reason=body.reason, tasks=tasks, audit=audit)
    except QueueActionError as exc:
        raise _refusal(exc)


@router.post("/api/tasks/{task_id}/stop")
async def stop(task_id: int, body: Reason = Body(default=Reason()),
               principal=Depends(security.actor)):
    """Ask the worker running this task to stop."""
    try:
        with deps.queue() as (tasks, audit):
            return queue_actions.stop_task(principal, deps.RUN, task_id,
                                           reason=body.reason, tasks=tasks, audit=audit)
    except QueueActionError as exc:
        raise _refusal(exc)


@router.post("/api/tasks/{task_id}/repoint")
async def repoint(task_id: int, body: Repoint = Body(default=Repoint()),
                  principal=Depends(security.actor)):
    """Pin a pending task to one crawler account, or release it back to the pool.

    **A pin cannot fall back**, which is the point of it and also the hazard: a task pinned to
    an account that cannot take it waits forever, PENDING, with no assignment and no error.
    Two ways to get there, both seen live -- an account at its hourly resolve cap, and an
    account with no `channel_access` row for the channel, since an `access_hash` is issued per
    account. The use case checks both and refuses rather than queueing a task nobody can claim.
    """
    try:
        with deps.queue_with_accounts() as (tasks, accounts, audit):
            return queue_actions.repoint_task(
                principal, deps.RUN, task_id,
                account=({"account_id": body.account_id}
                         if body.account_id is not None else None),
                tasks=tasks, accounts=accounts, audit=audit)
    except QueueActionError as exc:
        raise _refusal(exc)


@router.post("/api/queue/retry-failed")
async def retry_failed(principal=Depends(security.actor)):
    """Put every FAILED task back to PENDING.

    Clears `last_error` on the way: the column means "why this task is not done", and a row
    that is pending again carries no reason yet. `retry_count` answers how many attempts it
    took, which is the question the error column was being asked to answer twice.
    """
    with deps.queue_sweeps() as (tasks, audit):
        return {"retried": queue_admin.retry_failed_tasks(
            principal, deps.RUN, tasks=tasks, audit=audit)}


@router.post("/api/queue/clear-pending")
async def clear_pending(principal=Depends(security.actor)):
    """Empty the pending queue. Admin-only, and it discards crawl-discovered work."""
    with deps.queue_sweeps() as (tasks, audit):
        return {"cleared": queue_admin.clear_pending_queue(
            principal, deps.RUN, tasks=tasks, audit=audit)}


# ------------------------------------------------------------------------------ the reads
@router.get("/api/queue/pressure")
async def pressure(principal=Depends(security.actor)):
    """What every crawler already has waiting, so choosing one is a decision, not a guess.

    Grouped by the pinned account, with the shared pool as its own row rather than as one of
    them. A pinned task never waits behind the pool and the pool never waits behind a pinned
    one: they are two queues, and the client is given them as two.

    `requesters` travels because "12 waiting, all one person's bulk run" and "12 waiting from
    six people" are different situations for somebody deciding whether to queue a thirteenth.
    """
    require(principal, Action.CRAWL_REQUEST)
    now = datetime.now(timezone.utc)
    with deps.progress() as (repo, _accounts):
        rows = repo.queue_pressure()

    def row(r):
        return {
            "account_id": r.get("account_id"),
            "label": (r.get("label") or "").split(" · ")[0] or None,
            "pending": r.get("pending") or 0,
            "running": r.get("running") or 0,
            "pending_human": r.get("pending_human") or 0,
            "waiting_since": iso(r.get("waiting_since")),
            "waiting_seconds": clock.age_seconds(r.get("waiting_since"), now),
            "requesters": list(r.get("requesters") or ()),
        }

    return {
        "pinned": [row(r) for r in rows if r.get("account_id")],
        "pool": next((row(r) for r in rows if not r.get("account_id")), None),
    }


@router.get("/api/queue/waiting")
async def waiting_on(limit: int = Query(60, ge=1, le=200),
                     principal=Depends(security.actor)):
    """The jobs people are waiting on, in the order a worker would take them.

    **Human-requested work only.** The crawl's own backlog is thousands of rows, nobody is
    waiting on any of them, and none of them is a row a person may act on -- mixing them in
    would bury the handful somebody pressed a button for.

    Every row carries the same answer `/api/tasks/{id}/progress` gives for one, so a client
    never has to poll each row separately to find out why it is not moving.
    """
    require(principal, Action.CRAWL_REQUEST)
    now = datetime.now(timezone.utc)
    with deps.progress() as (repo, accounts):
        tasks = repo.pending_tasks(limit=limit, human_only=True)
        fleet = crawl_fleet.with_state(accounts.roster(), processes=deps.workers())
        uptimes = crawl_fleet.uptime_by_account(fleet)
        rows = [{
            **task_state.of(task, fleet, now=now, readers=readers, is_invite=is_invite,
                            join_candidates=joiners, uptimes=uptimes),
            # Who asked, and which crawler it is pinned to. Both are on the row rather than
            # looked up, because the queue is a thing somebody scans.
            "requested_by": (task.get("params") or {}).get("requested_by"),
            "pinned_to": (task.get("params") or {}).get("account_id"),
            "pinned_label": ((task.get("params") or {}).get("account_label") or "")
                            .split(" · ")[0] or None,
            "stop_requested": bool((task.get("params") or {}).get("stop_requested")),
            "launch_id": (task.get("params") or {}).get("launch"),
            # Who *could* run it, so the client offers a real choice rather than the whole
            # roster. None means the question does not apply -- a resolve needs no access.
            "can_be_run_by": readers,
        } for task, readers, joiners, is_invite in task_state.enrich(repo, accounts, tasks)]
    return {
        "count": len(rows),
        "waiting": sum(1 for r in rows if r["status"] == "PENDING"),
        "running": sum(1 for r in rows if r["status"] == "CLAIMED"),
        "tasks": rows,
    }
