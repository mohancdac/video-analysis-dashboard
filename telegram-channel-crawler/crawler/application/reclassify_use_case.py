"""Re-scoring every channel in a run from already-stored evidence.

No Telegram API calls — it re-reads stored messages, domains and media counts and re-runs
the classifier. Cheap in that sense, and consequential in another: it **overwrites**
`risk_score`, `classifier_result` and `classifier_reasons` for every channel in the run, and
those are what the dashboard's risk tiers and the analyst's triage order are built from. A
run of this after a classifier change moved 74 channels between tiers. There is no undo and
no record of the previous scores, so it is admin-only and audited with the resulting tier
counts.

**The work is injected.** `channel_reclassifier.reclassify_run` does it: loads channels,
message evidence and domains, calls `extractors.analyze_channel`, writes the result back. It
stays in the adapter layer because it opens its own connection, and a use case does no I/O of
its own. This wrapper adds the guard and the audit entry without duplicating the query logic.
"""

from crawler.domain.policy.permissions import Action, require


def reclassify_run(actor, run, *, reclassifier, audit=None):
    """Re-score every channel in `run`. Returns (channels_updated, tier_counts).

    `reclassifier` is a callable taking the run name — `channel_reclassifier.reclassify_run`
    in the app, a fake in tests.
    """
    require(actor, Action.RUN_RECLASSIFY)
    updated, tiers = reclassifier(run)
    if audit is not None:
        audit.record(actor, Action.RUN_RECLASSIFY, outcome="ok", run=run,
                     detail={"channels_updated": updated, "tiers": dict(tiers or {})})
    return updated, tiers
