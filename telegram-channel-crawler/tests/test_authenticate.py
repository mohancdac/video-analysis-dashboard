"""Sign-in, against a dict-backed fake repository — no database.

The point of the use case taking `analysts` and `now` as arguments is that lockout
escalation and hash upgrading are testable directly, rather than by driving a UI and
hoping the interesting branch was reached.
"""

from datetime import datetime, timedelta

import pytest

from crawler.application.authenticate_use_case import (
    AuthenticationFailed,
    authenticate,
    change_password,
)
from crawler.domain.entities.analyst import Role
from crawler.domain.policy import credentials as creds

NOW = datetime(2026, 7, 30, 12, 0, 0)
GOOD = "kolkata-frontier-2026"


class FakeAnalysts:
    """Stands in for AnalystRepository, recording the writes the use case makes."""

    def __init__(self, **overrides):
        record = {
            "analyst_id": 7,
            "username": "a.sharma",
            "display_name": "A. Sharma",
            "role": Role.ANALYST.value,
            "password_hash": creds.hash_password(GOOD),
            "must_change_password": False,
            "is_active": True,
            "failed_attempts": 0,
            "locked_until": None,
        }
        record.update(overrides)
        self.record = record
        self.missing = False
        self.failures = []
        self.successes = []
        self.password_sets = []

    def credentials_for(self, username):
        if self.missing or not username:
            return None
        return dict(self.record)

    def record_login_failure(self, analyst_id, failed_attempts, locked_until):
        self.failures.append((analyst_id, failed_attempts, locked_until))

    def record_login_success(self, analyst_id, *, new_password_hash=None):
        self.successes.append((analyst_id, new_password_hash))

    def set_password(self, analyst_id, password_hash, *, must_change_password=False):
        self.password_sets.append((analyst_id, password_hash, must_change_password))


class FakeAudit:
    def __init__(self):
        self.entries = []

    def record(self, actor, action, *, outcome="ok", run=None, target_platform=None,
               target_key=None, detail=None):
        self.entries.append({"actor": actor, "action": action, "outcome": outcome,
                             "detail": detail or {}})


# --------------------------------------------------------------------- happy path
def test_correct_password_signs_in():
    repo = FakeAnalysts()
    result = authenticate("a.sharma", GOOD, analysts=repo, now=NOW)
    assert result.analyst.username == "a.sharma"
    assert result.analyst.role is Role.ANALYST
    assert result.must_change_password is False
    assert repo.successes == [(7, None)]


def test_the_actor_carries_no_password_material():
    """Whatever ends up in a session must not contain a hash."""
    result = authenticate("a.sharma", GOOD, analysts=FakeAnalysts(), now=NOW)
    assert not hasattr(result.analyst, "password_hash")
    assert "password" not in repr(result.analyst).lower()


def test_temporary_password_is_reported_as_needing_a_change():
    repo = FakeAnalysts(must_change_password=True)
    assert authenticate("a.sharma", GOOD, analysts=repo, now=NOW).must_change_password


def test_admin_role_survives_the_round_trip():
    repo = FakeAnalysts(role="admin")
    assert authenticate("a.sharma", GOOD, analysts=repo, now=NOW).analyst.is_admin


# ------------------------------------------------------------------------ refusals
def test_unknown_username_and_wrong_password_are_indistinguishable():
    """Otherwise the login form tells an attacker which accounts exist."""
    absent = FakeAnalysts()
    absent.missing = True
    with pytest.raises(AuthenticationFailed) as unknown:
        authenticate("nobody", GOOD, analysts=absent, now=NOW)
    with pytest.raises(AuthenticationFailed) as wrong:
        authenticate("a.sharma", "wrong password", analysts=FakeAnalysts(), now=NOW)
    assert str(unknown.value) == str(wrong.value)
    # the reasons still differ internally, for the audit log
    assert unknown.value.reason == "unknown_username"
    assert wrong.value.reason == "bad_password"


def test_a_deactivated_account_is_refused():
    repo = FakeAnalysts(is_active=False)
    with pytest.raises(AuthenticationFailed) as exc:
        authenticate("a.sharma", GOOD, analysts=repo, now=NOW)
    assert exc.value.reason == "inactive"
    assert repo.successes == []


def test_a_locked_account_is_refused_even_with_the_right_password():
    repo = FakeAnalysts(locked_until=NOW + timedelta(minutes=5))
    with pytest.raises(AuthenticationFailed) as exc:
        authenticate("a.sharma", GOOD, analysts=repo, now=NOW)
    assert exc.value.reason == "locked_out"


def test_an_expired_lockout_lets_the_analyst_back_in():
    repo = FakeAnalysts(locked_until=NOW - timedelta(seconds=1))
    assert authenticate("a.sharma", GOOD, analysts=repo, now=NOW).analyst.analyst_id == 7


def test_lockout_is_checked_before_deactivation_without_leaking_either_way():
    """Both refusals are specific; assert the order is deterministic so the message an
    analyst sees does not depend on which check happened to run first."""
    repo = FakeAnalysts(is_active=False, locked_until=NOW + timedelta(minutes=5))
    with pytest.raises(AuthenticationFailed) as exc:
        authenticate("a.sharma", GOOD, analysts=repo, now=NOW)
    assert exc.value.reason == "locked_out"


# ------------------------------------------------------------------ lockout counter
def test_a_failed_attempt_increments_the_counter():
    repo = FakeAnalysts(failed_attempts=1)
    with pytest.raises(AuthenticationFailed):
        authenticate("a.sharma", "nope", analysts=repo, now=NOW)
    assert repo.failures == [(7, 2, None)]


def test_the_final_failed_attempt_sets_a_lockout():
    repo = FakeAnalysts(failed_attempts=creds.MAX_FAILED_ATTEMPTS - 1)
    with pytest.raises(AuthenticationFailed):
        authenticate("a.sharma", "nope", analysts=repo, now=NOW)
    _, attempts, until = repo.failures[0]
    assert attempts == creds.MAX_FAILED_ATTEMPTS
    assert until == NOW + timedelta(seconds=creds.LOCKOUT_SECONDS)


def test_a_successful_login_clears_the_counter():
    repo = FakeAnalysts(failed_attempts=3)
    authenticate("a.sharma", GOOD, analysts=repo, now=NOW)
    assert repo.successes == [(7, None)]   # record_login_success zeroes it
    assert repo.failures == []


# ------------------------------------------------------------------ hash upgrading
def test_a_weakly_hashed_password_is_upgraded_on_successful_login():
    # Genuinely derived at a lower cost, not a doctored string — an encoded hash whose
    # stated parameters do not match how it was derived would simply fail to verify, which
    # is a different code path from the upgrade this test is about.
    weak = creds.hash_password(GOOD, n=1024)
    assert creds.needs_rehash(weak)
    repo = FakeAnalysts(password_hash=weak)
    authenticate("a.sharma", GOOD, analysts=repo, now=NOW)
    _, upgraded = repo.successes[0]
    assert upgraded is not None
    assert not creds.needs_rehash(upgraded)
    assert creds.verify_password(GOOD, upgraded)


def test_a_current_hash_is_not_rewritten():
    repo = FakeAnalysts()
    authenticate("a.sharma", GOOD, analysts=repo, now=NOW)
    assert repo.successes[0][1] is None


def test_a_corrupt_stored_hash_denies_access_rather_than_upgrading_it():
    repo = FakeAnalysts(password_hash="garbage")
    with pytest.raises(AuthenticationFailed) as exc:
        authenticate("a.sharma", GOOD, analysts=repo, now=NOW)
    assert exc.value.reason == "bad_password"
    assert repo.successes == []


# ----------------------------------------------------------------------- audit log
def test_every_outcome_is_audited():
    audit = FakeAudit()
    authenticate("a.sharma", GOOD, analysts=FakeAnalysts(), now=NOW, audit=audit)
    with pytest.raises(AuthenticationFailed):
        authenticate("a.sharma", "nope", analysts=FakeAnalysts(), now=NOW, audit=audit)
    outcomes = [e["outcome"] for e in audit.entries]
    assert outcomes == ["ok", "denied"]


def test_an_attempt_on_an_unknown_username_is_audited_with_the_attempted_name():
    audit = FakeAudit()
    absent = FakeAnalysts()
    absent.missing = True
    with pytest.raises(AuthenticationFailed):
        authenticate("intruder", "x", analysts=absent, now=NOW, audit=audit)
    entry = audit.entries[0]
    assert entry["actor"] is None
    assert entry["outcome"] == "denied"
    assert entry["detail"]["attempted"] == "intruder"


# ------------------------------------------------------------------ password change
def test_changing_a_password_requires_the_current_one():
    repo = FakeAnalysts()
    actor = authenticate("a.sharma", GOOD, analysts=repo, now=NOW).analyst
    with pytest.raises(AuthenticationFailed) as exc:
        change_password(actor, "not the current one", "brand-new-passphrase",
                        analysts=repo, now=NOW)
    assert exc.value.reason == "bad_current_password"
    assert repo.password_sets == []


def test_a_password_change_clears_must_change_and_stores_a_verifiable_hash():
    repo = FakeAnalysts(must_change_password=True)
    actor = authenticate("a.sharma", GOOD, analysts=repo, now=NOW).analyst
    change_password(actor, GOOD, "brand-new-passphrase", analysts=repo, now=NOW)
    analyst_id, new_hash, must_change = repo.password_sets[0]
    assert (analyst_id, must_change) == (7, False)
    assert creds.verify_password("brand-new-passphrase", new_hash)


def test_a_weak_new_password_is_rejected():
    repo = FakeAnalysts()
    actor = authenticate("a.sharma", GOOD, analysts=repo, now=NOW).analyst
    with pytest.raises(AuthenticationFailed) as exc:
        change_password(actor, GOOD, "short", analysts=repo, now=NOW)
    assert exc.value.reason == "weak_password"
    assert repo.password_sets == []


def test_reusing_the_same_password_is_rejected():
    repo = FakeAnalysts()
    actor = authenticate("a.sharma", GOOD, analysts=repo, now=NOW).analyst
    with pytest.raises(AuthenticationFailed) as exc:
        change_password(actor, GOOD, GOOD, analysts=repo, now=NOW)
    assert exc.value.reason == "password_unchanged"


def test_changing_a_password_without_signing_in_is_refused():
    with pytest.raises(AuthenticationFailed) as exc:
        change_password(None, GOOD, "brand-new-passphrase",
                        analysts=FakeAnalysts(), now=NOW)
    assert exc.value.reason == "not_signed_in"
