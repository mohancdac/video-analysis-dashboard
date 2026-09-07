"""How far a queued task has got, for a client that polls instead of re-running a script.

Streamlit shows progress by re-executing the page every two seconds. Over HTTP that is a poll,
and these are what it polls. SSE was considered and not built: it is one more thing to keep
alive behind nginx, which here already cannot use HTTP/2 because Streamlit needs `Upgrade`.
"""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query

from crawler.adapters import crawl_fleet
from crawler.domain.policy import fetch_window
from crawler.presentation.api import deps, security, task_state
from crawler.presentation.api.responses import iso

router = APIRouter(tags=["progress"])


@router.get("/api/tasks/{task_id}/progress")
async def task_progress(task_id: int, principal=Depends(security.actor)):
    """Where one task is. Poll this."""
    now = datetime.now(timezone.utc)
    with deps.progress() as (repo, accounts):
        task = repo.task(task_id)
        if task is None:
            raise HTTPException(status_code=404, detail="no such task in the queue")
        fleet = crawl_fleet.with_state(accounts.roster(), processes=deps.workers())
        (task, readers, joiners, is_invite), = task_state.enrich(repo, accounts, [task])
    return task_state.of(task, fleet, now=now, readers=readers, is_invite=is_invite,
                         join_candidates=joiners,
                         uptimes=crawl_fleet.uptime_by_account(fleet))


@router.get("/api/launches")
async def unfinished(mine: bool = Query(True), principal=Depends(security.actor)):
    """Launches of the caller's that are still going, newest first.

    **The answer to "what happened to the thing I started".** A console that keeps the launch
    id only in the page loses it on a reload, in a new tab, and on another machine -- while the
    job carries on running, unwatched, with the queue knowing all about it and the person who
    started it told nothing. That is the worst shape this can fail in, because nothing anywhere
    says the work is still happening.

    Scoped to the caller by default. Everybody else's unfinished work is the Control Center's
    question, not this one's.
    """
    who = getattr(principal, "username", None) if mine else None
    with deps.progress() as (repo, _accounts):
        rows = repo.unfinished_launches(who)
    return {"launches": [{
        "launch_id": r.get("launch_id"),
        "task_id": r.get("task_id"),
        "task_type": r.get("task_type"),
        "status": r.get("status"),
        "channel_id": r.get("channel_id"),
        "target": r.get("target_identifier") or (f"channel {r['channel_id']}"
                                                 if r.get("channel_id") else None),
        # The window in the words the audit entry stored, so what an analyst is offered to
        # follow and what was recorded of it cannot disagree.
        "window": fetch_window.from_params(r.get("params") or {}).describe(),
        "requested_by": (r.get("params") or {}).get("requested_by"),
        "created_at": iso(r.get("created_at")),
    } for r in rows]}


@router.get("/api/launches/{launch_id}")
async def launch_progress(launch_id: str, principal=Depends(security.actor)):
    """Every task belonging to one launch, oldest first.

    **The chain, not the task the launch returned.** A launch against an unknown handle is one
    row that becomes two or three -- resolve, then possibly join, then fetch -- so following
    only the first would report the job finished at the moment before the actual work starts.

    `finished` is true only when every step is, which is the question a client polling this is
    really asking.
    """
    now = datetime.now(timezone.utc)
    with deps.progress() as (repo, accounts):
        chain = repo.chain(launch_id)
        if not chain:
            raise HTTPException(
                status_code=404,
                detail="no such launch, or its tasks have been cleared from the queue")
        fleet = crawl_fleet.with_state(accounts.roster(), processes=deps.workers())
        uptimes = crawl_fleet.uptime_by_account(fleet)
        rows = [task_state.of(task, fleet, now=now, readers=readers, is_invite=is_invite,
                              join_candidates=joiners, uptimes=uptimes)
                for task, readers, joiners, is_invite
                in task_state.enrich(repo, accounts, chain)]
    return {
        "launch_id": launch_id,
        "finished": all(r["finished"] for r in rows),
        "stalled": any(r["stalled"] for r in rows),
        "orphaned": any(r["orphaned"] for r in rows),
        "tasks": rows,
        "poll_after_seconds": POLL_SECONDS,
    }


#: What the launch panel refreshes at, so a client polling this behaves like the page rather
#: than choosing its own cadence and looking different for no reason.
POLL_SECONDS = 2
