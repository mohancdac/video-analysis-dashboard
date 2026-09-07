# `tests/` — 1351 tests, about 10 seconds

```bash
.venv/bin/pytest
```

**Most of these tests need no database.** The domain and application layers take their data as
arguments, so a test is a plain function call. This is the reason that the full set runs in
about 10 seconds, and it is the reason that the rules have thorough tests.

## What each group covers

| Group | Files |
|---|---|
| Policy, with plain function calls | `test_frontier.py`, `test_permissions.py`, `test_selectors.py`, `test_search_policy.py`, `test_media_policy.py`, `test_crawl_limits.py`, `test_credentials.py`, `test_session_policy.py`, `test_ocr_queue_policy.py`, `test_bans.py`, `test_manual_risk.py`, `test_effective_risk.py` |
| Extraction | `test_phones.py`, `test_seed_parsing.py`, `test_website_query.py`, `test_crawl_errors.py` |
| Use cases, with fake repositories | `test_authenticate.py`, `test_analyst_admin.py`, `test_investigation_actions.py`, `test_queue_admin.py`, `test_run_admin.py`, `test_session_control.py`, `test_telegram_accounts.py`, `test_operational_guards.py`, `test_ocr_admin.py`, `test_universal_search.py`, `test_reverse_lookup.py` |
| The reports | `test_channel_report.py`, `test_search_report.py`, `test_docx_report.py`, `test_channel_export.py` |
| The pages, through Streamlit `AppTest` | `test_login_gate.py`, `test_reverse_lookup_page.py`, `test_navigation.py`, `test_session_context.py`, `test_app_entrypoint.py`, `test_shell_run_selector.py` |
| The worker | `test_worker_media.py`, `test_worker_oneshot.py`, `test_worker_forward_source.py`, `test_worker_budget_visibility.py`, `test_telethon_source.py` |
| Against a real Postgres | `test_db.py`, `test_connection.py`, `test_website_lookup_repository.py`, `test_ocr_rescoring.py`, `test_task_errors.py` |
| Structure | `test_no_cached_widgets.py`, `test_no_undefined_names.py`, `test_intel_projection.py` |

The `apps/` directory holds small Streamlit applications. `AppTest` drives them. They exist
because `AppTest` needs a script to run, and a full page needs a database.

## The tests that guard the structure

These do not test behaviour. They stop a class of mistake that gives no error message.

**`test_no_cached_widgets.py`** walks the AST. It finds a cached function that draws a
widget, and it holds `load_graph_data` in place as a cached function. Python attaches a
decorator to the `def` that comes after it, so a new function between `@st.cache_data` and
its target becomes the cached one. Neither half of that mistake raises an exception.

**`test_no_undefined_names.py`** finds a module that names something that does not exist.

**`test_intel_projection.py`** holds the resolution of a run to a schema in place. The
projection stopped for three days because `_safe_schema` looked for a schema with the name of
the run.

**`test_effective_risk.py`** holds the crawl frontier and the pruner to the same effective
column. A person removed the effective column, and this test failed, as it must.

**`test_task_errors.py`** asserts that no failure path in the worker loses its reason.

## How to write a guard test

A guard test proves that a refusal **does not reach the repository**. A check that happens
after the delete is decoration.

```python
def test_an_analyst_cannot_delete_a_run():
    runs = RecordingRuns()
    with pytest.raises(NotAuthorized):
        delete_run(ANALYST, "default", runs=runs)
    assert runs.calls == []          # this line is the test
```

Each guard test asserts `calls == []`.

## Prove a change with a differential, not with a claim

Each refactor of live logic in this project had a check: run the old code and the new code
over the same inputs, and compare.

| Change | The check |
|---|---|
| The frontier moved to a policy | 1542 of 1542 decisions were the same |
| `fetch_history` | A sequence of 45 database calls was the same |
| Seed parsing | 29 inputs |
| The merge of the runs | 251,019 messages and 2,136 channels against an independent union |
| The effective risk verdict | 15 rows changed, and those were exactly the 15 overrides |

Do the same when you change something important. Run a destructive path inside a transaction,
and then roll that transaction back.
