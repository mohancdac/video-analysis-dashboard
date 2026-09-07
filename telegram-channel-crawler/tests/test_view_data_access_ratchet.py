"""Which views still open their own cursor, pinned so the list can only shrink.

`.importlinter` holds a contract saying a view reads through a query service and never
touches `db_pg`, `psycopg2` or a repository directly. It was written as a ratchet with the
three offending views forgiven in an `ignore_imports` worklist; all three are done and the
worklist is empty.

`lint-imports` already guards one direction: it errors on an ignore line that matches
nothing, so a line left behind after a view is cleaned up fails the build and names
itself. This guards the other direction, which nothing else does — **adding** a line
instead of doing the work. That is the cheap move under deadline, it looks like config
rather than debt, and the contract would go on reporting six kept, zero broken while the
thing it exists to prevent carried on happening.

Same rule as `tests/test_db_pg_surface.py`: the list may shrink freely, and a shrink is
the whole point. It may not grow.

Reads the config file. Imports nothing, and needs no database.
"""

import configparser
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONTRACT = "importlinter:contract:views-hold-no-data-access"

#: Every view that still holds data access, with what it reaches for. Delete an entry here
#: **and** in `.importlinter` when that view is clean; the two are checked against each
#: other below, so they cannot drift apart.
#:
#: investigation.py was here and is done: 20 queries, 0 left. Nothing in the remaining
#: entries writes — every INSERT/UPDATE/DELETE already goes through a use case.
#: Empty, and that is the finished state: no view holds data access. It stays here so a
#: regression has to add a name to a list somebody reviews, rather than a line to a config
#: file. See the contract's own comment for the history.
WORKLIST = set()

_VIEWS = "crawler.presentation.streamlit.views."


def _config():
    """The parsed `.importlinter`, with the contract asserted present.

    Checked here rather than only in the test below, so that deleting the contract fails
    with the sentence explaining why it was green instead of a bare KeyError from
    whichever test happened to run first.
    """
    parser = configparser.ConfigParser()
    parser.read(os.path.join(ROOT, ".importlinter"))
    assert CONTRACT in parser, (
        "The view data-access contract is gone from .importlinter. It was green when it "
        "was written, so there was no failing build to be rid of — see the comment on the "
        "contract, and tests/test_view_data_access_ratchet.py for what it held."
    )
    return parser


def _declared():
    """The (view, imported module) pairs the contract currently forgives."""
    parser = _config()
    pairs = set()
    # No key at all is the finished state, not a broken config.
    for line in parser[CONTRACT].get("ignore_imports", "").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        importer, _, imported = line.partition("->")
        importer = importer.strip()
        assert importer.startswith(_VIEWS), (
            f"{importer} is not a view. This worklist forgives views only; anything else "
            f"belongs in a contract of its own."
        )
        pairs.add((importer[len(_VIEWS):], imported.strip()))
    return pairs


def test_no_view_joins_the_worklist():
    """The list may shrink. It may not grow.

    A new entry means somebody wrote a query inside a page and silenced the contract
    instead of putting it behind a repository. That is the exact thing the contract
    exists to stop, and it would otherwise pass unremarked.
    """
    added = _declared() - WORKLIST
    assert not added, (
        "A view was added to the .importlinter worklist:\n  "
        + "\n  ".join(f"{v} -> {m}" for v, m in sorted(added))
        + "\n\nMove the read into a repository or a read model instead. If the entry is "
          "genuinely correct, it needs a reason in CLAUDE.md, not just a line here."
    )


def test_the_worklist_matches_the_contract():
    """The pin and the config are one list, not two.

    Cleaning a view means deleting its line from both. Delete it from only `.importlinter`
    and this file keeps claiming debt that is paid; delete it from only here and the
    contract goes on forgiving an import nothing records.
    """
    assert _declared() == WORKLIST, (
        "tests and .importlinter disagree about which views hold data access.\n"
        f"  only in .importlinter: {sorted(_declared() - WORKLIST)}\n"
        f"  only in this test:     {sorted(WORKLIST - _declared())}"
    )


def test_the_contract_still_exists():
    """A guard nobody can remove by deleting the thing it guards."""
    parser = _config()
    forbidden = parser[CONTRACT]["forbidden_modules"].split()
    assert {"db_pg", "psycopg2", "crawler.adapters.persistence"} <= set(forbidden)
