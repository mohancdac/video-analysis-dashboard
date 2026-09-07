"""Session token rules.

This is the piece that decides whether a stolen cookie is still a way in tomorrow, so the
expiry paths are tested harder than the happy one. The ordering test — token checked before
expiry — is the subtle one: reporting "expired" for a token that was never issued tells
someone probing with random values that they found a real session.
"""

from datetime import datetime, timedelta

import pytest

from crawler.domain.policy import sessions

NOW = datetime(2026, 8, 3, 12, 0, 0)


def _stored(token, *, created=None, last_seen=None, expires=None, revoked=None):
    created = created or NOW
    return {
        "token_hash": sessions.hash_token(token),
        "created_at": created,
        "last_seen_at": last_seen if last_seen is not None else created,
        "expires_at": expires if expires is not None else created + timedelta(days=7),
        "revoked_at": revoked,
    }


# ================================================================================ issuing
def test_a_token_is_long_and_random():
    first = sessions.issue(NOW)
    second = sessions.issue(NOW)
    assert first.token != second.token
    assert len(first.token) >= 40


def test_the_plaintext_token_is_never_what_gets_stored():
    """The whole point of hashing: a database leak must not yield usable sessions."""
    issued = sessions.issue(NOW)
    assert issued.token_hash != issued.token
    assert issued.token not in issued.token_hash


def test_the_stored_hash_verifies_the_token_it_came_from():
    issued = sessions.issue(NOW)
    assert sessions.tokens_match(issued.token, issued.token_hash)
    assert not sessions.tokens_match("something-else", issued.token_hash)


def test_hashing_is_sha256_not_scrypt():
    """Deliberate, and the module docstring explains why: a 256-bit random token has nothing
    to guess, so stretching buys nothing and would add ~32ms to every page load rather than
    to one login."""
    import hashlib
    assert sessions.hash_token("abc") == hashlib.sha256(b"abc").hexdigest()


def test_the_absolute_expiry_is_set_at_issue():
    issued = sessions.issue(NOW, absolute_seconds=3600)
    assert issued.expires_at == NOW + timedelta(hours=1)


def test_tokens_match_is_false_for_empty_inputs_rather_than_raising():
    assert not sessions.tokens_match("", "abc")
    assert not sessions.tokens_match("abc", "")
    assert not sessions.tokens_match(None, None)


# =============================================================================== validating
def test_a_fresh_session_validates():
    issued = sessions.issue(NOW)
    stored = _stored(issued.token)
    assert sessions.validate(stored, issued.token, NOW) is stored


def test_the_wrong_token_is_refused_even_when_the_session_is_alive():
    stored = _stored("the-real-token")
    with pytest.raises(sessions.SessionExpired) as caught:
        sessions.validate(stored, "a-guess", NOW)
    assert caught.value.reason == "unknown"


def test_an_unknown_session_is_refused():
    with pytest.raises(sessions.SessionExpired) as caught:
        sessions.validate(None, "anything", NOW)
    assert caught.value.reason == "unknown"


def test_a_bad_token_reports_unknown_rather_than_expired():
    """Ordering. If a wrong token against a long-dead session reported "expired", someone
    probing with random values would learn they had hit a real record."""
    dead = _stored("the-real-token", expires=NOW - timedelta(days=1))
    with pytest.raises(sessions.SessionExpired) as caught:
        sessions.validate(dead, "a-guess", NOW)
    assert caught.value.reason == "unknown", "leaked that the session exists"


# ================================================================================= expiry
def test_a_revoked_session_is_dead_however_recently_it_was_used():
    """Sign-out and deactivation both revoke. It must beat every other check."""
    stored = _stored("t", last_seen=NOW, revoked=NOW - timedelta(seconds=1))
    assert sessions.is_expired(stored, NOW) == "revoked"


def test_a_session_past_its_absolute_lifetime_is_dead_even_if_actively_used():
    """The point of the second clock: a stolen token has a shelf life however busy the
    thief is."""
    stored = _stored("t", last_seen=NOW, expires=NOW - timedelta(seconds=1))
    assert sessions.is_expired(stored, NOW) == "expired"


def test_a_session_unused_past_the_idle_window_is_dead():
    stale = NOW - timedelta(seconds=sessions.IDLE_SECONDS + 1)
    stored = _stored("t", created=stale, last_seen=stale)
    assert sessions.is_expired(stored, NOW) == "idle"


def test_a_session_used_within_the_idle_window_survives():
    recent = NOW - timedelta(seconds=sessions.IDLE_SECONDS - 60)
    stored = _stored("t", created=recent, last_seen=recent)
    assert sessions.is_expired(stored, NOW) is None


def test_the_idle_window_is_measured_from_last_use_not_from_creation():
    """Otherwise a session would die mid-shift for an analyst who has been working all day."""
    old = NOW - timedelta(days=3)
    stored = _stored("t", created=old, last_seen=NOW - timedelta(minutes=5))
    assert sessions.is_expired(stored, NOW) is None


def test_creation_stands_in_when_a_session_has_never_been_touched():
    stale = NOW - timedelta(seconds=sessions.IDLE_SECONDS + 1)
    stored = {"token_hash": "x", "created_at": stale, "last_seen_at": None,
              "expires_at": NOW + timedelta(days=1), "revoked_at": None}
    assert sessions.is_expired(stored, NOW) == "idle"


def test_expiry_reports_a_reason_so_a_sign_out_can_be_explained():
    """"You were signed out" and "your session was revoked" mean very different things when
    an analyst rings up about it."""
    for stored, expected in (
        (_stored("t", revoked=NOW), "revoked"),
        (_stored("t", expires=NOW - timedelta(seconds=1)), "expired"),
        (_stored("t", last_seen=NOW - timedelta(days=2)), "idle"),
        (None, "unknown"),
    ):
        assert sessions.is_expired(stored, NOW) == expected


def test_the_two_windows_are_ordered_sensibly():
    """An idle window longer than the absolute lifetime would be a window that never binds —
    protection that reads as present and is not. Same class of mistake as
    INVITE_CHECKS_PER_HOUR exceeding RESOLVES_PER_HOUR."""
    assert sessions.IDLE_SECONDS < sessions.ABSOLUTE_SECONDS


# ================================================================================= cookie
def test_the_cookie_does_not_outlive_the_session_it_carries():
    """A cookie that survives its session is a guaranteed-useless round trip on every load."""
    assert sessions.COOKIE_MAX_AGE_SECONDS <= sessions.ABSOLUTE_SECONDS


@pytest.mark.parametrize("value", [
    None, "", "short", "x" * 200, "has spaces in it", "semi;colon", "quote\"mark",
    "new\nline", 12345, b"bytes",
])
def test_junk_cookie_values_are_rejected_before_a_database_round_trip(value):
    assert sessions.looks_like_token(value) is False


def test_a_real_token_passes_the_cheap_filter():
    assert sessions.looks_like_token(sessions.issue(NOW).token)


def test_the_cheap_filter_is_not_the_check():
    """It only skips a round trip. A well-shaped token still has to validate."""
    plausible = "A" * 43
    assert sessions.looks_like_token(plausible)
    with pytest.raises(sessions.SessionExpired):
        sessions.validate(_stored("the-real-token"), plausible, NOW)
