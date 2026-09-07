"""When an OCR task may be handed out, reclaimed, retried or given up on.

Pure, so the decisions that make a distributed queue behave — lease length, retry limit, what
counts as abandoned — can be argued about and tested without a database or a desktop.

**Leases, not assignments.** A desktop is a machine someone might close the lid of. Handing a
task out permanently means one sleeping laptop silently strands work forever; a lease means
the task simply becomes claimable again once it expires. That is why nothing here has a
"release" that a worker is *obliged* to call — a worker that vanishes mid-task is the normal
case, and correctness cannot depend on its cooperation.

**The lease is longer than the work.** OCR of one image is a second or two, so a batch of
twenty is well under a minute. Ten minutes of lease is deliberately generous: a lease shorter
than the work means two desktops OCR the same image and the second overwrites the first, which
wastes effort but is otherwise harmless — whereas a lease that is too long only delays a retry.
Given the asymmetry, err long.

**Retries are bounded and the reason is kept.** An image that crashes an OCR engine will crash
it on every desktop, so retrying forever would let one bad blob consume the pool. Three
attempts, then FAILED with the last error recorded — an unreadable image is a finding about the
image, not a queue that needs draining.
"""

from dataclasses import dataclass
from datetime import timedelta

PENDING = "PENDING"
LEASED = "LEASED"
DONE = "DONE"
SKIPPED = "SKIPPED"
FAILED = "FAILED"

#: States a claim will consider. SKIPPED and FAILED are terminal by design — re-examining them
#: needs a deliberate requeue, not a worker happening to ask again.
CLAIMABLE_STATES = (PENDING, LEASED)
TERMINAL_STATES = (DONE, SKIPPED, FAILED)

#: How long a desktop holds a task before it becomes claimable again. See the docstring on why
#: this errs long.
LEASE_SECONDS = 10 * 60

#: Most tasks one claim may take. Bounds the response size and, more importantly, bounds how
#: much work a single desktop can strand by going away right after claiming.
MAX_BATCH = 50
DEFAULT_BATCH = 20

#: After this many attempts a blob is FAILED rather than handed out again.
MAX_ATTEMPTS = 3

#: Text longer than this from a single image is not text — it is an OCR engine hallucinating
#: on noise. Truncated rather than rejected: the beginning is usually still the real content.
MAX_OCR_CHARS = 20_000

#: A worker name has to be readable in an audit trail and safe in a log line.
_NAME_MAX = 64


class OcrQueueError(ValueError):
    """A submission or claim that cannot be accepted, with a message worth showing."""


@dataclass(frozen=True)
class Lease:
    """A claim's terms: who holds it and until when."""

    worker: str
    until: object
    batch: int


def clamp_batch(requested, *, default=DEFAULT_BATCH, maximum=MAX_BATCH):
    """A sane batch size from whatever a worker asked for.

    Clamped rather than rejected, following `crawl_limits`: a desktop asking for 10,000 tasks
    is misconfigured, not hostile, and should get useful work rather than an error.
    """
    try:
        value = int(requested)
    except (TypeError, ValueError):
        return default
    if value < 1:
        return default
    return min(value, maximum)


def lease_until(now, *, seconds=LEASE_SECONDS):
    return now + timedelta(seconds=seconds)


def is_lease_expired(leased_until, now):
    """Whether a held task is back up for grabs. A row with no lease is never held."""
    return leased_until is None or now >= leased_until


def may_claim(row, now):
    """Whether a queue row can be handed to a worker asking right now."""
    if row is None:
        return False
    state = row.get("ocr_state")
    if state not in CLAIMABLE_STATES:
        return False
    if (row.get("attempts") or 0) >= MAX_ATTEMPTS:
        return False
    if state == LEASED and not is_lease_expired(row.get("leased_until"), now):
        return False
    return True


def next_state_after_failure(attempts, *, maximum=MAX_ATTEMPTS):
    """Where a task goes after a worker reports it could not read it.

    Back to PENDING while attempts remain — a failure can be a half-downloaded blob or a
    desktop with a broken engine, and another machine may well succeed. FAILED once the budget
    is gone, because an image that defeats three desktops is an image, not a queue problem.
    """
    return FAILED if (attempts or 0) >= maximum else PENDING


def clean_ocr_text(text, *, limit=MAX_OCR_CHARS):
    """Normalise submitted OCR text for storage.

    Strips trailing whitespace per line, collapses the runs of blank lines OCR engines emit
    for image margins, and truncates absurd output. Returns "" for nothing usable, which is a
    legitimate result: an image with no text in it is a finding, not a failure.
    """
    if not text or not isinstance(text, str):
        return ""
    lines = [line.rstrip() for line in text.replace("\r\n", "\n").split("\n")]
    cleaned, blanks = [], 0
    for line in lines:
        if line:
            blanks = 0
            cleaned.append(line)
        else:
            blanks += 1
            if blanks <= 1:          # keep paragraph breaks, drop the margin padding
                cleaned.append("")
    result = "\n".join(cleaned).strip()
    return result[:limit] if len(result) > limit else result


def validate_worker_name(name):
    """A worker name fit for an audit trail, or raise.

    Restricted to characters that cannot break a log line or be mistaken for another worker:
    no spaces, no control characters, no unicode look-alikes.
    """
    value = (name or "").strip()
    if not value:
        raise OcrQueueError("A worker needs a name.")
    if len(value) > _NAME_MAX:
        raise OcrQueueError(f"Worker names are at most {_NAME_MAX} characters.")
    if not all(c.isalnum() or c in "-_." for c in value):
        raise OcrQueueError(
            "Worker names may use letters, digits, hyphen, underscore and dot only.")
    return value


def summarise(counts):
    """A one-line queue status from a state->count mapping, for the Control Center."""
    pending = counts.get(PENDING, 0)
    leased = counts.get(LEASED, 0)
    done = counts.get(DONE, 0)
    failed = counts.get(FAILED, 0)
    skipped = counts.get(SKIPPED, 0)
    total = pending + leased + done + failed + skipped
    return {"pending": pending, "leased": leased, "done": done, "failed": failed,
            "skipped": skipped, "total": total,
            "outstanding": pending + leased}
