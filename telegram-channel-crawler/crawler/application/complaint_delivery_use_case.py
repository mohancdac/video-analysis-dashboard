"""Telling the complaint-tracking tool that a channel it named is finished with.

They asked for push instead of polling. `docs/complaint-webhook-plan.md` records what that
costs and why the outbox is the only correct trigger: complaint state is derived on read, so
there is no moment when something changes and nothing to hook. What is stored is not the state
-- that would go stale -- but **what we last told them**, which is a record of a communication
and cannot.

Polling is deliberately not removed. A push system with no fallback turns their outage into
our data loss.

The sending itself is `adapters/notify/complaint_callback.py`. This module decides what to say
and what to write down; it opens nothing.
"""

from crawler.application import complaint_intake_use_case as complaint_intake
from crawler.domain.policy import complaints as policy
from crawler.domain.policy.permissions import Action, require


def deliver_pending(actor, run, *, complaints, deliveries, sender, build_report, limit=200,
                    audit=None):
    """Send every result that is due, and record what happened. Returns one summary dict.

    `build_report(complaint_number, channel_id)` returns a `ReportFile`, or None when there is
    nothing to attach. It is a callable for the reason `complaint_report`'s is: rendering a
    case file is a dozen queries and a contact sheet, and a target we are only telling them
    *failed* must not pay for one.

    **One delivery per target.** `ready` is not permanent -- a later crawl can add to a channel
    -- but their model is a job that ends, so a second push against a closed job would either
    be refused or overwrite a result somebody has already read. A re-filing that carries a new
    job id is a new dispatch on their side and is theirs to raise.

    **A refusal they will repeat is not retried.** `worth_retrying` keeps a 422 out of the
    backoff: their validator will refuse the same body identically for ever, and five more
    attempts only delay the moment a person looks at it.
    """
    require(actor, Action.COMPLAINT_FILE)

    sent = failed = skipped = 0
    for owed in deliveries.outstanding(limit=limit):
        number, raw = owed["complaint_number"], owed["raw_text"]
        row = _target(complaints, number, raw)
        if row is None:
            # The target was deleted between the two reads. Nothing to say and nothing owed.
            skipped += 1
            continue

        state = complaint_intake.state_of(row)
        outcome = policy.deliverable(state)
        if outcome is None:
            skipped += 1
            continue

        report = None
        if outcome == policy.COMPLETED and row.get("channel_id"):
            report = build_report(number, row["channel_id"])

        ok, status, error = sender.send(
            complaint_number=number, channel=raw, status=outcome, report=report,
            error=None if outcome == policy.COMPLETED else _why(row, state),
            job_id=owed.get("job_id"))

        if ok:
            sent += 1
            deliveries.delivered(number, raw, outcome=outcome, state_sent=state,
                                 http_status=status)
        else:
            failed += 1
            attempts = (owed.get("attempts") or 0) + 1
            delay = (policy.retry_delay_minutes(attempts)
                     if policy.worth_retrying(status) else None)
            deliveries.failed(number, raw, outcome=outcome, state_sent=state,
                              http_status=status, error=error, delay_minutes=delay)

        if audit is not None:
            # No report body and no error text from their side: the row records that we spoke
            # to them about this target and how it went, never a second copy of the evidence.
            audit.record(actor, Action.COMPLAINT_FILE, outcome="ok" if ok else "error",
                         run=run, target_platform="telegram", target_key=str(number),
                         detail={"complaint_number": number, "channel": raw,
                                 "sent": outcome, "state": state, "http_status": status,
                                 "attached": report is not None})

    return {"sent": sent, "failed": failed, "skipped": skipped}


def _target(complaints, complaint_number, raw_text):
    """The target row, with the facts its state is derived from. None if it has gone."""
    for row in complaints.targets(complaint_number):
        if row["raw_text"] == raw_text:
            return row
    return None


def _why(row, state):
    """What to put in their `error` field for a target we are reporting as failed.

    **Our own eight states are not their vocabulary**, so the state is named in the text
    rather than sent as a status they would have to learn. `unreachable` says whether a person
    needs to look: a filing set aside by our own name gate is a request quietly dropped, and
    it must not close their job looking like a fact about the world.
    """
    if state == policy.REJECTED:
        return row.get("rejected_reason") or "the target could not be read as a channel"
    if state == policy.NOT_A_CHANNEL:
        return "the identifier resolved to a user or a bot, not a channel"
    if state == policy.UNREACHABLE:
        if policy.unreachable_needs_review(state, row.get("settled")):
            return ("private or set aside for review; a person here has to look at it "
                    "before it can be read")
        return "private, and no account here can read it"
    return "the crawl attempted it and did not succeed; re-file to try again"
