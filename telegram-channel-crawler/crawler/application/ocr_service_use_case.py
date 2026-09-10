"""What an OCR desktop is allowed to do, and what happens when it does.

The pull side of the pipeline. A desktop authenticates, claims a batch, fetches the bytes for
each blob, runs whatever engine it has, and reports back. Everything it can do is here, so the
HTTP layer is transport and nothing else — which matters because the transport is the part
exposed to machines rather than to people.

**Workers are authenticated, not authorised.** There is no `Action` for "claim OCR work",
because a desktop is not an analyst: it has exactly one capability, it is issued a token by an
admin, and the token being valid *is* the permission. Modelling it as a role in the analyst
permission table would put a machine credential in the same space as a person's, which is
precisely the confusion that ends with a service account holding ANALYST_MANAGE.

**Results are typed and plural from the start.** A submission carries a list of findings
(`{"kind": "ocr_text", ...}`), not a bare string, so adding QR decoding later is a new `kind`
rather than a schema change and an API version. Only `ocr_text` is understood today; unknown
kinds are ignored rather than refused, so a desktop running a newer client against an older
server degrades instead of failing.
"""

import secrets

from crawler.domain.policy import ocr_queue as policy
from crawler.domain.policy import sessions as token_policy
from crawler.domain.policy.permissions import Action, require

#: Findings this server understands. Anything else is accepted and dropped — see the module
#: docstring on why that is deliberate rather than sloppy.
KNOWN_FINDING_KINDS = ("ocr_text",)


class OcrAuthFailed(Exception):
    """A worker token was absent, unknown, or belongs to a deactivated machine."""


def issue_worker_token(actor, name, *, workers, audit=None):
    """Register an OCR desktop and return (worker_id, token). Admin only.

    The plaintext token is returned exactly once, like an analyst's temporary password, and is
    never recoverable — only its SHA-256 is stored. Hashed fast rather than stretched for the
    same reason as a session token: this is 256 bits of `secrets` output, so there is nothing
    to guess and scrypt would only add latency to every claim.

    **The token is never in the audit entry.** Same rule as login codes and api_hash: the log
    records that a credential was issued and to which machine, not what it was.
    """
    require(actor, Action.OCR_WORKER_MANAGE)
    clean = policy.validate_worker_name(name)
    if workers.exists(clean):
        raise policy.OcrQueueError(f"A worker named '{clean}' already exists.")

    token = secrets.token_urlsafe(token_policy.TOKEN_BYTES)
    worker_id = workers.create(clean, token_policy.hash_token(token),
                               created_by=getattr(actor, "username", None))
    if audit is not None:
        audit.record(actor, Action.OCR_WORKER_MANAGE, outcome="ok",
                     target_platform="ocr", target_key=clean,
                     detail={"operation": "issue_token", "worker_id": worker_id,
                             "worker": clean})
    return worker_id, token


def set_worker_active(actor, worker_id, is_active, *, workers, audit=None):
    """Switch an OCR desktop on or off. Admin only.

    Deactivating is how a decommissioned or compromised machine is cut off: its token stops
    authenticating immediately, on its very next claim, because `authenticate_worker` re-reads
    `is_active` every time rather than trusting anything cached.
    """
    require(actor, Action.OCR_WORKER_MANAGE)
    changed = workers.set_active(worker_id, bool(is_active))
    if audit is not None:
        audit.record(actor, Action.OCR_WORKER_MANAGE, outcome="ok" if changed else "error",
                     target_platform="ocr", target_key=str(worker_id),
                     detail={"operation": "activate" if is_active else "deactivate",
                             "worker_id": worker_id, "changed": changed})
    return changed


def list_workers(actor, *, workers):
    """The desktop roster. Admin only — it names machines and their addresses."""
    require(actor, Action.OCR_WORKER_MANAGE)
    return workers.list_all()


def requeue_failed(actor, *, queue, audit=None, limit=None):
    """Give FAILED blobs another attempt budget. Admin only.

    Manual by design: a blob reaches FAILED after defeating three desktops, so the useful
    sequence is to fix the engine and *then* ask for a retry — not to have the queue keep
    trying on its own and hide the fact that something is wrong.
    """
    require(actor, Action.OCR_WORKER_MANAGE)
    count = queue.requeue_failed(limit=limit)
    if audit is not None:
        audit.record(actor, Action.OCR_WORKER_MANAGE, outcome="ok",
                     target_platform="ocr",
                     detail={"operation": "requeue_failed", "requeued": count})
    return count


def authenticate_worker(token, *, workers):
    """The worker presenting this token, or raise OcrAuthFailed.

    Deliberately gives the same error for unknown and deactivated: a machine probing tokens
    should not learn that one of its guesses named a real worker.
    """
    if not token_policy.looks_like_token(token):
        raise OcrAuthFailed("A worker token is required.")
    record = workers.by_token_hash(token_policy.hash_token(token))
    if record is None or not record.get("is_active"):
        raise OcrAuthFailed("Unknown or deactivated worker.")
    return record


def claim_batch(worker, requested, *, queue, workers, now, ip_address=None):
    """Lease a batch of blobs to `worker`. Returns the task list.

    An empty list is a normal answer, not an error — it means the queue is drained, and a
    desktop polling an empty queue is the steady state rather than a problem.
    """
    batch = policy.clamp_batch(requested)
    tasks = queue.claim(worker["name"], batch, now, policy.lease_until(now))
    workers.touch(worker["worker_id"], now, ip_address=ip_address, claimed=len(tasks))
    return [
        {"sha256": t["sha256"], "size_bytes": t["size_bytes"],
         "format": t["format"], "mime": t["mime"], "attempt": t["attempts"]}
        for t in tasks
    ]


def submit_result(worker, sha256, findings, *, queue, workers, now, engine=None):
    """Record what a desktop read from a blob. Returns (accepted, detail).

    `accepted` is False when the lease had already lapsed and another machine holds the row.
    That is reported rather than forced, because letting a slow desktop's result overwrite a
    fresher one would make the stored answer depend on network timing.
    """
    text = _text_from(findings)
    stored = policy.clean_ocr_text(text)
    ok = queue.complete(sha256, worker["name"], stored, engine or worker["name"], now)
    if ok:
        workers.touch(worker["worker_id"], now, completed=1)
        return True, {"chars": len(stored)}
    return False, {"reason": "the lease had lapsed and this blob is no longer yours"}


def report_failure(worker, sha256, error, *, queue, workers, now):
    """Record that a desktop could not read a blob.

    Returns it to the queue while attempts remain, since a failure can be a half-downloaded
    blob or one machine with a broken engine. Once the budget is gone it is FAILED — an image
    that defeats three desktops is a fact about the image.
    """
    current = queue.get(sha256)
    attempts = (current or {}).get("attempts") or 0
    next_state = policy.next_state_after_failure(attempts)
    ok = queue.fail(sha256, worker["name"], error, next_state, now)
    workers.touch(worker["worker_id"], now)
    return ok, next_state


def queue_status(*, queue):
    """Counts by state, for the API's status endpoint and the Control Center."""
    return policy.summarise(queue.counts())


def _text_from(findings):
    """The OCR text out of a findings list, tolerating the shapes a client might send.

    Accepts a bare string too. A desktop sending `{"text": "..."}` or just `"..."` is a client
    written against an older idea of this API, and refusing it would lose a result that was
    genuinely produced — the work is already done by the time it arrives.
    """
    if isinstance(findings, str):
        return findings
    if isinstance(findings, dict):
        findings = [findings]
    if not isinstance(findings, (list, tuple)):
        return ""

    parts = []
    for item in findings:
        if isinstance(item, str):
            parts.append(item)
        elif isinstance(item, dict):
            kind = (item.get("kind") or "ocr_text").strip().lower()
            if kind in KNOWN_FINDING_KINDS:
                value = item.get("text") or item.get("value") or ""
                if isinstance(value, str):
                    parts.append(value)
            # Unknown kinds — a client that already speaks QR, say — are dropped rather than
            # refused, so a newer desktop against an older server still delivers its text.
    return "\n".join(p for p in parts if p)
