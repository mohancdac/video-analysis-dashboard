"""Running the crawler: workers, Telegram accounts, tuning, and the whole-run re-score.

Admin-only. These change what every worker started afterwards does, on shared accounts that
get banned for going too fast.
"""

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from crawler.application import (
    crawl_settings_use_case as crawl_settings,
    reclassify_use_case as reclassify,
    telegram_accounts_use_case as telegram_accounts,
    worker_control_use_case as worker_control,
)
from crawler.application.telegram_accounts_use_case import TelegramAccountError
from crawler.domain.policy.permissions import Action, require
from crawler.presentation.api import deps, security

router = APIRouter(tags=["operations"])


class WorkerTarget(BaseModel):
    phone: str = Field(default="", max_length=32)


class LoginStart(BaseModel):
    """Begin an interactive Telegram login. Telegram sends a code to the phone."""

    phone: str = Field(min_length=3, max_length=32)
    api_id: int | None = None
    api_hash: str = Field(default="", max_length=64)


class LoginCode(BaseModel):
    code: str = Field(min_length=1, max_length=16)


class LoginPassword(BaseModel):
    password: str = Field(min_length=1, max_length=256)


class AccountSave(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    phone: str = Field(min_length=3, max_length=32)
    api_id: int | None = None
    api_hash: str = Field(default="", max_length=64)
    resolves_per_hour: int | None = None


class RateLimit(BaseModel):
    resolves_per_hour: int = Field(ge=1)


class Tuning(BaseModel):
    """Crawl knobs. Out-of-range numbers are clamped and saved, not rejected."""

    values: dict = Field(default_factory=dict)


# ---------------------------------------------------------------------------- workers
@router.get("/api/workers")
async def worker_status(principal=Depends(security.actor)):
    """What every crawler worker is doing.

    A read, but admin-shaped: it names sessions and phone numbers. Guarded by the same
    `WORKER_START` the start endpoint uses, since anyone who may not run a worker has no use
    for its pid.
    """
    require(principal, Action.WORKER_START)
    return {"workers": deps.workers().get_all_worker_statuses()}


@router.get("/api/workers/{session_name}/log")
async def worker_log(session_name: str, offset: int | None = Query(None, ge=0),
                     principal=Depends(security.actor)):
    """New log output since `offset`, for tailing a worker while it runs.

    Omit `offset` for the last few hundred lines, then send back the `offset` each response
    carries. Reading only what has arrived since makes a poll cost the new output rather than
    the size of the log, which after a few hours is over a megabyte per worker.

    `int | None`, not `int`: an explicit null has to mean "start from the tail". Declared as a
    bare `int` it would be a required parameter that rejects one.

    The three flags are not interchangeable and a client has to show them differently.
    `rotated` means the worker restarted and this is a new file, so what came before is gone.
    `skipped` means more arrived than one response may carry and a gap was jumped. `missing`
    means the worker has never run here, which is not the same as having run and said nothing.
    """
    require(principal, Action.WORKER_START)
    processes = deps.workers()
    if session_name not in processes.sessions_with_logs():
        # Never a sanitised path. The name is matched against the logs that exist, so nothing a
        # caller sends can address a file outside the run directory.
        raise HTTPException(status_code=404,
                            detail="no worker log for that session on this machine")
    return {"session": session_name, **processes.tail_log(session_name, offset)}


@router.post("/api/workers/{session_name}/start")
async def start_worker(session_name: str, body: WorkerTarget = None,
                       principal=Depends(security.actor)):
    """Start one crawler worker.

    Tracked by pidfile in `run/`, so a worker started here is visible to the console and to
    every other reader exactly as one started from the Control Center is.

    A worker reads config **once at startup**, so a tuning change needs the worker restarted
    before it applies.
    """
    with deps.audit() as audit:
        ok, message = worker_control.start_worker(
            principal, session_name, deps.RUN, workers=deps.workers(),
            phone=(body.phone or None) if body else None, audit=audit)
    if not ok:
        raise HTTPException(status_code=409, detail=message)
    return {"session": session_name, "started": True, "message": message}


@router.post("/api/workers/{session_name}/stop")
async def stop_worker(session_name: str, principal=Depends(security.actor)):
    with deps.audit() as audit:
        ok, message = worker_control.stop_worker(principal, session_name,
                                                 workers=deps.workers(), audit=audit)
    if not ok:
        raise HTTPException(status_code=409, detail=message)
    return {"session": session_name, "stopped": True, "message": message}


@router.post("/api/workers/start-all")
async def start_all(principal=Depends(security.actor)):
    with deps.audit() as audit:
        return {"results": worker_control.start_all_workers(
            principal, deps.RUN, workers=deps.workers(), audit=audit)}


@router.post("/api/workers/stop-all")
async def stop_all(principal=Depends(security.actor)):
    with deps.audit() as audit:
        return {"results": worker_control.stop_all_workers(
            principal, workers=deps.workers(), audit=audit)}


# ------------------------------------------------------------------- Telegram accounts
# **The login flow is stateful and the state lives in this process.** `account_manager._pending`
# holds a live Telethon client between `begin` and `code`, so a login started here can only be
# finished here -- not from the console, which is a different process, and not from a second
# uvicorn worker. See `deps.account_manager`.
#
# The code and the 2FA password arrive in a POST body and never in a query string: a query
# string is written to the nginx access log, and neither of these may be.


@router.post("/api/telegram-accounts/{session_name}/login/begin")
async def login_begin(session_name: str, body: LoginStart,
                      principal=Depends(security.actor)):
    """Ask Telegram to send a login code to this phone."""
    try:
        with deps.audit() as audit:
            with deps.control() as (_stats, _tasks, crawler_accounts):
                status, message = telegram_accounts.begin_login(
                    principal, session_name, body.phone, accounts=deps.account_manager(),
                    api_id=body.api_id, api_hash=body.api_hash or None,
                    crawler_accounts=crawler_accounts, audit=audit)
    except TelegramAccountError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"session": session_name, "status": status, "message": message}


@router.post("/api/telegram-accounts/{session_name}/login/code")
async def login_code(session_name: str, body: LoginCode,
                     principal=Depends(security.actor)):
    """Submit the code Telegram sent. Never recorded in the audit entry."""
    try:
        with deps.audit() as audit:
            with deps.control() as (_stats, _tasks, crawler_accounts):
                status, message = telegram_accounts.complete_login(
                    principal, session_name, body.code, accounts=deps.account_manager(),
                    crawler_accounts=crawler_accounts, audit=audit)
    except TelegramAccountError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"session": session_name, "status": status, "message": message}


@router.post("/api/telegram-accounts/{session_name}/login/password")
async def login_password(session_name: str, body: LoginPassword,
                         principal=Depends(security.actor)):
    """Submit the 2FA password. Never recorded in the audit entry."""
    try:
        with deps.audit() as audit:
            with deps.control() as (_stats, _tasks, crawler_accounts):
                status, message = telegram_accounts.complete_2fa(
                    principal, session_name, body.password, accounts=deps.account_manager(),
                    crawler_accounts=crawler_accounts, audit=audit)
    except TelegramAccountError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"session": session_name, "status": status, "message": message}


@router.post("/api/telegram-accounts/{session_name}/login/cancel")
async def login_cancel(session_name: str, principal=Depends(security.actor)):
    with deps.audit() as audit:
        telegram_accounts.cancel_login(principal, session_name,
                                       accounts=deps.account_manager(), audit=audit)
    return {"session": session_name, "cancelled": True}


@router.put("/api/telegram-accounts/{session_name}")
async def save_account(session_name: str, body: AccountSave,
                       principal=Depends(security.actor)):
    """Create or update a crawler account.

    `api_hash` is stored and is deliberately absent from the audit entry: what is recorded is
    *whether* the account has its own credentials, never what they are.
    """
    try:
        with deps.audit() as audit:
            ok, message = telegram_accounts.save_account(
                principal, body.name, body.phone, session_name,
                accounts=deps.account_manager(), api_id=body.api_id,
                api_hash=body.api_hash or None,
                resolves_per_hour=body.resolves_per_hour, audit=audit)
    except TelegramAccountError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if not ok:
        raise HTTPException(status_code=400, detail=message)
    return {"session": session_name, "saved": True, "message": message}


@router.delete("/api/telegram-accounts/{session_name}")
async def remove_account(session_name: str, delete_session_file: bool = False,
                         principal=Depends(security.actor)):
    """Take an account out of use, on both rosters.

    The database side is deactivated rather than deleted: that row owns the account's
    `channel_access`, and an `access_hash` is issued per account, so deleting it destroys the
    only way to address some channels. `POST .../active` puts it back.
    """
    try:
        with deps.control() as (_stats, _tasks, crawler_accounts):
            with deps.audit() as audit:
                ok, message = telegram_accounts.remove_account(
                    principal, session_name, accounts=deps.account_manager(),
                    crawler_accounts=crawler_accounts,
                    delete_session_file=delete_session_file, audit=audit)
    except TelegramAccountError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if not ok:
        raise HTTPException(status_code=404, detail=message)
    return {"session": session_name, "removed": True, "message": message}


@router.post("/api/telegram-accounts/{session_name}/restore")
async def restore_account(session_name: str, principal=Depends(security.actor)):
    """Put a removed account back on the list and into use.

    The explicit undo for the DELETE above. Signing the account in does this by itself, so
    this exists for the case where the session is already valid and only the flag is wrong.
    """
    try:
        with deps.control() as (_stats, _tasks, crawler_accounts):
            with deps.audit() as audit:
                changed = telegram_accounts.restore_account(
                    principal, session_name, crawler_accounts=crawler_accounts, audit=audit)
    except TelegramAccountError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    return {"session": session_name, "restored": True, "changed": changed}


@router.post("/api/telegram-accounts/{session_name}/rate-limit")
async def set_rate_limit(session_name: str, body: RateLimit,
                         principal=Depends(security.actor)):
    """Change one account's hourly resolve cap.

    Read **once at worker startup**, so an edit applies to the next start. `INVITE_CHECKS_PER_HOUR`
    is a sub-budget inside this one and cannot exceed it: above its parent it is a cap that
    never binds, which reads as protection that is not there.
    """
    try:
        with deps.audit() as audit:
            ok, message = telegram_accounts.set_rate_limit(
                principal, session_name, body.resolves_per_hour,
                accounts=deps.account_manager(), audit=audit)
    except TelegramAccountError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if not ok:
        raise HTTPException(status_code=400, detail=message)
    return {"session": session_name, "resolves_per_hour": body.resolves_per_hour,
            "message": message}


# ------------------------------------------------------------------------------ tuning
@router.post("/api/settings/crawl")
async def save_tuning(body: Tuning, principal=Depends(security.actor)):
    """Persist crawl overrides.

    `problems` are advisory: out-of-range numbers are clamped and saved rather than rejected,
    so a caller shows them beside a success. An empty `saved` with problems present means
    nothing was recognised and nothing was written.

    Process-wide rather than per-analyst, and applied to **newly started** workers.
    """
    with deps.audit() as audit:
        cleaned, problems = crawl_settings.save_crawl_tuning(
            principal, body.values, store=deps.settings_store(), audit=audit)
    return {"saved": cleaned, "problems": problems,
            "note": "Applies to workers started after this point, not to running ones."}


@router.post("/api/reclassify")
async def reclassify_run(principal=Depends(security.actor)):
    """Re-score every channel from stored evidence. Spends no API budget.

    Rewrites `classifier_result` / `risk_score` wholesale. Analyst overrides live in their own
    columns and survive this, which is the whole reason they are stored separately.
    """
    with deps.audit() as audit:
        return {"result": reclassify.reclassify_run(
            principal, deps.RUN, reclassifier=deps.reclassifier(), audit=audit)}
