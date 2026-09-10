"""Queue-wide administrative operations.

Two use cases in one module because they share a guard shape, an audit shape and a target:
the whole queue for one run. Splitting them into two files of eight lines each would spread
one decision across two places.

Both are use cases rather than bare repository calls because a function opening its own connection with no run
parameter, so they acted on whatever the process-wide active-run global held. Both are now
explicit about the run and refuse an actor who may not perform them.
"""

from crawler.domain.policy.permissions import Action, require


def retry_failed_tasks(actor, run, *, tasks, audit=None):
    """Reset every FAILED task in `run` to PENDING. Returns how many were reset.

    Recoverable — the tasks are re-attempted, not destroyed. Still admin-only, because on a
    shared crawler it re-enters work against a rate-limited API that other analysts are
    also waiting on.
    """
    require(actor, Action.QUEUE_RETRY_FAILED)
    count = tasks.retry_failed()
    _audit(audit, actor, Action.QUEUE_RETRY_FAILED, run, {"tasks_reset": count})
    return count


def clear_pending_queue(actor, run, *, tasks, audit=None):
    """Delete every PENDING task in `run`. Returns how many were removed.

    Not undoable: the discovery that produced those targets is not replayed, so anything
    queued and not yet crawled is simply lost until it is observed again. Audited with the
    count for exactly that reason.
    """
    require(actor, Action.QUEUE_CLEAR_PENDING)
    count = tasks.clear_pending()
    _audit(audit, actor, Action.QUEUE_CLEAR_PENDING, run, {"tasks_deleted": count})
    return count


def _audit(audit, actor, action, run, detail):
    if audit is not None:
        audit.record(actor, action, outcome="ok", run=run, detail=detail)
