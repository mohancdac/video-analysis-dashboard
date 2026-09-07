"""What `db_pg.py` still owns, and what nothing calls any more.

`db_pg.py` is 2,533 lines and 99 public functions. The migration out of it is deliberately
incomplete — see CLAUDE.md — so the module keeps growing an edge of functions that a caller
stopped using and nobody removed. Each one reads as live code. One of them is documented in
CLAUDE.md as an active hazard, and it has not run since the monolithic `app.py` was split.

So the inventory is pinned here. The list may **shrink** freely: to delete an orphan, or to
give it a caller, is progress. The list may not **grow** by accident, because a function that
quietly loses its last caller is how this edge formed.

Reads the source. Imports nothing, and needs no database.
"""

import ast
import glob
import os
import re

import db_pg

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

#: Public functions with no caller anywhere in the tree, including inside `db_pg` itself.
#: Each one carries an UNREFERENCED note in its docstring saying why it is still here.
#:
#: This is not a list of things to delete on sight. `messages_carrying` is the natural basis
#: for a per-image drill-down; `prune_offniche_pending_resolves` is the inverse of a live
#: gate and has to keep agreeing with it. Deleting is a decision, not tidying.
ORPHANED = {
    "prune_offniche_pending_resolves",   # its call site was in the monolithic app.py
    "record_channel_restriction",        # worker.py writes the restriction inline
    "messages_carrying",                 # measured and tested; no drill-down uses it yet
    "upsert_account",                    # get_or_create_account superseded it
}

# `save_active_run` was here and is gone: `active_run.txt`, `runstate.py` and the whole
# active-run global went with the per-run machinery on 2026-08-25.


def _public_functions():
    tree = ast.parse(open(os.path.join(ROOT, "db_pg.py")).read())
    return {n.name for n in tree.body
            if isinstance(n, ast.FunctionDef) and not n.name.startswith("_")}


def _sources():
    out = []
    for path in glob.glob(os.path.join(ROOT, "**", "*.py"), recursive=True):
        rel = os.path.relpath(path, ROOT)
        if rel.startswith(".venv") or "__pycache__" in rel:
            continue
        out.append(path)
    return out


def _called_anywhere():
    """Every name that appears as a *call*, anywhere, `db_pg.py` included.

    Inside `db_pg` counts. A helper that only its own module uses is not dead — it is badly
    named, which is a different and much smaller problem.

    Walks the AST rather than matching text. A regular expression for `name(` also matches
    the `def name(` line, so every function would look like its own caller and the check
    would pass on an empty repository.

    Only an invocation counts. `db_pg.prune_offniche_pending_resolves` handed to a test that
    reads its source is a reference, not a caller — the function still never runs, which is
    the property being measured.
    """
    called = set()
    for path in _sources():
        for node in ast.walk(ast.parse(open(path).read())):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            if isinstance(func, ast.Name):
                called.add(func.id)
            elif isinstance(func, ast.Attribute):
                called.add(func.attr)
    return called


def _uses(name):
    """Files that name this function, other than its own definition line."""
    pattern = re.compile(rf"\b{re.escape(name)}\b")
    hits = []
    for path in _sources():
        text = open(path).read()
        if path.endswith("db_pg.py"):
            text = re.sub(rf"^def {re.escape(name)}\b.*$", "", text, flags=re.M)
        if pattern.search(text):
            hits.append(os.path.relpath(path, ROOT))
    return hits


# ============================================================ the inventory, held in place
def test_no_function_has_quietly_lost_its_last_caller():
    """The regression. `prune_offniche_pending_resolves` lost its caller when the monolithic
    `app.py` was split into views, and nothing said so for weeks — CLAUDE.md went on
    describing it as a live hazard, and a test went on asserting which column its SQL reads.

    A growing list is the signal. Add the name here **and** an UNREFERENCED note on the
    function saying why it stays, or give it a caller.
    """
    called = _called_anywhere()
    orphans = {n for n in _public_functions() if n not in called}
    new = sorted(orphans - ORPHANED)
    assert new == [], (
        f"these lost their last caller: {new}. Either wire them up, delete them, or add them "
        "to ORPHANED with an UNREFERENCED note on the function explaining why they stay.")


def test_the_list_does_not_keep_names_that_found_a_caller_again():
    """A stale exception is worse than no exception: it says "we know about this one" about a
    function that is now live, and the next reader believes it."""
    called = _called_anywhere()
    revived = sorted(n for n in ORPHANED if n in called)
    assert revived == [], (
        f"these are called again and must come out of ORPHANED: {revived}")


def test_each_orphan_says_in_its_own_docstring_that_it_is_one():
    """A reader who opens the function must not have to find this test to learn that nothing
    runs it. The note is the load-bearing part; the list only stops it rotting."""
    for name in sorted(ORPHANED):
        doc = getattr(db_pg, name).__doc__ or ""
        assert "UNREFERENCED" in doc, f"{name} is in ORPHANED with no note on the function"


def test_the_orphans_still_exist():
    """Deleting one is fine, and then this test tells you to take it off the list too."""
    missing = sorted(n for n in ORPHANED if not hasattr(db_pg, n))
    assert missing == [], f"gone from db_pg; remove from ORPHANED: {missing}"


# =================================================== the parts that already have an owner
def test_the_delegating_adapters_still_delegate():
    """Three adapters call `db_pg` rather than reimplementing it, on purpose: those functions
    hold rules the crawler depends on, and two copies become different. CLAUDE.md says to
    leave them delegating until the owning repository exists. This is that sentence, checked.
    """
    for module, function in (
        ("crawler/adapters/persistence/postgres/seeds.py", "create_resolve_task_if_new"),
        ("crawler/adapters/persistence/postgres/investigation.py", "request_refetch"),
        ("crawler/application/reclassify.py", "reclassify_run"),
    ):
        text = open(os.path.join(ROOT, module)).read()
        assert function in text, f"{module} no longer delegates {function}"


def test_the_frontier_gate_has_exactly_one_writer():
    """`schedule_new_targets` and `prune_offniche_pending_resolves` are the same rule and its
    inverse. Both must read `effective_classifier_result`. `tests/test_effective_risk.py`
    checks the column; this checks that no third place has appeared to ask the same question.
    """
    text = open(os.path.join(ROOT, "db_pg.py")).read()
    gates = re.findall(r"classifier_result = ANY\(", text)
    assert len(gates) == 2, (
        f"expected the gate and its inverse, found {len(gates)} places asking whether a "
        "channel may expand the crawl")
