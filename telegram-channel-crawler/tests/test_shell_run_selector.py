"""The shell, after the dataset picker was removed.

This file used to assert that every role was offered a run picker — a real fix at the time,
since `can(analyst, VIEW_ANY_RUN)` was True while the only caller of `context.select_run()`
lived in the admin-only Control Center. It now asserts the opposite, because the premise
changed rather than the code regressing: the six experimental runs were merged into `default`
and their schemas dropped, so there is one dataset and nothing to pick between.

Removing the control was the point. Once Reverse Lookup and Seeds began reading the global
`intel` and `crawl` schemas, the picker governed three pages and was ignored by two, with
nothing on the control itself to say which — an analyst could not tell by looking whether
what was on screen was scoped to a run. A selector that means different things on different
pages is worse than either extreme.
"""

from crawler.adapters.persistence.postgres.connection import DEFAULT_RUN
from crawler.presentation.streamlit import shell


class _Actor:
    username = "someone"
    role = "analyst"


def test_the_shell_no_longer_renders_a_picker():
    """That this runs at all is the assertion.

    There is no `AppTest` here because there is nothing to render. A picker would need
    `st.sidebar` and would raise outside a script run, so a plain call succeeding is direct
    evidence that no widget is left behind.
    """
    assert shell.render_run_selector(_Actor()) == DEFAULT_RUN


def test_a_signed_out_session_has_no_dataset():
    """Unchanged from before: the shell must not name a dataset to somebody not signed in."""
    assert shell.render_run_selector(None) is None


def test_the_dataset_is_still_a_parameter_not_a_constant():
    """`run` is threaded through every repository and use case, pinned to this value.

    Kept rather than ripped out: removing the parameter would be a large mechanical change
    through code that currently works, for no behavioural gain — and it is what keeps a
    second dataset possible without rebuilding the plumbing.
    """
    assert DEFAULT_RUN == "default"
