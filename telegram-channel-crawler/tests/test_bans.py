"""Channels Telegram has already taken down.

Every reason string here is one that appears verbatim in the live data — the parser exists to
read Telegram's wording, so inventing plausible-looking inputs would test a format nobody
sends. The counts in the live corpus at the time of writing: 23 `all/law … (India)`, 10
Telegram terms, 3 Apple terms, 1 copyright, 1 porn.

What these protect:

* **A ban must never become a risk score.** It is an outcome, not an assessment, and putting
  it on the classifier's scale would invent a number for a channel that is already gone.
* **`classifier_result` must not be overwritten.** `frontier.GAMBLING_CLASSES` gates crawl
  expansion on it, and one restricted channel in the live data is also High Risk (Gambling) at
  85 — relabelling it would silently stop the crawl following its references.
* **The category must survive.** "Restricted under local law (India)" and "restricted" are
  different claims, and only the first is evidence of illegality.
"""

import pytest

from crawler.domain.policy import bans, frontier

INDIA_CHANNEL = "all/law: This channel can’t be displayed because it violated local laws (India)."
INDIA_GROUP = "all/law: This group can’t be displayed because it violated local laws (India)."
TG_TERMS = "all/terms: This channel can’t be displayed because it violated Telegram's Terms of Service."
APPLE = "ios/appleterms: Unfortunately, this channel couldn't be displayed on your device."
COPYRIGHT = "ios/copyright: This channel is unavailable due to copyright infringement."
PORN = ("all/porn: Sorry, this group is temporarily inaccessible in your country to give its "
        "moderators time to clean up after users who posted pornographic content. We will "
        "reopen the group as soon as order is restored.")


def _channel(reason=INDIA_CHANNEL, **over):
    row = {"channel_id": 1, "username": "x", "restricted": True, "status": "RESTRICTED",
           "restriction_reason": reason, "risk_score": 0,
           "classifier_result": "Unclassified", "evidence_count": 0}
    row.update(over)
    return row


# --------------------------------------------------------------------------- parsing
def test_an_indian_legal_takedown_names_its_jurisdiction():
    ban = bans.parse(INDIA_CHANNEL)
    assert ban.category == bans.LAW
    assert ban.jurisdiction == "India"
    assert ban.targets_india
    assert ban.is_legal
    assert ban.label == "Local law (India)"


def test_the_group_wording_parses_identically_to_the_channel_wording():
    """Telegram says "group" or "channel" depending on the entity. Reading only one of them
    would drop 10 of the 23 Indian takedowns in the live data."""
    assert bans.parse(INDIA_GROUP) == bans.parse(INDIA_CHANNEL)


@pytest.mark.parametrize("reason,category", [
    (INDIA_CHANNEL, bans.LAW),
    (TG_TERMS, bans.TERMS),
    (APPLE, bans.APPLE_TERMS),
    (COPYRIGHT, bans.COPYRIGHT),
    (PORN, bans.PORN),
])
def test_every_reason_in_the_corpus_is_recognised(reason, category):
    assert bans.parse(reason).category == category


def test_telegrams_own_sentence_is_kept_verbatim():
    """It is quoted in reports. A paraphrase would be us asserting what Telegram said."""
    assert bans.parse(INDIA_CHANNEL).text.startswith("This channel can’t be displayed")
    assert bans.parse(INDIA_CHANNEL).raw == INDIA_CHANNEL


def test_an_unrecognised_shape_is_still_a_ban():
    """A channel is restricted whether or not we can parse the wording. Dropping it because
    Telegram changed its phrasing would quietly shrink the list."""
    ban = bans.parse("something we have never seen")
    assert ban is not None
    assert ban.category == bans.UNKNOWN
    assert ban.text == "something we have never seen"


def test_no_reason_at_all_is_not_a_ban_on_its_own():
    assert bans.parse("") is None
    assert bans.parse(None) is None


# ------------------------------------------------------------- what a ban does NOT claim
def test_a_jurisdiction_is_only_claimed_when_telegram_stated_one():
    """The porn wording says "in your country" without naming it. Reading the crawling
    account's region into that would turn a fact about our vantage into a claim about the
    channel."""
    assert bans.parse(PORN).jurisdiction == ""
    assert not bans.parse(PORN).targets_india


def test_telegram_terms_is_not_a_legal_finding():
    ban = bans.parse(TG_TERMS)
    assert not ban.is_legal
    assert not ban.targets_india
    assert ban.label == "Telegram terms"


def test_an_apple_restriction_is_marked_as_platform_only():
    """Apple declining to display something on a platform this crawler does not run on is not
    a jurisdiction acting, and a report must not present it as one."""
    ban = bans.parse(APPLE)
    assert ban.platform_only
    assert not ban.is_legal


def test_a_legal_takedown_is_not_platform_only():
    assert not bans.parse(INDIA_CHANNEL).platform_only


# ------------------------------------------------------------------------- the list
def test_a_restricted_channel_is_on_the_list():
    assert bans.is_banned(_channel())


def test_the_flag_alone_is_enough_and_so_is_the_status():
    """The two disagree on a handful of rows in the live data. Requiring both would drop real
    takedowns off the list."""
    assert bans.is_banned(_channel(restricted=True, status="DONE"))
    assert bans.is_banned(_channel(restricted=False, status="RESTRICTED"))


def test_a_restricted_channel_with_no_reason_is_still_listed():
    ban = bans.of(_channel(restriction_reason=None))
    assert ban is not None
    assert ban.category == bans.UNKNOWN


def test_an_ordinary_channel_is_not_on_the_list():
    assert not bans.is_banned(_channel(restricted=False, status="DONE"))
    assert bans.of(_channel(restricted=False, status="DONE")) is None


def test_the_list_is_the_union_of_every_reason():
    """A channel removed under Telegram's or Apple's terms may be just as illegal here and
    simply tripped a different wire first — so it belongs on the list, with its reason."""
    rows = [_channel(r) for r in (INDIA_CHANNEL, TG_TERMS, APPLE, COPYRIGHT, PORN)]
    assert all(bans.is_banned(r) for r in rows)
    assert bans.summary(rows) == {bans.LAW: 1, bans.TERMS: 1, bans.APPLE_TERMS: 1,
                                  bans.COPYRIGHT: 1, bans.PORN: 1}


# ------------------------------------------------------------------------- ordering
def test_a_jurisdiction_acting_is_read_before_a_storefront_declining():
    rows = [_channel(APPLE, username="apple"), _channel(TG_TERMS, username="terms"),
            _channel(INDIA_CHANNEL, username="law")]
    assert [r["username"] for r in sorted(rows, key=bans.sort_key)] == ["law", "terms", "apple"]


def test_within_a_category_the_best_evidenced_comes_first():
    """A takedown we have messages for is one a report can actually describe."""
    rows = [_channel(INDIA_CHANNEL, username="thin", evidence_count=0),
            _channel(INDIA_CHANNEL, username="rich", evidence_count=400)]
    assert [r["username"] for r in sorted(rows, key=bans.sort_key)] == ["rich", "thin"]


def test_every_category_has_a_severity_position_and_a_label():
    for category in bans.LABELS:
        assert category in bans.SEVERITY
        assert bans.LABELS[category]


# ---------------------------------------------------------- the axes must stay separate
def test_a_ban_carries_no_score_at_all():
    """The whole design decision. A ban is an outcome; inventing a risk number for a channel
    that is already gone would put it on the classifier's scale."""
    ban = bans.parse(INDIA_CHANNEL)
    assert not hasattr(ban, "risk_score")
    assert not hasattr(ban, "score")


def test_nothing_here_reads_or_writes_the_classifier_result():
    """`frontier.GAMBLING_CLASSES` gates crawl expansion on `classifier_result`. A restricted
    channel that is also High Risk (Gambling) — there is one in the live data at 85 — would
    drop out of the expandable set if a ban relabelled it, silently stopping the crawl from
    following its references."""
    row = _channel(INDIA_CHANNEL, classifier_result="High Risk (Gambling)", risk_score=85)
    before = dict(row)
    assert bans.is_banned(row)
    assert row == before, "reading a ban must not mutate the channel"
    assert row["classifier_result"] in frontier.expandable_classes(30)


def test_a_banned_channel_keeps_whatever_the_classifier_decided():
    for verdict in ("Unclassified", "Low Risk / Clean", "High Risk (Gambling)"):
        row = _channel(INDIA_CHANNEL, classifier_result=verdict)
        assert bans.of(row).category == bans.LAW
        assert row["classifier_result"] == verdict


# ------------------------------------------------------------------------- liveness
from datetime import datetime, timedelta  # noqa: E402

NOW = datetime(2026, 8, 7, 12, 0)


def _checked(days_ago, **over):
    row = _channel(restricted=False, status="DONE", restriction_reason=None,
                   status_state=bans.LIVE,
                   status_checked_at=NOW - timedelta(days=days_ago))
    row.update(over)
    return row


def test_a_fresh_check_is_live_and_current():
    s = bans.status(_checked(1), now=NOW)
    assert s.state == bans.LIVE
    assert s.age_days == 1
    assert not s.is_stale
    assert s.is_known


def test_an_old_check_is_still_live_but_stale():
    """The state does not decay — nobody has said it went down. What decays is our right to
    quote it as current."""
    s = bans.status(_checked(bans.STALE_AFTER_DAYS + 1), now=NOW)
    assert s.state == bans.LIVE
    assert s.is_stale


def test_a_channel_nobody_checked_is_unchecked_not_live():
    """The failure this exists to prevent. Claiming a channel is up because nothing says
    otherwise is a confident wrong answer in a document that gets handed on."""
    s = bans.status(_channel(restricted=False, status="DONE", restriction_reason=None,
                             status_state=None, status_checked_at=None), now=NOW)
    assert s.state == bans.UNCHECKED
    assert not s.is_known
    assert s.is_stale


def test_a_successful_crawl_is_not_a_status_check():
    """A restricted channel serves an empty history with no error, so `last_crawled` says
    somebody read it, not that it was up."""
    row = _channel(restricted=False, status="DONE", restriction_reason=None,
                   status_state=None, status_checked_at=None, last_crawled=NOW)
    assert bans.status(row, now=NOW).state == bans.UNCHECKED


def test_a_ban_shows_through_even_without_a_recorded_state():
    """Every restriction in the data predates the status column — they were written by a
    resolve. Those channels must still read as banned."""
    row = _channel(INDIA_CHANNEL, status_state=None, status_checked_at=None,
                   last_crawled=NOW - timedelta(days=3))
    s = bans.status(row, now=NOW)
    assert s.state == bans.BANNED
    assert s.label == "Local law (India)"
    assert s.age_days == 3, "falls back to the crawl time rather than claiming it is current"


def test_a_recorded_state_wins_over_an_inferred_one():
    """`status_state` comes from a deliberate check; `restricted` may be a resolve side effect
    from months ago. A check that found the channel back up must not be overridden by a stale
    flag."""
    row = _channel(INDIA_CHANNEL, restricted=False, status="DONE",
                   restriction_reason=None, status_state=bans.LIVE,
                   status_checked_at=NOW)
    assert bans.status(row, now=NOW).state == bans.LIVE


def test_gone_is_not_reported_as_a_ban():
    """Telegram saying "there is nothing here" is not Telegram saying "this violated
    something", and a report must not upgrade one into the other."""
    row = _checked(0, status_state=bans.GONE, restriction_reason="UsernameNotOccupiedError")
    s = bans.status(row, now=NOW)
    assert s.state == bans.GONE
    assert s.label == "Gone"
    assert not bans.is_banned(row)


def test_every_state_has_a_label():
    for state in (bans.LIVE, bans.BANNED, bans.GONE, bans.UNCHECKED):
        assert bans.STATE_LABELS[state]


def test_the_ban_category_and_the_liveness_state_are_different_namespaces():
    """They briefly shared the name UNKNOWN with the same value, which is how a later edit
    swaps one for the other without any test noticing."""
    assert bans.UNCHECKED != bans.UNKNOWN
    assert bans.UNKNOWN not in bans.STATE_LABELS
    assert bans.UNCHECKED not in bans.LABELS


def test_status_never_mutates_the_channel():
    row = _checked(2)
    before = dict(row)
    bans.status(row, now=NOW)
    assert row == before


# ------------------------------------------------- naive database values against an aware now
# Postgres holds `status_checked_at` and `last_crawled` as `timestamp without time zone`, so
# psycopg2 returns them naive. `bans.status` had six callers passing two different conventions:
# four sent `datetime.now()` and worked, two sent `datetime.now(timezone.utc)` and raised
# `TypeError: can't subtract offset-naive and offset-aware datetimes`. Those two were
# `channel_report` and `search_report` -- so the page and the CSV were fine and only the PDF,
# Word and search-report downloads failed, for the 19.8% of channels carrying a status check.
# It presented as one analyst's machine being broken.
def test_a_naive_checked_at_survives_an_aware_now():
    from datetime import datetime, timezone
    row = {"status_state": "live", "status_checked_at": datetime(2026, 8, 10, 9, 0)}
    state = bans.status(row, now=datetime(2026, 8, 13, 9, 0, tzinfo=timezone.utc))
    assert state.age_days == 3


def test_a_naive_now_still_works():
    """The other four callers. Both conventions have to survive, or fixing one breaks them."""
    from datetime import datetime
    row = {"status_state": "live", "status_checked_at": datetime(2026, 8, 10, 9, 0)}
    assert bans.status(row, now=datetime(2026, 8, 13, 9, 0)).age_days == 3


def test_a_naive_value_is_read_as_utc_not_as_local_time():
    """The box runs IST. Relabelling a naive value as local would shift every age by 5h30m and,
    near a boundary, change what the page says about how stale a check is."""
    from datetime import datetime, timedelta, timezone
    checked = datetime(2026, 8, 13, 0, 30)                     # stored, meaning 00:30 UTC
    now = datetime(2026, 8, 13, 6, 0, tzinfo=timezone(timedelta(hours=5, minutes=30)))
    assert bans.status({"status_state": "live", "status_checked_at": checked},
                       now=now).age_days == 0


def test_a_naive_checked_at_is_read_as_server_local_time():
    """`status_checked_at` is written by Postgres `NOW()`, which renders in the server's zone.

    The earlier tests here asserted naive-means-UTC, which is wrong for every timestamp
    *column* in this database — only JSON payloads carry UTC. At day granularity a 5h30m error
    usually hides, which is why it survived; it shows at a boundary.
    """
    from datetime import datetime, timedelta, timezone
    now = datetime(2026, 8, 14, 6, 0, tzinfo=timezone.utc)
    # 20 hours before `now`, expressed the way the database would have stored it.
    checked = (now - timedelta(hours=20)).astimezone().replace(tzinfo=None)
    state = bans.status({"status_state": "live", "status_checked_at": checked}, now=now)
    assert state.age_days == 0, "20 hours is not a day, whatever the box's offset is"
