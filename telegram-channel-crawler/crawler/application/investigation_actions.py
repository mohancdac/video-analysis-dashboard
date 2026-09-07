"""What an analyst does from the Investigation page.

Unlike the Control Center use cases, most of these are **analyst-permitted** — investigating
is the job. They are guarded anyway, for two reasons that have nothing to do with keeping
analysts out:

1. **Attribution.** `db_pg.request_refetch` and `suppress_domains` already take a
   `requested_by` / `by` argument, and the page was filling it from
   `os.environ["USER"]` — which on a hosted box is the same string for every analyst, so the
   columns recorded nothing useful. Now the actor supplies it.
2. **Bounds.** A re-fetch depth typed into the UI reaches the queue, and each message is a
   row plus its extraction work while holding one account on one channel. The worker clamps
   it, but only after the task has been created claiming a depth it will not honour.

One is admin-only: suppressing a domain changes scoring for **every** analyst and every
future classification, so it is not a personal view filter even though it looks like one.
"""

from datetime import datetime, timezone

from crawler.domain.policy.crawl_limits import clamp_refetch_depth
from crawler.domain.policy import bans, frontier, risk
from crawler.domain.policy.permissions import Action, require


class InvestigationActionError(Exception):
    """An action was refused for a reason that is not about permissions."""


def request_refetch(actor, run, channel_id, depth, *, investigation, audit=None):
    """Queue a deeper fetch of one channel. Returns (task_id, depth, message).

    `task_id` is None when a fetch is already queued for the channel — reported rather than
    silently succeeding, since an analyst who clicks and sees nothing assumes a broken
    button and clicks again.
    """
    require(actor, Action.CHANNEL_REFETCH)

    try:
        clamped = clamp_refetch_depth(depth)
    except ValueError as exc:
        raise InvestigationActionError(str(exc)) from None

    task_id = investigation.request_refetch(channel_id, clamped,
                                            getattr(actor, "username", None))

    if audit is not None:
        audit.record(actor, Action.CHANNEL_REFETCH,
                     outcome="ok" if task_id else "error", run=run,
                     target_platform="telegram", target_key=str(channel_id),
                     detail={"depth": clamped, "requested_depth": depth,
                             "task_id": task_id, "already_queued": task_id is None})

    if task_id is None:
        return None, clamped, "A fetch is already queued for this channel."
    note = "" if clamped == depth else f" (depth clamped to {clamped})"
    return task_id, clamped, f"Queued fetch task {task_id}{note}."


def rescore_channel(actor, run, channel_id, *, rescorer, audit=None):
    """Re-run the classifier on one channel from stored evidence. Returns the result.

    Analyst-permitted and cheap: local only, no Telegram calls, and scoped to a single
    channel — unlike RUN_RECLASSIFY, which rewrites every channel in the run.
    """
    require(actor, Action.CHANNEL_RESCORE)
    result = rescorer(run, channel_id)
    if audit is not None:
        audit.record(actor, Action.CHANNEL_RESCORE, outcome="ok", run=run,
                     target_platform="telegram", target_key=str(channel_id),
                     detail={"result": _summarise(result)})
    return result


def suppress_domains(actor, run, domains, reason, *, investigation, audit=None):
    """Hide domains from the website and IOC views. Returns how many were added.

    **It does not touch scoring.** `channel_evidence` gathers a channel's domains with no
    suppression filter, so `reclassify_run`, the worker and `rescore_channels` all score the
    same domains whether or not one is suppressed. Both consoles say so where the control is,
    and `tests/test_domain_suppression.py` holds the two halves together: a suppression that
    silently lowered a score would change a finding somebody has already filed.

    **Admin-only** for the other reason. It is run-wide, not a personal view filter: a
    suppressed domain disappears from every analyst's website list, from the IOC exports and
    from the case file, so one analyst tidying their own view removes evidence from somebody
    else's document.
    """
    require(actor, Action.DOMAIN_SUPPRESS)
    cleaned = _clean_domains(domains)
    if not cleaned:
        raise InvestigationActionError("Select at least one domain to suppress.")

    count = investigation.suppress_domains(cleaned, reason or None,
                                          getattr(actor, "username", None))
    if audit is not None:
        audit.record(actor, Action.DOMAIN_SUPPRESS, outcome="ok", run=run,
                     detail={"operation": "suppress", "domains": cleaned,
                             "reason": reason or None, "added": count})
    return count


def unsuppress_domains(actor, run, domains, *, investigation, audit=None):
    """Return domains to scoring. Returns how many were removed."""
    require(actor, Action.DOMAIN_SUPPRESS)
    cleaned = _clean_domains(domains)
    if not cleaned:
        raise InvestigationActionError("Select at least one domain to restore.")

    count = investigation.unsuppress_domains(cleaned)
    if audit is not None:
        audit.record(actor, Action.DOMAIN_SUPPRESS, outcome="ok", run=run,
                     detail={"operation": "unsuppress", "domains": cleaned,
                             "removed": count})
    return count


# ------------------------------------------------------------------------- internals
def _clean_domains(domains):
    """Deduplicated, lowercased, blank-free domain list preserving the caller's order."""
    seen, cleaned = set(), []
    for domain in domains or ():
        value = (domain or "").strip().lower()
        if value and value not in seen:
            seen.add(value)
            cleaned.append(value)
    return cleaned


def _summarise(result):
    """A compact form of a rescore result for the audit detail.

    `rescore_channels.rescore_channel` returns `(old_risk, old_result, new_risk,
    new_result)`. Recorded as named fields so the audit answers the question actually worth
    asking — did the score move, and which way — rather than storing a stringified tuple.

    Anything else is stringified rather than raising: this shape has changed before, and an
    audit entry is not worth failing a rescore over.
    """
    if isinstance(result, (tuple, list)) and len(result) == 4:
        old_risk, old_res, new_risk, new_res = result
        return {"risk_before": old_risk, "result_before": old_res,
                "risk_after": new_risk, "result_after": new_res,
                "changed": (old_risk, old_res) != (new_risk, new_res)}
    if isinstance(result, dict):
        return {k: result[k] for k in ("risk_score", "classifier_result", "language")
                if k in result}
    return {"result": str(result)[:200]}


def set_channel_risk(actor, run, channel_id, classification, score, reason,
                     *, investigation, expand_min_risk=30, audit=None):
    """Record an analyst's verdict on a channel, overruling the classifier.

    Returns `(previous, new, crawl_effect, queue)` — two `risk.Risk` values, one of
    `"opened"` / `"closed"` / `""`, and the counts of what moved in the queue.

    **This is not a display setting.** The crawl frontier expands from channels whose
    classification is in the gambling set, so moving a channel into it makes every reference
    that channel ever posted eligible to become crawl work, and moving one out makes its
    pending references prunable. `crawl_effect` is returned rather than acted on: the caller
    shows it and the analyst decides, because a label change quietly reshaping a 3,000-task
    queue is not something to discover afterwards.

    The override is stored in its own columns, never in `risk_score`/`classifier_result` —
    `reclassify_run` and `rescore_channel` rewrite those wholesale from stored evidence and
    would erase it. See `domain/policy/risk.py`.
    """
    require(actor, Action.CHANNEL_RISK_OVERRIDE)

    try:
        score, reason = risk.validate(classification, score, reason)
    except risk.InvalidOverride as exc:
        raise InvestigationActionError(str(exc)) from exc

    before = investigation.channel_risk(channel_id)
    if before is None:
        raise InvestigationActionError(f"Channel {channel_id} is not in this dataset.")

    previous = risk.effective(before)
    # `expand_min_risk` is passed in rather than read from config: the application layer does
    # no I/O and does not import the flat modules, so the caller gathers it.
    expandable = frontier.expandable_classes(expand_min_risk)
    effect = risk.expands_the_crawl(previous.classification, classification, expandable)

    investigation.set_manual_risk(channel_id, classification, score, reason,
                                  getattr(actor, "username", None))

    # Raising a channel into the gambling set is a human saying the crawl missed something
    # here, so its neighbourhood is the best place to spend the next resolves — better than
    # anything the crawl found by itself. Everything it referenced is already in
    # `observations`, so this costs no API calls; it only decides where the queue looks next.
    # Mostly it *raises* rows that were already queued at DISCOVERED behind thousands of
    # others, since origin is the first ORDER BY term in the claim.
    promoted = {}
    if effect == "opened":
        promoted = investigation.promote_references(channel_id, frontier.ANALYST_REQUEST) or {}

    if audit is not None:
        # The previous value alongside the new one: an override that records only what it
        # became cannot be reviewed, and reviewing these is the point of allowing them.
        audit.record(actor, Action.CHANNEL_RISK_OVERRIDE, outcome="ok", run=run,
                     target_platform="telegram", target_key=str(channel_id),
                     detail={"from": {"classification": previous.classification,
                                      "score": previous.score,
                                      "source": previous.source},
                             "to": {"classification": classification, "score": score},
                             "reason": reason,
                             "crawl_effect": effect or "none",
                             "queue": promoted or None})

    new = risk.Risk(score=score, classification=classification, source="analyst",
                    reason=reason, set_by=getattr(actor, "username", None) or "")
    return previous, new, effect, promoted


def clear_channel_risk(actor, run, channel_id, *, investigation, audit=None):
    """Drop an analyst's verdict and fall back to the classifier. Returns the previous `Risk`."""
    require(actor, Action.CHANNEL_RISK_OVERRIDE)

    before = investigation.channel_risk(channel_id)
    if before is None:
        raise InvestigationActionError(f"Channel {channel_id} is not in this dataset.")
    previous = risk.effective(before)
    if not previous.is_manual:
        raise InvestigationActionError("This channel has no manual override to clear.")

    investigation.clear_manual_risk(channel_id)
    if audit is not None:
        audit.record(actor, Action.CHANNEL_RISK_OVERRIDE, outcome="ok", run=run,
                     target_platform="telegram", target_key=str(channel_id),
                     detail={"operation": "clear",
                             "from": {"classification": previous.classification,
                                      "score": previous.score,
                                      "reason": previous.reason,
                                      "set_by": previous.set_by}})
    return previous


def recheck_channel_status(actor, run, channel_id, *, investigation, audit=None):
    """Ask Telegram whether this channel is still up. Returns `(status, task_id)`.

    The queue does the work: this costs one resolve from the shared per-account budget, and
    that budget is what caps the entire crawl, so it is a guarded action rather than a free
    read. Queued at ANALYST_REQUEST — somebody is on the Investigation page deciding what to
    write, which is a stronger claim on the next API call than any amount of queued discovery.

    `task_id` is None when a check is already in flight. The caller reports the difference, so
    pressing twice reads as "already queued" rather than as a button that did nothing.

    **Returns the status as it stands now**, not what the check will find — the answer arrives
    when a worker gets to it. A page that showed the new state immediately would be asserting
    a result nobody has obtained.
    """
    require(actor, Action.CHANNEL_RECHECK_STATUS)

    row = investigation.channel_status(channel_id)
    if row is None:
        raise InvestigationActionError(f"Channel {channel_id} is not in this dataset.")

    current = bans.status(row, now=datetime.now(timezone.utc))
    task_id = investigation.request_status_recheck(
        channel_id, getattr(actor, "username", None))

    if audit is not None:
        # `outcome` is CHECK-constrained to ok/denied/error. "already_queued" was neither,
        # so the row was rejected and AuditLog swallowed the failure by design -- every
        # already-queued recheck went unrecorded. The distinction belongs in `detail`, which
        # is how `request_refetch` above already does it.
        audit.record(actor, Action.CHANNEL_RECHECK_STATUS,
                     outcome="ok", run=run,
                     target_platform="telegram", target_key=str(channel_id),
                     detail={"task_id": task_id, "already_queued": task_id is None,
                             "known_state": current.state,
                             "checked_at": (current.checked_at.isoformat()
                                            if current.checked_at else None),
                             "age_days": current.age_days})
    return current, task_id
