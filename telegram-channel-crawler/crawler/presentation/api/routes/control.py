"""Operating the crawl: what it is doing now, the queue, the tunables, the OCR desktops.

The writes already live in `routes/operations.py` and `routes/queue.py`. These are the reads
that page is built on, plus the OCR roster, which is global rather than per-dataset.
"""

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from crawler.application import ocr_local_use_case as ocr_local, ocr_rescore_use_case as ocr_rescore, ocr_service_use_case as ocr_service
from crawler.domain.policy import claims, crawl_limits, ocr_queue
from crawler.domain.policy import progress as progress_policy
from crawler.domain.policy.permissions import Action, require
from crawler.presentation.api import deps, security
from crawler.presentation.api.responses import iso

router = APIRouter(tags=["control"])


class OcrWorker(BaseModel):
    name: str = Field(min_length=1, max_length=64)


class OcrActive(BaseModel):
    is_active: bool


def _active_json(t):
    """One executing task, with how far it has got and how long it has been quiet.

    `progress` answers a different question from `last_error`: not why the task failed, but
    how far it is through. It is scheduling state and nothing in it survives the task.

    `silent_for` comes from the database's own clock. A worker that has hung still holds its
    claim, and its last self-reported timestamp is exactly the number that cannot be trusted
    to say so -- which is how two workers sat silent for ten hours while reporting healthy.
    """
    progress = t.get("progress") or {}
    return {
        "task_id": t.get("task_id"),
        "task_type": t.get("task_type"),
        # The channel this is reading, beside what it was queued as. A FETCH_HISTORY carries
        # no `target_identifier` -- the row above falls back to the title -- so without this
        # the panel names a channel there is no way to look up. Null for a resolve, which has
        # not decided which channel it is yet.
        "channel_id": t.get("channel_id"),
        "target": t.get("target_identifier") or t.get("title"),
        "assigned_to": t.get("assigned_to"),
        "started_at": iso(t.get("started_at")),
        "progress_at": iso(t.get("progress_at")),
        "silent_for": t.get("silent_for"),
        # Whether somebody has already asked this fetch to stop. The flag is merged into
        # `params` and the worker sees it on its next progress write, so between the press and
        # the break there is a window where a button that still says "Stop" invites a second
        # press on a task that is already stopping.
        "stop_requested": bool((t.get("params") or {}).get("stop_requested")),
        "stop_requested_by": (t.get("params") or {}).get("stop_requested_by"),
        "stage": progress.get("stage"),
        "done": progress.get("done"),
        "total": progress.get("total"),
        "note": progress.get("note"),
    }


@router.get("/api/control/active")
async def active_tasks(principal=Depends(security.actor)):
    """Just the executing tasks, for a panel that polls.

    Separate from `/api/control/overview` on purpose: the overview counts six tables and is
    not something to run every few seconds, while "what is running right now" is only useful
    if it is current. A page that had to re-read everything to refresh one panel would either
    poll too slowly to be live or cost far too much.
    """
    require(principal, Action.VIEW_CONTROL_CENTER)
    with deps.control() as (stats, _tasks, _accounts):
        snapshot = stats.snapshot()
    return {
        "active_tasks": [_active_json(t) for t in snapshot.get("active_tasks") or []],
        # How many messages a fetch reads between looks at its stop flag. Served rather than
        # written into the page: "stop" on a job reading a million messages has to say WHEN,
        # and a number the screen holds its own copy of is one that stops being true the day
        # the worker's interval changes, with the screen still confidently quoting the old one.
        "stop_checked_every": progress_policy.REPORT_EVERY_MESSAGES,
    }


@router.get("/api/control/overview")
async def overview(principal=Depends(security.actor)):
    """Whether a crawl is actually running, and what the queue and corpus look like.

    **A running worker process decides `crawling`, never the CLAIMED count.** The two were
    once combined with `or`, so a claim left behind by a dead worker reported an active crawl
    indefinitely -- the banner read "6 tasks executing" for eight days with nothing running.
    Claims are still reported, as claims rather than as evidence of life.
    """
    require(principal, Action.VIEW_CONTROL_CENTER)
    workers = deps.workers().get_all_worker_statuses()
    running = [w for w in workers if w.get("running")]
    with deps.control() as (stats, _tasks, _accounts):
        snapshot = stats.snapshot()

    active = snapshot.get("active_tasks") or []
    return {
        "crawling": claims.crawl_is_running(bool(running), len(active)),
        "workers_running": len(running),
        "workers_total": len(workers),
        "channels": snapshot.get("channel_stats") or {},
        "tasks": snapshot.get("task_stats") or {},
        "tasks_by_type": snapshot.get("task_type_stats") or {},
        "entities": snapshot.get("entity_counts") or {},
        "risk": dict(snapshot.get("risk_dist") or {}),
        "active_tasks": [_active_json(t) for t in active],
        "recent": [{
            "task_id": t.get("task_id"),
            "task_type": t.get("task_type"),
            "status": t.get("status"),
            "target": t.get("target_identifier") or t.get("title"),
            "finished_at": iso(t.get("finished_at") or t.get("created_at")),
        } for t in (snapshot.get("recent_tasks") or [])],
        # How long an abandoned claim blocks its channel before the queue takes it back.
        "lease_hours": claims.LEASE_SECONDS // 3600,
    }


@router.get("/api/queue")
async def queue(recent: int = Query(50, ge=1, le=500),
                failures: int = Query(200, ge=1, le=1000),
                principal=Depends(security.actor)):
    """The queue tally, what failed and why, and the most recent rows.

    **Most failures are not incidents.** A dead handle, an expired invite or an identifier
    that was never a channel is an ordinary outcome and the crawl is right to stop. The reason
    is here so those can be told apart from a flood wait or a bug without reading a worker log.
    A blank one means the task failed before the reason was recorded.
    """
    require(principal, Action.VIEW_CONTROL_CENTER)
    with deps.control() as (_stats, tasks, _accounts):
        tasks.ensure_error_columns()
        summary = tasks.summary()
        recent_rows = tasks.recent(limit=recent)
        failure_rows = tasks.failures(limit=failures)
    return {
        "summary": summary,
        "failures": [{
            "task_id": r.get("task_id"),
            "task_type": r.get("task_type"),
            "status": r.get("status"),
            # A retrying task is not FAILED, and would otherwise look like ordinary pending
            # work while failing on a loop.
            "retry_count": r.get("retry_count") or 0,
            "target": r.get("title") or r.get("target_identifier")
                      or (f"channel {r['channel_id']}" if r.get("channel_id") else None),
            "why": r.get("last_error"),
            "when": iso(r.get("last_error_at")),
        } for r in failure_rows],
        "recent": [{k: (iso(v) if hasattr(v, "isoformat") else v) for k, v in dict(r).items()}
                   for r in recent_rows],
    }


@router.get("/api/settings/crawl")
async def tuning(principal=Depends(security.actor)):
    """What every knob is set to now, and the range it may take.

    The bounds come from `crawl_limits.TUNABLES`, the one place they are declared -- a form
    with its own min and max would let somebody save a value the policy then clamps, and be
    told a number the worker never used.

    **Read at worker startup.** Saving affects newly started workers; the ones already running
    keep the values they launched with.
    """
    require(principal, Action.VIEW_CONTROL_CENTER)
    import config

    store = deps.settings_store()
    # The file, not this process's globals. `config.py` applies overrides at import, so what
    # this server believes is what the file said when the server booted -- which made every
    # save look like it had failed: the console wrote the file, re-read from here, and redrew
    # the form with the old numbers.
    values = crawl_limits.effective_values(
        defaults={t.key: getattr(config, t.key, None) for t in crawl_limits.TUNABLES.values()},
        overrides=store.load())
    return {
        "tunables": [{
            "key": t.key,
            "kind": t.kind,
            "minimum": t.minimum,
            "maximum": t.maximum,
            "note": t.note,
            "value": values.get(t.key),
        } for t in crawl_limits.TUNABLES.values()],
        "overrides_present": store.exists(),
        "overrides": store.raw() if store.exists() else None,
    }


@router.get("/api/telegram-accounts")
async def accounts(include_removed: bool = Query(False),
                   principal=Depends(security.actor)):
    """The crawler accounts as an operator needs them, from **both** places that know one.

    The database and `process_manager` keep separate rosters and they disagree — measured on
    this deployment, the database held five accounts and the machine had four session files,
    overlapping in three, with different display names for the same account. A page built from
    either one alone hides real accounts:

    - **in the database, no session here** — it holds `channel_access` rows, so it may be the
      only account that can read a given channel, and it cannot be started on this machine.
      Exactly that happened: the only account with read access to a live target was invisible.
    - **a session here, not in the database** — it can run, but holds no access rows, so it
      can resolve and little else.

    So this serves the union and says on every row which sides know it. `authorized` is a real
    check against the session file, not "the file is there" -- a logged-out session reads as
    fine right up until the worker dies on the login prompt.
    """
    require(principal, Action.WORKER_START)
    from crawler.adapters.telegram import account_manager

    processes = deps.workers()
    statuses = {w.get("session_name"): w for w in processes.get_all_worker_statuses()}
    configured = {a.get("session_name"): a for a in account_manager.load_accounts_raw()}
    with deps.control() as (_stats, _tasks, account_repo):
        roster = [dict(a) for a in account_repo.roster()]
        health = {h.get("session_file"): dict(h) for h in account_repo.health()}
        # Accounts an operator took off this list. Hidden rather than deleted: the row owns
        # the account's `channel_access`, and for most accounts here the majority of those
        # channels are addressable by no other account. Signing the account in restores it.
        hidden = account_repo.hidden()

    def session_of(row):
        return (row.get("session_file") or "").removesuffix(".session")

    in_db = {session_of(a): a for a in roster if session_of(a)}
    with_logs = processes.sessions_with_logs()
    rows = []
    for session in sorted(set(statuses) | set(in_db)):
        # Removed accounts are left out unless asked for. They are not gone — the row keeps
        # its `channel_access` — so they stay reachable behind `include_removed`, which is
        # what makes the undo findable. Hiding them with no way to look would be a delete
        # that lies about being one.
        if session in hidden and not include_removed:
            continue
        worker = statuses.get(session) or {}
        stored = in_db.get(session) or {}
        row = health.get(session) or health.get(f"{session}.session") or {}
        # Two budgets, and the difference is the finding. The cap is read ONCE at worker
        # startup, so an edit applies to the next start -- without both numbers a worker on a
        # stale budget is indistinguishable from one running the configured value.
        runtime = worker.get("runtime") or {}
        live = runtime.get("resolves_per_hour")
        setting = configured.get(session, {}).get("resolves_per_hour")
        if setting is None:
            setting = stored.get("resolves_per_hour")
        if setting is None:
            import config
            setting = getattr(config, "RESOLVES_PER_HOUR", None)
        known = [side for side, present in
                 (("machine", session in statuses), ("database", session in in_db)) if present]
        rows.append({
            "session": session,
            # Both names, because they disagree and neither is authoritative: the machine's is
            # what a log line says, the database's is what an access row belongs to.
            "name": worker.get("name") or stored.get("name") or session,
            "db_name": stored.get("name"),
            "account_id": stored.get("account_id"),
            "known_to": known,
            "runnable_here": session in statuses,
            "phone": worker.get("phone") or stored.get("phone"),
            "running": bool(worker.get("running")),
            "pid": worker.get("pid"),
            "uptime": worker.get("uptime"),
            "bound_run": worker.get("run"),
            "is_active": bool(stored.get("is_active", True)) if stored else None,
            "authorized": (bool(processes.is_session_authorized(session))
                           if session in statuses else None),
            "db_status": row.get("status") or stored.get("status"),
            "flood_until": iso(row.get("flood_until") or stored.get("flood_until")),
            "resolves_used": row.get("resolves_used", stored.get("resolves_used")),
            # None means the worker started before this was recorded. Said as unknown rather
            # than shown as the configured value, which would assert something unconfirmed.
            "live_budget": live,
            "live_invite_budget": runtime.get("invite_checks_per_hour"),
            "configured_budget": None if setting is None else int(setting),
            "budget_drift": (live is not None and setting is not None
                             and int(live) != int(setting)),
            "log_tail": worker.get("log_tail") or [],
            # Whether there is anything to tail, which is NOT the same as being runnable here.
            # An account whose session file has gone still has the log of everything it did,
            # and that is exactly when the record is worth keeping reachable.
            "has_log": session in with_logs,
            # Taken off the list by an operator. Nothing was deleted: the row still holds this
            # account's channel_access, and signing the account in puts it back.
            "removed": session in hidden,
        })
    return {"accounts": rows, "removed_count": len(hidden)}


@router.get("/api/ocr")
async def ocr_status(principal=Depends(security.actor)):
    """The OCR queue and the desktops draining it.

    **Global, not per-dataset.** A blob's OCR text does not depend on which crawl downloaded
    it, so this is the one part of the operator view that is not scoped to a dataset.
    """
    require(principal, Action.VIEW_CONTROL_CENTER)
    try:
        with deps.channels() as channel_repo:
            rescore_pending = len(channel_repo.needing_ocr_rescore())
    except Exception:  # noqa: BLE001 - a count is not worth failing the whole tab for
        rescore_pending = None
    try:
        with deps.ocr() as (queue_repo, workers, _audit):
            status = ocr_service.queue_status(queue=queue_repo)
            roster = ocr_service.list_workers(principal, workers=workers)
    except Exception as exc:  # noqa: BLE001 - the schema may not exist yet
        # Created the first time a worker stores an image, so "no such table" is an ordinary
        # state on a dataset that has never downloaded media -- not a fault to hide.
        raise HTTPException(status_code=503, detail=f"the OCR queue is not readable: {exc}")
    return {
        "queue": status,
        "workers": [{
            "worker_id": w.get("worker_id"),
            "name": w.get("name"),
            "is_active": bool(w.get("is_active")),
            "last_seen_at": iso(w.get("last_seen_at")),
            # `*_total`, which is what the repository returns. Reading "claimed"/"completed"
            # here yielded None for every desktop, so the table showed 0 read against a machine
            # that had read 217,311 images — a wrong number that looked like a working column.
            "claimed": w.get("claimed_total"),
            "completed": w.get("completed_total"),
        } for w in roster],
        # Channels whose images were read since they were last scored. Their risk does not
        # yet reflect what the OCR found, which is the whole point of reading the images.
        "rescore_pending": rescore_pending,
    }


@router.post("/api/ocr/workers")
async def add_ocr_worker(body: OcrWorker, principal=Depends(security.actor)):
    """Register a desktop and issue its token.

    The token is returned **once**. It is stored hashed, so it cannot be shown again, and it
    is deliberately absent from the audit entry -- a credential in an audit row is a second
    copy of the credential.
    """
    with deps.ocr() as (_queue, workers, audit):
        token = ocr_service.issue_worker_token(principal, body.name, workers=workers,
                                               audit=audit)
    return {"name": body.name, "token": token}


@router.post("/api/ocr/workers/{worker_id}/active")
async def set_ocr_worker_active(worker_id: int, body: OcrActive,
                                principal=Depends(security.actor)):
    with deps.ocr() as (_queue, workers, audit):
        ocr_service.set_worker_active(principal, worker_id, body.is_active, workers=workers,
                                      audit=audit)
    return {"worker_id": worker_id, "is_active": body.is_active}


@router.post("/api/ocr/requeue-failed")
async def requeue_failed_images(principal=Depends(security.actor)):
    """Put images that defeated three desktops back in the queue."""
    with deps.ocr() as (queue_repo, _workers, audit):
        return {"requeued": ocr_service.requeue_failed(principal, queue=queue_repo,
                                                       audit=audit)}


# ------------------------------------------------------------------- OCR on this machine
class LocalOcr(BaseModel):
    """How many readers to run here. `None` means "whatever the machine recommends"."""

    instances: int | None = Field(default=None, ge=0, le=64)


@router.get("/api/ocr/local")
async def local_ocr_status(principal=Depends(security.actor)):
    """What this machine could spare for OCR, and what it is already running.

    Served separately from `/api/ocr` because it is a live measurement of the host — load
    average moves between requests — while the queue and roster are database reads.
    """
    return ocr_local.capacity(principal, fleet=deps.ocr_fleet(),
                              api_url=deps.LOCAL_OCR_API)


@router.post("/api/ocr/local")
async def start_local_ocr(body: LocalOcr = None, principal=Depends(security.actor)):
    """Start OCR readers on the machine serving this console.

    The pull API remains the main path for desktops elsewhere; this is the case it cannot
    serve, because a browser may not start a process on the machine somebody is viewing from.
    """
    fleet = deps.ocr_fleet()
    wanted = (body.instances if body and body.instances is not None
              else fleet.capacity(deps.LOCAL_OCR_API)["recommended"])
    with deps.ocr() as (_queue, workers, audit):
        try:
            return ocr_local.start(principal, wanted, fleet=fleet, workers=workers,
                                   api_url=deps.LOCAL_OCR_API, audit=audit)
        except ocr_queue.OcrQueueError as exc:
            # 409, not 400: the request was well formed and the machine refused it. A caller
            # retrying after freeing memory is doing the right thing, and a 400 would tell
            # them to change the request instead.
            raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/api/ocr/local/stop")
async def stop_local_ocr(principal=Depends(security.actor)):
    """Stop every OCR reader running on this machine."""
    with deps.ocr() as (_queue, _workers, audit):
        return ocr_local.stop(principal, fleet=deps.ocr_fleet(), audit=audit)


@router.get("/api/ocr/local/{index}/log")
async def local_ocr_log(index: int, offset: int | None = Query(None, ge=0),
                        principal=Depends(security.actor)):
    """A local OCR reader's output, tailed the same way a crawl worker's is.

    `index` is validated against the readers that are actually running rather than turned into
    a path: the log name is built from it, and a number a caller supplies is never a filename.
    """
    require(principal, Action.OCR_WORKER_MANAGE)
    fleet = deps.ocr_fleet()
    if index not in {r["index"] for r in fleet.running()}:
        raise HTTPException(status_code=404, detail="no OCR reader running with that index")
    from crawler.adapters import worker_supervisor as process_manager
    return {"index": index,
            **process_manager.tail_file(fleet.log_file(index), offset)}


@router.post("/api/ocr/rescore")
async def rescore_after_ocr(principal=Depends(security.actor)):
    """Fold newly-read image text into the channel scores that predate it.

    No Telegram calls -- it re-reads stored evidence, now including OCR text, and re-runs the
    classifier. Batched rather than run per result on purpose: one widely reposted creative
    belongs to as many as 29 channels, and rescoring is idempotent, so a single pass at the end
    reaches the same answer for a fraction of the CPU.

    Returns the channels whose verdict actually **moved**, not just the count. A rescore that
    changed nothing and a rescore that re-graded eleven channels are different outcomes, and
    only one of them is worth an analyst's attention.
    """
    with deps.audit() as audit:
        total, changed = ocr_rescore.rescore_stale_ocr(
            principal, deps.RUN, rescorer=deps.ocr_rescorer(), audit=audit)
    return {
        "checked": total,
        "changed": [{"channel_id": row[0], "risk_before": row[1], "was": row[2],
                     "risk_after": row[3], "now": row[4]} for row in changed],
    }
