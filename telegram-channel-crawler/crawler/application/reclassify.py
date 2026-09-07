"""Re-scoring every channel in a run from already-stored evidence.

No Telegram API calls — it re-reads stored messages, domains and media counts and re-runs
the classifier. Cheap in that sense, and consequential in another: it **overwrites**
`risk_score`, `classifier_result` and `classifier_reasons` for every channel in the run, and
those are what the dashboard's risk tiers and the analyst's triage order are built from. A
run of this after a classifier change moved 74 channels between tiers. There is no undo and
no record of the previous scores, so it is admin-only and audited with the resulting tier
counts.

**Delegates for now.** `db_pg.reclassify_run` still does the work: it loads channels,
message evidence and domains, calls `extractors.analyze_channel`, and writes the result
back. That function is itself a misfiled use case — it lives in the persistence module and
does a function-local `import extractors` to dodge an import cycle, which is the clearest
single symptom of the old layering. Lifting it properly needs the evidence and
classification repositories, which is a later increment. Until then this wrapper adds the
guard and the audit entry without duplicating the query logic.
"""

from crawler.domain.policy.permissions import Action, require


def reclassify_run(actor, run, *, reclassifier, audit=None):
    """Re-score every channel in `run`. Returns (channels_updated, tier_counts).

    `reclassifier` is a callable taking the run name — `db_pg.reclassify_run` in the app, a
    fake in tests.
    """
    require(actor, Action.RUN_RECLASSIFY)
    updated, tiers = reclassifier(run)
    if audit is not None:
        audit.record(actor, Action.RUN_RECLASSIFY, outcome="ok", run=run,
                     detail={"channels_updated": updated, "tiers": dict(tiers or {})})
    return updated, tiers
