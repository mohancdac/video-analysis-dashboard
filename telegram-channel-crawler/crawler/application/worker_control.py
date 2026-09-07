"""Starting and stopping crawler workers.

Not destructive to data, but the most consequential shared action in the tool: a worker
spends a Telegram account's rate budget, and going too fast is what earns the multi-hour
flood waits in the logs. Stopping workers is equally shared — `stop_all` kills the process
running another analyst's in-flight investigation re-fetch.

The `workers` dependency is `process_manager` (duck-typed), so these are testable against a
fake that records what it was asked to do rather than spawning processes.

One thing these use cases deliberately do NOT do: check whether the target run exists, or
whether a session is authorised with Telegram. `process_manager` already reports both as a
(False, message) result, and duplicating the checks here would mean two places to keep in
step.
"""

from crawler.domain.policy.permissions import Action, require


def start_worker(actor, session_name, run, *, workers, phone=None, audit=None):
    """Start one worker against `run`. Returns (ok, message) from process_manager."""
    require(actor, Action.WORKER_START)
    ok, message = workers.start_worker(session_name, phone, run)
    _audit(audit, actor, Action.WORKER_START, run,
           {"session": session_name, "ok": bool(ok), "message": message},
           outcome="ok" if ok else "error")
    return ok, message


def stop_worker(actor, session_name, *, workers, audit=None):
    """Stop one worker. Returns (ok, message)."""
    require(actor, Action.WORKER_STOP)
    ok, message = workers.stop_worker(session_name)
    _audit(audit, actor, Action.WORKER_STOP, None,
           {"session": session_name, "ok": bool(ok), "message": message},
           outcome="ok" if ok else "error")
    return ok, message


def start_all_workers(actor, run, *, workers, audit=None):
    """Start every rostered account against `run`. Returns process_manager's result list."""
    require(actor, Action.WORKER_START)
    results = list(workers.start_all(run))
    _audit(audit, actor, Action.WORKER_START, run,
           {"scope": "all", "started": [n for n, ok, _ in results if ok],
            "failed": [n for n, ok, _ in results if not ok]})
    return results


def stop_all_workers(actor, *, workers, audit=None):
    """Stop every running worker. Returns process_manager's result list.

    Audited with the full list because this is the action most likely to surprise someone
    else — an analyst whose re-fetch died wants to know who stopped it.
    """
    require(actor, Action.WORKER_STOP)
    results = list(workers.stop_all())
    _audit(audit, actor, Action.WORKER_STOP, None,
           {"scope": "all", "stopped": [n for n, ok, _ in results if ok],
            "failed": [n for n, ok, _ in results if not ok]})
    return results


def _audit(audit, actor, action, run, detail, outcome="ok"):
    if audit is not None:
        audit.record(actor, action, outcome=outcome, run=run, detail=detail)
