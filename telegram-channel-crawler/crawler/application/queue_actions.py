"""Managing a task somebody is waiting on: move it to another crawler, or withdraw it.

These exist because of a real stall that took SQL to clear. A fetch was pinned to an account
holding no `channel_access` for its channel, so `claim_next_task` could never offer it to that
account and the pin stopped every other account taking it. The row sat PENDING with no
assignment, no error and no reason, and the console could neither explain it nor fix it — the
analyst watching the page had no way to act on the thing they were watching.

**Granted to analysts, on any task, by decision.** The alternative — admin only — means the
person who can see the problem is not the person who can fix it, which is the situation these
exist to end. The protection is that every call is audited with the previous value: a re-point
records the account it moved from, a cancel records what was withdrawn and why, and both name
who did it. Provenance rather than prohibition.

Both refuse before they validate. An unauthorised caller must be told "not permitted", never a
parse error implying the action would otherwise have worked.
"""

from crawler.domain.policy.permissions import Action, require


class QueueActionError(Exception):
    """The task cannot be changed, and the reason is worth reading."""


#: Only a task that has not started can be re-pointed or withdrawn. A CLAIMED row is being
#: worked on by a process that will write to it, and a DONE or FAILED one is history —
#: rewriting either would mean the queue no longer describes what happened.
_CHANGEABLE = ("PENDING",)


def repoint_task(actor, run, task_id, *, account=None, tasks, accounts=None, audit=None):
    """Move a pending task to a different crawler, or release it to the pool.

    `account` is `{"account_id", "label"}` to pin, or None to unpin. Unpinning is the common
    repair and the safer one: an unpinned task is claimable by any account that can actually do
    it, so it cannot be stranded a second time by the same mistake.

    **A pin onto an account that cannot read the channel is refused here, not discovered
    later.** That is the exact failure being repaired, and re-creating it from the repair tool
    would be its own joke. `accounts` is optional only so a caller with no channel in play (a
    resolve, which needs no `channel_access`) need not supply it.
    """
    require(actor, Action.TASK_REPOINT)

    task = tasks.task(task_id)
    if task is None:
        raise QueueActionError(f"Task {task_id} is not in the queue.")
    status = (task.get("status") or "").upper()
    if status not in _CHANGEABLE:
        raise QueueActionError(
            f"Task {task_id} is {status}, and only a PENDING task can be moved. A claimed task "
            f"is being worked on right now; a finished one is a record of what happened.")

    params = dict(task.get("params") or {})
    previous_id = params.get("account_id")
    previous_label = params.get("account_label")

    channel_id = task.get("channel_id")
    if account and channel_id is not None and accounts is not None:
        # `claim_next_task` gates a FETCH_HISTORY on the claiming account holding READABLE or
        # MEMBER, because an access_hash is issued per account. Pinning to an account without
        # one produces a task nothing can ever claim.
        readers = {str(a["account_id"]) for a in accounts.for_channel(channel_id)}
        if str(account["account_id"]) not in readers:
            raise QueueActionError(
                f"{account.get('label') or account['account_id']} has no read access to this "
                f"channel, so it could never claim the task. Access is issued per account. "
                f"Leave it unpinned, or choose an account that has read it before.")

    if account and account.get("account_id") is not None:
        # Text, because JSONB `->>` yields text and the claim gate compares strings. An integer
        # here compares 3 against "3" and matches nothing.
        params["account_id"] = str(account["account_id"])
        params["account_label"] = account.get("label") or ""
    else:
        params.pop("account_id", None)
        params.pop("account_label", None)

    tasks.set_task_params(task_id, params)
    _record(audit, actor, run, Action.TASK_REPOINT, task_id,
            {"from_account": previous_id, "from_label": previous_label,
             "to_account": params.get("account_id"),
             "to_label": params.get("account_label"),
             "task_type": task.get("task_type"), "channel_id": channel_id})
    return {"task_id": task_id, "account_id": params.get("account_id"),
            "account_label": params.get("account_label"),
            "was": previous_label or previous_id}


def cancel_task(actor, run, task_id, *, reason="", tasks, audit=None):
    """Withdraw a pending task.

    Cancelled rather than deleted: the queue's job is to say what was asked for and what became
    of it, and a row that vanishes cannot say it was withdrawn — it looks like work that was
    never requested. `reason` is stored for the same purpose, because "cancelled" without a why
    is the same dead end as a PENDING row with no explanation.
    """
    require(actor, Action.TASK_CANCEL)

    task = tasks.task(task_id)
    if task is None:
        raise QueueActionError(f"Task {task_id} is not in the queue.")
    status = (task.get("status") or "").upper()
    if status not in _CHANGEABLE:
        raise QueueActionError(
            f"Task {task_id} is {status}. Only a PENDING task can be withdrawn — a claimed one "
            f"is running, and a finished one already has an outcome.")

    who = getattr(actor, "username", None) or "unknown"
    note = f"cancelled by {who}" + (f": {reason.strip()}" if reason and reason.strip() else "")
    tasks.cancel_task(task_id, note)
    _record(audit, actor, run, Action.TASK_CANCEL, task_id,
            {"task_type": task.get("task_type"), "channel_id": task.get("channel_id"),
             "target": task.get("target_identifier"), "reason": reason or "",
             "was_requested_by": (task.get("params") or {}).get("requested_by")})
    return {"task_id": task_id, "note": note}


def release_task(actor, run, task_id, *, reason="", tasks, audit=None):
    """Hand a CLAIMED task back to the queue, for when the worker behind it is gone.

    A worker now releases its own claim on shutdown, so this is the recovery path for the ways
    that cannot happen: a process killed outright, a box that lost power, or a claim taken
    before the fix shipped. `release_abandoned_claims` covers the same ground eventually and
    deliberately waits six hours, because from the database alone a dead worker and one sitting
    in a flood wait look identical. A person looking at the Control Center can tell them apart,
    and should not have to wait out a lease to act on it.

    Refuses anything not CLAIMED. Releasing a PENDING row is a no-op dressed as an action, and
    releasing a finished one would rewrite history.
    """
    require(actor, Action.TASK_RELEASE)

    task = tasks.task(task_id)
    if task is None:
        raise QueueActionError(f"Task {task_id} is not in the queue.")
    status = (task.get("status") or "").upper()
    if status != "CLAIMED":
        raise QueueActionError(
            f"Task {task_id} is {status}, not CLAIMED — there is no claim to hand back.")

    who = getattr(actor, "username", None) or "unknown"
    note = f"claim released by {who}" + (f": {reason.strip()}" if reason and reason.strip() else "")
    if not tasks.release_claim(task_id, note):
        raise QueueActionError(
            f"Task {task_id} was claimed by a worker while you were looking at it. Nothing was "
            f"changed — reload and check whether it is running again.")
    _record(audit, actor, run, Action.TASK_RELEASE, task_id,
            {"task_type": task.get("task_type"), "channel_id": task.get("channel_id"),
             "was_assigned_to": task.get("assigned_to"), "reason": reason or "",
             "was_requested_by": (task.get("params") or {}).get("requested_by")})
    return {"task_id": task_id, "note": note}


def stop_task(actor, run, task_id, *, reason="", tasks, audit=None):
    """Ask a running fetch to finish early, and let the worker move on to the next task.

    Scoped to a CLAIMED FETCH_HISTORY row — the only task type with a read loop long enough to
    notice a flag. The worker checks it at the same cadence it already reports progress, so the
    stop is not immediate: whatever was read up to that point is kept and scored exactly as any
    other fetch would be (see `fetch_window.is_representative` — a shorter read of the history
    is not a biased one), and the task still finishes DONE rather than landing in a new status.
    """
    require(actor, Action.TASK_STOP)

    task = tasks.task(task_id)
    if task is None:
        raise QueueActionError(f"Task {task_id} is not in the queue.")
    status = (task.get("status") or "").upper()
    if status != "CLAIMED":
        raise QueueActionError(
            f"Task {task_id} is {status}, not CLAIMED — there is nothing running to stop.")
    if task.get("task_type") != "FETCH_HISTORY":
        raise QueueActionError(
            f"Task {task_id} is a {task.get('task_type')}, not a fetch — it finishes in one "
            f"call and cannot be interrupted partway through.")

    who = getattr(actor, "username", None) or "unknown"
    note = f"stop requested by {who}" + (f": {reason.strip()}" if reason and reason.strip() else "")
    if not tasks.request_stop(task_id, who):
        raise QueueActionError(
            f"Task {task_id} finished before the stop reached it. Nothing was changed.")
    _record(audit, actor, run, Action.TASK_STOP, task_id,
            {"task_type": task.get("task_type"), "channel_id": task.get("channel_id"),
             "reason": reason or "",
             "was_requested_by": (task.get("params") or {}).get("requested_by")})
    return {"task_id": task_id, "note": note}


def _record(audit, actor, run, action, task_id, detail):
    """Audit an outcome. Never a credential, and always the previous value where one changed."""
    if audit is None:
        return
    audit.record(actor, action, outcome="ok", run=run, target_platform="telegram",
                 target_key=str(task_id), detail=dict(detail, task_id=task_id))


__all__ = ["QueueActionError", "cancel_task", "release_task", "repoint_task"]
