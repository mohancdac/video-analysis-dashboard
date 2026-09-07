"""Suppression hides a domain from the views and never from the score.

The use case said the opposite for as long as it existed — "a suppressed domain stops
contributing to risk scores for every analyst" — while both consoles told the analyst, at the
control itself, that the data "keeps counting towards the risk score". The code agrees with
the consoles: no scoring path reads the table.

Which way it goes is a decision either way. What must not happen is the two drifting apart
again, because both failures are silent. If suppression started filtering the score, a channel
would get safer because somebody tidied a website list, and the report already filed would no
longer match the database. If the captions changed to promise filtering, an analyst would
suppress a domain expecting the score to move and read the unchanged number as the classifier
disagreeing with them.
"""

import ast
import pathlib

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]

#: Every path that turns stored evidence into a risk score. Each gathers the domains it scores
#: on; none of them may consult the suppression list.
SCORING_PATHS = [
    ("db_pg.py", "channel_evidence"),
    ("db_pg.py", "reclassify_run"),
    ("rescore_channels.py", "rescore_channel"),
]

SUPPRESSION_NAMES = ("domain_suppressions", "suppress", "suppressed")


def _function(path, name):
    tree = ast.parse((ROOT / path).read_text())
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name:
            return node
    raise AssertionError(f"{name} is no longer in {path}; this test needs re-pointing")


@pytest.mark.parametrize(("path", "name"), SCORING_PATHS, ids=lambda v: str(v))
def test_no_scoring_path_reads_the_suppression_list(path, name):
    """Walk the source, not the behaviour: the table may legitimately be empty in a fixture,
    and an empty list makes a filter that IS there look like one that is not."""
    source = ast.unparse(_function(path, name))
    found = [word for word in SUPPRESSION_NAMES if word in source]
    assert found == [], (
        f"{path}:{name} mentions {found}. Suppression is a view filter; if that is changing, "
        "change both captions and this test together.")


def test_both_consoles_say_the_score_is_unaffected():
    """The claim has to travel with the control. An analyst reading a caption is who this
    protects, and they will never read the use case."""
    react = (ROOT / "web/src/pages/investigation/WebsitesTab.tsx").read_text()
    streamlit = (ROOT / "crawler/presentation/streamlit/views/investigation.py").read_text()
    for name, source in (("the React console", react), ("Streamlit", streamlit)):
        assert "keeps counting towards" in source, (
            f"{name} no longer tells the analyst that a suppressed domain still counts "
            "towards the risk score. If that stopped being true, this test is what says so.")


def test_the_use_case_does_not_claim_it_filters_scoring():
    """The docstring is the third copy, and it was the wrong one."""
    source = (ROOT / "crawler/application/investigation_actions.py").read_text()
    start = source.index("def suppress_domains")
    body = source[start:source.index("def unsuppress_domains")]
    assert "does not touch scoring" in body
    assert "stops contributing to risk scores" not in body
