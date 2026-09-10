"""An analyst's verdict has to reach everything, not just the page it was typed on.

The bug: `set_risk` wrote `manual_classifier_result` / `manual_risk_score`, deliberately beside
the classifier's columns rather than over them (`reclassify_run` rewrites those wholesale, so
an override stored there is erased the next time anyone presses re-scan). Resolving the two
was left to the reader — and exactly one reader did it. The Investigation page showed the
escalation; the Dashboard, the CSV, the reports, Reverse Lookup and the Control Center all
kept reading `classifier_result` and showed the model's opinion.

**The consequential half was the crawl.** `schedule_new_targets` gates expansion on
`classifier_result`, so declaring a channel High Risk did not make its references crawlable.
Measured on live `default` at the time of the fix: 15 channels carried an override, 14 of them
moving Low or Medium to High Risk (Gambling), and 20 unresolved references sat behind them, 11
of which nothing else would ever open.

`prune_offniche_pending_resolves` is that gate inverted. It is checked here too, and it is
worth knowing that **nothing currently calls it** — see `tests/test_repository_surface.py`, which
holds the inventory of orphans. The check stays because the two must not come apart: if the
pruner is ever wired back up while reading a different column from the scheduler, it deletes
the work the scheduler just created, every tick, with nothing in the logs to say so.

There are now two ways to resolve it and no third:

* `risk.applied(row)` for code holding a channel dict,
* the `effective_risk_score` / `effective_classifier_result` **generated columns** for code
  holding a query — computed by Postgres, so no query can spell the COALESCE differently.

These tests need no database. The DDL ones read the SQL as text, which is the level the
bug lived at: every individual query was correct about the column it named.
"""

import re

import pytest

from crawler.adapters.persistence.postgres.schema import EFFECTIVE_RISK_DDL
from crawler.adapters.persistence.postgres.schema import ensure_manual_risk
from crawler.adapters.persistence.postgres.schema import MIGRATIONS
from crawler.adapters.persistence.postgres.crawl_task_repository import CrawlTaskRepository
from crawler.domain.policy import frontier, risk


CLASSIFIER_ROW = {
    "channel_id": 42, "title": "Toss King", "risk_score": 12,
    "classifier_result": "Low Risk / Clean",
    "manual_risk_score": None, "manual_classifier_result": None,
    "manual_risk_reason": None, "manual_risk_by": None, "manual_risk_at": None,
}

OVERRIDDEN = {**CLASSIFIER_ROW,
              "manual_classifier_result": "High Risk (Gambling)",
              "manual_risk_score": 85,
              "manual_risk_reason": "posts daily cricket odds with UPI collection",
              "manual_risk_by": "vedant"}


# ============================================================== applied: the dict-side path
def test_the_override_replaces_the_columns_every_reader_already_reads():
    """The point of `applied`: a caller that has only ever known about `risk_score` and
    `classifier_result` gets the right answer without being rewritten."""
    row = risk.applied(OVERRIDDEN)
    assert row["classifier_result"] == "High Risk (Gambling)"
    assert row["risk_score"] == 85


def test_a_channel_nobody_overruled_is_left_exactly_as_it_was():
    """2,982 of 2,997 rows take this path. If it changed anything, every table in the app
    would have moved."""
    row = risk.applied(CLASSIFIER_ROW)
    assert row["classifier_result"] == "Low Risk / Clean"
    assert row["risk_score"] == 12


def test_provenance_is_always_present_never_only_when_it_is_interesting():
    """A table cannot half-adopt this. If the keys appeared only on overridden rows, a page
    would render the column for fifteen channels and silently drop it for the rest, and the
    blank would read as "the classifier set this" rather than "this key is missing"."""
    for row in (CLASSIFIER_ROW, OVERRIDDEN):
        applied = risk.applied(row)
        assert risk.SOURCE_KEY in applied
        assert risk.SET_BY_KEY in applied


def test_the_source_says_which_kind_of_verdict_it_is():
    assert risk.applied(OVERRIDDEN)[risk.SOURCE_KEY] == "analyst"
    assert risk.applied(CLASSIFIER_ROW)[risk.SOURCE_KEY] == "classifier"


def test_a_classifier_verdict_names_nobody():
    """`risk_set_by` is the analyst who overruled the model. Leaving a stale name on a row the
    model produced would attribute a machine's output to a person."""
    assert risk.applied(CLASSIFIER_ROW)[risk.SET_BY_KEY] == ""


def test_the_input_row_is_not_mutated():
    """Callers pass rows they go on to use — the Dashboard reads `restricted`, `messages` and
    `classifier_reasons` off the same dict. A mutating helper would make the order of two
    unrelated reads matter."""
    before = dict(OVERRIDDEN)
    risk.applied(OVERRIDDEN)
    assert OVERRIDDEN == before


def test_everything_else_on_the_row_survives():
    row = risk.applied({**OVERRIDDEN, "restricted": True, "member_count": 12000})
    assert row["restricted"] is True
    assert row["member_count"] == 12000
    assert row["title"] == "Toss King"


def test_the_classifier_columns_stay_readable_underneath():
    """"The model said 12, we say 85" is the finding. A report that drops half of it makes the
    override unreviewable, so `applied` overlays rather than erases."""
    row = risk.applied(OVERRIDDEN)
    assert row["manual_risk_score"] == 85
    assert row["manual_risk_by"] == "vedant"


def test_applied_and_effective_cannot_disagree():
    """Two spellings of the same rule is the failure this whole module is about."""
    for row in (CLASSIFIER_ROW, OVERRIDDEN):
        value = risk.effective(row)
        applied = risk.applied(row)
        assert applied["risk_score"] == value.score
        assert applied["classifier_result"] == value.classification
        assert applied[risk.SOURCE_KEY] == value.source


def test_a_row_missing_the_manual_columns_entirely_still_works():
    """Not every query selects them. A `KeyError` here would take out whichever page forgot,
    which is worse than the stale number it replaced."""
    assert risk.applied({"risk_score": 70, "classifier_result": "Medium Risk"})[
        "risk_score"] == 70


# ================================================= the CHECK is what makes COALESCE correct
def test_validate_never_produces_a_class_without_a_score():
    """The generated column is a plain `COALESCE(manual_risk_score, risk_score)`. That is only
    equivalent to `risk.effective` because a manual class always carries a manual score —
    otherwise SQL would pair an analyst's classification with the model's number, which reads
    as a contradiction rather than as a missing value.

    Copying `DEFAULT_SCORES` into SQL would be a second definition of the rule. Instead the
    state it exists to handle is made unrepresentable: `validate` fills the score in, and the
    database refuses a row where it is absent.
    """
    for classification in risk.CLASSIFICATIONS:
        score, _reason = risk.validate(classification, None, "a reason long enough to keep")
        assert isinstance(score, int)
        assert score == risk.DEFAULT_SCORES[classification]


def test_the_database_refuses_the_state_that_would_make_them_diverge():
    assert "manual_risk_is_complete" in EFFECTIVE_RISK_DDL
    assert re.search(r"CHECK\s*\(\s*manual_classifier_result IS NULL\s+OR\s+"
                     r"manual_risk_score IS NOT NULL\s*\)", EFFECTIVE_RISK_DDL)


# ============================================================ the DDL, as the SQL-side path
@pytest.mark.parametrize("column, manual, computed", [
    ("effective_risk_score", "manual_risk_score", "risk_score"),
    ("effective_classifier_result", "manual_classifier_result", "classifier_result"),
])
def test_each_effective_column_is_generated_by_postgres(column, manual, computed):
    """`GENERATED ALWAYS AS ... STORED`, not a column the application maintains. A trigger or
    a backfill can be forgotten or can run late; this cannot be wrong."""
    pattern = (rf"{column}[^;]*GENERATED ALWAYS AS "
               rf"\(COALESCE\({manual}, {computed}\)\) STORED")
    assert re.search(pattern, EFFECTIVE_RISK_DDL, re.S), column


def test_the_migration_carries_the_ddl():
    """A column the console reads and `init_db` does not create is an `UndefinedColumn` on
    every page of a freshly created run."""
    assert EFFECTIVE_RISK_DDL in MIGRATIONS


def test_the_console_can_add_the_columns_without_waiting_for_a_worker():
    """Only a worker calls `init_db`. `ensure_manual_risk` is what the Investigation page
    calls, and it has to bring the derived pair with the columns they derive from — otherwise
    the fix lands the moment somebody remembers to restart a worker, which is the property
    that already failed once for the `intel` projection."""
    import inspect
    source = inspect.getsource(ensure_manual_risk)
    assert "EFFECTIVE_RISK_DDL" in source


# ======================================================================== the crawl frontier
def _source_of(function):
    import inspect
    return inspect.getsource(function)


def test_the_frontier_gate_reads_the_effective_class():
    """The consequential one. `frontier.expandable_classes` decides whether a channel's
    references may become crawl work, so an analyst escalating a mislabelled channel is not
    adjusting a display value — they are making its whole reference network visible to the
    crawler. Against the classifier's column, that did nothing at all."""
    source = _source_of(CrawlTaskRepository.schedule_new_targets)
    assert "src.effective_classifier_result = ANY(%(expandable)s)" in source


def test_the_pruner_reads_the_same_column_as_the_gate():
    """`prune_offniche_pending_resolves` is that gate inverted. A pruner reading a different
    column from the scheduler deletes the work the scheduler just created, and the two would
    fight every tick with nothing in the logs to say so."""
    assert "src.effective_classifier_result = ANY(%s)" in \
        _source_of(CrawlTaskRepository.prune_offniche_pending_resolves)


def test_neither_half_still_gates_on_the_raw_column():
    """The regression, stated as the thing that must not come back. Written as a search for
    the *bare* column so a well-meant "simplification" back to `src.classifier_result` fails
    here rather than quietly stopping the crawl from following an analyst's escalation."""
    for function in (CrawlTaskRepository.schedule_new_targets,
                     CrawlTaskRepository.prune_offniche_pending_resolves):
        source = _source_of(function)
        for line in source.splitlines():
            if line.lstrip().startswith("--"):        # the comments say the old name on purpose
                continue
            assert not re.search(r"(?<!effective_)\bsrc\.classifier_result\b", line), line


def test_the_gate_still_asks_the_policy_which_classes_expand():
    """The column changed; the rule did not. `frontier` remains the one place that decides
    what "on-niche" means, and both halves take their list from it."""
    assert "High Risk (Gambling)" in frontier.expandable_classes(30)
    assert "Medium Risk" in frontier.expandable_classes(30)
    assert "Medium Risk" not in frontier.expandable_classes(60)
