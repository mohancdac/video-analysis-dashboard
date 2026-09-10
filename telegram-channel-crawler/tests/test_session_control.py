"""Opening, restoring and ending sessions.

The behaviour worth protecting is that a session is not a cached copy of an analyst. An
admin deactivating an account, or demoting one, has to be felt by whoever is already signed
in — otherwise revoking access means "revoked whenever they next choose to sign out", which
is not revoking access. So the restore path re-reads the analyst every time, and these tests
pin that it does.

No database: the repositories are fakes.
"""

from datetime import datetime, timedelta

import pytest

from crawler.application import session_control_use_case as session_control
from crawler.application.session_control_use_case import SessionRestoreFailed
from crawler.domain.entities.analyst import Analyst, Role
from crawler.domain.policy import sessions as policy
from crawler.domain.policy.permissions import NotAuthorized

NOW = datetime(2026, 8, 3, 12, 0, 0)
ANALYST = Analyst(analyst_id=1, username="a.sharma", role=Role.ANALYST)
ADMIN = Analyst(analyst_id=2, username="root", role=Role.ADMIN)


class FakeSessions:
    def __init__(self):
        self.rows = {}
        self.calls = []
        self._next_id = 1

    def create(self, analyst_id, token_hash, expires_at, *, now=None,
               ip_address=None, user_agent=None):
        self.calls.append(("create", analyst_id))
        session_id = self._next_id
        self._next_id += 1
        self.rows[token_hash] = {
            "session_id": session_id, "analyst_id": analyst_id,
            "token_hash": token_hash, "created_at": now or NOW,
            "last_seen_at": now or NOW, "expires_at": expires_at,
            "revoked_at": None, "revoked_why": None,
            "created_ip": ip_address, "user_agent": user_agent,
        }
        return session_id

    def find(self, token_hash):
        self.calls.append(("find", token_hash[:8]))
        return self.rows.get(token_hash)

    def touch(self, session_id, now=None):
        self.calls.append(("touch", session_id))
        for row in self.rows.values():
            if row["session_id"] == session_id and row["revoked_at"] is None:
                row["last_seen_at"] = now or NOW
                return 1
        return 0

    def revoke(self, token_hash, why=None, now=None):
        self.calls.append(("revoke", why))
        row = self.rows.get(token_hash)
        if row and row["revoked_at"] is None:
            row["revoked_at"] = now or NOW
            row["revoked_why"] = why
            return 1
        return 0

    def revoke_all_for(self, analyst_id, why=None, now=None):
        self.calls.append(("revoke_all_for", analyst_id))
        n = 0
        for row in self.rows.values():
            if row["analyst_id"] == analyst_id and row["revoked_at"] is None:
                row["revoked_at"] = now or NOW
                row["revoked_why"] = why
                n += 1
        return n

    def names(self):
        return [c[0] for c in self.calls]


_DEFAULT_RECORD = object()   # sentinel: `record=None` must mean "the analyst is gone"


class FakeAnalysts:
    def __init__(self, record=_DEFAULT_RECORD):
        self.record = {
            "analyst_id": 1, "username": "a.sharma", "role": "analyst",
            "display_name": None, "is_active": True,
        } if record is _DEFAULT_RECORD else record
        self.reads = 0

    def get(self, analyst_id):
        self.reads += 1
        return self.record


class RecordingAudit:
    def __init__(self):
        self.entries = []

    def record(self, actor, action, **kwargs):
        self.entries.append({"actor": actor, "action": action, **kwargs})


def _opened(sessions, analyst=ANALYST, now=NOW):
    return session_control.open_session(analyst, sessions=sessions, now=now)


# ================================================================================= opening
def test_opening_a_session_stores_only_the_hash():
    sessions = FakeSessions()
    issued = _opened(sessions)
    stored = sessions.rows[issued.token_hash]
    assert issued.token not in str(stored), "the plaintext token reached storage"
    assert stored["analyst_id"] == 1


def test_opening_records_where_it_came_from_without_validating_against_it():
    """Recorded for the audit trail; never used to decide whether a session is valid — see
    the policy module on why binding to IP or user agent would sign honest analysts out
    without stopping anyone."""
    sessions = FakeSessions()
    issued = session_control.open_session(ANALYST, sessions=sessions, now=NOW,
                                         ip_address="10.244.1.38", user_agent="Firefox/141")
    stored = sessions.rows[issued.token_hash]
    assert stored["created_ip"] == "10.244.1.38"
    assert stored["user_agent"] == "Firefox/141"


def test_opening_a_session_refuses_an_unauthenticated_caller():
    """This must not become a second way to sign in — deciding *whether* to let someone in is
    authenticate()'s job."""
    for bad in (None, Analyst(analyst_id=None, username="x", role=Role.ANALYST)):
        with pytest.raises(ValueError):
            session_control.open_session(bad, sessions=FakeSessions(), now=NOW)


# =============================================================================== restoring
def test_a_fresh_token_gets_its_analyst_back():
    sessions, analysts = FakeSessions(), FakeAnalysts()
    issued = _opened(sessions)
    restored = session_control.restore_session(issued.token, sessions=sessions,
                                              analysts=analysts, now=NOW)
    assert restored.username == "a.sharma"
    assert restored.role is Role.ANALYST


def test_restoring_re_reads_the_analyst_every_time():
    """Not a cached copy in the session row. This read is what makes deactivation and role
    changes take effect for someone already signed in."""
    sessions, analysts = FakeSessions(), FakeAnalysts()
    issued = _opened(sessions)
    for _ in range(3):
        session_control.restore_session(issued.token, sessions=sessions,
                                       analysts=analysts, now=NOW)
    assert analysts.reads == 3


def test_a_deactivated_analyst_cannot_restore_and_the_session_is_revoked():
    """The scenario the re-read exists for."""
    sessions, analysts = FakeSessions(), FakeAnalysts()
    issued = _opened(sessions)
    analysts.record = {**analysts.record, "is_active": False}

    with pytest.raises(SessionRestoreFailed) as caught:
        session_control.restore_session(issued.token, sessions=sessions,
                                       analysts=analysts, now=NOW)
    assert caught.value.reason == "deactivated"
    assert sessions.rows[issued.token_hash]["revoked_at"] is not None


def test_a_role_change_is_picked_up_on_the_next_restore():
    sessions, analysts = FakeSessions(), FakeAnalysts()
    issued = _opened(sessions)
    analysts.record = {**analysts.record, "role": "admin"}
    restored = session_control.restore_session(issued.token, sessions=sessions,
                                              analysts=analysts, now=NOW)
    assert restored.role is Role.ADMIN


def test_a_session_touched_on_restore_pushes_its_idle_deadline_out():
    sessions, analysts = FakeSessions(), FakeAnalysts()
    issued = _opened(sessions)
    later = NOW + timedelta(hours=6)
    session_control.restore_session(issued.token, sessions=sessions, analysts=analysts,
                                   now=later)
    assert sessions.rows[issued.token_hash]["last_seen_at"] == later


def test_an_idle_session_is_refused_and_revoked():
    sessions, analysts = FakeSessions(), FakeAnalysts()
    issued = _opened(sessions)
    too_late = NOW + timedelta(seconds=policy.IDLE_SECONDS + 1)

    with pytest.raises(SessionRestoreFailed) as caught:
        session_control.restore_session(issued.token, sessions=sessions,
                                       analysts=analysts, now=too_late)
    assert caught.value.reason == "idle"
    assert sessions.rows[issued.token_hash]["revoked_why"] == "idle"


def test_a_session_past_its_absolute_lifetime_is_refused():
    sessions, analysts = FakeSessions(), FakeAnalysts()
    issued = _opened(sessions)
    with pytest.raises(SessionRestoreFailed) as caught:
        session_control.restore_session(
            issued.token, sessions=sessions, analysts=analysts,
            now=NOW + timedelta(seconds=policy.ABSOLUTE_SECONDS + 1))
    assert caught.value.reason == "expired"


def test_an_unknown_token_never_causes_a_write():
    """A write triggered by an unauthenticated guess is a way to make the server do work on
    demand. There is nothing to revoke for a token that was never issued."""
    sessions, analysts = FakeSessions(), FakeAnalysts()
    with pytest.raises(SessionRestoreFailed):
        session_control.restore_session("A" * 43, sessions=sessions, analysts=analysts,
                                       now=NOW)
    assert "revoke" not in sessions.names()


def test_a_junk_cookie_is_rejected_without_touching_the_database():
    sessions, analysts = FakeSessions(), FakeAnalysts()
    for junk in (None, "", "short", "has spaces", "x" * 500):
        with pytest.raises(SessionRestoreFailed):
            session_control.restore_session(junk, sessions=sessions, analysts=analysts,
                                           now=NOW)
    assert sessions.calls == []


def test_a_missing_analyst_row_revokes_rather_than_crashing():
    sessions = FakeSessions()
    issued = _opened(sessions)
    with pytest.raises(SessionRestoreFailed) as caught:
        session_control.restore_session(issued.token, sessions=sessions,
                                       analysts=FakeAnalysts(record=None), now=NOW)
    assert caught.value.reason == "unknown"
    assert sessions.rows[issued.token_hash]["revoked_at"] is not None


def test_a_revoked_session_stays_refused():
    sessions, analysts = FakeSessions(), FakeAnalysts()
    issued = _opened(sessions)
    session_control.close_session(issued.token, sessions=sessions)
    with pytest.raises(SessionRestoreFailed) as caught:
        session_control.restore_session(issued.token, sessions=sessions,
                                       analysts=analysts, now=NOW)
    assert caught.value.reason == "revoked"


def test_two_sessions_for_one_analyst_are_independent():
    """An analyst on a desktop and a laptop; signing out of one must not end the other."""
    sessions, analysts = FakeSessions(), FakeAnalysts()
    desktop, laptop = _opened(sessions), _opened(sessions)
    session_control.close_session(desktop.token, sessions=sessions)

    with pytest.raises(SessionRestoreFailed):
        session_control.restore_session(desktop.token, sessions=sessions,
                                       analysts=analysts, now=NOW)
    assert session_control.restore_session(laptop.token, sessions=sessions,
                                          analysts=analysts, now=NOW).username == "a.sharma"


# ================================================================================= closing
def test_closing_a_session_is_safe_with_junk():
    assert session_control.close_session(None, sessions=FakeSessions()) == 0
    assert session_control.close_session("nonsense", sessions=FakeSessions()) == 0


def test_closing_twice_is_idempotent():
    sessions = FakeSessions()
    issued = _opened(sessions)
    assert session_control.close_session(issued.token, sessions=sessions) == 1
    assert session_control.close_session(issued.token, sessions=sessions) == 0


# ============================================================================== revoke all
def test_an_admin_can_sign_an_analyst_out_everywhere():
    sessions = FakeSessions()
    _opened(sessions)
    _opened(sessions)
    audit = RecordingAudit()
    assert session_control.revoke_all_sessions(ADMIN, 1, sessions=sessions,
                                              audit=audit) == 2
    assert audit.entries[0]["detail"]["sessions_ended"] == 2


def test_an_analyst_may_not_revoke_anyone_elses_sessions():
    """As powerful as deactivating the account, so it is gated the same way."""
    sessions = FakeSessions()
    _opened(sessions)
    with pytest.raises(NotAuthorized):
        session_control.revoke_all_sessions(ANALYST, 1, sessions=sessions)
    assert "revoke_all_for" not in sessions.names()
