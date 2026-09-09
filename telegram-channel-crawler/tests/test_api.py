"""The HTTP surface: authentication, refusals, rate limiting, and what a response carries.

No database. Repositories are replaced through dependency overrides and monkeypatching, and
the unauthenticated tests below rely on the shape check in `deps.actor_for` refusing a
missing or malformed token before any connection is opened.
"""

import typing
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from crawler.application import universal_search
from crawler.application.service_admin import ServiceAuthFailed
from crawler.application.session_control import SessionRestoreFailed
from crawler.domain.entities.analyst import Analyst, Role
from crawler.domain.entities.service import ServiceClient
from crawler.domain.policy import api_limits, credentials as creds, permissions
from crawler.domain.policy import service_tokens
from crawler.domain.policy import sessions as session_policy
from crawler.domain.policy.permissions import NotAuthorized
from crawler.presentation.api import app as api
from crawler.presentation.api import deps, responses, security
from crawler.presentation.api.routes import reports as reports_route
from crawler.presentation.api.routes import channels as channel_routes
from crawler.presentation.api.routes import corpus as corpus_routes

SVC = ServiceClient(service_id=1, name="portal")
CHANNEL = {
    "channel_id": 42, "username": "betting_tips", "title": "Tips",
    "member_count": 900, "risk_score": 12, "classifier_result": "Low Risk",
    "manual_risk_score": 85, "manual_classifier_result": "High Risk (Gambling)",
    "manual_risk_by": "asha",
    "status_state": "live", "status_checked_at": datetime(2026, 8, 20, tzinfo=timezone.utc),
    "status_checked_by": "asha", "tme_link": "https://t.me/betting_tips",
}


@pytest.fixture
def client():
    api.app.dependency_overrides[security.actor] = lambda: SVC
    security._recheck_state.clear()
    yield TestClient(api.app)
    api.app.dependency_overrides.clear()
    security._recheck_state.clear()


@pytest.fixture
def anon():
    """No override: the real dependency runs and must refuse without a credential."""
    api.app.dependency_overrides.clear()
    return TestClient(api.app)


# ------------------------------------------------------------------ authentication
def test_health_needs_no_credential(anon):
    r = anon.get("/api/health")
    assert r.status_code == 200 and r.json()["status"] == "ok"


@pytest.mark.parametrize("path", [
    "/api/channels?q=bet", "/api/channels/42", "/api/channels/42/evidence", "/api/search?q=x",
])
def test_every_other_read_needs_a_credential(anon, path):
    assert anon.get(path).status_code == 401


def test_the_refusal_says_nothing_about_why(anon):
    """Distinguishing unknown from revoked tells a caller whether a guessed token exists.

    Both of these are refused on shape, so neither reaches Postgres — which is also what
    keeps this test database-free.
    """
    bad = anon.get("/api/channels?q=bet", headers={"Authorization": "Bearer not-a-token"})
    none = anon.get("/api/channels?q=bet")
    assert bad.status_code == none.status_code == 401
    assert bad.json() == none.json()


def test_a_missing_or_malformed_token_costs_no_database_round_trip(anon, monkeypatch):
    """The cheap pre-check has to be in front of the connection, not behind it."""
    def explode():
        raise AssertionError("opened a connection to refuse a malformed token")
    monkeypatch.setattr(deps, "registry_connection", explode)
    for headers in ({}, {"Authorization": "Bearer nonsense"}, {"Authorization": "Basic x"}):
        assert anon.get("/api/channels?q=bet", headers=headers).status_code == 401


# ------------------------------------------------------------------ the payload
def test_a_channel_carries_the_analyst_override_and_says_who_set_it(client, monkeypatch):
    """Provenance travels with the value. A bare number handed to another team is the
    failure CLAUDE.md describes: "the model said 12, we say 85" is the finding."""
    @contextmanager
    def fake():
        class R:
            def by_id(self, cid): return [dict(CHANNEL)]
            def search(self, q): return [dict(CHANNEL)]
        yield R()
    monkeypatch.setattr(deps, "channels", fake)
    body = client.get("/api/channels?q=betting_tips").json()["channels"][0]
    assert body["risk_score"] == 85, "the override, not the classifier's 12"
    assert body["classifier_result"] == "High Risk (Gambling)"
    assert body["risk_source"] == "analyst"
    assert body["risk_set_by"] == "asha", "who overruled the model is half the finding"


def test_a_channel_says_whether_it_is_still_up_and_who_checked(client, monkeypatch):
    @contextmanager
    def fake():
        class R:
            def by_id(self, cid): return [dict(CHANNEL)]
            def search(self, q): return [dict(CHANNEL)]
        yield R()
    monkeypatch.setattr(deps, "channels", fake)
    status = client.get("/api/channels?q=x").json()["channels"][0]["status"]
    assert status["state"] == "live"
    assert status["checked_by"] == "asha", "unchecked is not live, and the checker is named"
    assert "stale" in status and status["checked_at"]


def test_an_unknown_channel_is_a_404_not_an_empty_body(client, monkeypatch):
    @contextmanager
    def fake():
        class R:
            def detail(self, cid): return None
        yield R()
    monkeypatch.setattr(deps, "channels", fake)
    assert client.get("/api/channels/999").status_code == 404


def _api_paths():
    """Every path the API publishes.

    Read from the generated schema, not from `app.routes`: since routers were introduced the
    latter holds `_IncludedRouter` wrappers rather than the flat list, and walking it silently
    finds two paths instead of eighteen -- which makes any assertion over it pass for the
    wrong reason.
    """
    return set(api.app.openapi()["paths"])


def test_the_dataset_name_is_not_in_any_path(client):
    """`run` is pinned to `default` and on its way out. Publishing it would make a private
    concept a contract with other teams."""
    paths = _api_paths()
    assert len(paths) > 10, "the path list came back suspiciously short; see _api_paths"
    assert not any("run" in p for p in paths), sorted(paths)


# ------------------------------------------------------------------ input handling
@pytest.mark.parametrize("q", ["", "x" * 501])
def test_a_query_outside_the_bounds_is_refused_before_any_work(client, q):
    assert client.get(f"/api/search?q={q}").status_code == 422


def test_search_reports_a_bad_selector_as_a_client_error(client, monkeypatch):
    from crawler.application.lookup_selector import SelectorQueryError

    @contextmanager
    def fake():
        yield object(), object(), object()

    def boom(*a, **k):
        raise SelectorQueryError("nothing to look up")
    monkeypatch.setattr(deps, "search", fake)
    monkeypatch.setattr(corpus_routes.universal_search, "search", boom)
    r = client.get("/api/search?q=???")
    assert r.status_code == 400 and "nothing to look up" in r.json()["detail"]


def test_a_use_case_refusal_becomes_403_not_500(client, monkeypatch):
    """A guard firing inside a use case must not surface as a server error."""
    from crawler.domain.policy.permissions import Action, NotAuthorized

    @contextmanager
    def fake():
        yield object(), object(), object()

    def refuse(*a, **k):
        raise NotAuthorized(SVC, Action.WEBSITE_REVERSE_LOOKUP)
    monkeypatch.setattr(deps, "search", fake)
    monkeypatch.setattr(corpus_routes.universal_search, "search", refuse)
    assert client.get("/api/search?q=x").status_code == 403


# ------------------------------------------------------------------ rate limiting
def _stub_recheck(monkeypatch):
    from crawler.domain.policy import bans

    @contextmanager
    def fake():
        yield object(), object()
    monkeypatch.setattr(deps, "investigation", fake)
    monkeypatch.setattr(channel_routes.investigation_actions, "recheck_channel_status",
                        lambda *a, **k: (bans.status({"status_state": "live"}), 7))


def test_a_service_may_ask_whether_a_channel_is_still_up(client, monkeypatch):
    _stub_recheck(monkeypatch)
    body = client.post("/api/channels/42/recheck").json()
    assert body["queued"] is True and body["task_id"] == 7
    assert body["known_state"]["state"] == "live"


def test_the_recheck_budget_is_capped_per_service(client, monkeypatch):
    """It spends one resolve from the ~110/hour budget that caps the whole crawl, and the
    crawl's own accounting is per crawler account, not per caller."""
    _stub_recheck(monkeypatch)
    codes = [client.post("/api/channels/42/recheck").status_code
             for _ in range(api_limits.RECHECKS_PER_HOUR + 3)]
    assert codes.count(200) == api_limits.RECHECKS_PER_HOUR
    assert codes[-1] == 429


def test_a_throttled_caller_is_told_when_to_come_back(client, monkeypatch):
    _stub_recheck(monkeypatch)
    for _ in range(api_limits.RECHECKS_PER_HOUR):
        client.post("/api/channels/42/recheck")
    r = client.post("/api/channels/42/recheck")
    assert r.status_code == 429
    assert 0 < int(r.headers["Retry-After"]) <= api_limits.WINDOW_SECONDS


def test_the_window_is_per_service_not_global(client, monkeypatch):
    """One noisy sister project must not throttle another."""
    _stub_recheck(monkeypatch)
    for _ in range(api_limits.RECHECKS_PER_HOUR):
        client.post("/api/channels/42/recheck")
    api.app.dependency_overrides[security.actor] = lambda: ServiceClient(2, "other")
    assert client.post("/api/channels/42/recheck").status_code == 200


def test_a_full_window_reopens_once_it_has_elapsed():
    now = datetime(2026, 8, 25, 12, 0, 0)
    full = api_limits.check(api_limits.RECHECKS_PER_HOUR, now, now)
    assert not full.allowed
    later = api_limits.check(api_limits.RECHECKS_PER_HOUR, now,
                             now + timedelta(seconds=api_limits.WINDOW_SECONDS))
    assert later.allowed


# ------------------------------------------------------------------ the wider surface
def test_every_listing_says_what_it_is_a_slice_of(client, monkeypatch):
    """Twenty of six hundred has to say it is twenty of six hundred."""
    @contextmanager
    def fake():
        class R:
            def page(self, **kw): return [dict(CHANNEL)] * 3, 617
        yield R()
    monkeypatch.setattr(deps, "channels", fake)
    body = client.get("/api/channels?limit=3").json()
    assert body["total"] == 617 and body["limit"] == 3 and body["has_more"] is True
    assert len(body["items"]) == 3


def test_a_page_size_above_the_cap_is_refused(client):
    """366,533 URLs is not a response body, however the query string is written."""
    assert client.get(f"/api/iocs/domains?limit={responses.MAX_PAGE + 1}").status_code == 422
    assert client.get("/api/channels?limit=100000").status_code == 422


def test_an_unknown_ioc_kind_names_the_ones_that_exist(client):
    r = client.get("/api/iocs/passports")
    assert r.status_code == 404
    assert "domains" in r.json()["detail"]


def test_every_ioc_kind_the_repository_supports_is_reachable(client, monkeypatch):
    """`all_kinds` returned eight while the endpoint served six — bots and admins, the two
    that link one operator to several channels, were unreachable."""
    from crawler.adapters.persistence.postgres.ioc_rollup import KINDS

    @contextmanager
    def fake():
        class R:
            def by_kind(self, kind, **kw): return [], 0
        yield R()
    monkeypatch.setattr(deps, "iocs", fake)
    assert {"bots", "admins"} <= set(KINDS)
    for kind in KINDS:
        assert client.get(f"/api/iocs/{kind}").status_code == 200, kind


def test_messages_are_served_as_published_not_as_extracted(client, monkeypatch):
    """The crawler keeps a separate extraction text carrying URLs hidden in buttons. Serving
    that would show a message the channel never posted."""
    @contextmanager
    def fake():
        class R:
            def count_for_channel(self, cid): return 2
            def recent(self, cid, n):
                return [{"message_id": 1, "message_date": None, "raw_text": "hi",
                         "has_media": False}]
        yield R()
    monkeypatch.setattr(deps, "messages", fake)
    item = client.get("/api/channels/42/messages").json()["items"][0]
    assert item["text"] == "hi"
    assert "text_for_extraction" not in item


def test_an_unresolved_reference_keeps_its_handle_rather_than_being_dropped(client, monkeypatch):
    """A reference that did not resolve is not nothing — the target may simply not be crawled."""
    @contextmanager
    def fake():
        class R:
            def out_edges(self, ids, bots):
                return [{"ref_key": "somechannel", "edge_type": "mention",
                         "to_channel_id": None, "cnt": 3,
                         "first_seen": None, "last_seen": None}]
            def resolve_refs(self, keys): return {}
            def inbound_edges(self, cid, idents=()): return []
            def nodes(self, ids): return {}
        yield R()
    monkeypatch.setattr(deps, "graph", fake)
    out = client.get("/api/channels/42/network").json()["outbound"]
    assert out[0]["ref_key"] == "somechannel" and out[0]["target_id"] is None


def test_a_channel_citing_itself_is_not_a_reference(client, monkeypatch):
    """Channels sign their own posts — @mad_apes_call cites itself 214 times. Branding."""
    @contextmanager
    def fake():
        class R:
            def out_edges(self, ids, bots):
                return [{"ref_key": "self", "edge_type": "mention", "to_channel_id": 42,
                         "cnt": 214, "first_seen": None, "last_seen": None}]
            def resolve_refs(self, keys): return {}
            def inbound_edges(self, cid, idents=()): return []
            def nodes(self, ids): return {}
        yield R()
    monkeypatch.setattr(deps, "graph", fake)
    assert client.get("/api/channels/42/network").json()["outbound"] == []


def test_image_search_says_its_answers_are_machine_read(client, monkeypatch):
    """OCR is derived, not evidence, and the hash lets the original be checked."""
    @contextmanager
    def fake():
        class R:
            def images_with_text(self, q, limit=None):
                return [{"sha256": "abc", "ocr_text": "BET NOW"}], 1
            def ocr_coverage(self): return 211995, 311481
        yield R()
    monkeypatch.setattr(deps, "sightings", fake)
    body = client.get("/api/images/search?q=bet").json()
    assert "machine-read" in body["note"] and "311481" in body["note"]
    assert body["items"][0]["sha256"] == "abc"


# =========================================================== analyst authentication
# Stage A. The API had one principal, a machine; these cover the second one, a person.
# No database: `deps.sign_in` and `deps.registry_connection` are replaced, which is also
# what proves the shape checks happen before a connection is opened.

GOOD = "kolkata-frontier-2026"
ANALYST = Analyst(analyst_id=7, username="a.sharma", role=Role.ANALYST,
                  display_name="A. Sharma", is_active=True)
#: 43 URL-safe characters, the shape `sessions.issue` produces. Deliberately not `tgc_`.
SESSION_TOKEN = "s" * 43


class FakeAnalystRepo:
    def __init__(self, **overrides):
        self.row = {
            "analyst_id": 7, "username": "a.sharma", "display_name": "A. Sharma",
            "role": Role.ANALYST.value, "password_hash": creds.hash_password(GOOD),
            "must_change_password": False, "is_active": True,
            "failed_attempts": 0, "locked_until": None,
        }
        self.row.update(overrides)
        self.passwords_set = []

    def credentials_for(self, username):
        return dict(self.row) if username.lower() == self.row["username"] else None

    def get(self, analyst_id):
        if analyst_id != self.row["analyst_id"]:
            return None
        return Analyst(analyst_id=self.row["analyst_id"], username=self.row["username"],
                       role=Role.parse(self.row["role"]),
                       display_name=self.row["display_name"],
                       is_active=self.row["is_active"])

    def record_login_success(self, analyst_id, new_password_hash=None):
        pass

    def record_login_failure(self, analyst_id, attempts, locked_until):
        self.row["failed_attempts"] = attempts
        self.row["locked_until"] = locked_until

    def set_password(self, analyst_id, password_hash, must_change_password=False):
        self.passwords_set.append(password_hash)
        self.row["password_hash"] = password_hash
        self.row["must_change_password"] = must_change_password


class FakeSessionRepo:
    def __init__(self, stored=None):
        self.stored = stored
        self.created = []
        self.touched = []
        self.revoked = []
        self.revoked_all = []

    def create(self, analyst_id, token_hash, expires_at, *, now=None, ip_address=None,
               user_agent=None):
        self.created.append({"analyst_id": analyst_id, "token_hash": token_hash,
                             "ip_address": ip_address, "user_agent": user_agent})
        return 1

    def find(self, token_hash):
        return dict(self.stored) if self.stored else None

    def touch(self, session_id, now=None):
        self.touched.append(session_id)
        return 1

    def revoke(self, token_hash, why=None, now=None):
        self.revoked.append(why)
        return 1

    def revoke_all_for(self, analyst_id, why=None, now=None):
        self.revoked_all.append((analyst_id, why))
        return 2


class FakeAudit:
    def __init__(self):
        self.rows = []

    def record(self, actor, action, *, outcome="ok", run=None, target_platform=None,
               target_key=None, detail=None):
        self.rows.append({"analyst_id": getattr(actor, "analyst_id", None),
                          "username": getattr(actor, "username", None),
                          "action": getattr(action, "value", str(action)),
                          "outcome": outcome, "detail": detail or {}})


@pytest.fixture
def registry(monkeypatch):
    """One (analysts, sessions, audit) triple behind `deps.sign_in`, inspectable afterwards."""
    analysts, sessions, audit = FakeAnalystRepo(), FakeSessionRepo(), FakeAudit()

    @contextmanager
    def fake_sign_in():
        yield analysts, sessions, audit

    monkeypatch.setattr(deps, "sign_in", fake_sign_in)
    # The sign-in window is a module global keyed on the source address, and every TestClient
    # presents the same one. Left uncleared, the first test to reach the cap makes the rest of
    # the file fail with a 429 that has nothing to do with what it was testing.
    security._login_state.clear()
    yield analysts, sessions, audit
    security._login_state.clear()


def _live_session(now=None):
    now = now or datetime.now()
    return {"session_id": 1, "analyst_id": 7,
            "token_hash": session_policy.hash_token(SESSION_TOKEN),
            "created_at": now, "last_seen_at": now,
            "expires_at": now + timedelta(days=7), "revoked_at": None}


@contextmanager
def _fake_registry_connection(analysts, sessions):
    """Stands in for `deps.registry_connection`, returning whichever repo is asked for."""
    class Conn:
        autocommit = False
    yield Conn()


@pytest.fixture
def wired(monkeypatch):
    """`deps.actor_for` running for real over fake repositories.

    The repository classes are replaced rather than the use cases, so the discrimination in
    `actor_for` -- which of the two paths a token takes -- is what is under test.
    """
    analysts, sessions = FakeAnalystRepo(), FakeSessionRepo(stored=_live_session())

    monkeypatch.setattr(deps, "registry_connection",
                        lambda: _fake_registry_connection(analysts, sessions))
    monkeypatch.setattr(deps, "AnalystRepository", lambda conn: analysts)
    monkeypatch.setattr(deps, "SessionRepository", lambda conn: sessions)
    monkeypatch.setattr(deps, "AuditLog", lambda conn: FakeAudit())
    monkeypatch.setattr(deps, "ServiceClientRepository", lambda conn: object())
    monkeypatch.setattr(deps.service_admin, "authenticate",
                        lambda token, **kw: SVC)
    return analysts, sessions


# --------------------------------------------------------- which principal a token names
def test_a_session_token_resolves_to_the_analyst_it_belongs_to(wired):
    _analysts, sessions = wired
    with deps.actor_for(SESSION_TOKEN) as principal:
        assert isinstance(principal, Analyst)
        assert principal.username == "a.sharma" and principal.role is Role.ANALYST
    assert sessions.touched == [1], "the idle clock is only pushed out by touch()"


def test_a_service_token_never_takes_the_analyst_path(wired):
    """The prefix is checked first, and swapping the two branches must break this.

    A `tgc_` credential is 47 URL-safe characters, so it satisfies the session shape test as
    well. Were the order reversed it would be looked up as a session, match nothing and be
    refused -- a correct-looking 401 that would leave every sister project locked out with
    the response saying only "invalid credential".
    """
    _analysts, sessions = wired
    with deps.actor_for("tgc_" + "x" * 43) as principal:
        assert principal is SVC
    assert sessions.find(None) is not None, "fixture is wired; the session was simply not read"
    assert sessions.touched == []


@pytest.mark.parametrize("token", ["", None, "short", "has spaces in it", "Basic zzz"])
def test_a_malformed_token_is_refused_without_a_connection(token, monkeypatch):
    def explode():
        raise AssertionError("opened a connection to refuse a malformed token")
    monkeypatch.setattr(deps, "registry_connection", explode)
    with pytest.raises(ServiceAuthFailed):
        with deps.actor_for(token):
            pass


def test_a_deactivated_analyst_is_refused_on_the_next_request_not_the_next_sign_out(wired):
    """The reason the analyst is re-read rather than cached in the session row."""
    analysts, sessions = wired
    analysts.row["is_active"] = False
    with pytest.raises(SessionRestoreFailed):
        with deps.actor_for(SESSION_TOKEN):
            pass
    assert sessions.revoked == ["deactivated"]


def test_an_idle_session_is_refused_and_revoked(wired, monkeypatch):
    _analysts, sessions = wired
    stale = datetime.now() - timedelta(seconds=session_policy.IDLE_SECONDS + 60)
    sessions.stored = {**_live_session(), "last_seen_at": stale, "created_at": stale}
    with pytest.raises(SessionRestoreFailed):
        with deps.actor_for(SESSION_TOKEN):
            pass
    assert sessions.revoked == ["idle"]


def test_both_refusals_reach_the_client_as_one_401(anon, monkeypatch):
    """A person's expired session and a machine's revoked credential are the same answer."""
    @contextmanager
    def refuse_analyst(token):
        raise SessionRestoreFailed("expired")
        yield  # pragma: no cover
    monkeypatch.setattr(deps, "actor_for", refuse_analyst)
    r = anon.get("/api/channels/42", headers={"Authorization": f"Bearer {SESSION_TOKEN}"})
    assert r.status_code == 401
    assert r.json() == {"detail": "invalid or revoked credential"}


# ------------------------------------------------------------------------------ sign in
def test_a_correct_password_returns_a_session_token_and_what_it_may_do(registry):
    analysts, sessions, _audit = registry
    r = TestClient(api.app).post("/api/auth/login",
                                 json={"username": "a.sharma", "password": GOOD})
    body = r.json()
    assert r.status_code == 200
    assert body["kind"] == "analyst" and body["analyst_id"] == 7
    assert session_policy.looks_like_token(body["token"])
    # Stored hashed, never in plaintext -- the same rule as the cookie the console keeps.
    assert sessions.created[0]["token_hash"] == session_policy.hash_token(body["token"])
    assert body["token"] not in str(sessions.created)


def test_the_session_token_is_the_console_s_own_kind_and_not_a_second_scheme(registry):
    """One kind of session means an admin revoking somebody's sessions revokes this one."""
    _analysts, sessions, _audit = registry
    TestClient(api.app).post("/api/auth/login",
                             json={"username": "a.sharma", "password": GOOD})
    assert sessions.created[0]["analyst_id"] == 7
    assert not sessions.created[0]["token_hash"].startswith(service_tokens.TOKEN_PREFIX)


def test_an_analyst_is_told_the_fifteen_things_a_service_may_not_do(registry):
    """`allowed_actions` is what lets a UI hide what would be refused anyway.

    Fifteen since the dead-letter button: `complaint_resend` asks us to push a result to their
    tool again. Their own token is refused it -- they can already fetch the result by polling,
    and the button exists for a delivery that failed at THEIR end, which is the one moment
    their service's word for what happened is worth least.

    Fourteen before that, with complaints: `view_complaints` is an analyst's screen and means nothing to a
    machine, which reads a complaint through the API instead. `complaint_read` and
    `complaint_file` are granted to both -- the complaint-tracking tool is operated by analysts
    -- so neither appears here.

    Thirteen before that, since the labelling study: `channel_label` is granted to analysts, because the
    study needs more than one person's judgement, and withheld from a service, because a
    sister project's token must not be able to write into the gold set the paper rests on.

    Twelve before that, since `website_probe` was split out of `view_investigation`. It
    reaches outward — the request leaves this machine and lands in the logs of a site the
    crawl is investigating — and a service holding the view action must not spend that on our
    behalf.
    """
    body = TestClient(api.app).post(
        "/api/auth/login", json={"username": "a.sharma", "password": GOOD}).json()
    allowed = set(body["allowed_actions"])
    assert "channel_risk_override" in allowed and "crawl_request" in allowed
    service_allowed = {a.value for a in permissions.allowed_actions(Role.SERVICE)}
    assert allowed - service_allowed == {
        "channel_refetch", "channel_rescore", "crawl_request", "task_repoint", "task_cancel",
        "task_release", "task_stop", "case_record", "case_update_own", "report_generate",
        "channel_risk_override", "website_probe", "channel_label", "view_complaints",
        "complaint_resend"}


def test_an_analyst_token_may_override_a_risk_score_and_a_service_token_may_not(registry):
    """The gate every Stage B write will sit behind, checked at the policy it comes from."""
    body = TestClient(api.app).post(
        "/api/auth/login", json={"username": "a.sharma", "password": GOOD}).json()
    signed_in = Analyst(analyst_id=body["analyst_id"], username=body["username"],
                        role=Role.parse(body["role"]), is_active=body["is_active"])
    permissions.require(signed_in, permissions.Action.CHANNEL_RISK_OVERRIDE)
    with pytest.raises(NotAuthorized):
        permissions.require(SVC, permissions.Action.CHANNEL_RISK_OVERRIDE)


@pytest.mark.parametrize("username,password", [
    ("a.sharma", "wrong-password"), ("nobody", GOOD)])
def test_a_wrong_password_and_an_unknown_user_give_the_same_words(registry, username,
                                                                  password):
    r = TestClient(api.app).post("/api/auth/login",
                                 json={"username": username, "password": password})
    assert r.status_code == 401
    assert r.json()["detail"] == "Incorrect username or password."


def test_a_deactivated_account_is_told_so_rather_than_given_the_generic_message(registry):
    analysts, _sessions, _audit = registry
    analysts.row["is_active"] = False
    r = TestClient(api.app).post("/api/auth/login",
                                 json={"username": "a.sharma", "password": GOOD})
    assert r.status_code == 401 and "deactivated" in r.json()["detail"]


def test_a_temporary_password_gets_no_session(registry):
    """Issuing one would be a full-power token that never has to change the password."""
    analysts, sessions, audit = registry
    analysts.row["must_change_password"] = True
    r = TestClient(api.app).post("/api/auth/login",
                                 json={"username": "a.sharma", "password": GOOD})
    assert r.status_code == 403
    assert sessions.created == [], "no session may exist for a temporary password"
    assert "token" not in r.json()
    # A code beside the sentence: a client branching on prose breaks the first time somebody
    # improves the wording, and the improvement looks harmless.
    assert r.json()["reason"] == "must_change_password"
    assert r.json()["username"] == "a.sharma"
    denied = [row for row in audit.rows if row["outcome"] == "denied"]
    assert denied and denied[-1]["detail"]["reason"] == "must_change_password"


def test_no_credential_material_reaches_the_audit_log(registry):
    """Login codes, 2FA passwords and api_hash are absent from every detail; so is this."""
    analysts, _sessions, audit = registry
    analysts.row["must_change_password"] = True
    client = TestClient(api.app)
    client.post("/api/auth/login", json={"username": "a.sharma", "password": GOOD})
    client.post("/api/auth/login", json={"username": "a.sharma", "password": "guessing"})
    client.post("/api/auth/password", json={"username": "a.sharma",
                                            "current_password": GOOD,
                                            "new_password": "chennai-monsoon-2026"})
    trail = str(audit.rows)
    assert GOOD not in trail and "guessing" not in trail
    assert "chennai-monsoon-2026" not in trail


# ------------------------------------------------------------------------ rate limiting
def test_sign_in_attempts_are_paced_per_source(registry):
    """scrypt is ~32ms a go, so an unpaced endpoint is CPU anybody can spend."""
    client = TestClient(api.app)
    body = {"username": "a.sharma", "password": "wrong"}
    codes = [client.post("/api/auth/login", json=body).status_code
             for _ in range(api_limits.LOGINS_PER_WINDOW + 1)]
    assert codes[:-1] == [401] * api_limits.LOGINS_PER_WINDOW
    assert codes[-1] == 429


def test_a_forwarded_address_is_trusted_only_from_the_proxy():
    """Otherwise a caller picks their own bucket, which is the same as having no limit."""
    assert security.client_ip(_request("127.0.0.1", {"x-forwarded-for": "10.0.0.9, 10.0.0.1"})) \
        == "10.0.0.9"
    assert security.client_ip(_request("203.0.113.7", {"x-forwarded-for": "10.0.0.9"})) \
        == "203.0.113.7"
    assert security.client_ip(_request("127.0.0.1", {})) == "127.0.0.1"


def _request(host, headers):
    class R:
        client = type("C", (), {"host": host})()
    R.headers = headers
    return R()


def test_rechecks_are_counted_per_caller_not_per_service_id(client, monkeypatch):
    """An analyst and a service both hold CHANNEL_RECHECK_STATUS and both number from 1."""
    assert security.principal_key(SVC) == "svc:portal"
    assert security.principal_key(ANALYST) == "a.sharma"
    assert security.principal_key(SVC) != security.principal_key(ANALYST)


# ------------------------------------------------------------------- password and logout
def test_replacing_a_password_ends_every_session_it_opened(registry):
    analysts, sessions, _audit = registry
    r = TestClient(api.app).post("/api/auth/password",
                                 json={"username": "a.sharma", "current_password": GOOD,
                                       "new_password": "chennai-monsoon-2026"})
    assert r.status_code == 200 and r.json()["sessions_ended"] == 2
    assert sessions.revoked_all == [(7, "password_changed")]
    assert analysts.passwords_set and analysts.row["must_change_password"] is False


def test_a_weak_new_password_is_a_400_and_a_wrong_current_one_is_a_401(registry):
    weak = TestClient(api.app).post("/api/auth/password",
                                    json={"username": "a.sharma", "current_password": GOOD,
                                          "new_password": "x"})
    assert weak.status_code == 400
    wrong = TestClient(api.app).post("/api/auth/password",
                                     json={"username": "a.sharma",
                                           "current_password": "nope",
                                           "new_password": "chennai-monsoon-2026"})
    assert wrong.status_code == 401


def test_logout_revokes_the_session_the_token_names(registry):
    _analysts, sessions, _audit = registry
    r = TestClient(api.app).post("/api/auth/logout",
                                 headers={"Authorization": f"Bearer {SESSION_TOKEN}"})
    assert r.status_code == 200 and r.json()["ended"] == 1
    assert sessions.revoked == ["signed_out"]


def test_logout_works_with_a_token_that_is_already_dead(registry):
    """The token most worth discarding is the expired one; refusing it would strand a client."""
    r = TestClient(api.app).post("/api/auth/logout",
                                 headers={"Authorization": f"Bearer {SESSION_TOKEN}"})
    assert r.status_code == 200


def test_a_service_credential_cannot_be_logged_out(registry):
    """It has no session. "ended 0" would read as a token that had already expired."""
    _analysts, sessions, _audit = registry
    r = TestClient(api.app).post(
        "/api/auth/logout", headers={"Authorization": "Bearer tgc_" + "x" * 43})
    assert r.status_code == 400 and "revoke" in r.json()["detail"]
    assert sessions.revoked == []


# ------------------------------------------------------------------------------- whoami
def test_whoami_names_the_kind_of_caller_and_never_makes_a_machine_look_like_staff(client):
    body = client.get("/api/auth/me").json()
    assert body["kind"] == "service" and body["username"] == "svc:portal"
    # The audit FK must stay NULL for a machine -- a row naming a service as though it were
    # staff is worse than no row.
    assert body["analyst_id"] is None
    assert "report_generate" not in body["allowed_actions"]


def test_whoami_for_an_analyst_carries_the_analyst_id_the_audit_will_use(monkeypatch):
    api.app.dependency_overrides[security.actor] = lambda: ANALYST
    try:
        body = TestClient(api.app).get("/api/auth/me").json()
        assert body["kind"] == "analyst" and body["analyst_id"] == 7
        assert body["role"] == "analyst"
    finally:
        api.app.dependency_overrides.clear()


def test_whoami_needs_a_credential(anon):
    assert anon.get("/api/auth/me").status_code == 401


# ================================================================ the shape of the package
# `app.py` is the file every stage adds to. Stage B alone brings roughly twenty write
# endpoints, so without a guard the split just performed undoes itself one commit at a time.

ROUTE_VERBS = {"get", "post", "put", "patch", "delete", "head", "options"}


def _decorators(path):
    """(decorated function name, attribute called) for every decorator in a module."""
    import ast
    tree = ast.parse(open(path).read())
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for dec in node.decorator_list:
            call = dec.func if isinstance(dec, ast.Call) else dec
            if isinstance(call, ast.Attribute):
                yield node.name, call.attr


def test_app_py_defines_no_routes():
    """Handlers belong to a router. `app.py` mounts them and owns nothing else.

    A front door that grows an endpoint per feature stops being readable at about the size of
    a page, which is what this file was heading for: 619 lines and 18 routes before Stage B
    added its writes.
    """
    offenders = [name for name, attr in _decorators("crawler/presentation/api/app.py")
                 if attr in ROUTE_VERBS]
    assert offenders == [], (
        f"{offenders} is a route defined in app.py. Put it in the router for its resource "
        "-- routes/channels.py, routes/corpus.py, routes/auth.py, routes/meta.py -- or add a "
        "new one and mount it.")


def test_every_route_module_is_mounted():
    """A router nobody includes is a set of endpoints that quietly 404.

    Nothing about calling the API reveals it: an unmounted path and a path that was never
    written both answer the same way.
    """
    import importlib
    import pkgutil
    from crawler.presentation.api import routes

    published = _api_paths()
    for _finder, name, _ispkg in pkgutil.iter_modules(routes.__path__):
        module = importlib.import_module(f"crawler.presentation.api.routes.{name}")
        # `r.path` already carries the router's prefix; concatenating it again yields
        # `/api/auth/api/auth/login`, which looks like a mounting bug and is not one.
        declared = {r.path for r in module.router.routes}
        missing = declared - published
        assert missing == set(), (
            f"routes/{name}.py declares {sorted(missing)}, which the app does not publish. "
            "Add `app.include_router` for it in app.py.")


def test_the_route_table_is_the_size_it_was_last_agreed_to_be():
    """A count, deliberately needing an edit when the surface changes.

    105 with the two diagnostics reads: which logs this machine keeps, and a tail of one.
    Admin only, and reads -- nothing there starts, stops or retries anything;
    103 with the dead-letter re-send, which is the console's button on the complaints page;
    102 with complaint intake: filing one, the register, one complaint's status, and the
    report a complaint entitles its filer to. Three paths, four operations -- the register
    and the filing share `/api/complaints`;
    99 with the labelling assignments listing;
    98 with the case-file overview strip and the live Executing-now poll;
    96 with the labelling study's seven -- temporary, and removed whole with the study;
    89 with putting a crawler account back in use — the undo for a removal that now
    deactivates the database row instead of pretending to delete a roster entry;
    88 with the OCR rescore; 87 with OCR readers on this machine (status, start, stop,
    and one reader's log);
    84 with the worker log tail; 83 with /api/reference, which serves this table rather than
    adding to what the crawler does; 82 once the Control Center's seven landed; 75 with report formats; 74 with the case
    file's six; 68 with the Dashboard's; 64 with the Fetch screen's reads; 59 after Stage D
    added progress; 57 after Stage C; 52 after Stage B; 18 before it.

    What this catches is a route or a whole
    router disappearing -- `test_every_route_module_is_mounted` catches an unmounted module,
    but not an endpoint deleted from one that is mounted. Editing the number is the point:
    it makes a change to the published surface something somebody confirmed.
    """
    paths = _api_paths()
    assert len(paths) == 105, sorted(paths)
    for expected in ("/api/health", "/api/auth/login", "/api/auth/me", "/api/channels",
                     "/api/channels/{channel_id}/recheck", "/api/iocs/{kind}", "/api/search"):
        assert expected in paths, f"{expected} is gone from the route table"


# ================================================================= Stage B: the write surface
# "Done when: every use case an analyst can invoke from a page has an endpoint, and a service
# token is refused on each write." The refusal is `require()` inside the use case, not anything
# a handler does -- so what these check is that the guard is genuinely in the path, and that a
# refusal never reaches a repository method.

#: The one write a sister project may make. Granted deliberately: "is this channel still up?"
#: cannot be read from stored data, because `bans.status` returns `unchecked` until somebody
#: looks, so serving the stored value would answer a liveness question with silence.
SERVICE_MAY_WRITE = {("POST", "/api/channels/{channel_id}/recheck"),
                     # The complaint-tracking tool's own filing. It is the one write a
                     # machine may make, and it is capped and attributable: at most fifty
                     # channels, every one of them tied to a complaint number, queued through
                     # the same `SeedRepository.queue` a person uses. `CRAWL_REQUEST` stays
                     # withheld -- that one queues open-ended work against the same budget
                     # with nothing naming a reason.
                     ("POST", "/api/complaints")}

#: POSTs because they carry a file, not because they change anything, and
#: `WEBSITE_REVERSE_LOOKUP` is granted to services -- so they belong in
#: `test_a_service_may_run_a_hash_lookup` below, which stands a real search behind them,
#: rather than here where every repository returns None.
UPLOAD_ENDPOINTS = {"/api/search/image", "/api/search/apk"}

#: Unauthenticated by design -- they are how a principal is obtained in the first place.
NOT_GUARDED = {"/api/auth/login", "/api/auth/password", "/api/auth/logout"}

#: A body good enough to get past pydantic. A 422 would mask the 403 this is looking for.
WRITE_BODIES = {
    "/api/channels/{channel_id}/risk": {"classification": "High Risk (Gambling)",
                                        "score": 85, "reason": "operator confirmed"},
    "/api/channels/{channel_id}/refetch": {"depth": 500},
    "/api/domains/suppress": {"domains": ["example.com"], "reason": "hosting provider"},
    "/api/domains/unsuppress": {"domains": ["example.com"]},
    # Needs a valid body or FastAPI answers 422 from its own validation, before the handler
    # runs at all -- so the guard would never be reached and the refusal never tested.
    "/api/websites/probe": {"targets": ["example.com"]},
    "/api/ocr/workers": {"name": "desk-1"},
    "/api/ocr/workers/{worker_id}/active": {"is_active": False},
    "/api/seeds": {"seed": "@some_channel"},
    "/api/complaints": {"complaint_number": 4417, "channels": ["@mahadev_book"]},
    "/api/complaints/{complaint_number}/resend": {"channel": "@mahadev_book"},
    "/api/launches": {"target": "@some_channel"},
    "/api/tasks/{task_id}/repoint": {"account_id": 3},
    "/api/tasks/{task_id}/cancel": {"reason": "duplicate"},
    "/api/analysts": {"username": "newcomer", "role": "analyst"},
    "/api/analysts/{analyst_id}/active": {"is_active": False},
    "/api/analysts/{analyst_id}/role": {"role": "admin"},
    "/api/services": {"name": "portal", "description": "the sister project"},
    "/api/services/{name}/revoke": {"reason": "rotated"},
    "/api/settings/crawl": {"values": {"RESOLVES_PER_HOUR": 40}},
    "/api/research/labelling/verdict": {"channel_id": 1, "verdict": "yes"},
    "/api/telegram-accounts/{session_name}": {"name": "acct", "phone": "+919000000000"},
    "/api/telegram-accounts/{session_name}/login/begin": {"phone": "+919000000000"},
    "/api/telegram-accounts/{session_name}/login/code": {"code": "12345"},
    "/api/telegram-accounts/{session_name}/login/password": {"password": "hunter2"},
    "/api/telegram-accounts/{session_name}/rate-limit": {"resolves_per_hour": 40},
    "/api/telegram-accounts/{session_name}/active": {"is_active": True},
}



#: Path parameters, so a request reaches the handler rather than stopping at a 422.
#:
#: A 422 for an authenticated-but-unauthorised caller arrives *before* the 403, because FastAPI
#: validates the body while it solves dependencies. That is not the leak it looks like: an
#: unauthenticated caller gets 401 whatever the body, and `/api/openapi.json` publishes the
#: schema to anyone. What it does mean is that this test must send bodies that parse, or it
#: would pass on a 422 and prove nothing about the guard.
PATH_PARAMS = {"{channel_id}": "42", "{task_id}": "7", "{analyst_id}": "5",
               "{complaint_number}": "4417",
               "{session_name}": "crawler1", "{name}": "portal", "{kind}": "wallet",
               "{worker_id}": "3", "{sha256}": "a" * 64}


def _write_endpoints():
    """Every mutating path the app publishes, discovered rather than listed.

    Discovered on purpose: a list maintained by hand is one a new endpoint is forgotten from,
    and the endpoint it is forgotten from is the one nobody checked the guard on.
    """
    found = []
    for path, methods in api.app.openapi()["paths"].items():
        if path in NOT_GUARDED:
            continue
        for method in methods:
            if method.upper() in ("POST", "PUT", "PATCH", "DELETE"):
                if path in UPLOAD_ENDPOINTS:
                    continue
                found.append((method.upper(), path))
    return sorted(found)


class Recorder:
    """Anything a use case might be handed, recording every method called on it."""

    def __init__(self, calls=None):
        self.calls = calls if calls is not None else []

    def __getattr__(self, name):
        def record(*args, **kwargs):
            self.calls.append(name)
            return None
        return record


def _dep_arity():
    """How many repositories each dependency yields, read from `deps.py` itself.

    Derived rather than tabulated: a table goes stale the moment a dependency is added, and it
    goes stale silently -- the failure is "cannot unpack non-iterable Recorder", which reads as
    a bug in the handler rather than a gap in the test's bookkeeping.
    """
    import ast
    import inspect
    tree = ast.parse(inspect.getsource(deps))
    arity = {}
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for child in ast.walk(node):
            if isinstance(child, ast.Yield) and child.value is not None:
                arity[node.name] = (len(child.value.elts)
                                    if isinstance(child.value, ast.Tuple) else 1)
    return arity


@pytest.fixture
def no_repository_may_be_touched(monkeypatch):
    """Replace every dependency with recorders sharing one call list, and hand it back.

    `link_check` is stubbed too. It is not a dependency, so nothing above would replace it —
    and if the guard on `/api/websites/probe` ever regressed, this test would send real HTTP
    requests to whatever is in `WRITE_BODIES`. A unit test must not be able to reach the
    network to discover that a permission is missing.
    """
    calls = []
    arities = _dep_arity()

    from crawler.adapters import link_check

    def refuse_to_probe(targets, on_result=None):
        calls.append(("link_check.check_many", tuple(targets)))
        return []

    monkeypatch.setattr(link_check, "check_many", refuse_to_probe)

    def fake_for(arity):
        @contextmanager
        def fake(*a, **k):
            yield (Recorder(calls) if arity == 1
                   else tuple(Recorder(calls) for _ in range(arity)))
        return fake

    for name in dir(deps):
        if name.startswith("_") or name in ("RUN", "actor_for"):
            continue
        attr = getattr(deps, name)
        # Defined in deps.py, not merely imported into it: `registry_connection` and
        # `run_connection` are context managers too, and they are what the real dependencies
        # are built from rather than dependencies themselves.
        if getattr(attr, "__module__", None) != deps.__name__:
            continue
        if callable(attr) and hasattr(attr, "__wrapped__"):
            assert name in arities, f"{name} yields nothing this test can stand in for"
            monkeypatch.setattr(deps, name, fake_for(arities[name]))
    # These four are plain functions rather than context managers, so the loop above skips
    # them. Patched explicitly to keep the test hermetic: unpatched, a refused call still
    # imports `process_manager` and `account_manager` on the way to being refused.
    monkeypatch.setattr(deps, "rescorer", lambda: (lambda *a, **k: calls.append("rescore")))
    monkeypatch.setattr(deps, "expand_min_risk", lambda: 30)
    monkeypatch.setattr(deps, "workers", lambda: Recorder(calls))
    monkeypatch.setattr(deps, "account_manager", lambda: Recorder(calls))
    monkeypatch.setattr(deps, "settings_store", lambda: Recorder(calls))
    monkeypatch.setattr(deps, "reclassifier", lambda: (lambda *a, **k: calls.append("reclass")))
    return Recorder(calls)


@pytest.mark.parametrize("method,path", _write_endpoints())
def test_every_write_refuses_a_service_credential(method, path,
                                                  no_repository_may_be_touched):
    """A machine may read the corpus and ask whether a channel is up. It may not steer the crawl.

    The eleven actions an analyst holds that a service does not are precisely the ones that
    write or steer, and this is the assertion that they stay that way as endpoints are added.
    """
    # Overridden, not monkeypatched: `Depends(security.actor)` captured the function object
    # at import, so replacing the module attribute changes the override key and not the
    # dependency -- which reads as a 401 from the real resolver and looks like a token problem.
    api.app.dependency_overrides[security.actor] = lambda: SVC
    try:
        url = path
        for token, value in PATH_PARAMS.items():
            url = url.replace(token, value)
        # A granted endpoint runs its use case for real, against recorders that answer None
        # to everything, so it usually ends in an exception rather than a response. That is
        # not what this test measures -- it asks only whether the credential was refused --
        # so for those the exception is rendered as a 500. Every other endpoint keeps
        # raising: when a guard that should refuse instead breaks, the traceback is the
        # useful answer.
        client = TestClient(api.app,
                            raise_server_exceptions=(method, path) not in SERVICE_MAY_WRITE)
        r = client.request(method, url, json=WRITE_BODIES.get(path))
    finally:
        api.app.dependency_overrides.clear()

    if (method, path) in SERVICE_MAY_WRITE:
        assert r.status_code != 403, f"{method} {path} is meant to be granted to a service"
        return

    assert r.status_code == 403, f"{method} {path} answered {r.status_code}: {r.text[:200]}"
    # A guard that fires after the write is decoration.
    assert no_repository_may_be_touched.calls == [], (
        f"{method} {path} reached {no_repository_may_be_touched.calls} before refusing")


def test_the_write_endpoints_cover_what_an_analyst_does():
    """Every analyst action that is not a report or a read has a way in over HTTP.

    Reports are Stage C -- they return bytes, and that is a different piece of plumbing.
    """
    writes = {p for _m, p in _write_endpoints()}
    for expected in ("/api/channels/{channel_id}/risk",
                     "/api/channels/{channel_id}/refetch",
                     "/api/channels/{channel_id}/rescore",
                     "/api/domains/suppress", "/api/seeds", "/api/launches",
                     "/api/tasks/{task_id}/cancel", "/api/tasks/{task_id}/repoint",
                     "/api/tasks/{task_id}/release", "/api/tasks/{task_id}/stop"):
        assert expected in writes, f"{expected} is missing from the write surface"


def _methods_called_on(module, argument):
    """Every method a use-case module calls on the dependency named `argument`.

    Read from the source, so it covers whatever the module actually does rather than whatever
    a docstring says it needs.
    """
    import ast
    import inspect
    called = set()
    for node in ast.walk(ast.parse(inspect.getsource(module))):
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and isinstance(node.func.value, ast.Name)
                and node.func.value.id == argument):
            called.add(node.func.attr)
    return called


#: (dependency, slot, use-case module, argument name). The slot is which repository of the
#: tuple `deps.<dependency>` yields is passed as that argument.
WIRING = [
    ("queue", 0, "queue_actions", "tasks"),
    ("queue_with_accounts", 0, "queue_actions", "tasks"),
    ("queue_sweeps", 0, "queue_admin", "tasks"),
    ("investigation", 0, "investigation_actions", "investigation"),
    ("launch", 0, "launch_investigation", "investigation"),
    ("seeds", 0, "add_seed", "seeds"),
    ("registry", 0, "analyst_admin", "analysts"),
    ("services", 0, "service_admin", "services"),
]


@pytest.mark.parametrize("dependency,slot,use_case,argument", WIRING)
def test_each_dependency_carries_the_methods_its_use_case_calls(dependency, slot, use_case,
                                                                argument):
    """The composition root hands over a repository that can actually do the job.

    This exists because it did not, and nothing caught it: `queue_actions` takes its argument
    as `tasks` and needs `InvestigationRepository`, while `queue_admin` takes the same name and
    needs `TaskQueueRepository`. Wiring the second into the first type-checks, reads correctly,
    passes every test with a permissive fake, and fails only when somebody presses Cancel --
    with `AttributeError: 'TaskQueueRepository' object has no attribute 'task'`.

    Found by running it against the live database. This is the cheaper way to find it again.
    """
    import ast
    import importlib
    import inspect

    module = importlib.import_module(f"crawler.application.{use_case}")
    needed = _methods_called_on(module, argument)

    # Which class `deps.<dependency>` puts in that slot, read from its `yield`.
    tree = ast.parse(inspect.getsource(getattr(deps, dependency)))
    yielded = next(n.value for n in ast.walk(tree) if isinstance(n, ast.Yield))
    element = yielded.elts[slot] if isinstance(yielded, ast.Tuple) else yielded
    class_name = element.func.id

    import crawler.presentation.api.deps as deps_module
    repository = getattr(deps_module, class_name)
    missing = {m for m in needed if not hasattr(repository, m)}
    assert missing == set(), (
        f"deps.{dependency}() slot {slot} yields {class_name}, which cannot serve "
        f"{use_case}.{argument}: missing {sorted(missing)}")


# ------------------------------------------------------------------------ Stage C: files
def test_a_service_may_run_a_hash_lookup_and_the_file_is_never_kept(client, monkeypatch):
    """The upload is hashed and discarded. Nothing is stored, unpacked or executed.

    A POST because it carries a file, not because it changes anything -- so a service
    credential is allowed, exactly as it is for the reverse lookup this is a form of.
    """
    import hashlib

    from crawler.presentation.api.routes import corpus as corpus_routes

    seen = {}

    def fake_search(actor, run, text, **kwargs):
        seen["text"] = text
        seen["kind"] = kwargs.get("kind")
        return universal_search.UniversalSearch(raw=text)

    @contextmanager
    def fake_deps():
        yield object(), object(), FakeAudit()

    monkeypatch.setattr(deps, "search", fake_deps)
    monkeypatch.setattr(corpus_routes.universal_search, "search", fake_search)

    payload = b"\x89PNG\r\n\x1a\n" + b"not really an image" * 100
    r = client.post("/api/search/image",
                    files={"file": ("creative.png", payload, "image/png")})
    assert r.status_code == 200, r.text[:300]
    body = r.json()
    assert body["sha256"] == hashlib.sha256(payload).hexdigest()
    assert seen["text"] == body["sha256"], "the digest is what gets searched, not the bytes"
    assert seen["kind"] == "image_sha256"
    # The limitation is stated in the answer, not left to the client to know.
    assert "exact file" in body["note"]


def test_an_upload_above_the_cap_is_refused_before_it_is_all_read(client):
    """A file is read into memory to be hashed, so the cap is what stops one request costing
    the process. Refused while streaming rather than after."""
    from crawler.presentation.api.routes import corpus as corpus_routes

    oversize = b"x" * (corpus_routes.MAX_UPLOAD_BYTES + 1024)
    r = client.post("/api/search/apk", files={"file": ("big.apk", oversize,
                                                       "application/octet-stream")})
    assert r.status_code == 413


def test_an_empty_upload_is_a_400_not_the_hash_of_nothing(client):
    """`sha256("")` is a real, constant hash. Searching it would look like an honest miss."""
    r = client.post("/api/search/image", files={"file": ("empty.png", b"", "image/png")})
    assert r.status_code == 400


def test_no_path_is_shadowed_by_another_router_s_parameter():
    """A literal suffix must not sit behind a `{param}` that would swallow it.

    `/api/iocs/wallets.csv` matches `/api/iocs/{kind}` as the literal string `wallets.csv`, so
    the JSON route answers first, reports an unknown kind, and the CSV is unreachable. Which
    one wins depends on the order the routers were mounted in, which is not something a URL
    should depend on -- so the CSVs live under `/api/exports/` instead.
    """
    import re

    paths = _api_paths()
    parameterised = [p for p in paths if re.search(r"\{[^}]+\}$", p)]
    for path in paths:
        for other in parameterised:
            prefix = other[:other.rindex("{")]
            if path == other or not path.startswith(prefix):
                continue
            tail = path[len(prefix):]
            assert "/" in tail, (
                f"{path} is shadowed by {other}: the parameter matches {tail!r} whole, so "
                "whichever router was mounted first answers.")


def test_the_report_serves_every_container_from_one_html_string():
    """A PDF and a Word file are the same report, differing in what a recipient can do with it.

    Only `json` may omit the contact sheet -- the console's JSON download never carried it.
    Everything else is the same sections in the same order, because a report that drops a
    section depending on its container is not comparable with itself.
    """
    from crawler.presentation.api.routes import reports as report_routes

    assert set(report_routes.FORMATS) == {"json", "html", "pdf", "docx"}
    for fmt in ("html", "pdf", "docx"):
        assert report_routes.renderer_for(fmt) is not None
    # The HTML renderer goes through `generate_channel_report` like the others, so it is
    # audited and stamped rather than short-circuited in the handler.
    assert hasattr(report_routes._HtmlRenderer, "FORMAT")
    assert hasattr(report_routes._HtmlRenderer, "EXTENSION")
    assert hasattr(report_routes._HtmlRenderer, "MIME")


def test_the_csv_the_api_serves_is_the_one_the_console_serves():
    """One definition of the fourteen columns, now in the application layer.

    The Streamlit module is a re-export so its call sites read unchanged; if these two ever
    stop being the same object, two exports that look comparable have stopped being so.
    """
    from crawler.application import exports as application_exports
    from crawler.presentation.streamlit import exports as console_exports

    assert console_exports.CHANNEL_COLUMNS is application_exports.CHANNEL_COLUMNS
    assert console_exports.channels_csv is application_exports.channels_csv


# ------------------------------------------------------------------- Stage D: progress
# The three claims `domain/policy/progress.py` refuses to make, checked at the HTTP edge --
# each is one the obvious implementation makes by accident, and each would be a confident
# wrong answer to somebody watching a fetch they are paying an account's budget for.

from datetime import timedelta as _timedelta  # noqa: E402


def _task(**overrides):
    row = {"task_id": 9, "task_type": "FETCH_HISTORY", "channel_id": 42,
           "target_identifier": "somechannel", "status": "CLAIMED", "params": {},
           "progress": None, "progress_at": None, "last_error": None,
           "last_error_at": None, "retry_count": 0, "assigned_to": "crawler1",
           "created_at": None, "started_at": None, "finished_at": None}
    row.update(overrides)
    return row


@pytest.fixture
def progress_deps(monkeypatch):
    """`deps.progress` over one settable task and roster."""
    state = {"task": _task(), "chain": [], "roster": [], "readers": [],
             "joiners": [], "workers": [], "pending": [], "pressure": [],
             "unfinished": [], "channel": None, "id_range": (None, None),
             "settled": None, "asked_for": "unset"}

    class Repo:
        def task(self, task_id):
            return state["task"]

        def chain(self, launch_id):
            return state["chain"]

        def is_invite(self, identifier):
            return state.get("is_invite", False)

        def pending_tasks(self, limit=60, human_only=True):
            assert human_only, "the crawl's own backlog is not what a person is waiting on"
            return state["pending"]

        def queue_pressure(self):
            return state["pressure"]

        def unfinished_launches(self, requested_by=None, limit=5):
            state["asked_for"] = requested_by
            return state["unfinished"]

        def find_channel(self, numeric_id=None, handle=None):
            return state["channel"]

        def message_id_range(self, channel_id):
            return state["id_range"]

        def settled_as(self, identifier):
            return state["settled"]

    class Accounts:
        def roster(self):
            return state["roster"]

        def for_channel(self, channel_id, capabilities=("MEMBER", "READABLE")):
            readers = [{"account_id": a, "capability": "READABLE"} for a in state["readers"]]
            if "JOIN_REQUIRED" not in capabilities:
                return readers
            return readers + [{**a, "capability": "JOIN_REQUIRED"} for a in state["joiners"]]

    class Processes:
        """`process_manager`, as much of it as the fleet reads."""

        def sessions_with_logs(self):
            # Nothing on disk in a test. The roster must still build, and every account is
            # then reported as having no log to tail — which is the honest answer here.
            return set()

        def get_all_worker_statuses(self):
            return state["workers"]

        def is_session_authorized(self, session):
            return state.get("authorized", True)

    @contextmanager
    def fake():
        yield Repo(), Accounts()

    monkeypatch.setattr(deps, "progress", fake)
    monkeypatch.setattr(deps, "workers", Processes)
    return state


def test_a_bar_with_no_denominator_is_null_not_a_hundred_percent(client, progress_deps):
    """A resolve is one API call with no total. A bar that fills to an invented 100% and sits
    there is worse than no bar, because it says the work finished."""
    progress_deps["task"] = _task(task_type="RESOLVE_ENTITY", channel_id=None,
                                  progress={"stage": "resolving"})
    body = client.get("/api/tasks/9/progress").json()
    assert body["fraction"] is None
    assert body["total"] is None
    assert body["finished"] is False


def test_claimed_is_reported_as_accepted_not_as_running(client, progress_deps):
    """A worker sets a task CLAIMED before it does anything, and a process that dies between
    the two leaves a row that looks busy forever."""
    progress_deps["task"] = _task(status="CLAIMED", progress=None)
    body = client.get("/api/tasks/9/progress").json()
    assert body["stage"] == "claimed"
    assert body["stage_label"] == "Picked up, starting"


def test_silence_is_reported_as_silence(client, progress_deps):
    """Past the stale window the answer says it has gone quiet rather than repeating the last
    count as though it were current."""
    from crawler.domain.policy import progress as policy

    stale = datetime.now() - _timedelta(seconds=policy.STALE_AFTER_SECONDS + 60)
    progress_deps["task"] = _task(progress={"stage": "fetching", "done": 120, "total": 300},
                                  progress_at=stale)
    body = client.get("/api/tasks/9/progress").json()
    assert body["stalled"] is True
    assert body["done"] == 120, "the last count is still reported, just not as current"
    assert body["age_seconds"] > policy.STALE_AFTER_SECONDS


def test_a_finished_status_wins_over_a_stage_a_dead_worker_left_behind(client, progress_deps):
    """A worker that dies mid-fetch leaves `stage=fetching` on a row another worker has since
    failed. Reporting that as still reading would be a lie the client could not detect."""
    progress_deps["task"] = _task(status="FAILED", progress={"stage": "fetching", "done": 50},
                                  last_error="ChannelPrivateError")
    body = client.get("/api/tasks/9/progress").json()
    assert body["stage"] == "failed" and body["finished"] is True
    # The reason lives on its own column and is not copied into the progress blob.
    assert body["note"] == "ChannelPrivateError"
    assert body["last_error"] == "ChannelPrivateError"


def test_a_pinned_task_nobody_can_claim_says_why(client, progress_deps):
    """The hazard that cost two live requests: a pin cannot fall back, so the row sits PENDING
    with no assignment, no error and no reason, and the queue is behaving as designed."""
    progress_deps["task"] = _task(status="PENDING",
                                  params={"account_id": 2, "account_label": "acct2"})
    progress_deps["roster"] = [{"account_id": 2, "name": "acct2", "session_file": "acct2.session",
                                "resolves_used": 0, "invites_used": 0}]
    progress_deps["readers"] = [1]          # account 1 can read it; the pin is on 2
    body = client.get("/api/tasks/9/progress").json()
    assert body["waiting_reason"] == "pinned_account_cannot_read"
    assert "no read access" in body["waiting_because"]


def test_an_ordinary_queued_task_claims_no_special_reason(client, progress_deps):
    """A task sitting behind three thousand others is queued, which is ordinary, not stuck."""
    progress_deps["task"] = _task(status="PENDING", params={})
    progress_deps["roster"] = [{"account_id": 1, "name": "a", "session_file": "a.session",
                                "resolves_used": 0, "invites_used": 0}]
    progress_deps["readers"] = [1]      # somebody can read it; otherwise it is genuinely stuck
    body = client.get("/api/tasks/9/progress").json()
    assert body["waiting_reason"] is None and body["waiting_because"] == ""
    assert body["stalled"] is False, "queued is not stalled"


def test_a_fetch_no_account_can_read_says_so_rather_than_queued(client, progress_deps):
    """The console has said this since the Fetch page was split out; the API answered
    "queued", which is the unhelpful answer `waiting.py` exists to replace."""
    progress_deps["task"] = _task(status="PENDING", params={})
    progress_deps["roster"] = [{"account_id": 1, "name": "a", "session_file": "a.session",
                                "resolves_used": 0, "invites_used": 0}]
    progress_deps["readers"] = []
    body = client.get("/api/tasks/9/progress").json()
    assert body["waiting_reason"] == "no_account_can_read"
    assert "no crawler can read this channel yet" in body["waiting_because"]


def test_a_claim_with_no_worker_behind_it_is_not_reported_as_running(client, progress_deps):
    """`open_fetch_task` will not queue a replacement while a row is open, so a claim nothing
    is holding blocks its channel for the whole six-hour lease."""
    progress_deps["task"] = _task(status="CLAIMED", started_at=datetime.now(timezone.utc),
                                  assigned_to=1)
    progress_deps["roster"] = [{"account_id": 1, "name": "a", "session_file": "a.session",
                                "resolves_used": 0, "invites_used": 0}]
    progress_deps["workers"] = []       # nothing is up for account 1
    body = client.get("/api/tasks/9/progress").json()
    assert body["orphaned"] is True
    assert "This is not running" in body["waiting_because"]


def test_a_claim_younger_than_its_worker_is_simply_running(client, progress_deps):
    progress_deps["task"] = _task(status="CLAIMED", started_at=datetime.now(timezone.utc),
                                  assigned_to=1)
    progress_deps["roster"] = [{"account_id": 1, "name": "a", "session_file": "a.session",
                                "resolves_used": 0, "invites_used": 0}]
    progress_deps["workers"] = [{"session_name": "a", "running": True, "uptime": 7200}]
    body = client.get("/api/tasks/9/progress").json()
    assert body["orphaned"] is False and body["waiting_because"] == ""


def test_a_launch_follows_the_whole_chain_not_the_task_it_returned(client, progress_deps):
    """A launch against an unknown handle is one row that becomes two or three. Following only
    the first would report the job finished at the moment before the work starts."""
    progress_deps["chain"] = [
        _task(task_id=1, task_type="RESOLVE_ENTITY", status="DONE", channel_id=None),
        _task(task_id=2, task_type="FETCH_HISTORY", status="CLAIMED",
              progress={"stage": "fetching", "done": 40, "total": 300}),
    ]
    body = client.get("/api/launches/abc123").json()
    assert [t["task_id"] for t in body["tasks"]] == [1, 2]
    assert body["finished"] is False, "the resolve finishing is not the launch finishing"
    assert body["tasks"][1]["fraction"] == pytest.approx(40 / 300)


def test_a_launch_whose_tasks_are_gone_is_a_404_not_an_empty_success(client, progress_deps):
    """An empty list would read as a launch that finished instantly."""
    progress_deps["chain"] = []
    assert client.get("/api/launches/gone").status_code == 404


# --------------------------------------------------------- the browser session cookie
# The console's own cookie is written by JavaScript, because Streamlit has no server-side
# cookie API, so it cannot be HttpOnly. The API has one and uses it. These pin the properties
# that make that worth doing.

def test_signing_in_sets_an_httponly_cookie_the_page_cannot_read(registry):
    from crawler.domain.policy import sessions as policy

    r = TestClient(api.app).post("/api/auth/login",
                                 json={"username": "a.sharma", "password": GOOD})
    assert r.status_code == 200
    raw = r.headers["set-cookie"]
    assert policy.API_COOKIE_NAME in raw
    assert "HttpOnly" in raw, "script on the page must not be able to read the session"
    # Never sent on a cross-site request at all, which removes CSRF from the whole write
    # surface rather than defending each endpoint one at a time.
    assert "SameSite=strict" in raw.replace("samesite", "SameSite")
    assert r.cookies.get(policy.API_COOKIE_NAME) == r.json()["token"]


def test_the_api_cookie_does_not_share_a_name_with_the_console_s(registry):
    """Sharing one name would put two rules on one cookie: whichever set it last wins, and an
    HttpOnly cookie is invisible to `document.cookie`, so the console would silently lose the
    ability to read or refresh its own session."""
    from crawler.domain.policy import sessions as policy

    assert policy.API_COOKIE_NAME != policy.COOKIE_NAME


def test_a_cookie_alone_authenticates_a_request(wired):
    """The front end sends no Authorization header — it cannot, the token is HttpOnly."""
    from crawler.domain.policy import sessions as policy

    client = TestClient(api.app)
    client.cookies.set(policy.API_COOKIE_NAME, SESSION_TOKEN)
    r = client.get("/api/auth/me")
    assert r.status_code == 200, r.text[:200]
    assert r.json()["username"] == "a.sharma"


def test_an_authorization_header_wins_over_whatever_cookie_the_browser_carries(wired):
    """A machine caller's explicit credential must not be shadowed by a stray cookie."""
    from crawler.domain.policy import sessions as policy

    client = TestClient(api.app)
    client.cookies.set(policy.API_COOKIE_NAME, SESSION_TOKEN)
    r = client.get("/api/auth/me", headers={"Authorization": "Bearer tgc_" + "x" * 43})
    assert r.status_code == 200
    assert r.json()["kind"] == "service", r.json()


def test_signing_out_clears_the_cookie(registry):
    """A cookie left behind is presented on every page load and can only fail — and it makes a
    signed-out browser look signed in until the first request comes back 401."""
    from crawler.domain.policy import sessions as policy

    client = TestClient(api.app)
    client.cookies.set(policy.API_COOKIE_NAME, SESSION_TOKEN)
    r = client.post("/api/auth/logout")
    assert r.status_code == 200
    raw = r.headers["set-cookie"]
    assert policy.API_COOKIE_NAME in raw and ("Max-Age=0" in raw or "01 Jan 1970" in raw)


@pytest.mark.parametrize("headers,expect_secure", [
    ({"x-forwarded-proto": "https"}, True),
    ({"x-forwarded-proto": "https,http"}, True),
    ({"x-forwarded-proto": "http"}, False),
    ({}, False),
])
def test_secure_follows_the_proxy_not_the_hop_to_loopback(registry, headers, expect_secure):
    """nginx terminates TLS and proxies plain HTTP to loopback, so the request object says
    `http` on exactly the deployment where the cookie most needs Secure. And a developer on
    http://localhost must not get a Secure cookie, which browsers reject outright — the
    session would silently never persist."""
    r = TestClient(api.app).post("/api/auth/login", headers=headers,
                                 json={"username": "a.sharma", "password": GOOD})
    assert ("Secure" in r.headers["set-cookie"]) is expect_secure


# ------------------------------------------------------------------- serving the console
# One origin for the console and the API, because the session cookie is SameSite=Strict: a
# console on a different origin would have the browser drop it on every request, which reads
# as a login that silently never works.

def test_an_unmatched_api_path_stays_a_json_404(anon):
    """The console's catch-all must not swallow it.

    A caller that asked for a missing endpoint and got a page of HTML back cannot tell what
    went wrong — and the catch-all is registered last precisely so it can never shadow a real
    endpoint.
    """
    r = anon.get("/api/definitely-not-an-endpoint")
    assert r.status_code == 404
    assert r.headers["content-type"].startswith("application/json")


def test_the_console_never_shadows_a_real_endpoint():
    """Every published path still answers as itself, with the catch-all mounted."""
    from crawler.presentation.api import spa

    published = _api_paths()
    assert "/api/health" in published and len(published) > 50
    # The catch-all is out of the schema, so it cannot be mistaken for API surface.
    assert not any(p == "/{full_path:path}" for p in published)
    assert spa.DIST.name == "dist"


def test_the_root_is_never_a_bare_404(anon):
    """`{"detail":"Not Found"}` is the correct HTTP answer to a question nobody meant to ask,
    and a genuinely confusing thing to hit while looking for the console.

    Built: the console. Unbuilt: a 503 saying how to build it. Never a 404.
    """
    r = anon.get("/")
    assert r.status_code in (200, 503), r.status_code
    if r.status_code == 503:
        assert "build_it" in r.json()
    else:
        assert r.headers["content-type"].startswith("text/html")


# ============================================================ Stage E: what the Fetch screen reads
# Five reads, none of which existed when the console was the only client. Each answers a
# question the launch panel answers today by reaching into `process_manager` from a view.


@pytest.fixture
def analyst_client(progress_deps):
    """A signed-in analyst over the progress fixture. These reads are gated on CRAWL_REQUEST,
    which a sister project does not hold."""
    api.app.dependency_overrides[security.actor] = lambda: ANALYST
    yield TestClient(api.app)
    api.app.dependency_overrides.clear()


def test_a_service_credential_cannot_read_the_crawler_roster(client, progress_deps):
    """`CRAWL_REQUEST` is one of the eleven an analyst holds and a machine does not. The
    roster names sessions, and a sister project has no use for one."""
    assert client.get("/api/crawlers").status_code == 403
    assert client.get("/api/queue/pressure").status_code == 403
    assert client.get("/api/queue/waiting").status_code == 403
    assert client.get("/api/targets/preflight?target=@x").status_code == 403


def test_the_crawler_roster_carries_no_phone_column_and_no_pid(analyst_client, progress_deps):
    """`/api/workers` serves those and is admin-only for exactly that reason.

    Not a claim that no phone number can appear: `name` is whatever an admin called the
    account, and on this deployment four of the five are named after their number. What is
    withheld is the `phone` column and the pid -- the fields an analyst has no use for and
    that the launch panel has never shown them either."""
    progress_deps["roster"] = [{"account_id": 1, "name": "acct1", "session_file": "a.session",
                                "is_active": True, "resolves_used": 3, "invites_used": 0,
                                "phone": "+911234567890"}]
    progress_deps["workers"] = [{"session_name": "a", "running": True, "uptime": 600}]
    row, = analyst_client.get("/api/crawlers").json()["crawlers"]
    assert row["name"] == "acct1" and row["worker_running"] is True
    assert "phone" not in row and "pid" not in row
    assert row["blockers"] == [], "active, logged in, worker up, budget unspent"


def test_an_account_that_cannot_take_work_is_listed_and_labelled(analyst_client,
                                                                 progress_deps):
    """Hiding it turns "why is this greyed out" into "why is this one missing", which has no
    answer on the page."""
    progress_deps["roster"] = [{"account_id": 1, "name": "acct1", "session_file": "a.session",
                                "is_active": False, "in_flood": True,
                                "resolves_used": 0, "invites_used": 0}]
    row, = analyst_client.get("/api/crawlers").json()["crawlers"]
    assert row["blockers"] == ["inactive", "in a flood wait"]


def test_a_spent_resolve_budget_blocks_only_a_job_that_has_to_resolve(analyst_client,
                                                                     progress_deps):
    """A fetch of a channel already on file spends none. Warning about a cost that is not
    being paid is how people learn to ignore the warnings that matter."""
    progress_deps["roster"] = [{"account_id": 1, "name": "acct1", "session_file": "a.session",
                                "is_active": True, "resolves_used": 999, "invites_used": 0}]
    unspent, = analyst_client.get("/api/crawlers").json()["crawlers"]
    spent, = analyst_client.get("/api/crawlers?needs_resolve=true").json()["crawlers"]
    assert unspent["blockers"] == []
    assert any("budget spent" in b for b in spent["blockers"])
    assert unspent["resolves_used"] == 999, "the number travels either way"


def test_queue_pressure_keeps_the_pool_out_of_the_pinned_columns(analyst_client,
                                                                 progress_deps, monkeypatch):
    """A pinned task never waits behind the pool and the pool never waits behind a pinned one.
    Summing them would produce one number that answers neither question."""
    rows = [{"account_id": "2", "label": "acct2 · +9199", "pending": 4, "running": 1,
             "pending_human": 4, "waiting_since": None, "requesters": ["asha"]},
            {"account_id": None, "label": None, "pending": 3400, "running": 2,
             "pending_human": 1, "waiting_since": None, "requesters": []}]
    monkeypatch.setitem(progress_deps, "pressure", rows)
    body = analyst_client.get("/api/queue/pressure").json()
    assert [p["account_id"] for p in body["pinned"]] == ["2"]
    assert body["pool"]["pending"] == 3400 and body["pool"]["pending_human"] == 1
    assert body["pinned"][0]["label"] == "acct2", "the phone number is trimmed off the label"


def test_the_waiting_list_is_human_requested_work_only(analyst_client, progress_deps):
    """The crawl's own backlog is thousands of rows, nobody is waiting on any of them, and
    none is a row a person may act on."""
    progress_deps["pending"] = [_task(task_id=1, status="PENDING",
                                      params={"requested_by": "asha", "launch": "abc"})]
    progress_deps["readers"] = [1]
    progress_deps["roster"] = [{"account_id": 1, "name": "a", "session_file": "a.session",
                                "is_active": True, "resolves_used": 0, "invites_used": 0}]
    body = analyst_client.get("/api/queue/waiting").json()
    assert body["waiting"] == 1 and body["running"] == 0
    row, = body["tasks"]
    assert row["requested_by"] == "asha" and row["launch_id"] == "abc"
    assert row["can_be_run_by"] == [1]


def test_preflight_reports_a_half_typed_target_without_calling_it_an_error(analyst_client,
                                                                          progress_deps):
    """Half-typed text is the ordinary state of a box somebody is typing in."""
    body = analyst_client.get("/api/targets/preflight?target=%20").json()
    assert body["parsed"] is False and body["problem"]


def test_preflight_says_a_known_channel_needs_no_resolve(analyst_client, progress_deps):
    progress_deps["channel"] = {"channel_id": 42, "username": "betting_tips",
                                "title": "Betting Tips"}
    progress_deps["id_range"] = (100, 900)
    progress_deps["readers"] = [1]
    body = analyst_client.get("/api/targets/preflight?target=@betting_tips").json()
    assert body["known"] is True and body["needs_resolve"] is False
    assert body["channel_id"] == 42
    assert (body["oldest_message_id"], body["newest_message_id"]) == (100, 900)


def test_preflight_reports_the_previous_conclusion_rather_than_enforcing_it(analyst_client,
                                                                           progress_deps):
    """`resolved_non_channels` is terminal for the scheduler and an analyst may override it.
    Being told "it resolved to a bot in July" before waiting for the same answer is worth the
    round trip."""
    progress_deps["settled"] = {"kind": "bot", "first_seen": None}
    body = analyst_client.get("/api/targets/preflight?target=@somebot").json()
    assert body["settled"]["kind"] == "bot" and body["settled"]["firmly"] is True
    assert "bot" in body["settled"]["why"]


def test_unfinished_launches_are_scoped_to_the_caller(analyst_client, progress_deps):
    """A reload, a new tab or another machine loses the launch id while the job runs on."""
    progress_deps["unfinished"] = [{"launch_id": "abc", "task_id": 3,
                                    "task_type": "FETCH_HISTORY", "status": "CLAIMED",
                                    "channel_id": 42, "target_identifier": "betting_tips",
                                    "params": {"requested_by": "a.sharma", "limit": 300},
                                    "created_at": None}]
    body = analyst_client.get("/api/launches").json()
    row, = body["launches"]
    assert row["launch_id"] == "abc" and row["requested_by"] == "a.sharma"
    assert row["window"], "the window travels in the words the audit entry stored"
    assert progress_deps["asked_for"] == "a.sharma", "not everybody's unfinished work"


def test_no_optional_body_field_refuses_an_explicit_null():
    """`x: int = None` is a required int that happens to default to None, and pydantic v2
    rejects an explicit null with a 422. Every field written that way is one whose whole
    purpose is to be omittable, and a client that spells the omission as a null -- which JSON
    encoders do by default -- gets a refusal naming a type it never chose.

    It cost the one operation that can ONLY be a null: `Repoint.account_id`, "release the pin
    back to the pool", was unreachable over HTTP from Stage B until this was found.

    Read off the model classes rather than the generated schema. The defective form emits no
    `default` key at all, so it is indistinguishable in the schema from `Field(default_factory
    =dict)`, which is fine -- and a check that cannot tell those apart either fails on the
    good one or misses the bad one. It did both, in that order.
    """
    import importlib
    import pkgutil
    from pydantic import BaseModel
    from pydantic_core import PydanticUndefined
    from crawler.presentation.api import routes

    offenders = []
    for _finder, name, _ispkg in pkgutil.iter_modules(routes.__path__):
        module = importlib.import_module(f"crawler.presentation.api.routes.{name}")
        for attr in vars(module).values():
            if not (isinstance(attr, type) and issubclass(attr, BaseModel)
                    and attr is not BaseModel):
                continue
            for field, info in attr.model_fields.items():
                if info.default_factory is not None:
                    continue          # a real default the schema simply does not show
                if info.default is PydanticUndefined or info.default is not None:
                    continue          # required, or defaulting to something that is not null
                if type(None) not in typing.get_args(info.annotation):
                    offenders.append(f"{attr.__name__}.{field}")
    assert offenders == [], (
        f"{offenders} default to null but refuse one. Write `int | None = None`, not "
        "`int = None`.")


# ============================================================= Stage E: what the Dashboard reads
@pytest.fixture
def overview_deps(monkeypatch):
    """`deps.overview` over a settable roster, edge list and watchlist."""
    state = {"roster": [], "edges": [], "references": 0, "bots": {}, "watchlist": []}

    class Channels:
        def roster_with_links(self):
            return state["roster"]

        def backup_watchlist(self):
            return state["watchlist"]

    class Graph:
        def reference_count(self):
            return state["references"]

        def aggregated_edges(self):
            return state["edges"]

        def aggregated_edge_count(self):
            return len(state["edges"])

    class Iocs:
        def bot_usernames(self):
            return state["bots"]

    @contextmanager
    def fake():
        yield Channels(), Graph(), Iocs()

    monkeypatch.setattr(deps, "overview", fake)
    api.app.dependency_overrides[security.actor] = lambda: ANALYST
    yield state
    api.app.dependency_overrides.clear()


def _ch(cid, score=0, **extra):
    return {"channel_id": cid, "risk_score": score, "classifier_result": "Low Risk / Clean",
            "title": f"channel {cid}", "username": f"c{cid}", "member_count": 0, **extra}


def test_the_bands_do_not_sum_to_the_total_and_that_is_the_point(overview_deps, client):
    """Above the medium cutoff a restricted channel is genuinely high risk AND banned.
    Dropping it from its risk tab would lose the strongest disposition in the dataset."""
    overview_deps["roster"] = [
        _ch(1, 85, restricted=True), _ch(2, 0, restricted=True),
        _ch(3, 0, classifier_result="Unassessed"), _ch(4, 10),
    ]
    body = TestClient(api.app).get("/api/overview").json()
    assert body["bands"] == {"high": 1, "medium": 0, "low": 1, "unassessed": 1, "banned": 2}
    assert body["channels"] == 4


def test_the_graph_says_how_much_it_left_out(overview_deps):
    """A canvas that silently draws the top 200 of 4,000 looks like a small network rather
    than a capped view of a large one."""
    overview_deps["roster"] = [_ch(i, score=i) for i in range(1, 11)]
    body = TestClient(api.app).get("/api/graph?limit=3").json()
    assert body["shown"] == 3 and body["total_matching"] == 10
    assert [n["channel_id"] for n in body["nodes"]] == [10, 9, 8]


def test_a_graph_node_carries_its_band_and_whether_it_is_banned(overview_deps):
    overview_deps["roster"] = [_ch(1, 85, restricted=True)]
    node, = TestClient(api.app).get("/api/graph").json()["nodes"]
    assert node["band"] == "high" and node["banned"] is True


def test_a_graph_edge_to_an_undrawn_node_is_dropped(overview_deps):
    overview_deps["roster"] = [_ch(1, 90), _ch(2, 80)]
    overview_deps["edges"] = [
        {"from_channel_id": 1, "target": 2, "ref_key": "c2", "edge_type": "mention",
         "count": 3, "first_seen": None, "last_seen": None},
        {"from_channel_id": 1, "target": 99, "ref_key": "c99", "edge_type": "mention",
         "count": 1, "first_seen": None, "last_seen": None},
    ]
    body = TestClient(api.app).get("/api/graph?limit=1").json()
    assert body["edges"] == [], "channel 2 is not drawn, so neither edge has both ends"
    body = TestClient(api.app).get("/api/graph?limit=2").json()
    assert [e["target"] for e in body["edges"]] == [2]


def test_the_watchlist_says_how_many_have_nothing_stored(overview_deps):
    """Those are the ones that go live the moment a ban lands, with nothing to assess them
    by."""
    overview_deps["watchlist"] = [
        {"ref_key": "a", "target_messages": 0}, {"ref_key": "b", "target_messages": 40},
    ]
    body = TestClient(api.app).get("/api/watchlist").json()
    assert body["count"] == 2 and body["empty"] == 1
    assert body["watchlist"][0]["target_status"] == "NOT CRAWLED"


def test_a_service_credential_may_read_the_dashboard_but_not_steer_the_crawl(overview_deps):
    """`VIEW_DASHBOARD` is one of the seven a service holds, deliberately: reading the corpus
    is what the API exists for. What a machine does not hold is `CRAWL_REQUEST` — it may read
    what the crawl found and may not decide what the crawl does next.

    Written the other way round first, asserting 403 on all three. The code was right and the
    test was wrong, which is the failure worth leaving a note about: a guard test that asserts
    the wrong boundary would have been "fixed" by loosening the guard.
    """
    api.app.dependency_overrides[security.actor] = lambda: SVC
    try:
        for path in ("/api/overview", "/api/graph", "/api/watchlist"):
            assert TestClient(api.app).get(path).status_code == 200, path
        for path in ("/api/crawlers", "/api/queue/pressure", "/api/queue/waiting"):
            assert TestClient(api.app).get(path).status_code == 403, path
    finally:
        api.app.dependency_overrides.clear()


def test_the_dashboard_reads_still_need_a_credential(anon):
    for path in ("/api/overview", "/api/graph", "/api/watchlist"):
        assert anon.get(path).status_code == 401, path


@pytest.mark.parametrize("band,expected", [
    ("high", [1]), ("medium", [5]), ("low", [4]), ("unassessed", [3]), ("banned", [1, 2]),
])
def test_a_band_listing_is_bucketed_by_the_one_rule(overview_deps, band, expected):
    """The tab cannot disagree with its own label, because the rows and the counts come from
    the same `risk.bucket` call rather than from a threshold written twice."""
    overview_deps["roster"] = [
        _ch(1, 85, restricted=True), _ch(2, 0, restricted=True),
        _ch(3, 0, classifier_result="Unassessed"), _ch(4, 10), _ch(5, 45),
    ]
    body = TestClient(api.app).get(f"/api/overview/channels?band={band}").json()
    assert sorted(c["channel_id"] for c in body["items"]) == expected


def test_an_unknown_band_is_refused_by_name(overview_deps):
    r = TestClient(api.app).get("/api/overview/channels?band=critical")
    assert r.status_code == 400 and "unknown band" in r.json()["detail"]


def test_a_band_row_still_carries_its_risk_provenance(overview_deps):
    """`wire.channel_to_json` attaches it; a serializer that dropped it would make an
    override unreviewable."""
    overview_deps["roster"] = [_ch(1, 5, manual_classifier_result="High Risk (Gambling)",
                                  manual_risk_score=85, manual_risk_by="asha")]
    row, = TestClient(api.app).get("/api/overview/channels?band=high").json()["items"]
    assert row["risk_source"] == "analyst" and row["risk_set_by"] == "asha"
    assert row["risk_score"] == 85


def test_every_channel_serializer_spells_liveness_the_same_way(overview_deps):
    """`search_to_json` serves raw rows where `status` is the CRAWL status, and
    `channel_to_json` served an object of the same name holding the LIVENESS. One key, two
    meanings, and a client reading `status.state` across both got the string "DONE".

    The flat names are the CSV's, so the export, the search and the roster now agree.
    """
    overview_deps["roster"] = [_ch(1, 85, restricted=True, status="DONE",
                                   restriction_reason="law: India")]
    row, = TestClient(api.app).get("/api/overview/channels?band=high").json()["items"]
    assert row["status_state"] == "banned"
    assert "status_checked_at" in row and "status_checked_by" in row
    assert isinstance(row["status"], dict), "the richer nested form stays for existing callers"
    assert row["status"]["state"] == row["status_state"]


# ==================================================== Stage E: what the case file reads
@pytest.fixture
def case_deps(monkeypatch):
    """`deps.case` over settable evidence, suppressions and probe results."""
    state = {"websites": {"domains": [], "urls": []}, "suppressed": [], "probes": {},
             "channel": None, "promotions": ([], []), "out_edges": [], "resolve": {},
             "nodes": {}, "shared": {}}

    class Evidence:
        def websites(self, channel_id):
            return state["websites"]

        def shared_with(self, channel_id, peers):
            return state["shared"]

    class Investigation:
        def domain_suppressions(self):
            return state["suppressed"]

        def promotions(self, channel_id, idents=()):
            return state["promotions"]

    class Websites:
        def probe_results(self, targets):
            return state["probes"]

        def save_probe_results(self, results):
            state["saved"] = results

    class Channels:
        def detail(self, channel_id):
            return state["channel"]

    class Graph:
        def out_edges(self, ids, include_bots):
            return state["out_edges"]

        def resolve_refs(self, keys):
            return state["resolve"]

        def nodes(self, ids):
            return state["nodes"]

    @contextmanager
    def fake():
        yield {"evidence": Evidence(), "investigation": Investigation(),
               "websites": Websites(), "channels": Channels(), "graph": Graph(),
               "messages": None, "audit": None}

    monkeypatch.setattr(deps, "case", fake)
    api.app.dependency_overrides[security.actor] = lambda: ANALYST
    yield state
    api.app.dependency_overrides.clear()


def test_a_hidden_website_says_why_and_is_never_dropped(case_deps):
    """Hidden is not deleted: it stays in the database and keeps counting towards the risk
    score. The reason travels per row so a screen can offer to show them."""
    case_deps["websites"] = {
        "domains": [{"value": "youtube.com", "mentions": 3},
                    {"value": "spam.example", "mentions": 9},
                    {"value": "ruviplay.com", "mentions": 40}],
        "urls": [],
    }
    case_deps["suppressed"] = ["spam.example"]
    body = TestClient(api.app).get("/api/channels/7/websites").json()
    hidden = {d["value"]: d["hidden"] for d in body["domains"]}
    assert hidden["youtube.com"] == "mainstream platform"
    assert hidden["spam.example"] == "suppressed by the team"
    assert hidden["ruviplay.com"] is None
    assert len(body["domains"]) == 3, "nothing is dropped, only labelled"


def test_a_link_shortener_is_tagged_rather_than_hidden(case_deps):
    """A channel routing every link through a shortener is hiding its destination. That is a
    finding."""
    case_deps["websites"] = {"domains": [{"value": "bit.ly", "mentions": 5}], "urls": []}
    row, = TestClient(api.app).get("/api/channels/7/websites").json()["domains"]
    assert row["shortener"] is True


def test_a_website_never_checked_says_so_rather_than_reading_as_dead(case_deps):
    """`verdict: null` is "nobody looked". Defaulting it to dead would report a live site as
    gone on the strength of nothing."""
    case_deps["websites"] = {"domains": [{"value": "ruviplay.com", "mentions": 1}], "urls": []}
    row, = TestClient(api.app).get("/api/channels/7/websites").json()["domains"]
    assert row["status"]["verdict"] is None and row["status"]["checked_at"] is None


def test_the_cluster_carries_the_evidence_behind_it(case_deps):
    """A cluster on its own is a claim about references. The shared operator, bot, domain or
    payment identifier is what makes it a finding."""
    case_deps["out_edges"] = [
        {"from_channel_id": 7, "to_channel_id": 8, "ref_key": "b", "cnt": 4},
        {"from_channel_id": 8, "to_channel_id": 7, "ref_key": "a", "cnt": 2},
    ]
    case_deps["nodes"] = {7: {"title": "one"}, 8: {"title": "two", "risk_score": 90}}
    case_deps["shared"] = {"Domains": [{"value": "pay.example", "peers": [8]}]}
    body = TestClient(api.app).get("/api/channels/7/cluster").json()
    assert body["size"] == 2 and 8 in body["community"]
    assert body["mutual"] == [[7, 8]], "both cite each other — far stronger than a shout-out"
    assert body["shared"]["Domains"][0]["value"] == "pay.example"


def test_a_channel_alone_gets_an_empty_cluster_not_an_error(case_deps):
    body = TestClient(api.app).get("/api/channels/7/cluster").json()
    assert body["community"] == [] and body["density"] == 0.0 and body["peers"] == []


def test_a_blob_is_typed_from_its_bytes_never_from_a_declared_type(case_deps, monkeypatch):
    """Trusting a declared type is how a crafted attachment chooses how it is rendered."""
    class Store:
        def get(self, sha256, **kw):
            return b"%PDF-1.4" + b"\x00" * 20      # a PDF, whatever anyone calls it
    monkeypatch.setattr(deps, "blobs", Store)
    r = TestClient(api.app).get(f"/api/blobs/{'a' * 64}")
    assert r.status_code == 415, "a non-image must not come back with an image content type"


@pytest.mark.parametrize("addressed", [
    "abc",                              # too short
    "g" * 64,                           # right length, not hex
    "..%2F..%2Fetc%2Fpasswd",           # a traversal that survives inside one path segment
    "%2E%2E%2Fmedia%2Fsecret.jpg",
])
def test_a_blob_address_that_is_not_a_hash_never_reaches_the_store(case_deps, monkeypatch,
                                                                   addressed):
    """The check is on the shape, before anything is opened.

    Written first with a plain `../../etc/passwd`, which answered 200 — the client normalised
    the path away and the SPA catch-all served the console. That tested nothing, so the
    traversals here are percent-encoded and stay inside the one path segment the route matches.
    """
    touched = []

    class Store:
        def get(self, sha256, **kw):
            touched.append(sha256)
            return None

    monkeypatch.setattr(deps, "blobs", Store)
    r = TestClient(api.app).get(f"/api/blobs/{addressed}")
    # 400 from the shape check, or 404 when the decoded value spans more than the one path
    # segment the route matches and never reaches the handler. Both are refusals; what is
    # being asserted is the second line.
    assert r.status_code in (400, 404), r.text[:120]
    assert touched == [], "an address was handed to the store before it was checked"


def test_a_gallery_thumbnail_is_scaled_server_side(case_deps, monkeypatch):
    """475 originals at ~190 kB each is 90 MB over the wire for pictures shown 128 px wide.
    Measured on a real blob: 189,434 bytes whole, 30,071 at box=320."""
    from PIL import Image
    import io as _io

    buf = _io.BytesIO()
    Image.new("RGB", (1600, 1200), (12, 34, 56)).save(buf, format="JPEG", quality=95)
    original = buf.getvalue()

    class Store:
        def get(self, sha256, **kw):
            return original

    monkeypatch.setattr(deps, "blobs", Store)
    client = TestClient(api.app)
    whole = client.get(f"/api/blobs/{'a' * 64}")
    small = client.get(f"/api/blobs/{'a' * 64}?box=320")
    assert whole.status_code == 200 and small.status_code == 200
    assert len(small.content) < len(whole.content) / 2
    assert small.headers["content-type"] == "image/jpeg"


def test_an_undecodable_blob_is_served_whole_rather_than_lost(case_deps, monkeypatch):
    """A blob that will not decode is still evidence. The point of scaling is bandwidth, and
    failing to shrink one is not a reason to withhold it."""
    png = (b"\x89PNG\r\n\x1a\n" + b"\x00" * 40)          # a header with no image behind it

    class Store:
        def get(self, sha256, **kw):
            return png

    monkeypatch.setattr(deps, "blobs", Store)
    r = TestClient(api.app).get(f"/api/blobs/{'b' * 64}?box=320")
    assert r.status_code == 200 and r.content == png


def test_a_report_that_cannot_be_rendered_is_a_503_carrying_the_reason(monkeypatch):
    """It escaped as a bare 500. The renderer's message names the remedy — "install Chrome, or
    set REPORT_CHROME" — and says which exports still work, and all of that was thrown away."""
    from crawler.adapters import reporting
    from crawler.application import channel_report

    def refuse(*a, **k):
        raise reporting.ReportRenderError("No Chrome or Chromium was found on this machine.")

    monkeypatch.setattr(channel_report, "generate_channel_report", refuse)
    api.app.dependency_overrides[security.actor] = lambda: ANALYST

    @contextmanager
    def fake_case_file():
        yield {}

    monkeypatch.setattr(deps, "case_file", fake_case_file)
    monkeypatch.setattr(reports_route, "build_case", lambda repos, cid, with_images=True: {})
    try:
        r = TestClient(api.app).get("/api/channels/7/report?format=pdf")
    finally:
        api.app.dependency_overrides.clear()
    assert r.status_code == 503, r.text[:200]
    assert "No Chrome" in r.json()["detail"], "the renderer's own words must survive"


def test_the_formats_endpoint_says_which_containers_this_machine_can_produce(monkeypatch):
    """Asked before the button is drawn. A link that answers 503 on click is a worse answer
    than a control that says why."""
    api.app.dependency_overrides[security.actor] = lambda: ANALYST
    try:
        body = TestClient(api.app).get("/api/reports/formats").json()
    finally:
        api.app.dependency_overrides.clear()
    by_name = {f["format"]: f for f in body["formats"]}
    assert set(by_name) == {"json", "html", "pdf", "docx"}
    assert by_name["json"]["available"] and by_name["docx"]["available"], (
        "neither needs an external binary — DOCX is the export that still works with no browser")
    # PDF depends on the machine, so it is checked against the renderer rather than pinned to
    # a value. Written loosely first — as "available OR a reason" — which is satisfied by an
    # endpoint that reports everything available, so it could not catch the thing it names.
    from crawler.adapters.reporting import ChromePdfRenderer
    assert by_name["pdf"]["available"] is bool(ChromePdfRenderer().available)
    assert by_name["pdf"]["available"] or by_name["pdf"]["why"]


def test_an_unavailable_renderer_is_reported_as_unavailable(monkeypatch):
    """Whatever this machine happens to have installed."""
    class Missing:
        available = False

    monkeypatch.setattr(reports_route, "renderer_for", lambda fmt: Missing())
    api.app.dependency_overrides[security.actor] = lambda: ANALYST
    try:
        body = TestClient(api.app).get("/api/reports/formats").json()
    finally:
        api.app.dependency_overrides.clear()
    by_name = {f["format"]: f for f in body["formats"]}
    assert by_name["pdf"]["available"] is False and by_name["pdf"]["why"]
    assert by_name["json"]["available"] is True, "json needs no renderer at all"


# ================================================== Stage E: what the Control Center reads
@pytest.fixture
def control_deps(monkeypatch):
    """`deps.control` and `deps.workers` over a settable snapshot and roster."""
    state = {"snapshot": {}, "summary": {}, "recent": [], "failures": [],
             "health": [], "roster": [], "workers": [], "authorized": True}

    class Stats:
        def snapshot(self):
            return state["snapshot"]

    class Tasks:
        def ensure_error_columns(self):
            pass

        def summary(self):
            return state["summary"]

        def recent(self, limit=50):
            return state["recent"]

        def failures(self, limit=200):
            return state["failures"]

    class Accounts:
        def health(self):
            return state["health"]

        def roster(self):
            return state["roster"]

        def hidden(self):
            # Sessions an operator took off the list. Nothing is hidden in these fixtures;
            # `test_a_removed_account_is_left_off_the_list` sets it.
            return state.get("hidden", set())

    class Processes:
        def sessions_with_logs(self):
            # Nothing on disk in a test. The roster must still build, and every account is
            # then reported as having no log to tail — which is the honest answer here.
            return set()

        def get_all_worker_statuses(self):
            return state["workers"]

        def is_session_authorized(self, session):
            return state["authorized"]

    @contextmanager
    def fake():
        yield Stats(), Tasks(), Accounts()

    monkeypatch.setattr(deps, "control", fake)
    monkeypatch.setattr(deps, "workers", Processes)
    api.app.dependency_overrides[security.actor] = lambda: ADMIN_ACTOR
    yield state
    api.app.dependency_overrides.clear()


ADMIN_ACTOR = Analyst(analyst_id=1, username="root", role=Role.ADMIN,
                      display_name="Root", is_active=True)


def test_a_claim_left_by_a_dead_worker_is_not_a_running_crawl(control_deps):
    """The two were combined with `or`, so a claim nothing was holding reported an active
    crawl indefinitely — the banner read "6 tasks executing" for eight days with nothing
    running."""
    control_deps["workers"] = []                      # nothing is up
    control_deps["snapshot"] = {"active_tasks": [{"task_id": 1}, {"task_id": 2}]}
    body = TestClient(api.app).get("/api/control/overview").json()
    assert body["crawling"] is False, "no worker process means no crawl, whatever is CLAIMED"
    assert len(body["active_tasks"]) == 2, "the claims are still reported, as claims"
    assert body["lease_hours"] > 0, "how long an abandoned claim blocks its channel"


def test_a_running_worker_is_what_makes_it_a_crawl(control_deps):
    control_deps["workers"] = [{"session_name": "a", "running": True}]
    control_deps["snapshot"] = {"active_tasks": [{"task_id": 1}]}
    body = TestClient(api.app).get("/api/control/overview").json()
    assert body["crawling"] is True and body["workers_running"] == 1


def test_the_queue_carries_why_a_task_failed(control_deps):
    """Most failures are not incidents. The reason is what tells a dead handle apart from a
    flood wait without reading a worker log."""
    control_deps["failures"] = [
        {"task_id": 5, "task_type": "RESOLVE_ENTITY", "status": "FAILED", "retry_count": 3,
         "target_identifier": "gone_handle", "last_error": "No user has that username",
         "last_error_at": None},
    ]
    row, = TestClient(api.app).get("/api/queue").json()["failures"]
    assert row["why"] == "No user has that username" and row["retry_count"] == 3


def test_the_tunables_carry_the_bounds_the_policy_declares(control_deps):
    """A form with its own min and max would let somebody save a value the policy then
    clamps, and be told a number the worker never used."""
    body = TestClient(api.app).get("/api/settings/crawl").json()
    by_key = {t["key"]: t for t in body["tunables"]}
    assert "RESOLVES_PER_HOUR" in by_key
    assert by_key["RESOLVES_PER_HOUR"]["minimum"] == 1
    assert by_key["RESOLVES_PER_HOUR"]["maximum"] == 500
    assert by_key["ENFORCE_NICHE_FILTER"]["kind"] == "bool"


def test_a_worker_on_a_stale_budget_is_reported_as_drifting(control_deps, monkeypatch):
    """The cap is read once at startup, so an edit applies to the next start. With one number
    a stale worker is indistinguishable from one running the configured value."""
    control_deps["workers"] = [
        {"session_name": "a", "running": True, "runtime": {"resolves_per_hour": 50}},
    ]
    import account_manager
    monkeypatch.setattr(account_manager, "load_accounts_raw",
                        lambda: [{"session_name": "a", "resolves_per_hour": 20}])
    row, = TestClient(api.app).get("/api/telegram-accounts").json()["accounts"]
    assert row["live_budget"] == 50 and row["configured_budget"] == 20
    assert row["budget_drift"] is True


def test_a_worker_that_predates_the_runtime_file_reports_unknown_not_configured(
        control_deps, monkeypatch):
    """Showing the configured value there would assert something nobody confirmed."""
    control_deps["workers"] = [{"session_name": "a", "running": True}]
    import account_manager
    monkeypatch.setattr(account_manager, "load_accounts_raw",
                        lambda: [{"session_name": "a", "resolves_per_hour": 20}])
    row, = TestClient(api.app).get("/api/telegram-accounts").json()["accounts"]
    assert row["live_budget"] is None and row["budget_drift"] is False


def test_the_account_roster_is_the_union_of_both_places_that_know_one(control_deps,
                                                                      monkeypatch):
    """The database and `process_manager` keep separate rosters and they disagree. Measured on
    this deployment: five in the database, four session files, three names differing.

    Built from either alone, a real account disappears — and the one that disappeared held the
    only read access to a live target, so a fetch pinned to it would have waited forever with
    nothing on the page to explain it.
    """
    control_deps["workers"] = [{"session_name": "on_disk", "running": True, "name": "nobita"}]
    removed = set()

    class Accounts:
        def health(self):
            return []

        def roster(self):
            return [{"account_id": 4, "name": "loopy_21", "session_file": "in_db.session"},
                    {"account_id": 3, "name": "8703889393", "session_file": "on_disk.session"}]

        def hidden(self):
            return removed

    @contextmanager
    def fake():
        yield control_deps and _StatsStub(), _TasksStub(), Accounts()

    monkeypatch.setattr(deps, "control", fake)
    import account_manager
    monkeypatch.setattr(account_manager, "load_accounts_raw", lambda: [])

    rows = {a["session"]: a for a in
            TestClient(api.app).get("/api/telegram-accounts").json()["accounts"]}
    assert set(rows) == {"on_disk", "in_db"}
    assert rows["in_db"]["runnable_here"] is False
    assert rows["in_db"]["known_to"] == ["database"]
    assert rows["in_db"]["authorized"] is None, "there is no session here to check"
    assert rows["on_disk"]["known_to"] == ["machine", "database"]
    # Both names travel: the machine's is what a log line says, the database's is what an
    # access row belongs to.
    assert rows["on_disk"]["name"] == "nobita"
    assert rows["on_disk"]["db_name"] == "8703889393"
    assert all(a["removed"] is False for a in rows.values())

    # An account taken off the list. Nothing is deleted -- the row keeps its channel_access --
    # so it leaves the default listing and stays reachable behind include_removed, which is
    # what makes the way back findable rather than something you have to already know.
    removed.add("in_db")
    client = TestClient(api.app)
    default = client.get("/api/telegram-accounts").json()
    assert {a["session"] for a in default["accounts"]} == {"on_disk"}
    assert default["removed_count"] == 1

    shown = client.get("/api/telegram-accounts?include_removed=true").json()
    by_session = {a["session"]: a for a in shown["accounts"]}
    assert set(by_session) == {"on_disk", "in_db"}
    assert by_session["in_db"]["removed"] is True
    assert by_session["on_disk"]["removed"] is False


class _StatsStub:
    def snapshot(self):
        return {}


class _TasksStub:
    def ensure_error_columns(self):
        pass

    def summary(self):
        return {}

    def recent(self, limit=50):
        return []

    def failures(self, limit=200):
        return []


def test_the_cluster_carries_the_induced_subgraph_not_a_star(case_deps):
    """A star of "what this channel points at" cannot show that two of the neighbours cite
    each other — which is the whole reason a cluster is a cluster rather than a list."""
    case_deps["out_edges"] = [
        {"from_channel_id": 7, "to_channel_id": 8, "ref_key": "b", "cnt": 4},
        {"from_channel_id": 7, "to_channel_id": 9, "ref_key": "c", "cnt": 2},
        # Between two neighbours, touching the centre not at all. This is the edge a star loses.
        {"from_channel_id": 8, "to_channel_id": 9, "ref_key": "c", "cnt": 30},
    ]
    case_deps["nodes"] = {7: {"title": "centre"}, 8: {"title": "one"}, 9: {"title": "two"}}
    body = TestClient(api.app).get("/api/channels/7/cluster").json()
    pairs = {(e["from_channel_id"], e["target"]) for e in body["edges"]}
    assert (8, 9) in pairs, "an edge between two neighbours must survive"
    assert {"7", "8", "9"} <= set(body["nodes"]), "every drawn node must be named"
    assert body["nodes"]["9"]["band"], "a node carries its band so the drawing can colour it"


def test_a_cluster_node_is_never_drawn_as_an_unnamed_stub(case_deps):
    """A node with no title, risk or way to open it is worse than not drawing it."""
    case_deps["out_edges"] = [
        {"from_channel_id": 7, "to_channel_id": 8, "ref_key": "b", "cnt": 1},
    ]
    case_deps["nodes"] = {7: {"title": "centre"}, 8: {"title": "peer", "risk_score": 90}}
    body = TestClient(api.app).get("/api/channels/7/cluster").json()
    for edge in body["edges"]:
        assert str(edge["from_channel_id"]) in body["nodes"]
        assert str(edge["target"]) in body["nodes"]


# ---------------------------------------------------- a band, and the CSV of the same band
@pytest.fixture
def roster(monkeypatch):
    """A dataset spanning every band, behind `deps.overview`.

    Six channels chosen to separate the three readings a score cannot express on its own: a
    restricted channel above the cutoff that belongs in BOTH its risk band and the banned
    list, a restricted one below it that belongs in NEITHER low nor unassessed, and a channel
    scored 0 because nothing could be read from it.
    """
    rows = [
        {"channel_id": 1, "risk_score": 90, "classifier_result": "High Risk (Gambling)",
         "targets_india": True, "member_count": 100},
        {"channel_id": 2, "risk_score": 90, "classifier_result": "High Risk (Gambling)",
         "restricted": True, "restriction_reason": "all/law: India", "member_count": 50},
        {"channel_id": 3, "risk_score": 45, "classifier_result": "Medium Risk"},
        {"channel_id": 4, "risk_score": 5, "classifier_result": "Low Risk / Clean"},
        {"channel_id": 5, "risk_score": 0, "classifier_result": "Unassessed"},
        {"channel_id": 6, "risk_score": 5, "classifier_result": "Low Risk / Clean",
         "restricted": True, "restriction_reason": "all/terms: x"},
    ]

    @contextmanager
    def fake():
        class Channels:
            def roster_with_links(self): return [dict(r) for r in rows]
        class Graph:
            def reference_count(self): return 0
            def aggregated_edge_count(self): return 0
        yield Channels(), Graph(), None

    monkeypatch.setattr(deps, "overview", fake)
    return rows


def _csv_ids(response):
    import csv
    import io
    return [int(r["channel_id"])
            for r in csv.DictReader(io.StringIO(response.text))]


@pytest.mark.parametrize("band", ["high", "medium", "low", "unassessed", "banned"])
def test_the_csv_of_a_band_holds_exactly_what_the_band_tab_shows(client, roster, band):
    """The download sits beside the table. A file that disagrees with the rows above the
    button is worse than no download at all, because nothing on either says they differ.

    Both go through `risk.select_band`; this is the check that neither grew its own copy.
    """
    tab = client.get(f"/api/overview/channels?band={band}&limit=500").json()
    csv_ids = _csv_ids(client.get(f"/api/exports/channels.csv?band={band}"))
    assert [r["channel_id"] for r in tab["items"]] == csv_ids
    assert tab["total"] == len(csv_ids)


def test_a_banned_channel_above_the_cutoff_is_in_both_csvs(client, roster):
    """It is genuinely high risk AND banned, and the two files answer different questions."""
    assert 2 in _csv_ids(client.get("/api/exports/channels.csv?band=high"))
    assert 2 in _csv_ids(client.get("/api/exports/channels.csv?band=banned"))


def test_a_banned_channel_below_the_cutoff_is_in_no_risk_csv(client, roster):
    """"Low risk" would read as a clean bill of health for a channel Telegram removed, and
    "unassessed" as one nobody has looked at."""
    assert 6 not in _csv_ids(client.get("/api/exports/channels.csv?band=low"))
    assert 6 not in _csv_ids(client.get("/api/exports/channels.csv?band=unassessed"))
    assert 6 in _csv_ids(client.get("/api/exports/channels.csv?band=banned"))


def test_the_india_filter_reaches_the_csv(client, roster):
    """It is the checkbox beside the tabs, so the download has to honour it or the file is
    the whole band while the screen shows a fifth of it."""
    assert _csv_ids(client.get(
        "/api/exports/channels.csv?band=high&targets_india=true")) == [1]


@pytest.mark.parametrize("query", ["band=high&min_risk=70", "band=high&classifier=Medium+Risk",
                                   "band=high&restricted=true"])
def test_a_band_refuses_to_combine_with_a_score_filter(client, roster, query):
    """The intersection is usually empty, and an empty file reads as a band with nothing in
    it -- the one answer an export must never give by accident."""
    response = client.get(f"/api/exports/channels.csv?{query}")
    assert response.status_code == 400
    assert "band cannot be combined with" in response.json()["detail"]


def test_an_unknown_band_is_refused_by_both_the_tab_and_the_csv(client, roster):
    for url in ("/api/overview/channels?band=hgih", "/api/exports/channels.csv?band=hgih"):
        response = client.get(url)
        assert response.status_code == 400, url
        assert "unknown band" in response.json()["detail"]


def test_the_csv_is_named_after_the_band_it_holds(client, roster):
    """Five files called channels.csv in a downloads folder are five files nobody can tell
    apart, and these get attached to referrals."""
    disposition = client.get(
        "/api/exports/channels.csv?band=high").headers["content-disposition"]
    assert 'filename="channels-high.csv"' in disposition


def test_the_whole_roster_csv_still_answers_without_a_band(client, monkeypatch):
    """The unfiltered export is what the other pages link to, and it takes the SQL filters."""
    @contextmanager
    def fake():
        class R:
            def page(self, **kw): return [dict(CHANNEL)], 1
        yield R()
    monkeypatch.setattr(deps, "channels", fake)
    response = client.get("/api/exports/channels.csv?min_risk=70")
    assert response.status_code == 200
    assert 'filename="channels.csv"' in response.headers["content-disposition"]


def test_a_band_is_paged_and_says_what_it_is_a_slice_of(client, roster):
    """Page two of a band has to be reachable, and page one has to say there is a page two."""
    first = client.get("/api/overview/channels?band=high&limit=1&offset=0").json()
    second = client.get("/api/overview/channels?band=high&limit=1&offset=1").json()
    assert first["total"] == 2 and first["has_more"] is True
    assert second["has_more"] is False
    assert first["items"][0]["channel_id"] != second["items"][0]["channel_id"]


# ------------------------------------------------- stopping a read from the Control Center
def test_a_running_read_reports_whether_it_has_already_been_asked_to_stop(control_deps):
    """The flag is merged into `params` and the worker sees it on its next progress write, so
    between the press and the break there is a window. Without this on the row, the panel
    keeps offering a button for a task that is already stopping and invites a second press."""
    control_deps["snapshot"] = {"active_tasks": [
        {"task_id": 7, "task_type": "FETCH_HISTORY", "channel_id": 11,
         "params": {"stop_requested": True, "stop_requested_by": "root"}},
        {"task_id": 8, "task_type": "FETCH_HISTORY", "channel_id": 12, "params": {}},
    ]}
    rows = TestClient(api.app).get("/api/control/active").json()["active_tasks"]
    assert [r["stop_requested"] for r in rows] == [True, False]
    assert rows[0]["stop_requested_by"] == "root"


def test_a_task_with_no_params_is_not_reported_as_stopping(control_deps):
    """4,476 crawl-created fetches carry NULL params, so this is the ordinary row."""
    control_deps["snapshot"] = {"active_tasks": [
        {"task_id": 9, "task_type": "FETCH_HISTORY", "params": None}]}
    row = TestClient(api.app).get("/api/control/active").json()["active_tasks"][0]
    assert row["stop_requested"] is False and row["stop_requested_by"] is None


def test_the_panel_is_told_how_soon_a_stop_takes_effect(control_deps):
    """"Stop" on a job reading two million messages has to say WHEN, or the reader presses it
    again. Served from the policy the worker reads, so the screen cannot go on quoting a
    number the worker stopped using."""
    from crawler.domain.policy import progress as progress_policy
    control_deps["snapshot"] = {"active_tasks": []}
    body = TestClient(api.app).get("/api/control/active").json()
    assert body["stop_checked_every"] == progress_policy.REPORT_EVERY_MESSAGES


def test_stopping_is_scoped_to_a_read_that_is_actually_running():
    """`request_stop` is the guard, and it is an UPDATE with three conditions.

    A resolve or a join is one API call, over before a flag could be seen; a PENDING row has
    no worker to notice one. Widening any of the three would produce a button that reports
    success and does nothing.
    """
    import inspect

    from crawler.adapters.persistence.postgres.investigation import InvestigationRepository
    sql = inspect.getsource(InvestigationRepository.request_stop)
    assert "status = 'CLAIMED'" in sql
    assert "task_type = 'FETCH_HISTORY'" in sql
    assert "cur.rowcount > 0" in sql, (
        "the caller cannot tell 'the worker will see this' from 'there was nothing to stop'")
