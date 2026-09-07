"""No module references a name that does not exist.

This exists because one did, and it reached an analyst's screen: a view called a helper with
an `actor` variable that `main()` never binds, and the page died with the redacted "This app
has encountered an error" that Streamlit shows in the browser. Nothing in 1033 tests caught
it, and nothing could have — a `NameError` on a rarely-taken branch is invisible to import
checks and to every unit test that does not render that exact widget.

Streamlit makes this class of bug unusually expensive. Views are imported once and `main()`
runs per rerun, so a typo in a branch nobody clicked sits dormant until an analyst clicks it,
and the browser then refuses to say what happened — the traceback only exists in
`journalctl -u telegram-crawler-ui`. A static check costs milliseconds and removes the whole
category.

Only undefined names are enforced. Unused imports and unused locals are style, they change
over a refactor, and a test that fails on them trains people to ignore it.
"""

import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent

#: The layered package plus the flat modules still in the hot path. Scripts and one-off
#: backfills are excluded: they are run by hand, and a failure there is seen immediately by
#: the person who ran it rather than by an analyst mid-investigation.
TARGETS = ("crawler", "app.py", "worker.py", "db_pg.py", "process_manager.py",
           "account_manager.py", "config.py", "login.py")


def test_no_module_uses_an_undefined_name():
    pytest.importorskip("pyflakes")          # the check below shells out to it
    paths = [str(ROOT / t) for t in TARGETS if (ROOT / t).exists()]
    result = subprocess.run(
        [sys.executable, "-m", "pyflakes", *paths],
        capture_output=True, text=True, cwd=str(ROOT), check=False)

    findings = [line for line in (result.stdout or "").splitlines()
                if "undefined name" in line.lower()]
    assert not findings, (
        "Undefined name(s) — these raise NameError at runtime, and in a Streamlit view the "
        "browser hides the traceback:\n  " + "\n  ".join(findings))
