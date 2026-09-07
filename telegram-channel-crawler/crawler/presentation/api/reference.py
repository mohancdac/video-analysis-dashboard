"""The API's own reference: FastAPI's generated schema, plus the guard on each endpoint.

FastAPI derives everything a signature can carry — paths, parameters, bodies, responses. It
cannot derive who may call one, because authorization lives inside the use case rather than in
the signature, so every endpoint looks alike in the generated document. That is the half a
sister project most needs, and the half this module adds.
"""

import ast
import inspect
import textwrap

from crawler.domain.entities.analyst import Role
from crawler.domain.policy import api_limits
from crawler.domain.policy.permissions import Action, allowed_actions

#: How deep to follow a handler's calls looking for the guard. Three hops reaches a route's
#: own helper, the use case it calls, and one delegation inside that.
_MAX_DEPTH = 3

_cache = {}


def _actions_named(fn, seen, depth):
    """Every `Action.X` named by `fn`, or by a use case it calls.

    Reads the source rather than a declared table on purpose: a table listing the guard for
    each route is a second copy of a rule, and the copy is what goes stale when somebody
    changes the use case. Any `Action.X` in reach of the handler is the guard, because the
    only thing this code does with an Action is require it.
    """
    if depth > _MAX_DEPTH or fn in seen:
        return set()
    seen.add(fn)
    try:
        tree = ast.parse(textwrap.dedent(inspect.getsource(fn)))
    except (OSError, TypeError, SyntaxError):
        return set()

    found, calls = set(), []
    for node in ast.walk(tree):
        if (isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name)
                and node.value.id == "Action"):
            found.add(node.attr)
        elif isinstance(node, ast.Call):
            calls.append(node.func)
    if found:
        return found

    scope = getattr(fn, "__globals__", {})
    for call in calls:
        target = None
        if isinstance(call, ast.Attribute) and isinstance(call.value, ast.Name):
            module = scope.get(call.value.id)
            if getattr(module, "__name__", "").startswith("crawler.application"):
                target = getattr(module, call.attr, None)
        elif isinstance(call, ast.Name):
            candidate = scope.get(call.id)
            owner = getattr(candidate, "__module__", "")
            # A route's own helper counts: `search_image` does nothing but hand off to one.
            if owner.startswith("crawler.application") or owner == fn.__module__:
                target = candidate
        if callable(target):
            found |= _actions_named(target, seen, depth + 1)
    return found


def guard_for(endpoint):
    """The Action gating `endpoint`, or None when any credential may call it.

    None is a real answer, not a gap: about a quarter of the surface is an ordinary read that
    every authenticated caller may make. Two guards on one route would be ambiguous to report,
    so that returns None too and the route is treated as undocumented rather than guessed at.
    """
    # Keyed on the module as well as the name. Two routers both call their listing handler
    # `listing`, so a qualname alone served `/api/crawlers` the guard belonging to
    # `/api/seeds` — a wrong answer that looked entirely correct. Caught by the sweep.
    key = (getattr(endpoint, "__module__", ""),
           getattr(endpoint, "__qualname__", None) or repr(endpoint))
    if key not in _cache:
        names = _actions_named(endpoint, set(), 0)
        _cache[key] = getattr(Action, names.pop()).value if len(names) == 1 else None
    return _cache[key]


def roles_for(action):
    """Which principals may call an endpoint guarded by `action`.

    Computed from the grant table rather than stated beside each route, so a capability the
    sister projects gain or lose is reported by the reference on the next request.
    """
    if action is None:
        return sorted(r.value for r in Role)
    return sorted(r.value for r in Role
                  if any(a.value == action for a in allowed_actions(r)))


def routes_of(app):
    """Every mounted API route, as (method, path, endpoint).

    Walks the included routers rather than reading `app.routes`, which holds one opaque
    wrapper per `include_router` in this version of FastAPI.
    """
    def walk(routes):
        for route in routes:
            sub = getattr(route, "original_router", None)
            if sub is not None:
                yield from walk(sub.routes)
            else:
                yield route

    found = []
    for route in walk(app.routes):
        path = getattr(route, "path", "")
        endpoint = getattr(route, "endpoint", None)
        # FastAPI's own /api/docs and /api/openapi.json are mounted here too. They serve the
        # document rather than appearing in it, and they carry no guard to report.
        if not path.startswith("/api") or endpoint is None:
            continue
        if not getattr(endpoint, "__module__", "").startswith("crawler."):
            continue
        for method in sorted(set(getattr(route, "methods", ())) - {"HEAD", "OPTIONS"}):
            found.append((method, path, route.endpoint))
    return found


def build(app):
    """The reference document: the generated schema, and the guard on every operation.

    The schema is passed through whole rather than rewritten into a shape of our own. A client
    that wants to generate itself a stub reads the OpenAPI it already understands; the guards
    ride alongside, keyed the way a caller has the two values to hand.
    """
    schema = app.openapi()
    guards = {}
    for method, path, endpoint in routes_of(app):
        action = guard_for(endpoint)
        guards[f"{method} {path}"] = {
            "permission": action,
            "roles": roles_for(action),
        }
    return {
        "openapi": schema,
        "guards": guards,
        "limits": {
            "rechecks_per_hour": api_limits.RECHECKS_PER_HOUR,
            "window_seconds": api_limits.WINDOW_SECONDS,
            "logins_per_window": api_limits.LOGINS_PER_WINDOW,
            "login_window_seconds": api_limits.LOGIN_WINDOW_SECONDS,
        },
    }
