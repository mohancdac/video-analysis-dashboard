"""Which website checks are too old to print, and what "working" means.

The rule only. The caller gathers the rows, runs the probes and stores them —
`adapters/link_check.py` does the HTTP and `routes/reports.py` wires it to a report.
"""

from datetime import timedelta

#: A check older than this is re-run before a report is issued. A report is a dated document
#: that leaves the building, so "checked this morning" is a claim it can make and "checked in
#: June" is one it should not make quietly.
STALE_AFTER_HOURS = 24

#: How old a check may be and still be printed on a report without being re-run.
#:
#: An hour, not `STALE_AFTER_HOURS`: a document issued today should say what was true today,
#: and a verdict taken twenty-three hours ago is yesterday's answer wearing today's date. The
#: window is not zero because a report regenerated twice in a morning -- which happens, and
#: happens most on the channels under active work -- should not probe the same hosts twice.
REPORT_MAX_AGE_HOURS = 1

#: How many hosts one report will probe. Bounds the wait: a probe is up to 13s of timeouts and
#: `link_check` runs 12 at a time, so 40 is about four batches. The 99th-percentile channel
#: carries 311 domains and probing all of them would hold an HTTP request for minutes.
PROBE_LIMIT = 40

LIVE = "live"
BLOCKED = "blocked"
DEAD = "dead"
UNKNOWN = "unknown"

#: Verdicts that mean the host answered. `blocked` is 401/403/429/451 — the site refusing
#: *us*, which is a site that is up. Folding it into "dead" would report a live betting portal
#: as gone because it declined one request from this machine.
RESPONDING = (LIVE, BLOCKED)


def is_stale(row, *, now, max_age_hours=STALE_AFTER_HOURS):
    """True when this check is old enough to be worth running again.

    A missing row and a missing `checked_at` are both stale: never checked is not fresh.
    """
    if not row:
        return True
    when = row.get("checked_at")
    if when is None:
        return True
    try:
        return (now - when) > timedelta(hours=max_age_hours)
    except TypeError:
        # A string timestamp from a serialised row. Unknown age is not proof of freshness.
        return True


def due_for_probe(websites, probes, *, now, limit=PROBE_LIMIT,
                  max_age_hours=STALE_AFTER_HOURS):
    """The hosts to check before this report goes out, most-mentioned first.

    `websites` are dicts carrying `value`, `mentions` and `mainstream`; `probes` is
    `{target: row}` of what is already stored.

    **Mainstream platforms are never probed.** Every channel links to youtube and instagram,
    they are up, and spending the budget on them is what would push the operator's own hosts
    past `limit` — the ones the report exists to describe.

    Ordered by mentions so that when the cap does bite, what gets checked is what the channel
    pushed hardest, not whatever sorted first alphabetically.
    """
    due = [w for w in (websites or [])
           if w.get("value")
           and not w.get("mainstream")
           and is_stale(probes.get(w["value"]), now=now, max_age_hours=max_age_hours)]
    due.sort(key=lambda w: (-(w.get("mentions") or 0), w["value"]))
    return [w["value"] for w in due[:max(0, int(limit))]]


def times(row):
    """`(checked_at, last_live_at, last_dead_at)` for one stored check, as they are.

    Kept together because the three are read as one answer -- "what does it say now, when did
    it last work, when did it last not" -- and a reader given only the first cannot tell a
    site that has always been dead from one that died last week.
    """
    row = row or {}
    return row.get("checked_at"), row.get("last_live_at"), row.get("last_dead_at")


__all__ = ["BLOCKED", "DEAD", "LIVE", "PROBE_LIMIT", "REPORT_MAX_AGE_HOURS", "RESPONDING",
           "STALE_AFTER_HOURS", "UNKNOWN", "due_for_probe", "is_stale", "times"]
