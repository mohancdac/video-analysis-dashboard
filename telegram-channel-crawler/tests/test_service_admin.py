"""Issuing, revoking and authenticating sister-project credentials.

No database: the repository is a fake that records every call, which is also what lets the
guard tests assert a refusal never reached it.
"""

from datetime import datetime, timedelta

import pytest

from crawler.application import service_admin_use_case as service_admin
from crawler.application.service_admin_use_case import ServiceAdminError, ServiceAuthFailed
from crawler.domain.entities.analyst import Analyst, Role
from crawler.domain.entities.service import ServiceClient
from crawler.domain.policy import service_tokens as tokens
from crawler.domain.policy.permissions import Action, NotAuthorized

NOW = datetime(2026, 8, 25, 12, 0, 0)
ADMIN = Analyst(analyst_id=1, username="root", role=Role.ADMIN)
ANALYST = Analyst(analyst_id=2, username="asha", role=Role.ANALYST)
SERVICE = ServiceClient(service_id=9, name="osint-portal")


class FakeServices:
    def __init__(self, rows=None):
        self.rows = list(rows or [])
        self.calls = []

    def create(self, **kw):
        self.calls.append(("create", kw))
        if any(r["name"] == kw["name"] for r in self.rows):
            return None
        row = {"service_id": len(self.rows) + 1, "is_active": True, "revoked_at": None,
               "expires_at": kw.get("expires_at"), "created_by": kw["created_by"],
               "name": kw["name"], "token_hash": kw["token_hash"]}
        self.rows.append(row)
        return dict(row)

    def by_token_hash(self, h):
        self.calls.append(("by_token_hash", h))
        return next((dict(r) for r in self.rows if r.get("token_hash") == h), None)

    def listing(self):
        self.calls.append(("listing", None))
        return [dict(r) for r in self.rows]

    def revoke(self, name, *, by, why=None):
        self.calls.append(("revoke", name))
        for r in self.rows:
            if r["name"] == name and not r["revoked_at"]:
                r.update(revoked_at=NOW, revoked_by=by, revoked_why=why, is_active=False)
                return True
        return False

    def touch(self, sid, now):
        self.calls.append(("touch", sid))


class FakeAudit:
    def __init__(self):
        self.entries = []

    def record(self, actor, action, **kw):
        self.entries.append({"actor": actor, "action": action, **kw})


# ------------------------------------------------------------------ guards
@pytest.mark.parametrize("actor", [ANALYST, SERVICE, None])
def test_only_an_admin_may_issue_and_the_refusal_never_reaches_the_store(actor):
    """A check that fires after the write is decoration. `calls == []` is the assertion."""
    services = FakeServices()
    with pytest.raises(NotAuthorized):
        service_admin.issue_credential(actor, "portal", services=services, now=NOW)
    assert services.calls == []


@pytest.mark.parametrize("actor", [ANALYST, SERVICE, None])
def test_only_an_admin_may_revoke_or_list(actor):
    services = FakeServices()
    for call in (lambda: service_admin.revoke_credential(actor, "portal", services=services),
                 lambda: service_admin.list_credentials(actor, services=services)):
        with pytest.raises(NotAuthorized):
            call()
    assert services.calls == []


def test_a_service_cannot_mint_another_service():
    """The privilege-escalation shape: a machine issuing itself more machines."""
    from crawler.domain.policy.permissions import allowed_actions
    assert Action.SERVICE_CLIENT_MANAGE not in allowed_actions(Role.SERVICE)
    services = FakeServices()
    with pytest.raises(NotAuthorized):
        service_admin.issue_credential(SERVICE, "another", services=services, now=NOW)
    assert services.calls == []


# ------------------------------------------------------------------ issuing
def test_issuing_returns_the_token_once_and_stores_only_its_hash():
    services, audit = FakeServices(), FakeAudit()
    row, token = service_admin.issue_credential(ADMIN, "OSINT-Portal", services=services,
                                                now=NOW, audit=audit)
    stored = services.calls[0][1]
    assert stored["name"] == "osint-portal", "the name is normalized before storage"
    assert token not in str(stored), "the plaintext token is never handed to storage"
    assert stored["token_hash"] == tokens.hash_token(token)
    assert stored["created_by"] == "root"
    assert row["name"] == "osint-portal"


def test_the_token_is_never_written_to_the_audit_log():
    """Same rule that keeps login codes and api_hash out of every other entry."""
    services, audit = FakeServices(), FakeAudit()
    _, token = service_admin.issue_credential(ADMIN, "portal", services=services,
                                              now=NOW, audit=audit)
    assert token not in str(audit.entries)
    assert tokens.hash_token(token) not in str(audit.entries)
    assert audit.entries[0]["detail"]["operation"] == "issue"


def test_a_duplicate_name_is_refused_rather_than_silently_reissued():
    """Reissuing would hand out a second live credential for one integration."""
    services, audit = FakeServices(), FakeAudit()
    service_admin.issue_credential(ADMIN, "portal", services=services, now=NOW)
    with pytest.raises(ServiceAdminError):
        service_admin.issue_credential(ADMIN, "portal", services=services, now=NOW,
                                       audit=audit)
    assert audit.entries[-1]["outcome"] == "error"


def test_a_bad_name_is_refused_and_audited_without_touching_the_store():
    services, audit = FakeServices(), FakeAudit()
    with pytest.raises(ServiceAdminError):
        service_admin.issue_credential(ADMIN, "evil:admin", services=services, now=NOW,
                                       audit=audit)
    assert services.calls == []
    assert audit.entries[-1]["outcome"] == "error"


# ------------------------------------------------------------------ authenticating
def _issued(services, **kw):
    _, token = service_admin.issue_credential(ADMIN, "portal", services=services, now=NOW, **kw)
    return token


def test_a_live_token_authenticates_to_a_service_principal():
    services = FakeServices()
    token = _issued(services)
    actor = service_admin.authenticate(token, services=services, now=NOW)
    assert isinstance(actor, ServiceClient)
    assert actor.username == "svc:portal"
    assert actor.analyst_id is None, "the audit FK must stay NULL for a machine"
    assert ("touch", actor.service_id) in services.calls


@pytest.mark.parametrize("bad", ["", None, "nonsense", "tgc_", "Bearer tgc_abc", 7])
def test_a_malformed_token_is_refused_without_a_database_round_trip(bad):
    services = FakeServices()
    with pytest.raises(ServiceAuthFailed):
        service_admin.authenticate(bad, services=services, now=NOW)
    assert services.calls == []


def test_an_unknown_token_of_the_right_shape_is_refused():
    services = FakeServices()
    _issued(services)
    with pytest.raises(ServiceAuthFailed):
        service_admin.authenticate(tokens.issue(NOW).token, services=services, now=NOW)


def test_a_revoked_token_stops_working_immediately():
    services, audit = FakeServices(), FakeAudit()
    token = _issued(services)
    assert service_admin.revoke_credential(ADMIN, "portal", services=services, audit=audit)
    with pytest.raises(ServiceAuthFailed) as exc:
        service_admin.authenticate(token, services=services, now=NOW)
    assert exc.value.reason == "revoked"


def test_revoking_twice_reports_that_it_was_already_off():
    services = FakeServices()
    _issued(services)
    assert service_admin.revoke_credential(ADMIN, "portal", services=services) is True
    assert service_admin.revoke_credential(ADMIN, "portal", services=services) is False


def test_an_expired_token_stops_working():
    services = FakeServices()
    token = _issued(services, lifetime_days=1)
    with pytest.raises(ServiceAuthFailed) as exc:
        service_admin.authenticate(token, services=services, now=NOW + timedelta(days=2))
    assert exc.value.reason == "expired"


def test_the_failure_is_one_exception_for_every_cause():
    """Distinguishing them would tell an attacker whether a guessed token exists."""
    services = FakeServices()
    causes = []
    for bad in ("nonsense", tokens.issue(NOW).token):
        try:
            service_admin.authenticate(bad, services=services, now=NOW)
        except ServiceAuthFailed as exc:
            causes.append(type(exc))
    assert causes == [ServiceAuthFailed, ServiceAuthFailed]


def test_a_failed_authentication_is_audited_with_no_actor():
    """The credential is what is in question, so there is nobody to name."""
    services, audit = FakeServices(), FakeAudit()
    token = _issued(services)
    service_admin.revoke_credential(ADMIN, "portal", services=services)
    with pytest.raises(ServiceAuthFailed):
        service_admin.authenticate(token, services=services, now=NOW, audit=audit)
    denied = [e for e in audit.entries if e.get("outcome") == "denied"]
    assert denied and denied[-1]["actor"] is None
    assert denied[-1]["detail"]["reason"] == "revoked"


def test_an_already_queued_recheck_still_writes_an_audit_row():
    """`outcome` is CHECK-constrained to ok/denied/error in registry.audit_log.

    `recheck_channel_status` used to pass "already_queued", so Postgres rejected the row and
    AuditLog swallowed the failure by design — the press was never recorded. Measured: 23 API
    calls produced 5 audit rows.
    """
    from crawler.application import investigation_actions_use_case as investigation_actions

    class Repo:
        def channel_status(self, cid):
            return {"channel_id": cid, "status_state": "live"}

        def request_status_recheck(self, cid, by):
            return None                      # one is already queued

    audit = FakeAudit()
    investigation_actions.recheck_channel_status(
        ADMIN, "default", 7, investigation=Repo(), audit=audit)
    entry = audit.entries[-1]
    assert entry["outcome"] in ("ok", "denied", "error"), entry["outcome"]
    assert entry["detail"]["already_queued"] is True
    assert entry["detail"]["task_id"] is None
