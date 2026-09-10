"""Managing analyst logins.

The interesting tests are the lockout-prevention ones. With no active admin, nobody can
create logins or operate the crawler, and there is no way back through the UI — the
bootstrap CLI refuses to run on a non-empty registry, so recovery means hand-editing SQL.
Two clicks could get there (demote yourself, or deactivate the only other admin), so both
are refused in the use case rather than only disabled in the view.
"""

import dataclasses

import pytest

from crawler.application.analyst_admin_use_case import (
    AnalystAdminError,
    create_analyst,
    list_analysts,
    reset_password,
    set_active,
    set_role,
    unlock,
)
from crawler.domain.entities.analyst import Analyst, Role
from crawler.domain.policy import credentials as creds
from crawler.domain.policy.permissions import Action, NotAuthorized

ADMIN = Analyst(analyst_id=1, username="root", role=Role.ADMIN)
OTHER_ADMIN = Analyst(analyst_id=2, username="second", role=Role.ADMIN)
ANALYST = Analyst(analyst_id=3, username="a.sharma", role=Role.ANALYST)
SUSPENDED = dataclasses.replace(ADMIN, is_active=False)
REFUSED = [ANALYST, None, SUSPENDED]


def _row(analyst_id, username, role="analyst", is_active=True, **extra):
    row = {"analyst_id": analyst_id, "username": username, "display_name": username,
           "role": role, "is_active": is_active, "must_change_password": False,
           "failed_attempts": 0, "locked_until": None, "last_login_at": None}
    row.update(extra)
    return row


class FakeAnalysts:
    """Stands in for AnalystRepository over a list of rows."""

    def __init__(self, rows=None):
        self.rows = rows if rows is not None else [
            _row(1, "root", "admin"),
            _row(3, "a.sharma", "analyst"),
        ]
        self.created = []
        self.passwords = []
        self.activations = []
        self.roles = []
        self.unlocks = []

    def list_all(self):
        return [dict(r) for r in self.rows]

    def exists(self, username):
        return any(r["username"].lower() == (username or "").strip().lower()
                   for r in self.rows)

    def count_active_admins(self):
        return sum(1 for r in self.rows if r["role"] == "admin" and r["is_active"])

    def create(self, username, password_hash, role, *, display_name=None, email=None,
               created_by=None, must_change_password=True):
        self.created.append({"username": username, "hash": password_hash,
                             "role": getattr(role, "value", role),
                             "display_name": display_name, "email": email,
                             "created_by": created_by,
                             "must_change_password": must_change_password})
        return 99

    def set_password(self, analyst_id, password_hash, *, must_change_password=False):
        self.passwords.append((analyst_id, password_hash, must_change_password))

    def set_active(self, analyst_id, is_active):
        self.activations.append((analyst_id, is_active))

    def set_role(self, analyst_id, role):
        self.roles.append((analyst_id, getattr(role, "value", role)))

    def unlock(self, analyst_id):
        self.unlocks.append(analyst_id)


class FakeAudit:
    def __init__(self):
        self.entries = []

    def record(self, actor, action, *, outcome="ok", run=None, target_platform=None,
               target_key=None, detail=None):
        self.entries.append({"action": action, "target_key": target_key,
                             "detail": detail or {}})


# --------------------------------------------------------------------------- create
def test_admin_can_create_an_analyst_and_gets_a_temporary_password():
    repo, audit = FakeAnalysts(), FakeAudit()
    analyst_id, temporary = create_analyst(ADMIN, "n.patel", Role.ANALYST,
                                           analysts=repo, audit=audit)
    assert analyst_id == 99
    created = repo.created[0]
    assert created["username"] == "n.patel"
    assert created["must_change_password"] is True
    assert created["created_by"] == "root"
    assert audit.entries[0]["action"] is Action.ANALYST_MANAGE


def test_the_temporary_password_is_strong_enough_and_verifies():
    repo = FakeAnalysts()
    _, temporary = create_analyst(ADMIN, "n.patel", Role.ANALYST, analysts=repo)
    assert creds.validate_password(temporary) == []
    assert creds.verify_password(temporary, repo.created[0]["hash"])


def test_the_plaintext_password_is_never_handed_to_the_repository():
    repo = FakeAnalysts()
    _, temporary = create_analyst(ADMIN, "n.patel", Role.ANALYST, analysts=repo)
    assert temporary not in repo.created[0]["hash"]


def test_the_password_is_not_written_to_the_audit_log():
    repo, audit = FakeAnalysts(), FakeAudit()
    _, temporary = create_analyst(ADMIN, "n.patel", Role.ANALYST,
                                  analysts=repo, audit=audit)
    assert temporary not in repr(audit.entries)


def test_a_duplicate_username_is_refused_case_insensitively():
    """Sign-in compares case-insensitively, so 'Root' and 'root' would collide there."""
    repo = FakeAnalysts()
    for attempt in ("root", "ROOT", "  Root  "):
        with pytest.raises(AnalystAdminError, match="already taken"):
            create_analyst(ADMIN, attempt, Role.ANALYST, analysts=repo)
    assert repo.created == []


@pytest.mark.parametrize("bad", ["", "   ", "ab"])
def test_an_unusable_username_is_refused(bad):
    repo = FakeAnalysts()
    with pytest.raises(AnalystAdminError):
        create_analyst(ADMIN, bad, Role.ANALYST, analysts=repo)
    assert repo.created == []


def test_an_unknown_role_is_refused():
    repo = FakeAnalysts()
    with pytest.raises(AnalystAdminError, match="not a valid role"):
        create_analyst(ADMIN, "n.patel", "superuser", analysts=repo)
    assert repo.created == []


def test_display_name_defaults_to_the_username():
    repo = FakeAnalysts()
    create_analyst(ADMIN, "n.patel", Role.ANALYST, analysts=repo, display_name="  ")
    assert repo.created[0]["display_name"] == "n.patel"


# ------------------------------------------------------------- cannot lock yourself out
def test_an_admin_cannot_deactivate_themselves():
    repo = FakeAnalysts([_row(1, "root", "admin"), _row(2, "second", "admin")])
    with pytest.raises(AnalystAdminError, match="cannot deactivate your own account"):
        set_active(ADMIN, 1, False, analysts=repo)
    assert repo.activations == []


def test_an_admin_cannot_demote_themselves():
    repo = FakeAnalysts([_row(1, "root", "admin"), _row(2, "second", "admin")])
    with pytest.raises(AnalystAdminError, match="cannot remove your own admin role"):
        set_role(ADMIN, 1, Role.ANALYST, analysts=repo)
    assert repo.roles == []


def test_the_last_active_admin_cannot_be_deactivated():
    """Would leave nobody able to manage logins, with no route back through the UI."""
    repo = FakeAnalysts([_row(1, "root", "admin"), _row(3, "a.sharma", "analyst")])
    with pytest.raises(AnalystAdminError, match="only active admin"):
        set_active(OTHER_ADMIN, 1, False, analysts=repo)
    assert repo.activations == []


def test_the_last_active_admin_cannot_be_demoted():
    repo = FakeAnalysts([_row(1, "root", "admin"), _row(3, "a.sharma", "analyst")])
    with pytest.raises(AnalystAdminError, match="only active admin"):
        set_role(OTHER_ADMIN, 1, Role.ANALYST, analysts=repo)
    assert repo.roles == []


def test_an_admin_can_be_deactivated_when_another_active_admin_remains():
    repo = FakeAnalysts([_row(1, "root", "admin"), _row(2, "second", "admin")])
    set_active(ADMIN, 2, False, analysts=repo)
    assert repo.activations == [(2, False)]


def test_an_already_inactive_admin_does_not_count_toward_the_last_admin_rule():
    """Only *active* admins can actually do anything, so a deactivated one is not cover."""
    repo = FakeAnalysts([_row(1, "root", "admin"),
                         _row(2, "second", "admin", is_active=False)])
    with pytest.raises(AnalystAdminError, match="only active admin"):
        set_role(OTHER_ADMIN, 1, Role.ANALYST, analysts=repo)


def test_deactivating_an_analyst_is_always_allowed():
    repo = FakeAnalysts()
    set_active(ADMIN, 3, False, analysts=repo)
    assert repo.activations == [(3, False)]


def test_reactivating_is_never_blocked_by_the_last_admin_rule():
    """The rule protects against removing capability, not restoring it."""
    repo = FakeAnalysts([_row(1, "root", "admin", is_active=False)])
    set_active(OTHER_ADMIN, 1, True, analysts=repo)
    assert repo.activations == [(1, True)]


def test_promoting_yourself_to_admin_is_a_no_op_not_a_refusal():
    """The self-protection rules only apply to *losing* capability."""
    repo = FakeAnalysts([_row(1, "root", "admin")])
    set_role(ADMIN, 1, Role.ADMIN, analysts=repo)
    assert repo.roles == [(1, "admin")]


# ------------------------------------------------------------------ reset / unlock
def test_reset_password_issues_a_new_temporary_one():
    repo, audit = FakeAnalysts(), FakeAudit()
    temporary = reset_password(ADMIN, 3, analysts=repo, audit=audit)
    analyst_id, hashed, must_change = repo.passwords[0]
    assert analyst_id == 3
    assert must_change is True
    assert creds.verify_password(temporary, hashed)
    assert audit.entries[0]["detail"]["operation"] == "reset_password"


def test_unlock_clears_the_lockout():
    repo, audit = FakeAnalysts(), FakeAudit()
    unlock(ADMIN, 3, analysts=repo, audit=audit)
    assert repo.unlocks == [3]
    assert audit.entries[0]["detail"]["operation"] == "unlock"


@pytest.mark.parametrize("operation", [
    lambda repo: reset_password(ADMIN, 404, analysts=repo),
    lambda repo: set_active(ADMIN, 404, False, analysts=repo),
    lambda repo: set_role(ADMIN, 404, Role.ADMIN, analysts=repo),
    lambda repo: unlock(ADMIN, 404, analysts=repo),
])
def test_operating_on_a_missing_analyst_is_reported_clearly(operation):
    repo = FakeAnalysts()
    with pytest.raises(AnalystAdminError, match="No analyst with id 404"):
        operation(repo)


# -------------------------------------------------------------------------- refusals
@pytest.mark.parametrize("actor", REFUSED)
def test_a_non_admin_cannot_list_analysts(actor):
    with pytest.raises(NotAuthorized):
        list_analysts(actor, analysts=FakeAnalysts())


@pytest.mark.parametrize("actor", REFUSED)
def test_a_non_admin_cannot_create_a_login(actor):
    repo = FakeAnalysts()
    with pytest.raises(NotAuthorized):
        create_analyst(actor, "sneaky", Role.ADMIN, analysts=repo)
    assert repo.created == []


@pytest.mark.parametrize("actor", REFUSED)
def test_a_non_admin_cannot_grant_themselves_admin(actor):
    """The escalation path that matters most."""
    repo = FakeAnalysts()
    with pytest.raises(NotAuthorized):
        set_role(actor, 3, Role.ADMIN, analysts=repo)
    assert repo.roles == []


@pytest.mark.parametrize("actor", REFUSED)
def test_a_non_admin_cannot_reset_someone_elses_password(actor):
    repo = FakeAnalysts()
    with pytest.raises(NotAuthorized):
        reset_password(actor, 1, analysts=repo)
    assert repo.passwords == []


def test_permission_is_checked_before_the_target_is_looked_up():
    """An analyst gets 'not permitted', not 'no such analyst' — the latter would confirm
    which ids exist."""
    with pytest.raises(NotAuthorized):
        reset_password(ANALYST, 404, analysts=FakeAnalysts())
