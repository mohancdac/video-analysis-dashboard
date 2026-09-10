"""What the repositories own that nothing calls.

A repository method with no caller reads as live code and is not. The list below is every
one of them, held in place: it may **shrink** freely — giving a method a caller, or deleting
it, is progress — and may not **grow** by accident, because a method that quietly loses its
last caller is how this edge forms.

Reads the source. Imports nothing, needs no database.
"""

import ast
import glob
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPOSITORIES = os.path.join(ROOT, "crawler", "adapters", "persistence")

#: Public repository methods with no caller anywhere in the tree.
#:
#: Not a delete-on-sight list. `for_selectors` is measured and tested and is the natural basis
#: for a per-value drill-down; `record_restriction` says in its own docstring that the owner
#: is a RECHECK_STATUS handler that has not moved behind a repository yet. Deleting one is a
#: decision, and the two that carry an UNREFERENCED note have already had it made for them.
UNCALLED = {
    "AccountRepository.upsert_account",
    "ChannelRepository.record_restriction",
    "CrawlTaskRepository.prune_offniche_pending_resolves",
    "GraphRepository.edge_evidence",
    "IocRollupRepository.all_kinds",
    "MessageRepository.messages_carrying",
    "SeedRegistry.mark",
    "ServiceClientRepository.by_name",
    "SessionRepository.live_for",
    "SessionRepository.purge",
    "SightingsRepository.for_selectors",
    "SightingsRepository.images_with_text_total",
    "SightingsRepository.text_total",
}

#: Methods carrying an UNREFERENCED note, which must keep it: a reader who opens one must not
#: have to find this file to learn that nothing runs it.
ANNOTATED = {
    "AccountRepository.upsert_account",
    "ChannelRepository.record_restriction",
    "MessageRepository.messages_carrying",
    "CrawlTaskRepository.prune_offniche_pending_resolves",
}


def _sources():
    out = []
    for path in glob.glob(os.path.join(ROOT, "**", "*.py"), recursive=True):
        rel = os.path.relpath(path, ROOT)
        if rel.startswith((".venv", "orphaned")) or "__pycache__" in rel:
            continue
        out.append(path)
    return out


def _called_anywhere():
    """Every name invoked as a call, anywhere. Only an invocation counts.

    Matched on the bare method name, not the class: Python does not say which type a call
    lands on without inference. That makes this **conservative** — it can miss an orphan whose
    name is live on another class, never invent one. `AccountRepository.upsert_account` keeps
    its longer name for exactly that reason: as `upsert` it was indistinguishable from
    `ChannelRepository.upsert` and this file could not see it.
    """
    called = set()
    for path in _sources():
        try:
            tree = ast.parse(open(path).read())
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                func = node.func
                name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", None)
                if name:
                    called.add(name)
    return called


def _repository_methods():
    """{"Class.method": docstring} for every public method of every repository."""
    out = {}
    for path in glob.glob(os.path.join(REPOSITORIES, "**", "*.py"), recursive=True):
        if "__pycache__" in path:
            continue
        tree = ast.parse(open(path).read())
        for cls in [n for n in tree.body if isinstance(n, ast.ClassDef)]:
            for member in cls.body:
                if isinstance(member, ast.FunctionDef) and not member.name.startswith("_"):
                    out[f"{cls.name}.{member.name}"] = ast.get_docstring(member) or ""
    return out


def test_no_repository_method_has_quietly_lost_its_last_caller():
    """The regression this file was written for.

    A growing list is the signal: add the name here **and** say why on the method, or give it
    a caller.
    """
    called = _called_anywhere()
    orphans = {name for name in _repository_methods() if name.split(".")[-1] not in called}
    new = sorted(orphans - UNCALLED)
    assert new == [], (
        f"these lost their last caller: {new}. Either wire them up, delete them, or add them "
        "to UNCALLED with a note on the method explaining why they stay.")


def test_the_list_does_not_keep_names_that_found_a_caller_again():
    """A stale exception is worse than none: it says "we know about this one" about a method
    that is now live, and the next reader believes it."""
    called = _called_anywhere()
    revived = sorted(n for n in UNCALLED if n.split(".")[-1] in called)
    assert revived == [], f"these are called again and must come out of UNCALLED: {revived}"


def test_the_annotated_orphans_still_say_so_in_their_own_docstrings():
    """The note is the load-bearing part; the list only stops it rotting.

    A method that loses its note reads as live with nothing to say otherwise.
    """
    methods = _repository_methods()
    for name in sorted(ANNOTATED):
        assert name in methods, f"{name} is gone; take it out of ANNOTATED and UNCALLED too"
        assert "UNREFERENCED" in methods[name], f"{name} lost its note in the move"


def test_every_listed_method_still_exists():
    """Deleting one is fine, and then this tells you to take it off the list too."""
    methods = _repository_methods()
    missing = sorted(n for n in UNCALLED if n not in methods)
    assert missing == [], f"gone from the repositories; remove from UNCALLED: {missing}"
