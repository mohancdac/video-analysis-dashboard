"""Folding newly-read image text into channel scores, for every channel that needs it.

No Telegram API calls — it re-reads stored evidence, now including OCR text, and re-runs the
classifier. `channel_rescore` (in `investigation_actions.py`) is the single-channel sibling,
scoped to one channel from the Investigation page; this is the Control Center's batch
counterpart, scoped to every channel whose images were read since it was last scored.

**Found ungated.** `_render_ocr_rescore` in `views/control_center.py` called
`rescore_channels.rescore_stale_ocr(run)` directly, with no `require()` anywhere in the
call chain — unlike the single-channel path, which already went through
`investigation_actions.rescore_channel` and its guard. Control Center's own `main()` docstring
says why that matters: "Navigation already keeps analysts off this page, but the actor is
threaded down so each destructive action can be checked at its own boundary — a page that is
merely hidden is not a permission boundary." This wrapper is that boundary, for this one
action. It changes nothing for a signed-in admin, who already holds every `Action` — the fix
is that the function is no longer callable by anything else, present or future, without
one.

**Delegates for now.** `rescore_channels.rescore_stale_ocr` still does the work, the same
injection pattern `reclassify_use_case.py` uses for `channel_reclassifier.reclassify_run` — lifting the
query into a proper repository is a later increment, not blocking the guard.
"""

from crawler.domain.policy.permissions import Action, require


def rescore_stale_ocr(actor, run, *, rescorer, audit=None):
    """Rescore every channel in `run` whose OCR text is newer than its last score.

    Returns (total_checked, changed) — `changed` is the list of channels whose score or
    classification actually moved. `rescorer` is a callable taking (run, limit=None) —
    `rescore_channels.rescore_stale_ocr` in the app, a fake in tests.
    """
    require(actor, Action.OCR_RESCORE)
    total, changed = rescorer(run)
    if audit is not None:
        audit.record(actor, Action.OCR_RESCORE, outcome="ok", run=run,
                     detail={"channels_checked": total, "channels_changed": len(changed)})
    return total, changed
