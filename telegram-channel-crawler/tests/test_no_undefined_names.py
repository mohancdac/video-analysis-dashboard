"""No module references a name that does not exist.

This exists because one did, and it reached an analyst's screen: a helper was called with a
variable nothing bound, and the request died. The suite did not catch it and could not have —
a `NameError` on a rarely-taken branch is invisible to import checks and to every unit test
that does not walk that exact branch.

The cost is in where it surfaces. A typo on a path nobody exercises sits dormant until an
analyst takes it, and the browser shows a failed request rather than the reason; the traceback
is only in `journalctl`. A static check costs milliseconds and removes the whole category.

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
TARGETS = ("crawler", "config.py")


def test_no_module_uses_an_undefined_name():
    pytest.importorskip("pyflakes")          # the check below shells out to it
    paths = [str(ROOT / t) for t in TARGETS if (ROOT / t).exists()]
    result = subprocess.run(
        [sys.executable, "-m", "pyflakes", *paths],
        capture_output=True, text=True, cwd=str(ROOT), check=False)

    findings = [line for line in (result.stdout or "").splitlines()
                if "undefined name" in line.lower()]
    assert not findings, (
        "Undefined name(s) — these raise NameError at runtime, and the browser shows the "
        "browser hides the traceback:\n  " + "\n  ".join(findings))
