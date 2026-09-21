"""Complaints filed from outside: recording them, reporting their state, serving their reports.

The complaint-tracking tool is operated by analysts. It sends a complaint number and the
channels named in it, polls until they are worked, and pulls a report per channel. The same
complaints are an analyst's work queue inside the console.

**Channels enter the crawl through `SeedRepository.queue` and nowhere else.** That is the one
path a human-chosen target takes, shared with the Seeds page and the Investigation launcher.
The reason is written at that function and was learned expensively: a caller that skipped its
`upsert_observation` sent a live invite hash down the username path and killed a real analyst
request. `tests/test_launch_investigation.py` walks the AST of every caller to keep it one
implementation.
"""

from datetime import datetime, timezone

from crawler.application import channel_report_use_case as channel_report
from crawler.domain.extraction.seeds import parse_target
from crawler.domain.policy import complaints as policy
from crawler.domain.policy import frontier
from crawler.domain.policy.permissions import Action, require


class ComplaintError(Exception):
    """The filing itself is malformed: a bad number, or too many channels at once.

    Distinct from a channel we could not read. A bad target is one `rejected` row in an
    otherwise accepted complaint; refusing the whole filing because one line was wrong would
    lose the nine that were right.
    """


def file_complaint(actor, run, *, complaint_number, channels, note=None,
                   complaint_date=None, complaints, seeds, registry=None, audit=None):
    """Record a complaint and queue the channels it names. Returns (case, targets).

    Filing the same number again adds channels to it. A target already present is returned
    with what is known and is NOT queued again -- except one whose resolve failed, which is
    the case `policy.should_requeue` exists for: the queue gives up after
    `MAX_QUEUE_ATTEMPTS` and after that nothing anywhere tries again, so without this a
    complaint stays incomplete for ever with one row reading `failed`.
    """
    require(actor, Action.COMPLAINT_FILE)

    if not policy.is_complaint_number(complaint_number):
        raise ComplaintError("A complaint number is a positive integer assigned by the "
                             "complaint-tracking tool.")
    named = [_named(entry) for entry in (channels or ())]
    if not named:
        raise ComplaintError("A complaint must name at least one channel.")
    if len(named) > policy.MAX_CHANNELS_PER_REQUEST:
        raise ComplaintError(
            f"{len(named)} channels in one filing; the limit is "
            f"{policy.MAX_CHANNELS_PER_REQUEST}. More than that would spend days of the "
            f"resolve budget, which caps the whole crawl.")
    if note and len(note) > policy.MAX_NOTE:
        raise ComplaintError(f"The note is longer than {policy.MAX_NOTE} characters.")

    case = complaints.remember(complaint_number, filed_by=_who(actor), note=note,
                               complaint_date=complaint_date)

    known = {row["raw_text"]: row for row in complaints.targets(complaint_number)}
    results = []
    for entry in named:
        results.append(_accept(entry, complaint_number, known, complaints=complaints,
                               seeds=seeds, registry=registry, actor=actor, run=run))

    if audit is not None:
        audit.record(actor, Action.COMPLAINT_FILE, outcome="ok", run=run,
                     target_platform="telegram", target_key=str(complaint_number),
                     detail={"channels": len(named),
                             "queued": sum(1 for r in results if r["queued"]),
                             "rejected": sum(1 for r in results
                                             if r["state"] == policy.REJECTED),
                             "submissions": case.get("submissions")})
    return case, results


def _named(entry):
    """One named channel as (raw text, job_id).

    A plain string is still a whole filing -- their poller and the console both send one -- and
    means "crawl this, I will ask you about it". The object form carries the job id their own
    dispatcher minted, which is the only way a finished result can be pushed back to them:
    their callback resolves a job on it, and it cannot be invented here.
    """
    if isinstance(entry, str) or entry is None:
        return (entry or "").strip(), None
    get = entry.get if isinstance(entry, dict) else lambda k, d=None: getattr(entry, k, d)
    return (get("target") or "").strip(), (get("job_id") or None)


def _accept(entry, complaint_number, known, *, complaints, seeds, registry, actor, run):
    """Record one named channel and queue it if it is new or its resolve failed."""
    raw, job_id = entry
    ids = {"job_id": job_id}

    existing = known.get(raw)
    if existing is not None:
        state = state_of(existing)
        if not policy.should_requeue(state):
            # Nothing to queue, but the job id may be new: they re-dispatched a target we
            # already hold. Recorded now or the result can never be pushed, only polled for.
            if job_id:
                complaints.add_target(complaint_number, raw_text=raw, **ids)
            else:
                ids = {"job_id": existing.get("job_id")}
            return _result(raw, ids, kind=existing.get("kind"),
                           identifier=existing.get("identifier"),
                           channel_id=existing.get("channel_id"), state=state,
                           queued=False, reason=existing.get("rejected_reason"))

    try:
        target = parse_target(raw)
    except ValueError as exc:
        complaints.add_target(complaint_number, raw_text=raw, rejected_reason=str(exc), **ids)
        return _result(raw, ids, state=policy.REJECTED, reason=str(exc))

    # `parse_target` also accepts a bare channel id and Telegram's in-app t.me/c/ link. Those
    # need no resolve at all -- the number IS the channel -- so they are recorded against it
    # directly and nothing is queued for identity.
    if getattr(target, "channel_id", None):
        complaints.add_target(complaint_number, raw_text=raw, kind="CHANNEL_ID",
                              identifier=str(target.channel_id),
                              channel_id=target.channel_id, **ids)
        return _result(raw, ids, kind="CHANNEL_ID", identifier=str(target.channel_id),
                       channel_id=target.channel_id, state=policy.CRAWLING)

    seed = target.seed
    complaints.add_target(complaint_number, raw_text=raw, kind=seed.kind,
                          identifier=seed.identifier, **ids)

    # ANALYST_REQUEST: somebody filed a complaint about this channel and is waiting on it.
    # The cost is written down in docs/complaint-intake-plan.md -- a read at 30 passes 27 to
    # everything it discovers, ahead of the whole pending resolve queue.
    queued = seeds.queue(seed, origin=frontier.ANALYST_REQUEST)
    if registry is not None:
        registry.remember(seed, actor=actor, campaign=run,
                          note=f"complaint {complaint_number}")

    return _result(raw, ids, kind=seed.kind, identifier=seed.identifier,
                   state=policy.QUEUED, queued=bool(queued))


def _result(raw, ids, *, kind=None, identifier=None, channel_id=None, state, queued=False,
            reason=None):
    """What the filing says back about one target.

    **`job_id` travels but decides nothing.** Their callback matches a result on the complaint
    number and the channel as filed, so every target here can be reported on. The job id is
    passed back when a filing carried one, because they accept it and it names the dispatch
    attempt on their side.
    """
    return {"raw": raw, "kind": kind, "identifier": identifier, "channel_id": channel_id,
            "state": state, "queued": queued, "reason": reason,
            "job_id": ids.get("job_id")}


def state_of(row):
    """The state of one target row from `ComplaintRepository.targets`.

    Kept here rather than in the repository because it is a reading of the facts, not a way of
    fetching them, and it must be the same reading everywhere: the status endpoint, the report
    gate and the re-queue decision all ask this question and must not answer it differently.
    """
    settled = row.get("settled")
    if row.get("rejected_reason"):
        return policy.REJECTED
    task = ({"status": row["task_status"], "task_type": row.get("task_type")}
            if row.get("task_status") else None)
    # The restriction facts travel with `last_crawled`: a channel Telegram has taken down
    # serves an empty history, so the crawl never stamps `last_crawled` for it and the state
    # would otherwise stay `crawling` for ever. `state_for` decides what that means.
    channel = ({"last_crawled": row.get("last_crawled"),
                "restricted": row.get("restricted"),
                "status_state": row.get("status_state")}
               if row.get("channel_id") and row.get("title") is not None else None)
    return policy.state_for(parsed=True, channel=channel, open_task=task, settled=settled)


def complaint_status(actor, *, complaint_number, complaints, deliveries=None):
    """The complaint, every channel it names, and where each has got to. None if unknown.

    `deliveries` is optional because their tool does not care: it is being *told*, and what we
    have said to it is our record rather than an answer to their question. The console passes
    one, because a dead letter nobody can see is data loss with extra steps.
    """
    require(actor, Action.COMPLAINT_READ)

    case = complaints.case(complaint_number)
    if case is None:
        return None

    sent = deliveries.for_complaint(complaint_number) if deliveries is not None else {}
    rows, counts = [], {}
    for row in complaints.targets(complaint_number):
        state = state_of(row)
        counts[state] = counts.get(state, 0) + 1
        rows.append({**row, "state": state,
                     "report_available": policy.report_available(state),
                     "needs_review": policy.unreachable_needs_review(
                         state, row.get("settled")),
                     **_delivery(sent.get(row["raw_text"]))})
    return {"case": case, "targets": rows, "counts": counts}


def _delivery(row):
    """What we have told them about one target, flattened onto it.

    Always present, and `not_sent` when nothing was ever sent -- a missing key would read as
    "no delivery information" on a screen whose whole job is to say whether the result got
    there.
    """
    return {"delivery": policy.delivery_state(row),
            "delivery_attempts": (row or {}).get("attempts") or 0,
            "delivery_error": (row or {}).get("last_error"),
            "delivery_status": (row or {}).get("http_status"),
            "delivered_at": (row or {}).get("delivered_at"),
            "delivery_next_attempt_at": (row or {}).get("next_attempt_at")}


def complaint_register(actor, *, complaints, deliveries=None, limit=200):
    """Every complaint, newest first, with how its channels are going. The work queue.

    The state counts are derived here from the same `state_of` every other reader uses, over
    one pass of every target. Storing a per-complaint progress number would be the stale copy
    this feature refuses everywhere else, and asking per complaint would be one join per row on
    the screen.
    """
    require(actor, Action.VIEW_COMPLAINTS)

    cases = complaints.register(limit=limit)
    known = {c["complaint_number"] for c in cases}
    sent = deliveries.all() if deliveries is not None else {}

    states, delivery = {}, {}
    for row in complaints.targets():
        number = row["complaint_number"]
        if number not in known:
            continue
        state = state_of(row)
        states.setdefault(number, {})[state] = states.setdefault(number, {}).get(state, 0) + 1
        seen = policy.delivery_state(sent.get((number, row["raw_text"])))
        delivery.setdefault(number, {})[seen] = delivery.setdefault(number, {}).get(seen, 0) + 1

    return [{**case,
             "states": states.get(case["complaint_number"], {}),
             "deliveries": delivery.get(case["complaint_number"], {})}
            for case in cases]


def resend_result(actor, run, *, complaint_number, channel=None, complaints, deliveries,
                  audit=None):
    """Make a delivery due again. One target when `channel` is given, else the whole complaint.
    Returns the rows re-queued, which is empty when there was nothing to send again.

    **It does not send: the dispatcher does**, on its next pass, so a re-send goes out the
    same way every other delivery does and is recorded the same way. A button that posted
    directly would be a second sender with its own error handling -- and the one that is not
    under the timer's advisory lock.

    **A re-send carries a freshly rendered report, not the one that went last time.** Nothing
    is stored: `deliver_pending` calls `build_report` at the moment it sends, which assembles
    the case file from the database as it stands. That is the whole point of the button -- a
    channel crawled further since the first delivery has more in it, and the recipient is
    holding the thinner document.

    **It supersedes `deliver_pending`'s one-delivery-per-target rule deliberately.** That rule
    is about the dispatcher never pushing twice on its own, because their model is a job that
    ends and an unasked-for second push would overwrite a result somebody has read. A person
    pressing this has decided the newer document is worth that, which is the same judgement as
    a launch overruling the crawl's skip-list.
    """
    require(actor, Action.COMPLAINT_RESEND)

    if channel is None:
        rows = deliveries.resend_all(complaint_number)
    else:
        row = deliveries.resend(complaint_number, channel)
        rows = [row] if row else []

    if audit is not None:
        audit.record(actor, Action.COMPLAINT_RESEND, outcome="ok" if rows else "error", run=run,
                     target_platform="telegram", target_key=str(complaint_number),
                     detail={"complaint_number": complaint_number,
                             # The channel when one was named, and the list when the whole
                             # complaint was re-sent: "which targets did we push again" is the
                             # question this row has to answer a month later.
                             "channel": channel,
                             "channels": None if channel else [r["raw_text"] for r in rows],
                             "resend": True, "queued": len(rows),
                             # The count is kept rather than zeroed, so the row still says how
                             # many times this has been tried. Worth having in the audit too.
                             "attempts": rows[0].get("attempts") if len(rows) == 1 else None})
    return rows


class NotNamed(Exception):
    """This complaint does not name this channel."""


class NotReady(Exception):
    """The channel has not been read yet, so there is nothing honest to report.

    Carries the state so the caller can say what it is waiting for rather than only that it
    is not ready.
    """

    def __init__(self, state):
        self.state = state
        super().__init__(f"the channel is {state}; no report can be issued yet")


def check_reportable(actor, *, complaint_number, channel_id, complaints):
    """Raise unless a report for this channel may be issued under this complaint.

    Two refusals, deliberately different:

    **`NotNamed`** is the permission. `COMPLAINT_READ` is scoped to the channels a complaint
    names, which is what stops the token becoming a general report-generation credential --
    the reason `REPORT_GENERATE` itself stays withheld from services.

    **`NotReady`** is the honesty rule. A report for a channel nobody has read has every
    section empty, and that is indistinguishable from a channel investigated and found clean.
    These documents get handed on.

    **One pass over the targets answers both.** This briefly asked a separate
    `names_channel` query first, which was a second copy of the same COALESCE across
    `observations`, `channels.username` and `channel_aliases` -- and two copies of a rule that
    decides a permission is two things that can come to disagree about who may read a report.
    Caught by a mutation that removed one check and left the test passing on the other.
    """
    require(actor, Action.COMPLAINT_READ)

    for row in complaints.targets(complaint_number):
        if row.get("channel_id") == channel_id:
            state = state_of(row)
            if not policy.report_available(state):
                raise NotReady(state)
            return state
    raise NotNamed(f"complaint {complaint_number} does not name channel {channel_id}")


def complaint_report(actor, run, *, complaint_number, channel_id, complaints,
                     build_case, renderer=None, audit=None, logos=None):
    """The channel report for a channel this complaint names. HTML, or a renderer's bytes.

    **`build_case` is a callable, not a case file, and that is the point.** Assembling one is
    a dozen queries and a contact sheet; a caller asking about a channel outside its complaint
    must be refused before any of that runs. Taking the case as a value would have put the
    expensive half in front of the gate, where a later caller reaches it by forgetting a line.

    **It does not go through `generate_channel_report`.** That function requires
    `REPORT_GENERATE`, which a service deliberately does not hold: an ordinary report is the
    document a named person hands to a recipient. This one is issued for a named reason
    instead -- the complaint, which is printed on the document and recorded in the audit row.
    The format is not a second definition: the HTML comes from `build_report_html`, the same
    string the console's PDF is printed from, so the two carry the same sections in the same
    order.

    **A renderer is a container, never a second report.** `renderer.render` is handed the same
    HTML string, which is what makes "the Word file they receive is the report the console
    shows" true by construction rather than by intention -- a writer walking the case file on
    its own would be a second definition of the format, and the drift would be invisible.
    """
    check_reportable(actor, complaint_number=complaint_number, channel_id=channel_id,
                     complaints=complaints)

    case = build_case()
    meta = {
        "run": run,
        "generated_by": _who(actor),
        "generated_at": datetime.now(timezone.utc),
        "layout": channel_report.LAYOUT,
        "format_version": channel_report.format_version(),
        "logos": logos or {},
        "issued_for": f"complaint {complaint_number}",
        # The number itself, not just the sentence: the deliverable's document id is built
        # from it, in the reference report's own scheme.
        "complaint_number": complaint_number,
        # "Date of assignment" on the report: when the complaint reached us, which is the one
        # date in the document that is theirs rather than ours. Only this path can supply it
        # -- an analyst generating a report off their own back was assigned nothing.
        # **Their date, not ours.** `received_at` is when this row was written; the report
        # prints when the complaint reached the office that filed it, and the identifier is
        # built from it. Absent when they did not send one -- the segment is then left out
        # rather than filled with the day we happened to record the filing.
        "complaint_date": (complaints.case(complaint_number) or {}).get("complaint_date"),
    }
    document = channel_report.build_report_html(case, meta)
    body = document if renderer is None else renderer.render(document)

    if audit is not None:
        # What left, not what was in it. The complaint number is the reason this document
        # exists and the field that makes the row answerable a year later; the body is a
        # second copy of the evidence and has no business in an audit row.
        audit.record(
            actor, Action.COMPLAINT_READ, outcome="ok", run=run,
            target_platform="telegram", target_key=str(channel_id),
            detail={"complaint_number": complaint_number,
                    # Read off the instance, not the module: a module-level-only constant
                    # logged every Word report as a PDF until a test caught it.
                    "format": getattr(renderer, "FORMAT", "html"),
                    "format_version": channel_report.format_version(),
                    "bytes": len(body if isinstance(body, bytes)
                                 else body.encode("utf-8")),
                    "messages": len(case.get("messages") or [])})
    return body


def _who(actor):
    return getattr(actor, "username", None) or "unknown"
