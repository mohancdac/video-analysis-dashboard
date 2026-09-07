"""Changing the crawl knobs.

Admin-only, and audited, because the effect is process-wide rather than per-analyst: one
person raising `MESSAGES_PER_CHANNEL` or `RESOLVES_PER_HOUR` changes what every worker
started afterwards does, on shared accounts that get banned for going too fast. Without an
audit entry there is no way to answer "who widened this and when" after an account is
limited.
"""

from crawler.domain.policy.crawl_limits import validate_overrides
from crawler.domain.policy.permissions import Action, require


def save_crawl_tuning(actor, values, *, store, audit=None):
    """Validate and persist crawl overrides. Returns (cleaned, problems).

    `problems` are advisory: out-of-range numbers are clamped and saved rather than
    rejected, so the caller shows them as warnings alongside a success. An empty `cleaned`
    with problems present means nothing was recognised and nothing was written.

    **Merged into what is already saved**, so a caller sending one setting changes one
    setting. Every value is still read at worker startup, so this affects newly started
    workers and not the ones already running.
    """
    require(actor, Action.CONFIG_TUNE)

    cleaned, problems = validate_overrides(values)
    if not cleaned:
        return cleaned, problems or ["No recognised settings to save."]

    previous = store.load()
    # Merged, not replaced. `store.save` overwrites the file wholesale, so saving one setting
    # used to drop every other override on the floor. The Control Center happens to send all
    # of them every time and so never noticed; a sister project calling this endpoint with a
    # single key would have silently reset the crawl.
    store.save({**previous, **cleaned})

    if audit is not None:
        # Both sides recorded: "who set RESOLVES_PER_HOUR to 200" is only answerable if the
        # value it replaced is there too.
        changed = {k: {"from": previous.get(k), "to": v}
                   for k, v in cleaned.items() if previous.get(k) != v}
        audit.record(actor, Action.CONFIG_TUNE, outcome="ok",
                     detail={"changed": changed, "problems": problems})

    return cleaned, problems
