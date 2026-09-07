"""The window, translated into Telethon's own parameters.

This is the seam the whole feature rests on: a window that validates cleanly here and reaches
`iter_messages` wrong produces a fetch that succeeds and returns the wrong messages, which is
indistinguishable from an honest answer.
"""

from datetime import date, datetime, timezone

import pytest
from telethon.tl.types import (
    InputMessagesFilterDocument,
    InputMessagesFilterPhotos,
    InputMessagesFilterUrl,
)

from crawler.adapters.telegram import telethon_source as ts
from crawler.domain.policy import fetch_window as fw


# ---------------------------------------------------------------------------- the translation
def test_no_window_means_no_extra_parameters():
    """An ordinary crawl pass must call Telethon exactly as it always did."""
    assert ts.telethon_kwargs(None) == {}


def test_a_plain_depth_adds_nothing_either():
    """`limit` is passed separately by the caller, so a depth-only window is still no kwargs."""
    assert ts.telethon_kwargs(fw.build(500)) == {}


def test_oldest_first_becomes_reverse():
    assert ts.telethon_kwargs(fw.build(500, oldest_first=True)) == {"reverse": True}


def test_a_date_becomes_offset_date_as_an_aware_datetime():
    kwargs = ts.telethon_kwargs(fw.build(500, before_date=date(2026, 5, 1)))
    assert kwargs["offset_date"] == datetime(2026, 5, 1, tzinfo=timezone.utc)


def test_the_id_bounds_map_to_min_id_and_max_id():
    kwargs = ts.telethon_kwargs(fw.build(500, after_id=10, before_id=900))
    assert kwargs == {"min_id": 10, "max_id": 900}


def test_an_absent_id_bound_is_omitted_not_passed_as_none():
    """Telethon defaults `min_id`/`max_id` to 0, not None. A None reaches the request builder
    where an int is expected."""
    kwargs = ts.telethon_kwargs(fw.build(500, after_id=10))
    assert "max_id" not in kwargs
    assert kwargs["min_id"] == 10


def test_a_search_term_is_passed_through():
    assert ts.telethon_kwargs(fw.build(500, search="upi"))["search"] == "upi"


@pytest.mark.parametrize("kind,expected", [
    (fw.MEDIA_PHOTOS, InputMessagesFilterPhotos),
    (fw.MEDIA_FILES, InputMessagesFilterDocument),
    (fw.MEDIA_LINKS, InputMessagesFilterUrl),
])
def test_a_media_kind_becomes_the_matching_telegram_filter(kind, expected):
    assert ts.telethon_kwargs(fw.build(500, media=kind))["filter"] is expected


def test_every_media_kind_the_domain_offers_has_a_telegram_filter():
    """A kind the page offers and the adapter drops would return the whole history while the
    label said otherwise — the same failure as a selector kind declared but never projected."""
    for kind in fw.MEDIA_KINDS:
        if kind == fw.MEDIA_ANY:
            assert "filter" not in ts.telethon_kwargs(fw.build(500, media=kind))
        else:
            assert ts.telethon_kwargs(fw.build(500, media=kind)).get("filter") is not None


def test_the_stop_date_is_never_sent_to_telegram():
    """Telegram takes one date offset and has no lower bound. A `min_date=` would be silently
    ignored, and the read would run to the end of the channel."""
    kwargs = ts.telethon_kwargs(fw.build(500, stop_date=date(2020, 1, 1)))
    assert kwargs == {}


def test_a_full_window_translates_every_field_at_once():
    kwargs = ts.telethon_kwargs(fw.build(
        800, oldest_first=True, before_date=date(2026, 1, 1), stop_date=date(2026, 6, 1),
        after_id=5, before_id=9000, search="withdraw"))
    assert set(kwargs) == {"reverse", "offset_date", "min_id", "max_id", "search"}


# ------------------------------------------------------------------- the caller-side date stop
class FakeMessage:
    def __init__(self, when):
        self.date = when


def test_reading_newest_first_stops_at_a_message_older_than_the_bound():
    window = fw.build(500, stop_date=date(2026, 5, 1))
    assert ts._past_stop_date(FakeMessage(datetime(2026, 4, 30, tzinfo=timezone.utc)), window)
    assert not ts._past_stop_date(
        FakeMessage(datetime(2026, 5, 2, tzinfo=timezone.utc)), window)


def test_reading_oldest_first_stops_at_a_message_newer_than_the_bound():
    window = fw.build(500, oldest_first=True, stop_date=date(2026, 5, 1))
    assert ts._past_stop_date(FakeMessage(datetime(2026, 5, 2, tzinfo=timezone.utc)), window)
    assert not ts._past_stop_date(
        FakeMessage(datetime(2026, 4, 30, tzinfo=timezone.utc)), window)


def test_no_stop_date_never_ends_the_read():
    assert not ts._past_stop_date(
        FakeMessage(datetime(1999, 1, 1, tzinfo=timezone.utc)), fw.build(500))


def test_no_window_never_ends_the_read():
    assert not ts._past_stop_date(FakeMessage(datetime(1999, 1, 1, tzinfo=timezone.utc)), None)


def test_a_message_with_no_date_never_ends_the_read():
    """Losing the rest of a channel's history is far worse than reading a few messages that
    are then discarded."""
    assert not ts._past_stop_date(FakeMessage(None), fw.build(500, stop_date=date(2026, 5, 1)))


def test_a_naive_message_date_is_compared_rather_than_raising():
    """Comparing naive and aware datetimes raises TypeError, which inside the crawl loop would
    abort the whole channel."""
    window = fw.build(500, stop_date=date(2026, 5, 1))
    assert ts._past_stop_date(FakeMessage(datetime(2026, 4, 30)), window)
