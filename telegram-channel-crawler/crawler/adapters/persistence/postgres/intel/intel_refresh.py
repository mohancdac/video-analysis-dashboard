"""Rebuilding the searchable index from what the crawl has collected.

A projection somebody has to remember to rebuild is one that stops happening, so a worker
does it as it goes. `pg_try_advisory_lock` means only one of several workers pays for it and
the others carry on crawling.
"""

import time

import config
from crawler.adapters.persistence.postgres.intel.intel_projection import IntelProjection


#: When this worker last refreshed the index. Process-local: the advisory lock below is what
#: actually coordinates between workers, so this only saves a lock attempt per loop.
_last_intel_refresh = 0.0


#: A fixed key for `pg_try_advisory_lock`. Any constant works as long as nothing else in this
#: database uses it; it is written in hex so it is recognisable in `pg_locks`.
_INTEL_LOCK_KEY = 0x1E7E1


def refresh_intel_index(conn, run, *, now=None, interval=None):
    """Rebuild the searchable index from what has been collected since last time.

    **The index is a projection, and nothing was rebuilding it.** `project_run` raised
    `no such run schema: 'default'` after the single-dataset move — the run name is not the
    schema name — so it had not run since the merge. Reverse Lookup answered from a three-day
    old snapshot missing 33% of domains, 25% of URLs and 42% of channels, and every absence
    looked exactly like an honest miss.

    Run from the worker because a worker is the thing that changes the data, so the index
    heals itself with no operator step. That is the property that failed: a rebuild somebody
    has to remember is a rebuild that stops happening.

    **One worker at a time.** `pg_try_advisory_lock` returns rather than waits, so the other
    two carry on crawling instead of queueing behind a 15-second projection. Failure is
    logged and swallowed: the index being stale is bad, a crawl stopping because the index
    could not be rebuilt is worse.
    """
    interval = config.INTEL_REFRESH_SECONDS if interval is None else interval
    if not interval:
        return None
    global _last_intel_refresh
    now = time.time() if now is None else now
    if now - _last_intel_refresh < interval:
        return None
    _last_intel_refresh = now

    try:
        with conn.cursor() as cur:
            cur.execute("SELECT pg_try_advisory_lock(%s)", (_INTEL_LOCK_KEY,))
            if not cur.fetchone()[0]:
                return None
        try:
            started = time.time()
            counts = IntelProjection(conn).project_run(run)
            conn.commit()
            print(f"[intel] refreshed in {time.time() - started:.1f}s: "
                  f"{counts['selectors']} selectors, {counts['observations']} observations")
            return counts
        finally:
            with conn.cursor() as cur:
                cur.execute("SELECT pg_advisory_unlock(%s)", (_INTEL_LOCK_KEY,))
            conn.commit()
    except Exception as exc:  # noqa: BLE001 - see the docstring
        print(f"[intel] refresh failed, continuing: {exc}")
        try:
            conn.rollback()
        except Exception:  # noqa: BLE001
            pass
        return None
