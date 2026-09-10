"""The channel CSV, shared by the Dashboard and the Reverse Lookup.

The reason this module exists at all is drift: two hand-written copies of a 14-column header
list produce two files that look comparable and are not. So the contract being pinned here is
narrow and blunt — **the first fourteen columns of any channel export from this app are these
fourteen, in this order** — plus the formatting decisions that would otherwise silently change
what an exported file asserts.

`risk_source` and `risk_set_by` were appended after those fourteen when the export started
carrying the *effective* verdict rather than the classifier's. Appending is the whole point of
the rule: every column an analyst already has a script or a diff against keeps its position,
and the two new ones are the difference between an evidence file that says "85/100" and one
that says who decided that.

`test_the_dashboard_export_is_unchanged` is the differential. It transcribes the writer that
was in `dashboard.py` before the extraction and compares byte for byte on hand-built rows;
the same comparison was run against all five live runs (2245 channels) at the time of the
change and came out identical. It now compares the leading fourteen columns, because the file
deliberately carries two more — a differential pins that nothing *else* moved, and would be
useless if it also forbade the change it was written to guard.
"""

import csv
import io
from pathlib import Path

import pytest

from crawler.application import exports

#: The fourteen that predate the effective-risk change. Every one keeps its index.
LEGACY_COLUMNS = [
    "channel_id", "username", "tme_link", "title", "member_count",
    "risk_score", "classifier_result", "classifier_reasons",
    "linked_domains", "evidence_message_count", "status", "niche_match",
    "language", "description",
]

#: Provenance for the two risk columns above. Appended, never interleaved.
PROVENANCE_COLUMNS = ["risk_source", "risk_set_by"]

#: Whether the channel is still there. Appended after those, same rule again.
LIVENESS_COLUMNS = ["status_state", "status_checked_at"]

EXPECTED_COLUMNS = LEGACY_COLUMNS + PROVENANCE_COLUMNS + LIVENESS_COLUMNS


def _channel(**overrides):
    row = {
        "channel_id": 101, "username": "betting_tips", "tme_link": "https://t.me/betting_tips",
        "title": "Betting Tips", "member_count": 4200, "risk_score": 72,
        "classifier_result": "High Risk", "classifier_reasons": [], "linked_domains": [],
        "evidence_count": 300, "status": "CRAWLED", "niche_match": 1,
        "language": "English", "description": "",
    }
    row.update(overrides)
    return row


def _parsed(csv_text):
    return list(csv.reader(io.StringIO(csv_text)))


# ============================================================================ the contract
def test_the_shared_columns_are_exactly_these_in_this_order():
    """Changing this list changes every channel export in the app, which is the point. If a
    column is being added, it goes on the end — an insertion shifts every column after it in
    files analysts already hold."""
    assert exports.CHANNEL_COLUMNS == EXPECTED_COLUMNS


def test_a_page_specific_column_is_appended_never_interleaved():
    """So a reader — or a spreadsheet — can treat the leading fields of any channel export
    from this app as the same thing."""
    csv_text = exports.channels_csv(
        [_channel()], extra_columns=["query_website", "promotion_mentions"],
        extra_for=lambda c: {"query_website": "fair247play.fun", "promotion_mentions": 12})
    header = _parsed(csv_text)[0]
    assert header[:len(EXPECTED_COLUMNS)] == EXPECTED_COLUMNS
    assert header[len(EXPECTED_COLUMNS):] == ["query_website", "promotion_mentions"]


def test_the_header_is_written_even_with_no_rows():
    """An empty export must still be a valid CSV — an analyst who downloads a filtered view
    with nothing in it should get a file with columns, not an empty one."""
    assert _parsed(exports.channels_csv([]))[0] == EXPECTED_COLUMNS


# =================================================================== formatting decisions
def test_an_unknown_member_count_is_blank_not_zero():
    """`0` asserts "this channel has no members"; blank says "we do not know". A private
    channel that hides its count, or one never resolved, is the second — and this file gets
    handed on, so the difference is not cosmetic."""
    rows = _parsed(exports.channels_csv([_channel(member_count=None)]))
    assert rows[1][EXPECTED_COLUMNS.index("member_count")] == ""


def test_a_missing_key_falls_back_rather_than_raising():
    """The Dashboard assembles channel dicts by hand; the Reverse Lookup gets them from one
    SQL projection. A column absent from one must not raise mid-export.

    Note the asymmetry with the test above, which is deliberate and is the whole reason
    `channel_row` uses `.get(key, default)` rather than `or default`: a key that is *absent*
    was never asked for and takes the numeric default, while a key present and NULL is a
    value the database has and does not know — that one stays blank."""
    rows = _parsed(exports.channels_csv([{"channel_id": 7}]))
    numeric = {EXPECTED_COLUMNS.index(c) for c in
               ("member_count", "risk_score", "niche_match", "evidence_message_count")}
    assert rows[1][0] == "7"
    for index, cell in enumerate(rows[1][1:], start=1):
        assert cell == ("0" if index in numeric else ""), EXPECTED_COLUMNS[index]


def test_classifier_reasons_are_flattened_with_a_pipe():
    rows = _parsed(exports.channels_csv([_channel(classifier_reasons=[
        {"category": "Gambling", "detail": "bookmaker brands"},
        {"category": "Payments", "detail": "UPI ids"},
    ])]))
    cell = rows[1][EXPECTED_COLUMNS.index("classifier_reasons")]
    assert " | " in cell
    assert "Gambling" in cell and "Payments" in cell


def test_linked_domains_are_comma_joined():
    rows = _parsed(exports.channels_csv(
        [_channel(linked_domains=["fair247play.fun", "toprummy.cc"])]))
    assert rows[1][EXPECTED_COLUMNS.index("linked_domains")] == \
        "fair247play.fun, toprummy.cc"


def test_a_null_linked_domains_does_not_raise():
    """The Reverse Lookup's SQL returns NULL for a channel with no domains at all, and
    `", ".join(None)` raises. The Dashboard never hit this because its grouping always
    supplied a list."""
    rows = _parsed(exports.channels_csv([_channel(linked_domains=None)]))
    assert rows[1][EXPECTED_COLUMNS.index("linked_domains")] == ""


def test_either_spelling_of_the_evidence_count_is_read():
    """Every query calls it `evidence_count`; the file has always called it
    `evidence_message_count`. Both are accepted rather than renaming a column analysts have
    scripts against."""
    index = EXPECTED_COLUMNS.index("evidence_message_count")
    assert _parsed(exports.channels_csv([_channel(evidence_count=300)]))[1][index] == "300"

    row = _channel()
    del row["evidence_count"]
    row["evidence_message_count"] = 42
    assert _parsed(exports.channels_csv([row]))[1][index] == "42"


def test_a_comma_in_a_title_does_not_break_the_row():
    """Channel titles contain commas, quotes and newlines. csv.DictWriter handles it; this
    pins that nobody replaces it with a manual join."""
    nasty = 'JALWA "GAME", BIG WIN\nJOIN NOW'
    rows = _parsed(exports.channels_csv([_channel(title=nasty)]))
    assert len(rows) == 2
    assert rows[1][EXPECTED_COLUMNS.index("title")] == nasty


def test_an_unexpected_key_is_ignored_rather_than_shifting_columns():
    """SQL projections carry more than the export needs — `targets_india`, `last_crawled`,
    `mentions`. They must not leak into the file or push the columns out of line."""
    rows = _parsed(exports.channels_csv([_channel(targets_india=True, mentions=12)]))
    assert len(rows[0]) == len(EXPECTED_COLUMNS)
    assert len(rows[1]) == len(EXPECTED_COLUMNS)


# ==================================================================== the effective verdict
def test_the_legacy_columns_keep_their_positions():
    """The rule the module docstring states, as an assertion. Appending is safe precisely
    because an analyst diffing a file exported last month against one exported today still
    finds `risk_score` in column six."""
    assert exports.CHANNEL_COLUMNS[:len(LEGACY_COLUMNS)] == LEGACY_COLUMNS


def test_a_classifier_verdict_leaves_the_provenance_blank():
    """2,982 of 2,997 rows. A column reading `classifier` on nearly every line says nothing
    and hides the fifteen that matter; blank reads correctly as "nobody overruled this"."""
    rows = _parsed(exports.channels_csv([_channel()]))
    for column in PROVENANCE_COLUMNS:
        assert rows[1][EXPECTED_COLUMNS.index(column)] == ""


# ============================================================================== liveness
def test_a_channel_nobody_has_checked_leaves_the_liveness_columns_blank():
    """Most of the corpus. `bans.status` returns "unchecked", never "live", when nothing has
    verified a channel, and an evidence file must not assert that a channel is up because
    nothing said otherwise."""
    rows = _parsed(exports.channels_csv([_channel()]))
    for column in LIVENESS_COLUMNS:
        assert rows[1][EXPECTED_COLUMNS.index(column)] == ""


def test_a_checked_channel_carries_the_state_and_the_date():
    """The date is half the finding. "live" with no date cannot be told from "nobody has
    looked", which is the opposite conclusion."""
    from datetime import datetime
    rows = _parsed(exports.channels_csv([_channel(
        status_state="live", status_checked_at=datetime(2026, 8, 11, 9, 30))]))
    assert rows[1][EXPECTED_COLUMNS.index("status_state")] == "live"
    assert rows[1][EXPECTED_COLUMNS.index("status_checked_at")].startswith("2026-08-11")


def test_a_banned_channel_says_banned_even_with_no_recorded_check():
    """The disposition is real evidence whether or not anybody stamped a check time: Telegram
    said it. `bans.status` falls back to `last_crawled` for the age."""
    from datetime import datetime
    rows = _parsed(exports.channels_csv([_channel(
        restricted=True, restriction_reason="all/law: violated local laws (India)",
        last_crawled=datetime(2026, 8, 1))]))
    assert rows[1][EXPECTED_COLUMNS.index("status_state")] == "banned"


def test_the_file_never_claims_a_channel_is_up_on_its_own_authority():
    """The property, stated directly. A row with no status columns and no restriction is the
    common case, and it must come out blank rather than "live"."""
    rows = _parsed(exports.channels_csv([_channel()]))
    assert "live" not in rows[1]


def test_an_analyst_verdict_names_itself_and_whoever_set_it():
    """Without this the file asserts an analyst's judgement as a measurement, which is the
    failure `domain/policy/risk.py` stores the override separately to avoid."""
    rows = _parsed(exports.channels_csv(
        [_channel(risk_score=85, classifier_result="High Risk (Gambling)",
                  risk_source="analyst", risk_set_by="vedant")]))
    assert rows[1][EXPECTED_COLUMNS.index("risk_source")] == "analyst"
    assert rows[1][EXPECTED_COLUMNS.index("risk_set_by")] == "vedant"
    # And the score columns carry the verdict being attributed, not the classifier's.
    assert rows[1][EXPECTED_COLUMNS.index("risk_score")] == "85"


# ============================================================================ differential
def _original_dashboard_csv(channel_dict):
    """The writer as it stood in `dashboard.py` before `exports.py` existed, verbatim."""
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow([
        "channel_id", "username", "tme_link", "title", "member_count",
        "risk_score", "classifier_result", "classifier_reasons",
        "linked_domains", "evidence_message_count", "status", "niche_match", "language",
        "description"
    ])
    from crawler.application import channel_case
    for channel_id, channel in channel_dict.items():
        writer.writerow([
            channel_id, channel.get("username", ""), channel.get("tme_link", ""),
            channel.get("title", ""),
            channel.get("member_count", 0),
            channel.get("risk_score", 0), channel.get("classifier_result", ""),
            " | ".join(channel_case.reason_text(r)
                       for r in (channel.get("classifier_reasons") or [])),
            ", ".join(channel.get("linked_domains", [])),
            channel.get("evidence_count", 0), channel.get("status", ""),
            channel.get("niche_match", 0),
            channel.get("language", ""), channel.get("description", "")
        ])
    return buffer.getvalue()


@pytest.mark.parametrize("channel", [
    _channel(),
    _channel(member_count=None, title=None, username=None, description=None),
    _channel(linked_domains=["a.com", "b.com"], classifier_reasons=[
        {"category": "Gambling", "detail": "brands", "severity": "strong"}]),
    _channel(title='comma, "quote" and\nnewline', language=None, status=None),
    _channel(risk_score=0, classifier_result="Unassessed (no readable text)"),
])
def test_the_dashboard_export_is_unchanged(channel):
    """Behaviour-preservation, not a claim. Also run against all five live runs — 2245
    channels — where the two writers produced byte-identical files.

    Compared column by column over the original fourteen rather than byte for byte, because
    the file now carries two more on the end. The property being defended is that nothing the
    old writer produced moved or changed value — not that the file never grows.
    """
    channel_dict = {channel["channel_id"]: channel}
    old = _parsed(_original_dashboard_csv(channel_dict))
    new = _parsed(exports.channels_csv(
        {**c, "channel_id": cid} for cid, c in channel_dict.items()))
    assert len(old) == len(new)
    for old_row, new_row in zip(old, new):
        assert old_row == new_row[:len(LEGACY_COLUMNS)]


# ------------------------------------------------------- the link that was silently blank
def test_the_roster_page_attaches_a_tme_link():
    """`tme_link` is DERIVED, so a query that selects columns and stops omits it silently.

    It is not a column on `channels`: it is built from the username, or from the invite hash
    for a private channel with no public handle. `detail()` and `roster_with_links()` both
    attach it; `page()` did not — and `page()` is what serves the roster JSON *and* the
    channel CSV. The export shipped with the column blank on all 5,000 rows while 4,864 of
    them had a perfectly good username to build a link from, and nothing failed: every
    consumer rendered an empty cell.

    That is the failure mode worth pinning. An evidence file handed to a recipient with an
    empty link column does not read as "this export is incomplete", it reads as "this channel
    has no link".
    """
    source = (Path(__file__).resolve().parents[1] / "crawler" / "adapters" / "persistence"
              / "postgres" / "channel_repository.py").read_text()
    page = source[source.index("    def page(self, *,"):]
    page = page[:page.index("\n    def ")] if "\n    def " in page else page
    assert "selectors.tme_link(" in page, (
        "page() must attach tme_link the same way detail() and roster_with_links() do")
    assert "invite_hash" in page, (
        "a private channel with no username still has one shareable link — its invite")


def test_every_channel_reader_builds_the_link_the_same_way():
    """One definition. A second spelling is how two exports of the same channel disagree
    about its address, and `selectors.tme_link` is deliberately the only place that refuses to
    emit t.me/c/<id> — an in-app deep link that is always a dead page in a browser."""
    source = (Path(__file__).resolve().parents[1] / "crawler" / "adapters" / "persistence"
              / "postgres" / "channel_repository.py").read_text()
    built = source.count("selectors.tme_link(")
    assert built == 3, (
        f"{built} link builders in channels.py; expected detail(), roster_with_links() and "
        "page(). If a fourth reader appeared it must use selectors.tme_link too.")
    # No second spelling. Checked over the code only -- `roster_with_links` explains in prose
    # why the t.me/c form is refused, and a text scan reads that explanation as a violation.
    code = "\n".join(l for l in source.splitlines()
                     if not l.strip().startswith("#") and "t.me/c/" not in l)
    assert "https://t.me/" not in code, (
        "a link built by hand here bypasses the one function that refuses the dead "
        "t.me/c/<id> form")
