"""Which API capabilities the React console does not expose.

**This test exists because the gaps were being found by the user, one at a time.** Each screen
was ported and checked on its own, and each looked right; nothing compared the finished console
against everything the API can do. So "the account manager is missing" surfaced weeks after
"the OCR rescore button is missing", and both were found by a person, not by the suite.

The API is the common surface. Streamlit calls the use cases directly, but the console can only
do what it calls an endpoint for, so an endpoint nothing under `web/src` reaches is a capability
the console does not have. That is mechanical, and mechanical checks belong here.

`UNREACHED` is the agreed list. Adding to it is a decision somebody writes down; a route
falling out of the console silently is what this catches.
"""

import pathlib
import re

import pytest

from crawler.presentation.api import app as api, reference

WEB = pathlib.Path(__file__).resolve().parents[1] / "web" / "src"

#: How many entries below are a real gap — something Streamlit can do and the console cannot —
#: rather than a deliberate omission. It went 11 -> 17 when the matcher stopped believing a
#: client function nobody calls, and 17 -> 0 as they were closed. An endpoint shipped with no
#: way to use it has to be argued for in writing, here.
#:
#: 0 -> 2 for the complaints work queue, and this is the one rise so far. The API and its page
#: are separate stages of an agreed plan (docs/complaint-intake-plan.md §8) because the
#: complaint-tracking tool integrates against the API and does not wait for a screen. Stage 6
#: is the page, and takes this back to 0. A rise that is not a stage of a written plan is the
#: thing this number exists to make somebody argue for.
GAPS = 2

#: Endpoints the console does not call, and why. Each line is a decision somebody made.
UNREACHED = {
    # Filing a complaint. Their tool owns the complaint number sequence, so an analyst filing
    # one from here would have to invent a number -- and a number we invented is one their
    # tool cannot find. Deliberate, not a gap.
    "POST /api/complaints": "the complaint-tracking tool owns the number sequence",
    # The complaint-scoped report. This route exists so a service token can have a report
    # without holding `REPORT_GENERATE`; an analyst holds it already and reaches the full
    # report, in four containers, from the case file.
    "GET /api/complaints/{complaint_number}/channels/{channel_id}/report":
        "an analyst reaches the same report from the case file, which is not complaint-scoped",
    # The work queue itself. Stage 6 of docs/complaint-intake-plan.md.
    "GET /api/complaints": "GAP -- the complaints page is stage 6",
    "GET /api/complaints/{complaint_number}": "GAP -- the complaints page is stage 6",
    # Drawing the labelling study's cohort. Deliberately not a button. The sample is fixed
    # once and a redraw would orphan every label already made, so the one press that could do
    # that is not put on a page an analyst is working in all day -- it is run once from a
    # script, by an admin, and the use case refuses a second draw regardless.
    "POST /api/research/labelling/cohort": "drawn once from a script; a button would be a "
                                          "redraw waiting to happen",
    # Read by the study's operator to see how the work landed and who has started. Not on a
    # page because a labeller needs their own share, which `/progress` already carries.
    "GET /api/research/labelling/assignments": "operator view; a labeller's own share is on "
                                               "/progress",
    # Liveness for a load balancer, not for a page.
    "GET /api/health": "for monitoring, not the console",
    # The console reads the same denominators from /api/overview and /api/ocr.
    "GET /api/stats": "covered by the overview and OCR endpoints",
    # Standalone alternatives to /api/search, which the console uses with
    # `include_message_text=true` instead. Same feature, one request.
    "GET /api/messages/search": "served by /api/search?include_message_text",
    "GET /api/images/search": "served by /api/search?include_message_text",
    # The Fetch screen polls a launch, which carries its tasks' progress with it.
    "GET /api/tasks/{task_id}/progress": "the launch endpoint carries this",
    # The Network tab gets a channel's peers from /api/channels/{id}/cluster, which returns
    # them alongside the induced subgraph in one request.
    "GET /api/channels/{channel_id}/peers": "served by /api/channels/{id}/cluster",
    # The console reads the roster from /api/telegram-accounts, which is the union of the
    # database's accounts and this machine's worker processes. /api/workers sees only the
    # second, so it would hide an account with no session file here -- which is the state
    # that most needs showing.
    "GET /api/workers": "served by /api/telegram-accounts, which is a superset",

    # ---- Below here are real gaps, listed so the count is honest. -------------------
    # Reverse Lookup DOES upload both, through one client function that builds
    # `/api/search/${kind}` from a "image" | "apk" union. The literal path never appears, so
    # the matcher cannot see it and this is a limit of the check rather than a missing
    # feature. Verified in the browser: a stored blob hashed and returned its channel.
    "POST /api/search/image": "reached via a templated path the matcher cannot resolve",
    "POST /api/search/apk": "reached via a templated path the matcher cannot resolve",
    # The legacy bare-depth re-fetch. Streamlit stopped offering it too: reading a channel now
    # goes through the launch panel, which takes the whole window (depth, direction, a date or
    # message-id range, a search term, one media type, which crawler) and reports progress.
    # Investigation hands the channel to the Fetch screen prefilled rather than queueing a
    # fetch nobody chose the shape of.
    "POST /api/channels/{channel_id}/refetch": "superseded by the launch panel, as in Streamlit",
}




def _client_functions():
    """`lib/api.ts` split into its exported members: (namespace, name) -> that member's source.

    That file is the map from a path to a *feature*, and reading it as plain text — which the
    first version of this test did — counts a client function nobody calls as a shipped
    capability. Two were sitting there exactly like that: `control.setRateLimit` and
    `search.byFile` both existed with no screen behind either.
    """
    namespace = member = None
    blocks = {}
    for line in (WEB / "lib" / "api.ts").read_text().splitlines():
        opened = re.match(r"export const (\w+) = \{", line)
        if opened:
            namespace, member = opened.group(1), None
            continue
        if namespace and line.startswith("};"):
            namespace = member = None
            continue
        if not namespace:
            continue
        named = re.match(r"  (\w+):", line)
        if named:
            member = named.group(1)
            blocks[(namespace, member)] = ""
        if member:
            blocks[(namespace, member)] += line + "\n"
    return blocks


#: `import { analysts as api, ... } from "@/lib/api"`. Screens rename the namespace on import
#: — Analysts.tsx calls it `api` — so searching for `analysts.list` finds nothing at all.
#: Resolving the alias is what makes the call count.
_IMPORT = re.compile(r'import\s*\{([^}]*)\}\s*from\s*"(?:@/lib/api|\./api)"', re.S)


def _is_the_client(path):
    return path.name == "api.ts" and path.parent.name == "lib"


def _called_from_a_screen():
    """Every (namespace, member) that something other than the client itself calls."""
    called = set()
    for path in WEB.rglob("*.ts*"):
        if _is_the_client(path):
            continue
        text = path.read_text()
        for group in _IMPORT.findall(text):
            for piece in group.split(","):
                piece = piece.strip().removeprefix("type ").strip()
                if not piece:
                    continue
                real, _, alias = piece.partition(" as ")
                real, alias = real.strip(), (alias.strip() or piece.strip())
                # `dashboard\n  .overview()` is one call split over two lines.
                for hit in re.findall(rf"\b{re.escape(alias)}\s*\.\s*(\w+)", text):
                    called.add((real, hit))
    return called


#: How a client function states its method. The raw-`fetch` form is the multipart upload,
#: which cannot go through `api.post` because the browser must set the boundary itself.
_VERBS = {"api.get": "GET", "api.post": "POST", "api.put": "PUT", "api.del": "DELETE"}


def _request_sites():
    """(method, source) for every place the console actually issues a request.

    Two kinds, and the second is not an oversight: `LogTail`, `DownloadLink` and an `<img>`
    build their URL inline, because the browser fetches it rather than this code. Those are
    GETs by construction.
    """
    sites = []
    called = _called_from_a_screen()
    for key, block in _client_functions().items():
        if key not in called:
            continue
        verbs = {verb for token, verb in _VERBS.items() if token in block}
        verbs |= set(re.findall(r'method:\s*"(\w+)"', block))
        sites.extend((verb, block) for verb in verbs)
    sites.extend(("GET", p.read_text()) for p in WEB.rglob("*.ts*") if not _is_the_client(p))
    return sites


#: What may legitimately follow a path in the source: the end of the string it sits in, a
#: query string, or a further interpolation. Anchoring on these is the point — a bare
#: substring search reports `/api/seeds` as reached by `/api/seedsXX`, so renaming an endpoint
#: in the client would not be noticed. Caught by mutation: the first version of this passed
#: when the console's only call to `/api/seeds` was renamed away.
_BOUNDARY = r"""(?=[`'"?]|\$\{|$)"""


def _reached(method, path, sites):
    """Whether the console issues `method path`.

    Path parameters are interpolated (`/api/channels/${id}/risk`), so each `{param}` matches
    any run of characters that is not a quote or a backtick. The method has to match too:
    without it `POST .../rate-limit` made `PUT` and `DELETE` on the same collection look
    reached, and neither had any UI behind it.
    """
    escaped = re.escape(path).replace(r"\{", "{").replace(r"\}", "}")
    pattern = re.sub(r"\{[a-z0-9_]+\}", r"[^`'\"]+?", escaped) + _BOUNDARY
    return any(verb == method and re.search(pattern, source) for verb, source in sites)


def test_no_endpoint_falls_out_of_the_console_unnoticed():
    """Every route is either reached by the console or listed above with a reason."""
    sites = _request_sites()
    unreached = {f"{method} {path}"
                 for method, path, _ in reference.routes_of(api.app)
                 if not _reached(method, path, sites)}
    surprise = unreached - set(UNREACHED)
    assert surprise == set(), (
        f"{len(surprise)} endpoint(s) the console no longer reaches and nobody decided to "
        f"drop: {sorted(surprise)}")


def test_the_gap_list_does_not_grow_quietly():
    """A ratchet on the honest number.

    Zero does not mean the console is finished — it means every endpoint the API serves is
    reachable from a screen, which is the property that was silently untrue for weeks.
    """
    gaps = [k for k, why in UNREACHED.items() if why.startswith("GAP")]
    assert len(gaps) == GAPS, (
        f"{len(gaps)} gaps, was {GAPS}. Closing one? Delete its line. Adding one? Say why here.")


@pytest.mark.parametrize("key", sorted(UNREACHED))
def test_a_listed_exception_is_still_unreached(key):
    """The list has to shrink when the console grows.

    Without this, closing a gap and leaving its line here is silent: the check above only
    looks for routes nobody decided to drop, so a stale entry keeps claiming a capability is
    missing long after it shipped. The gap count is quoted; it has to mean something.
    """
    method, _, path = key.partition(" ")
    assert not _reached(method, path, _request_sites()), (
        f"{key} IS reached by the console now. Delete its line from UNREACHED and lower GAPS "
        "if it was one.")


@pytest.mark.parametrize("key", sorted(UNREACHED))
def test_every_listed_exception_is_still_a_real_route(key):
    """A stale entry hides a route that has actually gone missing."""
    routes = {f"{m} {p}" for m, p, _ in reference.routes_of(api.app)}
    assert key in routes, f"{key} is no longer a route; remove it from UNREACHED"
