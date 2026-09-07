"""How often one caller may spend the crawl's resolve budget, and may try to sign in.

`CHANNEL_RECHECK_STATUS` is the only granted action that costs an API call. The crawl's own
budget is per *crawler account* and has no per-caller accounting, so a sister project polling
this would take throughput from the analysts with nothing anywhere to say why.
"""

from dataclasses import dataclass

#: Status rechecks one service may request per window. Deliberately well under the ~110/hour
#: whole-crawl resolve budget: a liveness answer is worth having, and worth nobody's crawl.
RECHECKS_PER_HOUR = 20

WINDOW_SECONDS = 3600

#: Sign-in attempts one source may make per window. `credentials.verify_password` stretches
#: with scrypt at ~32ms a go, so an unpaced login endpoint is CPU anybody can spend without
#: holding a credential at all.
#:
#: This is the *other* half of the lockout in `authenticate`, not a duplicate of it. That one
#: escalates per account and stops guessing at one person's password; this one is per source
#: and stops the same guess being sprayed across a hundred usernames, which the per-account
#: counter never sees.
LOGINS_PER_WINDOW = 10

#: Five minutes. Short enough that an analyst who fat-fingered their password and waited is
#: not locked out of their own console for an hour.
LOGIN_WINDOW_SECONDS = 300


@dataclass(frozen=True)
class Decision:
    """Whether a call is allowed, and when the caller may try again."""

    allowed: bool
    remaining: int
    retry_after_seconds: int = 0


def check(used, window_started_at, now, *, cap=RECHECKS_PER_HOUR, window=WINDOW_SECONDS):
    """Whether one more call fits. A fixed window, reset once `window` has elapsed.

    Fixed rather than sliding on purpose: a sliding window needs every timestamp kept per
    caller, and the thing being protected is a budget measured in tens per hour, where the
    burst a fixed window permits at a boundary is cheaper than the bookkeeping.
    """
    elapsed = (now - window_started_at).total_seconds() if window_started_at else window
    if elapsed >= window:
        return Decision(allowed=True, remaining=cap - 1)
    if used < cap:
        return Decision(allowed=True, remaining=cap - used - 1)
    return Decision(allowed=False, remaining=0,
                    retry_after_seconds=max(1, int(window - elapsed)))
