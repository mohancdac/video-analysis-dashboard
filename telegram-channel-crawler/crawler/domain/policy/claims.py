"""When a claimed task should be considered abandoned.

A worker claims a task by setting it CLAIMED and then executes it. Nothing released the claim
if the worker never came back — killed, crashed, machine rebooted, `systemctl stop` on the
wrong unit — so the row stayed CLAIMED indefinitely.

Two consequences, and the quiet one is the serious one:

* The Control Center read the CLAIMED count as work in flight and reported "CRAWL IN PROGRESS"
  with no worker anywhere. Misleading, but visible.
* **The channel became permanently unfetchable.** `open_fetch_task` refuses to queue a channel
  that already has an open task — correctly, since that is what stops duplicate fetches — so a
  task stuck CLAIMED blocks its own replacement forever. Six channels were in that state, the
  oldest for eight days, and nothing in the console said so.

The fix is the one `media.objects` already uses for OCR blobs: a lease. A claim older than
`LEASE_SECONDS` is assumed abandoned and returned to PENDING, so it is picked up again rather
than stranding the channel. The OCR queue stores an explicit `leased_until`; here the same
question is answered from `started_at`, which the table already records.

**Generous on purpose.** A `FETCH_HISTORY` over a large channel with media downloads and a
flood wait in the middle can legitimately run for a long time, and requeueing live work would
have two accounts fetching one channel and spending scarce budget twice. Waiting hours to
recover an abandoned task costs nothing; reclaiming a running one costs API calls that are the
system's binding constraint.
"""

#: A claim older than this is treated as abandoned. Six hours: comfortably longer than any
#: legitimate task, including one that hit a multi-hour flood wait mid-fetch, and short enough
#: that a crashed worker's channels come back the same day.
LEASE_SECONDS = 6 * 60 * 60


def is_abandoned(started_at, now, lease_seconds=LEASE_SECONDS):
    """Whether a claim begun at `started_at` should be released.

    A claim with no `started_at` is abandoned by definition — it cannot be aged, and a row
    that reached CLAIMED without recording when is already inconsistent. Fail toward
    recovering the work: leaving it costs a channel permanently, releasing it costs at worst
    one duplicated fetch.
    """
    if started_at is None:
        return True
    return (now - started_at).total_seconds() >= lease_seconds


def crawl_is_running(worker_running, claimed_tasks=0):
    """Whether to report a crawl as in progress.

    **A running worker process, not a count of CLAIMED rows.** The two were combined with
    `or`, which meant one stale claim reported an active crawl indefinitely — the banner said
    "CRAWL IN PROGRESS — 6 task(s) executing" for eight days with nothing running.

    `claimed_tasks` is still accepted so a caller can describe what those rows are without
    letting them decide the question.
    """
    return bool(worker_running)


__all__ = ["LEASE_SECONDS", "crawl_is_running", "is_abandoned"]
