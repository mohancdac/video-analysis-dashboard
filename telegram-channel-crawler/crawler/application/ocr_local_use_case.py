"""Running OCR readers on the console's own machine.

The OCR design is a pull API and desktops elsewhere remain the main path. This is the case
that path cannot serve: a browser may not start a process on the machine somebody is viewing
the console from, and the console's own host is usually the one machine with spare cores and
tesseract already installed.

Guarded like anything else that spends the machine: `OCR_WORKER_MANAGE`, audited on every
outcome including refusals, and never carrying the token into the log.
"""

import secrets

from crawler.domain.policy import ocr_queue as queue_policy
from crawler.domain.policy import ocr_fleet as policy
from crawler.domain.policy import sessions as token_policy
from crawler.domain.policy.permissions import Action, require

#: The roster name local readers register under. One name however many processes: the roster
#: counts machines that read images, and this is one machine.
WORKER_NAME = "this-server"


def capacity(actor, *, fleet, api_url=None):
    """What this machine could spare, and how many readers are up. Admin only."""
    require(actor, Action.OCR_WORKER_MANAGE)
    measured = fleet.capacity(api_url)
    live = fleet.running()
    # Both numbers, because they answer different questions: `recommended` is what to do,
    # `max_instances` is what the machine will physically allow an operator to choose.
    return {**measured, "running": len(live), "readers": live,
            "max_instances": policy.hard_ceiling(
                cores=measured["cores"], available_ram_mb=measured["available_ram_mb"])}


def start(actor, count, *, fleet, workers, api_url, audit=None):
    """Start `count` OCR readers here. Returns the resulting state.

    The count is clamped against what the machine can actually take -- a number typed into a
    box is not evidence, and this spawns processes on the host the whole system runs on. The
    clamp is reported rather than applied silently, so an operator who asked for eight and got
    five knows which.

    **Refuses outright without tesseract.** Every reader would start, fail on its first image
    and exit, which from the console is indistinguishable from a queue that will not drain.
    """
    require(actor, Action.OCR_WORKER_MANAGE)

    measured = fleet.capacity(api_url)
    if not measured["tesseract"]:
        _log(audit, actor, "start", "error", requested=count,
             reason="tesseract is not installed on this machine")
        raise queue_policy.OcrQueueError(
            "tesseract is not installed on this machine, so a reader would start, fail on its "
            "first image and exit. Install it with: sudo apt install tesseract-ocr")

    # The third thing a reader needs, after the engine and the cores: somewhere to claim from.
    # Without it every reader starts, fails to claim and retries forever — which reads as a
    # queue that will not drain rather than as a service that is down.
    if measured.get("api_reachable") is False:
        _log(audit, actor, "start", "error", requested=count,
             reason="the OCR pull API is not answering")
        raise queue_policy.OcrQueueError(
            f"The OCR pull API at {api_url} is not answering, so a reader would start and "
            "never claim any work. Start it with: sudo systemctl start telegram-crawler-ocr-api")

    allowed, note = policy.clamp(count, cores=measured["cores"],
                                 load_average=measured["load_average"],
                                 available_ram_mb=measured["available_ram_mb"])
    # Recorded because it is a decision, not a default. "Somebody deliberately ran more than
    # recommended" is exactly the thing worth reading back after a slow afternoon.
    above_advice = allowed > measured["recommended"]
    if allowed < 1:
        _log(audit, actor, "start", "error", requested=count, reason=note or measured["reason"])
        raise queue_policy.OcrQueueError(note or measured["reason"])

    # A fresh token per start. It is never shown to anybody -- generated here, passed to the
    # children in their environment, and forgotten -- so rotating costs nothing and keeps the
    # credential from outliving the processes that hold it.
    token = secrets.token_urlsafe(token_policy.TOKEN_BYTES)
    worker_id = workers.replace_token(WORKER_NAME, token_policy.hash_token(token),
                                      created_by=getattr(actor, "username", None))
    started, notes = fleet.start(allowed, api_url=api_url, token=token)

    _log(audit, actor, "start", "ok", requested=count, allowed=allowed, started=started,
         worker_id=worker_id, reason=note or None, recommended=measured["recommended"],
         above_recommended=above_advice)
    return {"requested": int(count), "allowed": allowed, "started": started,
            "running": len(fleet.running()), "note": note, "messages": notes,
            "recommended": measured["recommended"], "above_recommended": above_advice}


def stop(actor, *, fleet, audit=None):
    """Stop every OCR reader running on this machine."""
    require(actor, Action.OCR_WORKER_MANAGE)
    stopped = fleet.stop_all()
    _log(audit, actor, "stop", "ok", stopped=stopped)
    return {"stopped": stopped, "running": len(fleet.running())}


def _log(audit, actor, operation, outcome, **detail):
    """Audit the outcome. **The token is never a field here** -- same rule as login codes,
    2FA passwords and `api_hash`: record that a credential was issued, never what it was."""
    if audit is None:
        return
    audit.record(actor, Action.OCR_WORKER_MANAGE, outcome=outcome,
                 target_platform="ocr", target_key=WORKER_NAME,
                 detail={"operation": f"local_{operation}", **detail})
