"""The fetch window: what an analyst may ask for, and what the answer may then claim.

Plain function calls, no database and no Telegram. The rule these exist to hold is
`is_representative` — a narrowed read must not re-score the channel — because the failure it
prevents is silent and points the wrong way: a channel would get *safer* the more precisely
somebody looked at it.
"""

from datetime import date, datetime, timezone

import pytest

from crawler.domain.policy import fetch_window as fw
from crawler.domain.policy.crawl_limits import MAX_REFETCH_MESSAGES


# ------------------------------------------------------------------------ the load-bearing rule
def test_a_plain_depth_read_may_re_score_the_channel():
    window = fw.build(500)
    assert window.is_representative
    assert not window.is_narrowed


def test_a_search_read_may_not_re_score_the_channel():
    """Telegram returns only the posts matching the term. Scoring that would replace a verdict
    drawn from a whole history with one drawn from the handful that said 'upi'."""
    window = fw.build(500, search="upi")
    assert window.is_narrowed
    assert not window.is_representative


def test_a_media_filtered_read_may_not_re_score_the_channel():
    window = fw.build(500, media=fw.MEDIA_FILES)
    assert not window.is_representative


@pytest.mark.parametrize("kwargs", [
    {"oldest_first": True},
    {"before_date": date(2026, 5, 1)},
    {"after_id": 100},
    {"before_id": 9000},
    {"stop_date": date(2020, 1, 1)},
])
def test_reading_less_of_the_history_is_still_the_history(kwargs):
    """A count, a direction, a date or an id range all read the history, just less of it. Only
    a search term or a media type reads something *else*, and only those suppress scoring."""
    assert fw.build(500, **kwargs).is_representative


# ------------------------------------------------------------------------------------ bounds
def test_depth_is_clamped_not_refused():
    window = fw.build(99_000)
    assert window.limit == MAX_REFETCH_MESSAGES


def test_a_clamp_is_reported_so_nobody_records_a_depth_that_did_not_happen():
    window = fw.build(99_000)
    note = fw.clamp_note(99_000, window)
    assert str(MAX_REFETCH_MESSAGES) in note.replace(",", "")
    assert "entire channel history" in note   # says how to actually go deeper


def test_an_honoured_depth_has_no_note():
    assert fw.clamp_note(500, fw.build(500)) == ""


def test_a_search_term_is_length_checked_rather_than_truncated():
    """Silently cutting a term returns a different set of messages from the one asked for,
    and nothing on the page would show that it happened."""
    with pytest.raises(fw.InvalidWindow):
        fw.build(500, search="x" * (fw.SEARCH_MAX + 1))


def test_an_unknown_media_kind_is_refused():
    with pytest.raises(fw.InvalidWindow):
        fw.build(500, media="apks")


# ------------------------------------------------------------------------- impossible windows
def test_an_inverted_id_range_is_refused():
    with pytest.raises(fw.InvalidWindow) as exc:
        fw.build(500, after_id=9000, before_id=100)
    assert "no room" in str(exc.value)


def test_adjacent_ids_hold_nothing_and_are_refused():
    """`after_id=1, before_id=2` reads like a small range and is empty by construction: both
    bounds reach Telethon as `min_id`/`max_id`, which are exclusive, so the window holds the
    ids strictly between them and there are none.

    Not hypothetical. Eight fetches were queued exactly this way against two channels; each
    returned zero messages, and because an id range is not a *narrowing* filter the classifier
    then ran on nothing and stamped both 0/100."""
    with pytest.raises(fw.InvalidWindow) as exc:
        fw.build(500, after_id=1, before_id=2)
    assert "no room" in str(exc.value)
    assert "3" in str(exc.value)        # tells you the smallest bound that would work


def test_a_range_with_exactly_one_message_in_it_is_allowed():
    """The boundary of the rule above: after_id=1, before_id=3 admits message 2."""
    window = fw.build(500, after_id=1, before_id=3)
    assert (window.after_id, window.before_id) == (1, 3)


def test_newest_first_needs_the_stop_date_earlier_than_the_start():
    with pytest.raises(fw.InvalidWindow):
        fw.build(500, before_date=date(2026, 1, 1), stop_date=date(2026, 6, 1))


def test_oldest_first_needs_the_stop_date_later_than_the_start():
    with pytest.raises(fw.InvalidWindow):
        fw.build(500, oldest_first=True, before_date=date(2026, 6, 1),
                 stop_date=date(2026, 1, 1))


def test_a_consistent_date_range_is_accepted_in_both_directions():
    assert fw.build(500, before_date=date(2026, 6, 1), stop_date=date(2026, 1, 1))
    assert fw.build(500, oldest_first=True, before_date=date(2026, 1, 1),
                    stop_date=date(2026, 6, 1))


def test_pinned_messages_do_not_combine_with_a_search():
    with pytest.raises(fw.InvalidWindow):
        fw.build(500, search="bonus", media=fw.MEDIA_PINNED)


# ---------------------------------------------------------------------------------- timezone
def test_a_bare_date_becomes_midnight_utc():
    """Naive, this would be read against the crawler box's zone (IST), putting every boundary
    five and a half hours out."""
    window = fw.build(500, before_date=date(2026, 5, 1))
    assert window.before_date == datetime(2026, 5, 1, tzinfo=timezone.utc)


def test_an_aware_datetime_is_converted_rather_than_relabelled():
    ist = timezone(offset=__import__("datetime").timedelta(hours=5, minutes=30))
    window = fw.build(500, before_date=datetime(2026, 5, 1, 5, 30, tzinfo=ist))
    assert window.before_date == datetime(2026, 5, 1, 0, 0, tzinfo=timezone.utc)


# ------------------------------------------------------------------------------- persistence
def test_a_plain_depth_serialises_exactly_as_the_queue_has_always_stored_it():
    """The compatibility guarantee. Anything reading `params` — the recent-fetches table, a
    script, an old worker — keeps seeing the shape it has always seen."""
    assert fw.build(3000).as_params() == {"limit": 3000}


def test_every_field_survives_a_round_trip():
    window = fw.build(1200, oldest_first=True, before_date=date(2026, 5, 1),
                      stop_date=date(2026, 6, 1), after_id=10, before_id=9000,
                      search="withdraw", media=fw.MEDIA_LINKS)
    assert fw.from_params(window.as_params()) == window


def test_a_task_queued_before_windows_existed_reads_as_an_ordinary_fetch():
    window = fw.from_params({"limit": 800, "requested_by": "vedant"})
    assert window.limit == 800
    assert window.is_representative
    assert not window.oldest_first


def test_params_that_cannot_be_parsed_never_raise():
    """The worker calls this on a row it did not write. A cosmetic mistake in a JSON blob must
    not become a channel nobody ever reads."""
    window = fw.from_params({"limit": "not a number", "before_date": "the fifth of May",
                             "after_id": "x", "media": "nonsense", "search": "y" * 500},
                            default_limit=300)
    assert window.limit == 300
    assert window.before_date is None
    assert window.after_id is None
    assert window.media == fw.MEDIA_ANY
    assert window.search == ""


def test_one_bad_field_does_not_discard_a_good_one():
    window = fw.from_params({"limit": 900, "before_date": "rubbish", "search": "upi"})
    assert window.limit == 900
    assert window.search == "upi"


def test_from_params_tolerates_a_missing_blob():
    assert fw.from_params(None, default_limit=300).limit == 300


# -------------------------------------------------------------------------------- describing
def test_the_description_names_every_narrowing_that_was_applied():
    """This string is what the analyst reads before spending budget and what the audit stores.
    A narrowing missing from it is a narrowing nobody can review."""
    text = fw.build(1200, oldest_first=True, search="upi", media=fw.MEDIA_FILES,
                    before_date=date(2026, 5, 1)).describe()
    assert "1,200 messages" in text
    assert "oldest first" in text
    assert "upi" in text
    assert "files only" in text.lower()
    assert "2026-05-01" in text


# ============================================================== the whole history
def test_everything_has_no_limit_at_all():
    """The only uncapped setting, and only because it is a deliberate choice rather than a
    number that could be a slipped keystroke."""
    window = fw.build(500, everything=True)
    assert window.is_everything
    assert window.limit is None


def test_everything_ignores_whatever_number_was_in_the_box():
    assert fw.build(50, everything=True).limit is None


def test_everything_is_still_a_representative_read():
    """It is the *most* representative read there is."""
    assert fw.build(500, everything=True).is_representative


def test_everything_says_so_in_words():
    assert "every message" in fw.build(500, everything=True).describe()


def test_everything_is_stored_as_its_own_key_not_as_a_null_limit():
    """`params.get("limit") or default` reads a null and a missing key the same way, so a
    whole-history request stored as `{"limit": null}` would come back as 300 and read 300
    while the page said it was reading them all."""
    params = fw.build(500, everything=True).as_params()
    assert params == {"all": True}
    assert "limit" not in params


def test_everything_survives_the_round_trip():
    window = fw.build(500, everything=True, oldest_first=True)
    assert fw.from_params(window.as_params()) == window
    assert fw.from_params(window.as_params()).is_everything


def test_a_numbered_window_never_reads_back_as_everything():
    assert not fw.from_params({"limit": 300}).is_everything
    assert not fw.from_params({}).is_everything
    assert not fw.from_params({"limit": None}, default_limit=300).is_everything


def test_no_clamp_note_for_the_whole_history():
    assert fw.clamp_note(500, fw.build(500, everything=True)) == ""


# ================================================= text posts, attachments, or both
def test_the_default_keeps_everything():
    window = fw.build(500)
    assert window.content == fw.CONTENT_ANY
    assert window.accepts(has_text=True, has_media=False)
    assert window.accepts(has_text=False, has_media=True)
    assert window.accepts(has_text=True, has_media=True)


def test_text_only_keeps_a_plain_post():
    assert fw.build(500, content=fw.CONTENT_TEXT).accepts(has_text=True, has_media=False)


def test_text_only_KEEPS_a_captioned_image_and_reads_its_caption():
    """The behaviour that was wrong first time round. It selects on *having text*, not on
    having no attachment: on these channels the caption of a promotional image is routinely
    the only place a UPI id or a domain appears, so dropping the message to avoid the picture
    would discard the evidence in order to avoid the cost. Avoiding the cost is
    `download_media`, and the two are meant to be used together."""
    assert fw.build(500, content=fw.CONTENT_TEXT).accepts(has_text=True, has_media=True)


def test_text_only_drops_an_album_sibling_which_has_no_text():
    """A caption attaches to one message of an album; the rest arrive genuinely empty. Those
    are attachments with nothing to read, which is exactly what was excluded."""
    assert not fw.build(500, content=fw.CONTENT_TEXT).accepts(has_text=False, has_media=True)


def test_text_only_drops_a_bare_photo():
    assert not fw.build(500, content=fw.CONTENT_TEXT).accepts(has_text=False, has_media=True)


def test_text_only_pairs_with_skipping_the_downloads():
    """The combination the controls exist for: read every message that has readable text,
    including image captions, and spend nothing transferring the images. It was refused as
    meaningless under the old semantics."""
    window = fw.build(500, content=fw.CONTENT_TEXT, download_media=False)
    assert window.accepts(has_text=True, has_media=True)
    assert window.download_media is False


def test_text_only_combines_with_a_media_type_to_mean_captioned_ones():
    """Also refused under the old semantics, and meaningful under these: photos that carry a
    caption."""
    window = fw.build(500, content=fw.CONTENT_TEXT, media=fw.MEDIA_PHOTOS)
    assert window.accepts(has_text=True, has_media=True)


def test_attachments_only_keeps_anything_with_a_file():
    window = fw.build(500, content=fw.CONTENT_MEDIA)
    assert window.accepts(has_text=False, has_media=True)
    assert window.accepts(has_text=True, has_media=True)
    assert not window.accepts(has_text=True, has_media=False)


def test_a_content_filter_suppresses_re_scoring():
    """It changes `media_count` and the message set the classifier sees, so the sample is
    biased in exactly the way a media filter's is."""
    assert not fw.build(500, content=fw.CONTENT_TEXT).is_representative
    assert not fw.build(500, content=fw.CONTENT_MEDIA).is_representative


def test_a_content_filter_costs_no_extra_telegram_call():
    """It is applied here, not by Telegram, so it changes no request."""
    assert not fw.build(500, content=fw.CONTENT_TEXT).uses_search_api


def test_an_unknown_content_kind_is_refused():
    with pytest.raises(fw.InvalidWindow):
        fw.build(500, content="captions")


def test_the_content_choice_survives_the_round_trip():
    window = fw.build(500, content=fw.CONTENT_MEDIA)
    assert fw.from_params(window.as_params()).content == fw.CONTENT_MEDIA


# ================================================= skipping the downloads (the speed lever)
def test_downloading_is_the_default():
    assert fw.build(500).download_media is True
    assert "download" not in fw.build(500).describe()


def test_skipping_downloads_is_recorded_and_described():
    window = fw.build(500, download_media=False)
    assert window.download_media is False
    assert "attachments not downloaded" in window.describe()
    assert window.as_params()["download_media"] is False


def test_skipping_downloads_does_NOT_suppress_re_scoring():
    """The mirror of the narrowing rule, and just as important. Skipping transfers changes
    which bytes are stored, not which messages are read — the texts, the indicators, the edges
    and the media *count* are identical, and those are the classifier's whole input. Treating
    it as narrowing would refuse to score a read that is not biased at all."""
    window = fw.build(500, download_media=False)
    assert window.is_representative
    assert not window.is_narrowed


def test_skipping_downloads_keeps_every_message():
    window = fw.build(500, download_media=False)
    assert window.accepts(has_text=False, has_media=True)


def test_a_task_queued_before_this_existed_still_downloads():
    assert fw.from_params({"limit": 300}).download_media is True


def test_the_fastest_useful_combination_round_trips():
    """Read everything, skip the files. This is the setting the whole feature is for."""
    window = fw.build(0, everything=True, download_media=False)
    restored = fw.from_params(window.as_params())
    assert restored == window
    assert restored.is_everything and not restored.download_media
    assert restored.is_representative



# ---------------------------------------------------------- a window that can hold no messages
def test_before_message_one_is_refused():
    """Telegram numbers messages from 1, so "before message 1" holds nothing. It returns zero
    successfully, which is indistinguishable from a channel that has no messages — and the
    control defaults from the oldest stored id, so a channel nobody has read is exactly where
    this gets set by accident. Seen on a real analyst request, 2026-08-11."""
    with pytest.raises(fw.InvalidWindow) as exc:
        fw.build(500, before_id=1)
    assert "holds no messages" in str(exc.value)


def test_before_message_two_is_allowed():
    assert fw.build(500, before_id=2).before_id == 2


# ------------------------------------------------------- an empty read must not erase a verdict
# `is_representative` judges the *request*; `may_rescore` judges the request and its outcome
# together. A read of the newest 300 messages is perfectly representative right up until it
# comes back with nothing, and handing that nothing to the classifier scores the channel
# "Unclassified (0 Messages)" at 0/100 — erasing a real assessment while thousands of its
# messages sit in the database. Seen live on two analyst-requested channels.
def test_an_empty_read_may_not_rescore_a_channel_that_has_stored_messages():
    window = fw.build(500)
    assert window.is_representative           # the request was fine
    assert not fw.may_rescore(window, messages_read=0, messages_stored=2735)


def test_an_empty_read_of_a_genuinely_new_channel_still_scores():
    """Nothing stored means no verdict to protect, and "Unclassified (0 Messages)" is then the
    honest answer rather than an erasure. This is why the rule takes what is stored as an
    argument instead of assuming."""
    assert fw.may_rescore(fw.build(500), messages_read=0, messages_stored=0)


def test_a_normal_read_rescores():
    assert fw.may_rescore(fw.build(500), messages_read=300, messages_stored=2735)


@pytest.mark.parametrize("kwargs", [
    {"search": "upi"},
    {"media": fw.MEDIA_PHOTOS},
    {"content": fw.CONTENT_TEXT},
])
def test_a_narrowed_window_never_rescores_however_much_it_read(kwargs):
    """The older rule still holds and is not weakened by the new one."""
    window = fw.build(500, **kwargs)
    assert not fw.may_rescore(window, messages_read=4957, messages_stored=0)
