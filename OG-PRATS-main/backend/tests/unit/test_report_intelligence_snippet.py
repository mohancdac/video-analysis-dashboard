"""`_center_snippet` fixes the reported "huge raw paragraph" problem in
Report Intelligence: the identifier/ILIKE search path used to always
return the document's first 240 characters, regardless of where (or
whether) the actual match fell -- often a generic opening paragraph with
no visible connection to what was searched. This is pure string logic
with no database dependency, so it's covered as a plain unit test.
"""

from __future__ import annotations

from app.modules.report_intelligence.repositories.document_repository import (
    _SNIPPET_FALLBACK_LENGTH,
    _center_snippet,
)

DOCUMENT = (
    "This report documents an investigation into an illegal betting platform. "
    "The website operates a lottery-style game mechanic where users bet on "
    "colours (Green, Violet, Red) and numbers (0-9) through betbhai style "
    "markets. The site is hosted overseas and accepts UPI payments via "
    "third-party collection agents."
)


def test_centers_on_the_actual_match_instead_of_the_document_opening() -> None:
    snippet = _center_snippet(DOCUMENT, "betbhai", "betbhai")

    assert "<mark>betbhai</mark>" in snippet
    # The old behavior (first 240 chars) started with "This report
    # documents..." regardless of the query -- that must be gone now.
    assert not snippet.startswith("This report documents")


def test_is_short_not_a_dump_of_the_whole_document() -> None:
    snippet = _center_snippet(DOCUMENT, "betbhai", "betbhai", radius=90)

    assert len(snippet) < len(DOCUMENT)
    assert len(snippet) < 250


def test_marks_truncation_with_an_ellipsis_on_both_sides_when_applicable() -> None:
    snippet = _center_snippet(DOCUMENT, "betbhai", "betbhai", radius=20)

    assert snippet.startswith("…")
    assert snippet.endswith("…")


def test_no_ellipsis_when_the_match_is_near_the_very_start() -> None:
    snippet = _center_snippet(DOCUMENT, "This report", "This report", radius=50)

    assert not snippet.startswith("…")
    assert "<mark>This report</mark>" in snippet


def test_falls_back_to_the_alt_query_for_the_telegram_t_me_swap() -> None:
    document = "Investigators identified the channel telegram.me/somechannel as the primary distribution point."
    # The caller passes the ORIGINAL query the analyst typed (t.me/...) and
    # the swapped form (telegram.me/...) that the document actually contains.
    snippet = _center_snippet(document, "t.me/somechannel", "telegram.me/somechannel")

    assert "<mark>telegram.me/somechannel</mark>" in snippet


def test_falls_back_to_the_document_opening_when_neither_form_matches_as_text() -> None:
    # e.g. the row matched on file_hash/complaint_number/report_name/file_name,
    # not on the extracted text itself -- there is no "location" to center on.
    snippet = _center_snippet(DOCUMENT, "not-present-anywhere", "also-not-present")

    assert snippet == DOCUMENT[:_SNIPPET_FALLBACK_LENGTH].strip()
    assert "<mark>" not in snippet
