# The evidence-budget study

Working area for the report on how much of a Telegram channel must be read before it can be
categorised as promoting online money gaming.

    evidence-budget-study.md    the draft, chapter by chapter
    figures/                    generated plots (script-produced, never hand-drawn)
    tables/                     generated CSVs backing each table in the text

**Every number in the draft is either measured and dated, or marked `[PENDING]`.** Nothing is
estimated into the text and then forgotten: a placeholder that survives to the final draft is
a visible hole, and a plausible invented figure is not.

Regenerate the measurements with:

    .venv/bin/python scripts/evidence_budget_ladder.py     # the classifier ladder
    .venv/bin/python scripts/study_report.py               # tables and figures  [PENDING]
