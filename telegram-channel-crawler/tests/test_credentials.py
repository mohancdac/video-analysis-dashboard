"""Password hashing and lockout rules.

Uses a deliberately cheap scrypt cost where the test only cares about round-tripping —
the real parameters take ~32ms per hash, which is correct for a login and wasteful when
multiplied across a suite.
"""

from datetime import datetime, timedelta

import pytest

from crawler.domain.policy import credentials as creds

NOW = datetime(2026, 7, 30, 12, 0, 0)


# ------------------------------------------------------------------ hash / verify
def test_hash_then_verify_round_trips():
    encoded = creds.hash_password("correct horse battery staple")
    assert creds.verify_password("correct horse battery staple", encoded)


def test_wrong_password_is_rejected():
    encoded = creds.hash_password("correct horse battery staple")
    assert not creds.verify_password("Correct horse battery staple", encoded)
    assert not creds.verify_password("", encoded)
    assert not creds.verify_password("correct horse battery stapl", encoded)


def test_the_same_password_hashes_differently_every_time():
    """Each password gets its own salt, so identical passwords are not identifiable
    as identical from the stored rows."""
    a = creds.hash_password("same password")
    b = creds.hash_password("same password")
    assert a != b
    assert creds.verify_password("same password", a)
    assert creds.verify_password("same password", b)


def test_stored_format_carries_its_parameters():
    encoded = creds.hash_password("whatever it is")
    scheme, n, r, p, salt, derived = encoded.split("$")
    assert scheme == creds.SCHEME
    assert (int(n), int(r), int(p)) == (creds.SCRYPT_N, creds.SCRYPT_R, creds.SCRYPT_P)
    assert salt and derived


def test_hash_password_refuses_empty_input():
    for bad in ("", None, 12345):
        with pytest.raises(ValueError):
            creds.hash_password(bad)


# ------------------------------------------------------------------ corrupt rows
@pytest.mark.parametrize("stored", [
    None,
    "",
    "not-a-hash",
    "scrypt$16384$8$1$onlyfourparts",
    "scrypt$16384$8$1$!!!notbase64!!!$aaaa",
    "argon2$1$2$3$c2FsdA==$aGFzaA==",      # a scheme we do not implement
    "scrypt$abc$8$1$c2FsdA==$aGFzaA==",    # non-numeric cost
    12345,
])
def test_a_corrupt_stored_hash_fails_the_login_without_raising(stored):
    """A bad row must deny access, not crash the login page for everyone."""
    assert creds.verify_password("anything", stored) is False


def test_absurd_stored_parameters_are_refused_not_crashed():
    """Beyond maxmem, scrypt raises. That must read as 'denied', not a 500."""
    encoded = "scrypt$1073741824$8$1$c2FsdHNhbHQ=$aGFzaGhhc2g="
    assert creds.verify_password("anything", encoded) is False


# ------------------------------------------------------------------ rehashing
def test_current_parameters_do_not_need_rehashing():
    assert not creds.needs_rehash(creds.hash_password("a good long password"))


def test_weaker_stored_parameters_need_rehashing():
    weak = creds.hash_password("a good long password", n=1024)
    assert creds.needs_rehash(weak)
    # still verifiable — an old hash must keep working until its owner next signs in
    assert creds.verify_password("a good long password", weak)


@pytest.mark.parametrize("stored", [None, "", "garbage", "argon2$1$2$3$x$y"])
def test_unusable_hashes_need_rehashing(stored):
    assert creds.needs_rehash(stored)


# ------------------------------------------------------------------ strength rules
def test_a_reasonable_password_is_accepted():
    assert creds.validate_password("kolkata-frontier-2026") == []


def test_short_passwords_are_rejected():
    problems = creds.validate_password("abcd")
    assert any(f"{creds.MIN_PASSWORD_LENGTH} characters" in p for p in problems)


def test_a_password_at_exactly_the_minimum_is_accepted():
    """The boundary is the whole point of the rule, so it is pinned rather than assumed.

    Six *characters*, not six digits. The distinction is the entire security argument for
    this length -- see the note on MIN_PASSWORD_LENGTH -- and a test that passed for a PIN
    would let the two be confused later.
    """
    assert len("delhi7") == creds.MIN_PASSWORD_LENGTH
    assert creds.validate_password("delhi7") == []


def test_low_variety_passwords_are_rejected():
    problems = creds.validate_password("aaaaaaaaaaaaaaaa")
    assert any("different characters" in p for p in problems)


def test_a_repeated_pair_is_still_too_little_variety():
    """`121212` is long enough and looks like a PIN somebody would pick. Two distinct
    characters is below the floor, and this is the case the floor exists for."""
    assert creds.validate_password("121212")


@pytest.mark.parametrize("guessable", ["password", "PASSWORD", "changeme ", "cdac"])
def test_obvious_passwords_are_rejected(guessable):
    assert creds.validate_password(guessable)


@pytest.mark.parametrize("empty", [None, "", "   ", 42])
def test_empty_passwords_are_rejected(empty):
    assert creds.validate_password(empty) == ["Password must not be empty."]


def test_generated_temporary_password_is_usable_and_unique():
    a = creds.generate_temporary_password()
    b = creds.generate_temporary_password()
    assert a != b
    assert len(a) == 14
    assert creds.verify_password(a, creds.hash_password(a))


# ------------------------------------------------------------------ lockout rules
def test_not_locked_when_there_is_no_lockout():
    assert not creds.is_locked_out(None, NOW)


def test_locked_while_the_lockout_is_in_the_future():
    assert creds.is_locked_out(NOW + timedelta(minutes=1), NOW)


def test_lockout_expires():
    assert not creds.is_locked_out(NOW - timedelta(seconds=1), NOW)


def test_failures_below_the_threshold_do_not_lock():
    for prior in range(creds.MAX_FAILED_ATTEMPTS - 1):
        attempts, until = creds.lockout_after_failure(prior, NOW)
        assert attempts == prior + 1
        assert until is None


def test_the_threshold_failure_locks_the_account():
    attempts, until = creds.lockout_after_failure(creds.MAX_FAILED_ATTEMPTS - 1, NOW)
    assert attempts == creds.MAX_FAILED_ATTEMPTS
    assert until == NOW + timedelta(seconds=creds.LOCKOUT_SECONDS)


def test_lockout_handles_a_null_attempt_count():
    """A fresh row has NULL, not 0."""
    assert creds.lockout_after_failure(None, NOW) == (1, None)


def test_remaining_attempts_counts_down_and_floors_at_zero():
    assert creds.remaining_attempts(0) == creds.MAX_FAILED_ATTEMPTS
    assert creds.remaining_attempts(None) == creds.MAX_FAILED_ATTEMPTS
    assert creds.remaining_attempts(creds.MAX_FAILED_ATTEMPTS) == 0
    assert creds.remaining_attempts(999) == 0
