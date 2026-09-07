"""
Absolete per run classification should be removed. this is old code that is not used anymore. It was used to create, clone, reset and delete runs. It is kept here for reference only.
"""

from crawler.domain.policy.permissions import Action, require

DEFAULT_RUN = "default"


class RunAdminError(Exception):
    """A run operation was refused for a reason that is not about permissions."""






def reset_run(actor, run, *, runs, audit=None):
    """Empty a run's data, keeping the run. Returns how many tables were emptied.

    Destructive but bounded: the schema survives, so a reset run can be crawled again.
    Deleting is the irreversible one.
    """
    require(actor, Action.RUN_RESET)
    tables = runs.reset(run)
    _audit(audit, actor, Action.RUN_RESET, run, {"tables_emptied": tables})
    return tables




def _audit(audit, actor, action, run, detail):
    if audit is not None:
        audit.record(actor, action, outcome="ok", run=run, detail=detail)
