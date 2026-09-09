"""The reference the console serves, and the derivation of who may call each endpoint.

The derivation reads the source of every handler looking for the Action it requires. That is
worth distrusting, so the central test here reads no source at all: it calls every route with a
principal that holds no permissions and records which ones refuse it. A refusal names the
action, so a route that refuses proves its own guard.

Measured 2026-08-31 across 89 operations before this endpoint existed: 46 could be measured this way and **all 46 agreed
with the derivation, with no conflicts**. The rest are inconclusive rather than wrong -- a
handler that opens a repository before calling its use case reaches the stub first, so the
guard never gets to fire. The sweep is a lower bound on the guards and an exact check on the
ones it can see.
"""

import contextlib

import pytest
from fastapi.testclient import TestClient

from crawler.domain.entities.analyst import Role
from crawler.domain.entities.service import ServiceClient
from crawler.domain.policy.permissions import Action, allowed_actions, require
from crawler.presentation.api import app as api
from crawler.presentation.api import deps, reference, security

#: Every route the API serves. Edited consciously, so a new endpoint cannot arrive without
#: somebody deciding what the reference should say about it.
ROUTE_COUNT = 114

#: How many of those the sweep below can actually make refuse. A floor rather than a count: if
#: a refactor moves guards behind the repository call, the sweep measures fewer and silently
#: checks less, which is the regression this pins.
MEASURABLE = 46


class Inert:
    """Stands in for a repository. Any use of it raises, so nothing downstream of a guard runs.

    Safety, not fidelity: the sweep calls every write endpoint this API has, including the ones
    that start workers and clear the queue. None of them may reach a real one.
    """

    def __getattr__(self, name):
        raise RuntimeError(f"ungated: the handler reached {name}")

    def __iter__(self):
        return iter((Inert(), Inert(), Inert()))


class Nobody:
    """A principal whose role does not parse, which `permissions.can` fails closed on."""

    username = "zz-probe"
    role = None
    analyst_id = 1
    display_name = ""
    is_active = True


@pytest.fixture
def client():
    api.app.dependency_overrides[security.actor] = lambda: ServiceClient(service_id=1, name="portal")
    yield TestClient(api.app)
    api.app.dependency_overrides.clear()


@pytest.fixture
def anon():
    api.app.dependency_overrides.clear()
    return TestClient(api.app)


@pytest.fixture
def sweeper(monkeypatch):
    """A client with every data dependency inert, signed in as a principal who may do nothing."""
    for name in dir(deps):
        if name.startswith("_") or name in ("RUN", "actor_for"):
            continue
        if callable(getattr(deps, name)):
            monkeypatch.setattr(deps, name, lambda *a, **k: contextlib.nullcontext(Inert()))
    api.app.dependency_overrides[security.actor] = lambda: Nobody()
    yield TestClient(api.app, raise_server_exceptions=False)
    api.app.dependency_overrides.clear()


def _dummy(schema, defs, depth=0):
    """A value of the right shape for a field, so body validation cannot mask the guard.

    A 422 for a missing field leaves the endpoint unmeasured, and an unmeasured endpoint is one
    this test has quietly stopped covering.
    """
    while "$ref" in schema and depth < 8:
        schema = defs[schema["$ref"].split("/")[-1]]
        depth += 1
    for key in ("anyOf", "allOf", "oneOf"):
        if key in schema:
            for alt in schema[key]:
                if alt.get("type") != "null":
                    return _dummy(alt, defs, depth + 1)
    if "enum" in schema:
        return schema["enum"][0]
    kind = schema.get("type")
    if kind == "integer":
        return max(1, schema.get("minimum", 1))
    if kind == "number":
        return float(max(1, schema.get("minimum", 1)))
    if kind == "boolean":
        return False
    if kind == "array":
        item = schema.get("items", {"type": "string"})
        return [_dummy(item, defs, depth + 1) for _ in range(max(1, schema.get("minItems", 1)))]
    if kind == "object":
        required = schema.get("required", [])
        return {k: _dummy(v, defs, depth + 1)
                for k, v in schema.get("properties", {}).items() if k in required}
    return "x" * max(1, schema.get("minLength", 1))


def _operations():
    """(method, path, operation, definitions) for everything in the generated schema."""
    doc = api.app.openapi()
    defs = doc.get("components", {}).get("schemas", {})
    for path, item in doc["paths"].items():
        for method, op in item.items():
            yield method.upper(), path, op, defs


def _call(client, method, path, op, defs):
    """Make the request, filling whatever the schema says is required."""
    url, query = path, {}
    for param in op.get("parameters", []):
        value = _dummy(param.get("schema", {"type": "string"}), defs)
        if param.get("in") == "path":
            url = url.replace("{%s}" % param["name"], str(value))
        elif param.get("required"):
            query[param["name"]] = value
    body = files = None
    content = (op.get("requestBody") or {}).get("content", {})
    if "application/json" in content:
        body = _dummy(content["application/json"]["schema"], defs)
    elif "multipart/form-data" in content:
        files = {"file": ("probe.bin", b"x")}
    return client.request(method, url, params=query, json=body, files=files)


def _refused_action(response):
    """The action named in a 403, or None when the response was not a refusal."""
    if response.status_code != 403:
        return None
    detail = response.json().get("detail", "")
    if " is not permitted to " not in detail:
        return None
    return detail.split(" is not permitted to ", 1)[1].split(" (")[0]


# ------------------------------------------------------------------ the differential
def test_every_route_that_refuses_names_the_action_the_reference_claims(sweeper):
    """Call the whole surface with a principal who may do nothing, and check the refusals.

    This is what makes the source walk trustworthy. A derivation that read the wrong call, or
    followed one hop too few, shows up here as an endpoint refusing on an action the reference
    does not name.
    """
    document = reference.build(api.app)
    measured, conflicts = 0, []
    for method, path, op, defs in _operations():
        action = _refused_action(_call(sweeper, method, path, op, defs))
        if action is None:
            continue
        measured += 1
        claimed = document["guards"][f"{method} {path}"]["permission"]
        if claimed != action:
            conflicts.append(f"{method} {path}: reference says {claimed}, API refused on {action}")
    assert conflicts == [], "\n".join(conflicts)
    assert measured >= MEASURABLE, (
        f"only {measured} routes could be measured, was {MEASURABLE}. The sweep has lost "
        "coverage, so fewer of the reference's claims are being checked.")


def test_an_endpoint_the_reference_calls_open_never_refuses(sweeper):
    """The converse. An endpoint documented as needing no permission, that in fact refuses,
    sends an integrator off to write a client for a call they can never make."""
    document = reference.build(api.app)
    for method, path, op, defs in _operations():
        if document["guards"][f"{method} {path}"]["permission"] is not None:
            continue
        refused = _refused_action(_call(sweeper, method, path, op, defs))
        assert refused is None, f"{method} {path} is documented as open but refused on {refused}"


# ------------------------------------------------------------------ what the document says
def test_the_reference_covers_every_route(client):
    """A route with no entry is a route the console draws nothing for."""
    document = client.get("/api/reference").json()
    paths = {f"{m.upper()} {p}"
             for p, item in document["openapi"]["paths"].items() for m in item}
    assert len(paths) == ROUTE_COUNT, (
        f"{len(paths)} routes, ratchet says {ROUTE_COUNT}. Update it deliberately, and say what "
        "the new endpoint's guard is.")
    assert paths - set(document["guards"]) == set(), "an operation with no guard entry"


def test_the_reference_needs_a_credential(anon):
    """Unlike FastAPI's own /api/docs, which is open.

    The schema names every administrative write this deployment offers, and a caller who cannot
    authenticate has no business reading the shape of them.
    """
    assert anon.get("/api/reference").status_code == 401


def test_who_may_call_an_endpoint_is_computed_from_the_grant_table(client):
    """Not stated beside each route.

    A capability the sister projects gain or lose has to reach this document on the next
    request. A second list kept by hand is one that says `service` for a month after the grant
    was withdrawn.
    """
    document = client.get("/api/reference").json()
    for key, guard in document["guards"].items():
        action = guard["permission"]
        if action is None:
            assert guard["roles"] == sorted(r.value for r in Role), key
            continue
        for role in Role:
            held = any(a.value == action for a in allowed_actions(role))
            assert (role.value in guard["roles"]) is held, f"{key} misreports {role.value}"


#: Every non-GET endpoint a sister project's token can reach, pinned exactly.
#:
#: The service role reads; anything that steers the crawl belongs to a named analyst. These
#: seven are the deliberate exceptions and each earns its place differently -- three are the
#: authentication mechanism itself, two are reads that take a POST because they carry an
#: uploaded file, one asks Telegram whether a channel is still up, and the last is the
#: complaint-tracking tool filing a complaint. An eighth appearing here is a grant somebody
#: has to argue for.
#:
#: `POST /api/complaints` is the only one of them that queues crawl work, which is why the
#: grant is `COMPLAINT_FILE` and not `CRAWL_REQUEST`: it is capped at fifty channels a
#: filing and every one is tied to a complaint number, where `CRAWL_REQUEST` is open-ended
#: work against the same ban-prone budget with nothing recording why.
SERVICE_WRITABLE = {
    "POST /api/auth/login",
    "POST /api/auth/password",
    "POST /api/auth/logout",
    "POST /api/search/image",
    "POST /api/search/apk",
    "POST /api/channels/{channel_id}/recheck",
    "POST /api/complaints",
}


def test_nothing_new_becomes_reachable_by_a_sister_project_s_token(client):
    """What a machine caller can POST is a security fact, so it is pinned rather than described.

    An Action added to `_SERVICE_ACTIONS` widens this set silently, and the endpoint it opens
    is not necessarily the one the grant was written for.
    """
    document = client.get("/api/reference").json()
    reachable = {key for key, guard in document["guards"].items()
                 if not key.startswith("GET ") and "service" in guard["roles"]}
    assert reachable == SERVICE_WRITABLE, (
        f"gained {sorted(reachable - SERVICE_WRITABLE)}, "
        f"lost {sorted(SERVICE_WRITABLE - reachable)}")


def test_the_reference_states_the_limits_a_caller_will_hit(client):
    """A 429 with no published ceiling reads as the API being broken."""
    limits = client.get("/api/reference").json()["limits"]
    assert limits["rechecks_per_hour"] > 0 and limits["window_seconds"] > 0
    assert limits["logins_per_window"] > 0 and limits["login_window_seconds"] > 0


# ------------------------------------------------------------------ the derivation itself
def test_two_guards_on_one_route_are_reported_as_none_rather_than_guessed():
    """An ambiguous derivation must not pick one and present it as the answer."""
    def two_guards(principal):
        require(principal, Action.VIEW_DASHBOARD)
        require(principal, Action.WORKER_START)

    reference._cache.clear()
    assert reference.guard_for(two_guards) is None


def test_a_handler_whose_source_cannot_be_read_is_reported_as_open():
    """A built-in or dynamically assembled endpoint degrades to "no claim", never to a crash."""
    reference._cache.clear()
    assert reference.guard_for(len) is None


def test_the_walk_follows_a_route_into_the_use_case_that_guards_it():
    """The guard is rarely in the handler: the handler calls the use case, and the use case
    requires. A walk that stopped at the handler would report most of the API as open."""
    from crawler.presentation.api.routes import seeds

    assert reference.guard_for(seeds.add) == Action.SEED_ADD.value


def test_the_walk_follows_a_route_into_its_own_helper():
    """`search_image` does nothing but hand off to a local helper, and the guard is past it.

    Found by the sweep: the derivation reported both hash searches as open, and the API refused
    them on website_reverse_lookup.
    """
    from crawler.presentation.api.routes import corpus

    assert reference.guard_for(corpus.search_image) == Action.WEBSITE_REVERSE_LOOKUP.value
