"""Crawl failure classification.

The distinction these types exist to make is **retry or give up**, and getting it wrong is
expensive in both directions: retrying a dead username forever burns the API budget that
finds real channels, and treating a transient failure as permanent silently abandons a
channel. So the hierarchy is asserted rather than assumed, because `except` clauses elsewhere
depend on it.
"""

import pytest

from crawler.domain.errors import (
    ChannelPrivate,
    CrawlError,
    FloodWait,
    PermanentCrawlError,
    RetryableCrawlError,
    error_reason,
)


def test_a_caller_can_catch_either_kind_with_the_base_class():
    for error in (RetryableCrawlError("x"), PermanentCrawlError("x"),
                  ChannelPrivate("x"), FloodWait(5)):
        assert isinstance(error, CrawlError)


def test_retryable_and_permanent_are_not_interchangeable():
    """An `except RetryableCrawlError` must not swallow a permanent failure, or a dead
    username would be retried until the queue is exhausted."""
    assert not isinstance(PermanentCrawlError("x"), RetryableCrawlError)
    assert not isinstance(RetryableCrawlError("x"), PermanentCrawlError)


def test_channel_private_is_permanent_so_the_read_is_not_retried():
    """Reading a private channel can only keep failing; the answer is to queue a join."""
    assert isinstance(ChannelPrivate("x"), PermanentCrawlError)
    assert not isinstance(ChannelPrivate("x"), RetryableCrawlError)


def test_a_flood_wait_is_retryable_and_carries_telegrams_own_delay():
    """Ignoring the supplied figure and retrying sooner is how limited becomes banned."""
    error = FloodWait(600)
    assert isinstance(error, RetryableCrawlError)
    assert error.delay_seconds == 600
    assert error.seconds == 600
    assert "600" in str(error)


def test_a_flood_wait_message_can_be_overridden_without_losing_the_delay():
    error = FloodWait(30, "slow down on @agnesodds1")
    assert error.delay_seconds == 30
    assert str(error) == "slow down on @agnesodds1"


def test_a_retryable_error_without_a_delay_leaves_the_choice_to_the_caller():
    """The domain has no business reading config.RETRY_DELAY_SECONDS, so None means
    'caller decides' rather than 'retry immediately'."""
    assert RetryableCrawlError("transient").delay_seconds is None


@pytest.mark.parametrize("error", [
    RetryableCrawlError("a"), PermanentCrawlError("b"), ChannelPrivate("c"), FloodWait(1),
])
def test_every_error_carries_a_readable_message(error):
    """These end up in worker logs an operator reads to work out what happened."""
    assert str(error).strip()


# ---------------------------------------------------------- error_reason
# Moved here from worker.py, which re-exports it as `_error_reason` because
# tests/test_task_errors.py calls it by that name and it is raised and caught throughout
# that module. The full matrix (length cap, newline collapsing, DB round trip) stays there;
# these pin the pure function directly now that it is reachable without a worker or a
# database at all.

class _Bare(Exception):
    """An exception whose message is empty — the case that would store a blank."""


def test_error_reason_falls_back_to_the_class_name_when_the_message_is_empty():
    assert error_reason(_Bare()) == "_Bare"


def test_error_reason_names_the_class_alongside_the_message():
    assert (error_reason(ValueError("could not find the input entity"))
            == "ValueError: could not find the input entity")


def test_error_reason_does_not_repeat_a_message_that_is_already_the_class_name():
    assert error_reason(_Bare("_Bare")) == "_Bare"
