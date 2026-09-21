"""Every third-party package that production code imports is declared.

Five were not, on 2026-08-10: `pillow`, `requests`, `urllib3`, `starlette` and `uvicorn`. All
five were installed in `.venv` by hand while the feature that needed them was written, so
nothing failed here and nothing would fail until somebody built the environment from
`requirements.txt`. The report thumbnails, the website liveness probe and the whole OCR pull
API would all have raised `ModuleNotFoundError` on a new machine.

The failure mode is the point: a missing requirement is invisible on the machine that added
the import, and only that machine matters until somebody deploys.

This test reads the source. It does not import anything and it needs no database.
"""

import ast
import glob
import os
import re
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

#: Modules that belong to this repository. An import of one of these is not a dependency.
LOCAL = {
    "crawler", "ocr_client", "tests", "config",
}

#: The import name is not always the package name.
DISTRIBUTION = {
    "PIL": "pillow",
    "psycopg2": "psycopg2-binary",
    "dotenv": "python-dotenv",
    "docx": "python-docx",
}


def _declared(path):
    names = set()
    for line in open(path):
        line = line.split("#")[0].strip()
        if not line or line.startswith("-r"):
            continue
        names.add(re.split(r"[<>=!\[]", line)[0].strip().lower())
    return names


def _imported(paths):
    names = set()
    for path in paths:
        tree = ast.parse(open(path).read())
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    names.add(alias.name.split(".")[0])
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                names.add(node.module.split(".")[0])
    return {n for n in names if n not in sys.stdlib_module_names and n not in LOCAL}


def _production_sources():
    out = []
    for path in glob.glob(os.path.join(ROOT, "**", "*.py"), recursive=True):
        rel = os.path.relpath(path, ROOT)
        # `orphaned/` holds retired one-offs; the `*-trial/` folders hold measurement
        # experiments. All are gitignored, so they do not exist in a fresh clone — but they
        # do exist on the machine that ran them, and their imports are not what a build needs.
        if (rel.startswith((".venv", "tests", "scripts", "orphaned", "llm-message-gate-trial",
                            "semantic-search-trial")) or "__pycache__" in rel):
            continue
        out.append(path)
    return out


def test_every_third_party_import_is_declared():
    """The regression. A new import without a line here is a machine that cannot be built."""
    declared = _declared(os.path.join(ROOT, "requirements.txt"))
    missing = sorted(DISTRIBUTION.get(name, name).lower()
                     for name in _imported(_production_sources())
                     if DISTRIBUTION.get(name, name).lower() not in declared)
    assert missing == [], (
        f"imported in production but absent from requirements.txt: {missing}. "
        "Add the line. It is not enough that the package is in .venv on this machine.")


def test_the_dev_file_builds_on_the_runtime_one():
    """`-r requirements.txt` rather than a second copy. Two lists become different, and the
    difference appears as a test suite that passes here and fails on the next machine."""
    text = open(os.path.join(ROOT, "requirements-dev.txt")).read()
    assert "-r requirements.txt" in text


@pytest.mark.parametrize("tool", ["pytest", "import-linter", "pyflakes"])
def test_the_tools_the_project_depends_on_are_declared(tool):
    """`lint-imports` is not optional here. It is the only check on the layer contracts, and
    a contributor who cannot run it will break one without knowing."""
    assert tool in _declared(os.path.join(ROOT, "requirements-dev.txt"))


def test_the_ocr_client_declares_its_own_dependency():
    """That client ships to somebody else's desktop as a ZIP file, without this repository.
    Contract 5 stops it importing the rest; this stops it depending on the rest."""
    assert "requests" in _declared(os.path.join(ROOT, "ocr_client", "requirements.txt"))


def test_the_ocr_client_needs_nothing_that_is_not_in_its_own_file():
    """It is deliberately one package. Each addition is a step that somebody has to do on a
    machine that this team does not administer."""
    sources = glob.glob(os.path.join(ROOT, "ocr_client", "*.py"))
    declared = _declared(os.path.join(ROOT, "ocr_client", "requirements.txt"))
    missing = sorted(DISTRIBUTION.get(n, n).lower() for n in _imported(sources)
                     if DISTRIBUTION.get(n, n).lower() not in declared)
    assert missing == []
