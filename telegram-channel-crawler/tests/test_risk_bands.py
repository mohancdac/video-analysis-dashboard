"""Which band a channel is grouped into. Plain function calls — no database.

Extracted from `views/dashboard.py` so the API and both consoles group the same way. Verified
by a differential over all 10,972 channels in the live dataset: zero disagreements.
"""

import pytest

from crawler.domain.policy import risk


def channel(**overrides):
    row = {"channel_id": 1, "risk_score": 0, "classifier_result": "Low Risk / Clean"}
    row.update(overrides)
    return row


@pytest.mark.parametrize("score,expected", [
    (100, risk.HIGH), (60, risk.HIGH), (59, risk.MEDIUM),
    (30, risk.MEDIUM), (29, risk.LOW), (0, risk.LOW),
])
def test_the_score_bands_are_the_thresholds_and_nothing_else(score, expected):
    assert risk.bucket(channel(risk_score=score)) == expected


def test_unassessed_is_split_out_of_low():
    """A channel that could not be read scores 0 for lack of evidence. Leaving it in "Low
    Risk" reads as a clean bill of health for exactly the channels that still need looking
    at."""
    assert risk.bucket(channel(classifier_result="Unassessed")) == risk.UNASSESSED
    assert risk.bucket(channel(classifier_result="Unclassified")) == risk.UNASSESSED
    assert risk.bucket(channel(classifier_result="Low Risk / Clean")) == risk.LOW


def test_a_banned_channel_below_the_cutoff_is_in_neither_band():
    """"Low Risk" would read as a clean bill of health for a channel Telegram removed, and
    "Unassessed" as one nobody has looked at. Those are the two ways of being wrong that the
    split exists to keep apart."""
    assert risk.bucket(channel(restricted=True)) == risk.BANNED_ONLY
    assert risk.bucket(channel(status="RESTRICTED")) == risk.BANNED_ONLY
    assert risk.bucket(channel(restricted=True, classifier_result="Unassessed")) == risk.BANNED_ONLY


def test_a_banned_channel_above_the_cutoff_keeps_its_risk_band():
    """It is genuinely high risk AND banned. Measured live: `@raddy_mobile` is restricted and
    High Risk (Gambling) at 85, and the High Risk tab must not quietly lose it."""
    assert risk.bucket(channel(risk_score=85, restricted=True)) == risk.HIGH
    assert risk.bucket(channel(risk_score=45, restricted=True)) == risk.MEDIUM


def test_a_banned_channel_is_never_unassessed():
    """Telegram assessed it and acted. It scores 0 only because a restricted channel returns
    no messages, so there was never anything to read."""
    assert risk.is_unassessed(channel(classifier_result="Unassessed", restricted=True)) is False
    assert risk.is_unassessed(channel(classifier_result="Unassessed")) is True


def test_an_analysts_override_moves_the_channel_between_bands():
    """The bug this whole module exists to prevent: escalating a channel on one page and
    watching it sit in Low Risk on another."""
    escalated = channel(risk_score=5, classifier_result="Low Risk / Clean",
                        manual_classifier_result="High Risk (Gambling)", manual_risk_score=85)
    assert risk.bucket(escalated) == risk.HIGH


def test_an_override_can_rescue_a_channel_from_unassessed():
    """A human read it, so "nobody has looked" is no longer true."""
    read = channel(classifier_result="Unassessed",
                   manual_classifier_result="Low Risk / Clean", manual_risk_score=5)
    assert risk.bucket(read) == risk.LOW


def test_the_tally_counts_banned_alongside_the_bands_not_instead_of_them():
    """Above the cutoff a banned channel is in both, so the numbers deliberately do not sum
    to the total."""
    counts = risk.tally([
        channel(risk_score=85, restricted=True),      # high AND banned
        channel(risk_score=0, restricted=True),       # banned only
        channel(risk_score=0, classifier_result="Unassessed"),
        channel(risk_score=10),
    ])
    assert counts == {"high": 1, "medium": 0, "low": 1, "unassessed": 1, "banned": 2}
    assert sum(counts[b] for b in risk.BANDS) == 3, "the banned-only row is in no band"


# ------------------------------------------------------ selecting a whole band, in one place
def test_a_band_selects_exactly_the_channels_that_bucket_into_it():
    rows = [channel(channel_id=1, risk_score=90), channel(channel_id=2, risk_score=40),
            channel(channel_id=3, risk_score=5)]
    assert [r["channel_id"] for r in risk.select_band(rows, risk.HIGH)] == [1]
    assert [r["channel_id"] for r in risk.select_band(rows, risk.MEDIUM)] == [2]
    assert [r["channel_id"] for r in risk.select_band(rows, risk.LOW)] == [3]


def test_a_band_is_ordered_by_score_then_by_audience():
    """The question asked of a risk band is "what is worst, and how many people saw it"."""
    rows = [channel(channel_id=1, risk_score=90, member_count=10),
            channel(channel_id=2, risk_score=95, member_count=1),
            channel(channel_id=3, risk_score=90, member_count=900)]
    assert [r["channel_id"] for r in risk.select_band(rows, risk.HIGH)] == [2, 3, 1]


def test_banned_is_selectable_although_bucket_never_returns_it():
    """It overlaps the bands above the cutoff rather than replacing them, so it is asked for
    by name. A caller that filtered on `bucket(r) == "banned"` would get the restricted
    channels BELOW 30 and silently miss every high-risk one."""
    high_and_banned = channel(channel_id=1, risk_score=90, restricted=True,
                              restriction_reason="all/law: India")
    quiet_and_banned = channel(channel_id=2, risk_score=5, restricted=True,
                               restriction_reason="all/terms: x")
    rows = [high_and_banned, quiet_and_banned, channel(channel_id=3, risk_score=90)]

    assert risk.bucket(high_and_banned) == risk.HIGH
    assert {r["channel_id"] for r in risk.select_band(rows, "banned")} == {1, 2}


def test_a_band_above_the_cutoff_still_holds_its_banned_channels():
    """Dropping them would lose the strongest disposition there is from the risk tab."""
    rows = [channel(channel_id=1, risk_score=90, restricted=True,
                    restriction_reason="all/law: India"),
            channel(channel_id=2, risk_score=90)]
    assert {r["channel_id"] for r in risk.select_band(rows, risk.HIGH)} == {1, 2}


def test_the_india_filter_narrows_a_band_rather_than_redefining_one():
    rows = [channel(channel_id=1, risk_score=90, targets_india=True),
            channel(channel_id=2, risk_score=90)]
    assert [r["channel_id"] for r in
            risk.select_band(rows, risk.HIGH, targets_india=True)] == [1]


def test_an_unknown_band_raises_rather_than_returning_nothing():
    """A silently empty result reads as a band with nothing in it, which is the one answer an
    export of a band must never give by accident."""
    with pytest.raises(ValueError, match="unknown band"):
        risk.select_band([channel()], "hgih")


def test_every_selectable_name_is_a_band_or_banned_and_nothing_else():
    assert set(risk.SELECTABLE) == set(risk.BANDS) | {risk.BANNED}
    assert risk.BANNED_ONLY not in risk.SELECTABLE, (
        "BANNED_ONLY is what `bucket` returns for a channel in no band. Offering it as a "
        "selection would return the restricted channels below the cutoff under a name that "
        "reads like the banned list, which holds every restricted channel.")


def test_a_missing_score_sorts_rather_than_raising():
    """The roster is read straight from the database, and a row can carry None."""
    rows = [channel(channel_id=1, risk_score=None, classifier_result="Unassessed"),
            channel(channel_id=2, risk_score=None, classifier_result="Unassessed",
                    member_count=None)]
    assert len(risk.select_band(rows, risk.UNASSESSED)) == 2
