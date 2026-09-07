"""Rules for handing OCR work to machines that may vanish mid-task.

A desktop is something with a lid. Correctness cannot depend on a worker calling anything back,
so the tests that matter are the ones about a lease expiring and a bad blob being given up on
— not the happy path.
"""

from datetime import datetime, timedelta

import pytest

from crawler.domain.policy import ocr_queue as q

NOW = datetime(2026, 8, 3, 12, 0, 0)


def _row(state=q.PENDING, attempts=0, leased_until=None):
    return {"ocr_state": state, "attempts": attempts, "leased_until": leased_until}


# ================================================================================= batching
@pytest.mark.parametrize("asked,expected", [
    (1, 1), (20, 20), (50, 50),
    (10_000, q.MAX_BATCH),          # misconfigured, not hostile: clamp, don't refuse
    (0, q.DEFAULT_BATCH), (-5, q.DEFAULT_BATCH),
    (None, q.DEFAULT_BATCH), ("abc", q.DEFAULT_BATCH), ("30", 30),
])
def test_batch_sizes_are_clamped_not_rejected(asked, expected):
    assert q.clamp_batch(asked) == expected


def test_the_default_batch_is_within_the_maximum():
    assert q.DEFAULT_BATCH <= q.MAX_BATCH


# =================================================================================== leases
def test_a_lease_runs_from_now():
    assert q.lease_until(NOW, seconds=600) == NOW + timedelta(minutes=10)


def test_a_held_task_is_not_claimable_until_its_lease_lapses():
    held = _row(q.LEASED, leased_until=NOW + timedelta(minutes=5))
    assert not q.may_claim(held, NOW)
    assert q.may_claim(held, NOW + timedelta(minutes=6))


def test_a_task_whose_worker_vanished_becomes_claimable_again():
    """The whole reason leases exist: one closed laptop must not strand work forever."""
    stranded = _row(q.LEASED, leased_until=NOW - timedelta(seconds=1))
    assert q.may_claim(stranded, NOW)


def test_a_row_with_no_lease_is_never_considered_held():
    assert q.is_lease_expired(None, NOW)


def test_the_lease_is_comfortably_longer_than_the_work():
    """A lease shorter than the work means two desktops OCR the same image; a lease that is
    too long only delays a retry. Given the asymmetry, err long."""
    assert q.LEASE_SECONDS >= 5 * 60


# ================================================================================ claiming
def test_a_pending_task_is_claimable():
    assert q.may_claim(_row(), NOW)


@pytest.mark.parametrize("state", [q.DONE, q.SKIPPED, q.FAILED])
def test_terminal_states_are_never_handed_out_again(state):
    """Re-examining one needs a deliberate requeue, not a worker happening to ask."""
    assert not q.may_claim(_row(state), NOW)


def test_a_task_out_of_attempts_is_not_handed_out_even_while_pending():
    """An image that defeats three desktops would otherwise consume the pool forever."""
    assert not q.may_claim(_row(q.PENDING, attempts=q.MAX_ATTEMPTS), NOW)


def test_nothing_is_claimable_from_a_missing_row():
    assert not q.may_claim(None, NOW)


# ================================================================================= failures
def test_a_failure_with_attempts_left_goes_back_to_the_queue():
    """A failure can be a half-downloaded blob or one desktop with a broken engine; another
    machine may well succeed."""
    assert q.next_state_after_failure(1) == q.PENDING


def test_a_failure_that_exhausts_the_budget_is_terminal():
    assert q.next_state_after_failure(q.MAX_ATTEMPTS) == q.FAILED
    assert q.next_state_after_failure(q.MAX_ATTEMPTS + 1) == q.FAILED


def test_the_attempt_budget_is_small_enough_to_bound_a_bad_blob():
    assert 1 < q.MAX_ATTEMPTS <= 5


# ===================================================================== cleaning submitted text
def test_empty_output_is_a_result_not_a_failure():
    """An image with no text in it is a finding."""
    assert q.clean_ocr_text("") == ""
    assert q.clean_ocr_text(None) == ""
    assert q.clean_ocr_text("   \n\n  ") == ""


def test_trailing_whitespace_and_margin_padding_are_collapsed():
    raw = "MAHADEV BOOK   \n\n\n\n\nDeposit 9876543210@ybl  \n\n\n"
    assert q.clean_ocr_text(raw) == "MAHADEV BOOK\n\nDeposit 9876543210@ybl"


def test_a_single_blank_line_survives_because_it_is_a_paragraph_break():
    assert q.clean_ocr_text("one\n\ntwo") == "one\n\ntwo"


def test_windows_line_endings_are_normalised():
    assert q.clean_ocr_text("a\r\nb") == "a\nb"


def test_absurd_output_is_truncated_rather_than_rejected():
    """An engine hallucinating on noise should not be able to write a novel into the row, but
    the beginning is usually still the real content."""
    result = q.clean_ocr_text("x" * (q.MAX_OCR_CHARS + 5000))
    assert len(result) == q.MAX_OCR_CHARS


def test_non_string_output_does_not_crash_the_submission():
    for junk in (42, b"bytes", [], {}):
        assert q.clean_ocr_text(junk) == ""


# ================================================================================== workers
@pytest.mark.parametrize("name", ["desk-01", "ocr_box.2", "LabMachine7"])
def test_reasonable_worker_names_are_accepted(name):
    assert q.validate_worker_name(name) == name


@pytest.mark.parametrize("name", [
    "", "   ", None,
    "has space", "new\nline", "tab\there", "semi;colon",
    "x" * 100,
    "desk‑01",          # unicode hyphen look-alike
])
def test_worker_names_that_could_break_a_log_line_are_refused(name):
    with pytest.raises(q.OcrQueueError):
        q.validate_worker_name(name)


def test_a_worker_name_is_trimmed():
    assert q.validate_worker_name("  desk-01  ") == "desk-01"


# =================================================================================== status
def test_the_summary_counts_outstanding_work():
    summary = q.summarise({q.PENDING: 10, q.LEASED: 2, q.DONE: 100, q.FAILED: 1, q.SKIPPED: 7})
    assert summary["outstanding"] == 12
    assert summary["total"] == 120


def test_the_summary_copes_with_an_empty_queue():
    assert q.summarise({})["total"] == 0


def test_terminal_and_claimable_states_do_not_overlap():
    assert not set(q.CLAIMABLE_STATES) & set(q.TERMINAL_STATES)
