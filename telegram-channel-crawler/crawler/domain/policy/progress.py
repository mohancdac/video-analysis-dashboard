"""How far a queued task has got, and what may honestly be said about it.

The queue could say a task was PENDING, CLAIMED, DONE or FAILED, and nothing between. For the
crawl that is enough — nobody watches it. For an analyst who has just spent an account's budget
on one channel and is waiting on the page, four states covering a read that can last twenty
minutes is the difference between "it is working" and "it is broken", and the page had no way
to tell them apart. The answer lived in the worker's stdout, which an analyst cannot see.

So a task now records where it is, and this module owns what that means.

**Three claims this refuses to make, each of which the obvious implementation makes by
accident:**

- **A bar with no denominator.** `fraction` is None whenever the total is unknown, and a
  resolve genuinely has no total. A bar that fills to an invented 100% and then sits there is
  worse than no bar, because it says the work finished.
- **Claimed is not running.** A worker sets a task CLAIMED before it does anything, and a
  process that dies between the two leaves a row that looks busy forever. `CLAIMED` with no
  progress written is reported as `claimed` — accepted, not yet started.
- **Silence is not progress.** Past `STALE_AFTER_SECONDS` with no update, `is_stalled` is
  true and the page says how long it has been quiet instead of continuing to show the last
  count as though it were current. `release_abandoned_claims` will eventually recover the
  task; until it does, the honest report is that nobody has heard anything.

Pure and stdlib-only: the stage vocabulary is a rule, and the worker, the repository and the
page all have to agree on it. Reading `now` as an argument keeps staleness testable without
sleeping.
"""

from dataclasses import dataclass
from datetime import datetime, timezone

from crawler.domain.policy import clock

# ------------------------------------------------------------------------------- stages
QUEUED = "queued"
CLAIMED = "claimed"
RESOLVING = "resolving"
JOINING = "joining"
FETCHING = "fetching"
SCORING = "scoring"
DONE = "done"
FAILED = "failed"
BLOCKED = "blocked"

#: In the order work passes through them. `index` uses this, so a stage added in the middle
#: moves the ones after it — which is correct, since it is a real extra step.
STAGES = (QUEUED, CLAIMED, RESOLVING, JOINING, FETCHING, SCORING, DONE)

#: Stages that mean nothing further will happen without somebody acting.
FINISHED = frozenset({DONE, FAILED, BLOCKED})

STAGE_LABEL = {
    QUEUED: "Waiting for a worker",
    CLAIMED: "Picked up, starting",
    RESOLVING: "Asking Telegram who this is",
    JOINING: "Joining the channel",
    FETCHING: "Reading messages",
    SCORING: "Scoring what was read",
    DONE: "Finished",
    FAILED: "Failed",
    BLOCKED: "Blocked",
}

#: How a task's own status maps to a stage when the worker has written no progress of its own.
#: Every path through the queue produces one of these, including the rows queued before
#: progress existed, so a task is never left without a reading.
STATUS_STAGE = {
    "PENDING": QUEUED,
    "CLAIMED": CLAIMED,
    "DONE": DONE,
    "FAILED": FAILED,
    "BLOCKED": BLOCKED,
}

#: No word from a running task for this long and the page stops presenting its last count as
#: current. Chosen against the work rather than as a round number: one `iter_messages` batch is
#: 100 messages, and the slowest observed batch on a media-heavy channel — where each message
#: is also a download — is well inside two minutes.
STALE_AFTER_SECONDS = 180

#: How often a long read should write where it is. Every message would be one UPDATE per row
#: stored: 3,000 writes to say what 120 would say as well.
REPORT_EVERY_MESSAGES = 25


@dataclass(frozen=True)
class Progress:
    """Where one task is, as far as anybody can honestly tell."""

    stage: str = QUEUED
    done: int = None
    total: int = None
    note: str = ""
    at: datetime = None
    age_seconds: float = None

    # ------------------------------------------------------------------------- readings
    @property
    def is_finished(self):
        return self.stage in FINISHED

    @property
    def fraction(self):
        """How far through, 0.0–1.0, or **None when that cannot be known**.

        None is the common case and is not a failure: a resolve is one API call with no
        denominator, and a fetch bounded by a date rather than a count does not know how many
        messages it will read until it stops. The caller shows a count instead of a bar.

        A finished task reads 1.0 whatever it counted, because it is finished.
        """
        if self.stage == DONE:
            return 1.0
        if self.done is None or not self.total:
            return None
        return max(0.0, min(1.0, self.done / self.total))

    @property
    def index(self):
        """This stage's position in `STAGES`, or None for a stage outside the happy path."""
        return STAGES.index(self.stage) if self.stage in STAGES else None

    def describe(self):
        """One line for a person waiting on it."""
        label = STAGE_LABEL.get(self.stage, self.stage)
        if self.done is not None and self.total:
            label = f"{label} — {self.done:,} of {self.total:,}"
        elif self.done is not None:
            label = f"{label} — {self.done:,} so far"
        return f"{label}. {self.note}".strip() if self.note else label


def of(row, *, now=None):
    """The `Progress` a `crawl_tasks` row reports.

    Takes the row rather than the JSON blob because the two together are the answer: the stage
    a worker wrote is more specific than the status, and the status is what says the task ended.
    A worker that dies mid-fetch leaves `stage="fetching"` behind on a row another worker has
    since failed, and reporting that as still reading would be a lie the page could not detect.
    So **a finished status always wins over a stored stage.**
    """
    row = row or {}
    status = (row.get("status") or "").upper()
    stored = row.get("progress") if isinstance(row.get("progress"), dict) else {}

    stage = STATUS_STAGE.get(status, QUEUED)
    if stage not in FINISHED and stored.get("stage") in STAGE_LABEL:
        stage = stored["stage"]

    at = _as_datetime(row.get("progress_at") or stored.get("at"))
    note = stored.get("note") or ""
    if stage == FAILED and not note:
        # The reason a task failed is already recorded, on its own column and truncated
        # centrally. Repeating it into the progress blob would give one fact two homes.
        note = row.get("last_error") or ""

    return Progress(
        stage=stage,
        done=_as_int(stored.get("done")),
        total=_as_int(stored.get("total")),
        note=note,
        at=at,
        age_seconds=_age(at, now),
    )


def is_stalled(progress, *, now=None, after_seconds=STALE_AFTER_SECONDS):
    """Whether a running task has gone quiet for long enough to say so.

    A finished task is never stalled, and neither is one still waiting for a worker: a task
    sitting PENDING behind three thousand others is queued, which is ordinary, not stuck.
    """
    if progress is None or progress.is_finished or progress.stage == QUEUED:
        return False
    age = progress.age_seconds if progress.at is not None else _age(None, now)
    return age is None or age > after_seconds


def report(stage, *, done=None, total=None, note="", now=None):
    """The blob a worker stores. Kept here so its shape has one definition.

    `now` is an argument for the same reason it is everywhere else in `policy/`: a test that
    has to sleep to check a timestamp is a test nobody runs.
    """
    moment = now or datetime.now(timezone.utc)
    payload = {"stage": stage if stage in STAGE_LABEL else QUEUED,
               "at": moment.isoformat(timespec="seconds")}
    if done is not None:
        payload["done"] = int(done)
    if total is not None:
        payload["total"] = int(total)
    if note:
        payload["note"] = str(note)[:200]
    return payload


def should_report(count, *, every=REPORT_EVERY_MESSAGES):
    """Whether a fetch that has read `count` messages should write where it is.

    The first message reports immediately. Waiting for the twenty-fifth would leave the page
    on "picked up, starting" through the slowest part of a fetch — the first batch, which pays
    for the connection — and that is exactly the stretch somebody is watching.
    """
    return count == 1 or count % max(1, every) == 0


# ------------------------------------------------------------------------------ internals
def _as_int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _as_datetime(value):
    """A timestamp from Postgres or from the stored JSON, as an aware datetime, or None.

    Both shapes arrive, and they do not share a convention: `progress_at` is a
    `timestamp without time zone` written by Postgres `NOW()`, which renders in the server's
    zone (IST here), while `at` inside the blob is an ISO string a worker wrote in UTC. This
    function is handed either, sometimes in the same expression — see `of`, which prefers the
    column and falls back to the blob.

    `clock.as_utc` is the single rule: naive means server-local, aware is converted. Reading the
    column as UTC put every age 5h30m out, which is what made a task running for two and a half
    hours report as "running for 0 s".
    """
    if value in (None, ""):
        return None
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        except ValueError:
            return None
    if not isinstance(value, datetime):
        return None
    # `clock.as_utc`, not `replace(tzinfo=utc)`. Relabelling a naive value as UTC is what hid
    # the staleness: `progress_at` from Postgres `NOW()` is IST, relabelling it moved it 5h30m
    # into the future, and `age_seconds` clamps a negative age to zero — so a task whose last
    # report was two and a half hours old read as having reported this instant, and
    # `is_stalled` could never fire on the one signal it exists to raise.
    return clock.as_utc(value)


def _age(at, now):
    """Seconds since `at`, or None when there is no timestamp to measure from."""
    return clock.age_seconds(at, now or datetime.now(timezone.utc))


__all__ = [
    "BLOCKED",
    "CLAIMED",
    "DONE",
    "FAILED",
    "FETCHING",
    "FINISHED",
    "JOINING",
    "Progress",
    "QUEUED",
    "REPORT_EVERY_MESSAGES",
    "RESOLVING",
    "SCORING",
    "STAGES",
    "STAGE_LABEL",
    "STALE_AFTER_SECONDS",
    "STATUS_STAGE",
    "is_stalled",
    "of",
    "report",
    "should_report",
]
