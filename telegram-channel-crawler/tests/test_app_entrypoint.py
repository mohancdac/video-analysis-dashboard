"""The real `app.py`, booted through AppTest.

Cheap on purpose. It runs the entrypoint unauthenticated, which stops at the login form
before any view renders — so it proves the things that actually broke during the move
without touching Postgres:

- every import resolves from the new package locations
- `st.set_page_config` still precedes any other st.* call (Streamlit errors otherwise, and
  the import of `nav` deliberately sits after it)
- importing the views has no module-level `st.*` side effects
- the gate stops the script for an unauthenticated visitor

Rendering a signed-in dashboard is left out deliberately: it would load every channel in the
run out of Postgres, which makes the suite slow and dependent on live data. Which pages a
role is offered is covered in tests/test_navigation.py against the spec list.
"""

from contextlib import contextmanager
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from crawler.presentation.streamlit import login

APP = str(Path(__file__).resolve().parents[1] / "app.py")


@pytest.fixture(autouse=True)
def no_registry(monkeypatch):
    """The login form must render without a reachable registry."""
    @contextmanager
    def scope():
        raise AssertionError("the registry must not be touched before a submit")
        yield  # pragma: no cover

    monkeypatch.setattr(login, "registry_scope", scope)


def test_the_entrypoint_boots_to_the_login_form():
    at = AppTest.from_file(APP, default_timeout=60)
    at.run()
    assert not at.exception, f"app.py raised on boot: {at.exception}"
    assert len(at.text_input) == 2, "expected exactly the username and password inputs"


def test_no_page_content_leaks_before_sign_in():
    """st.stop() must fire before st.navigation runs, or a visitor sees the dashboard."""
    at = AppTest.from_file(APP, default_timeout=60)
    at.run()
    body = " ".join(m.value for m in at.markdown) + " ".join(t.value for t in at.title)
    for leaked in ("Control Center", "Investigation Dashboard", "Graph Controls"):
        assert leaked not in body, f"{leaked!r} rendered before authentication"


def test_the_launch_command_still_points_at_a_top_level_app_py():
    """`streamlit run app.py` is in the README and in people's shell history."""
    assert Path(APP).is_file()
