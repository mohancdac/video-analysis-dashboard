"""One design followed everywhere, enforced rather than remembered.

The React console has a shared component folder, and screens are meant to draw from it. That
is an intention until something checks it: the failure mode is not a dramatic one, it is a
button styled in place on a Tuesday that looks almost right, and six screens later nothing
matches anything.

These are text checks over `web/src`, deliberately. A real linter would need a node toolchain
in the Python test run to say the same things, and what is being asserted here is not about
JavaScript -- it is about where a decision is allowed to live.
"""

import re
from pathlib import Path

import pytest

WEB = Path(__file__).resolve().parents[1] / "web" / "src"
PAGES = WEB / "pages"
COMPONENTS = WEB / "components"

pytestmark = pytest.mark.skipif(not WEB.is_dir(), reason="the React console is not present")


def _sources(folder):
    return sorted(p for p in folder.rglob("*.tsx") if p.is_file())


def _pages():
    return _sources(PAGES)


# ------------------------------------------------------------------ colour lives in one place
#: `[#abc123]` and friends. Tailwind's default palette is replaced rather than extended, so
#: `bg-red-500` already does not exist -- an arbitrary value is the remaining way to smuggle a
#: colour past the tokens.
ARBITRARY_VALUE = re.compile(r"\[#[0-9a-fA-F]{3,8}\]")
HEX_LITERAL = re.compile(r"#[0-9a-fA-F]{6}\b")
#: `%23f8fafc` inside a data: URI is the same colour wearing a disguise. Caught after writing
#: a checkbox whose tick was a background image: the hex was real, the token file did not own
#: it, and neither check above could see it through the URL encoding.
ENCODED_HEX = re.compile(r"%23[0-9a-fA-F]{6}\b")


@pytest.mark.parametrize("path", _pages() + _sources(COMPONENTS), ids=lambda p: p.name)
def test_no_colour_is_defined_outside_the_tokens(path):
    """Every colour comes from `tailwind.config.js`.

    Two definitions of "high risk red" is how an export and a page quietly stop agreeing, and
    the divergence is invisible until somebody puts two documents side by side.
    """
    source = path.read_text()
    assert not ARBITRARY_VALUE.search(source), (
        f"{path.name} uses an arbitrary Tailwind colour. Add it to tailwind.config.js and "
        "use the name.")
    assert not HEX_LITERAL.search(source), (
        f"{path.name} has a hex literal. Colour belongs in tailwind.config.js.")
    assert not ENCODED_HEX.search(source), (
        f"{path.name} has a URL-encoded hex, most likely inside a data: URI. Draw the shape "
        "as an element so its colour can come from a token.")


# ------------------------------------------------------------- screens use the shared set
#: Controls a screen must not hand-roll. Each already exists in `components/`, and each carries
#: a rule the raw element does not: a focus ring, a disabled treatment that stays readable, a
#: label bound to its input, a table that does not stripe.
RAW_CONTROLS = ("<button", "<input", "<select", "<table", "<th ", "<th>", "<td ", "<td>")


@pytest.mark.parametrize("path", _pages(), ids=lambda p: p.name)
def test_a_screen_hand_rolls_no_control(path):
    """A screen composes components; it does not restyle one in place.

    The components folder is where a decision about how a control looks is allowed to live.
    A screen that reaches past it has made that decision somewhere nobody will look again.
    """
    source = path.read_text()
    offenders = [tag for tag in RAW_CONTROLS if tag in source]
    assert offenders == [], (
        f"{path.name} uses {offenders} directly. Use the shared component, or add one to "
        "web/src/components/ if what you need is not there yet.")


@pytest.mark.parametrize("path", _pages(), ids=lambda p: p.name)
def test_every_screen_draws_from_the_shared_set(path):
    source = path.read_text()
    assert 'from "@/components"' in source, (
        f"{path.name} imports nothing from the shared set, which is unlikely to be right.")
    # Reaching into a component file directly sidesteps the barrel, and with it the one place
    # that says what the shared set contains.
    assert 'from "@/components/' not in source, (
        f"{path.name} imports a component by path. Export it from components/index.ts and "
        "import from '@/components'.")


# --------------------------------------------------------------- the rules that are not style
def test_the_risk_badge_carries_the_classifier_s_own_numbers():
    """A bare number handed on is the failure CLAUDE.md describes.

    "The model said 12, we say 85" is the finding; a badge that renders one of them makes the
    override unreviewable, and these documents get handed on.
    """
    source = (COMPONENTS / "RiskBadge.tsx").read_text()
    for field in ("classifier_score", "classifier_classification", "set_by"):
        assert field in source, f"RiskBadge must render {field}"


def test_unchecked_liveness_is_not_styled_as_healthy():
    """`bans.status` returns `unchecked` until somebody deliberately looks, and most of the
    corpus has never been checked. It must read as absence of information."""
    source = (COMPONENTS / "LivenessPill.tsx").read_text()
    assert "unchecked" in source
    # Hollow and dashed, exactly as an unassessed risk band is, and never the live colours.
    unchecked_line = next(line for line in source.splitlines()
                          if line.strip().startswith("unchecked:"))
    assert "border-dashed" in unchecked_line, unchecked_line
    assert "live-" not in unchecked_line, unchecked_line


def test_the_empty_state_cannot_be_rendered_without_saying_which_kind():
    """An empty result is a finding, and there are three of them. A component with a default
    would let a screen render all three as "No results", which destroys the difference."""
    source = (COMPONENTS / "EmptyState.tsx").read_text()
    assert 'type Kind = "query" | "crawl" | "not-searched"' in source
    assert "kind: Kind;" in source, "kind must be required, with no default"


def test_allowed_actions_is_documented_as_a_courtesy_not_a_boundary():
    """A UI that treats it as enforcement is one 403 away from a blank screen it cannot
    explain."""
    source = (WEB / "lib" / "nav.ts").read_text()
    assert "courtesy" in source.lower() and "require()" in source


def test_the_crawler_picker_is_populated_before_a_target_is_typed():
    """The list came only from the preflight response, which does not exist until a target
    parses — so an empty box offered "Any available crawler" and nothing else, which reads as
    "there are no other crawlers". That is a different claim from "no target yet"."""
    source = (PAGES / "fetch" / "LaunchForm.tsx").read_text()
    assert "plan?.crawlers ?? fleet" in source, (
        "the picker must fall back to the roster the page already loaded")
    assert "fleet: Crawler[]" in source, "the roster must be passed in, not re-fetched here"


@pytest.mark.parametrize("path", _pages(), ids=lambda p: p.name)
def test_no_screen_grows_without_bound(path):
    """A table on this console scrolls inside itself.

    A page of stacked panels each running to its natural length cannot be navigated: reaching
    the third panel means scrolling past four hundred rows of the first, and the headings stop
    being reachable at all. `maxHeight` costs nothing on a short list — it only binds past the
    height — so every table carries it rather than each screen deciding.
    """
    source = path.read_text()
    tables = source.count("<Table") + source.count("<ChannelTable")
    if not tables:
        pytest.skip("no table on this screen")
    assert source.count("maxHeight") >= tables, (
        f"{path.name} has {tables} table(s) and {source.count('maxHeight')} maxHeight. "
        "Pass maxHeight={PANEL_HEIGHT} (or HALF_PANEL_HEIGHT beside another panel).")


def test_a_sticky_header_is_ruled_with_a_shadow_not_a_border():
    """With `border-collapse: collapse` a border on a sticky cell is painted with the table
    rather than with the cell, so it scrolls away and leaves the header floating."""
    source = (COMPONENTS / "Table.tsx").read_text()
    header = source[source.index("sticky top-0"):source.index("sticky top-0") + 400]
    assert "shadow-[inset" in header
    assert "border-b" not in header, "a border on a sticky th scrolls away under collapse"


# ------------------------------------------------------- one panel must not take the app down
def test_every_screen_is_behind_an_error_boundary():
    """React unmounts the whole tree on an uncaught render error.

    Without a boundary a single bad field blanks the console — including the navigation that
    would let somebody leave the broken screen. That happened: a graph node mapping called a
    string method on an object, and the Dashboard went blank a second after the button was
    pressed, with no message and nothing to report.
    """
    source = (WEB / "App.tsx").read_text()
    assert "ErrorBoundary" in source, "App.tsx must wrap its screens"
    guarded = source.count("<Guarded action=")
    labelled = source.count('label="')
    assert labelled >= guarded, (
        f"{guarded} guarded routes but {labelled} labelled — every screen needs a boundary "
        "label so a failure can say WHICH screen failed.")


def test_the_graph_never_passes_undefined_for_shape_properties():
    """vis reads `shapeProperties.borderDashes` without checking, so passing `undefined`
    throws rather than falling back to a default. Found in a real browser, not by reading."""
    source = (COMPONENTS / "NetworkGraphCanvas.tsx").read_text()
    line = next(l for l in source.splitlines() if "shapeProperties:" in l)
    assert "undefined" not in line, line
    assert "borderDashes" in line, line


def test_the_graph_has_its_own_louder_palette():
    """A network canvas and a table badge are read completely differently.

    The rest of the console is read for hours as text, so its risk colours are hints. A graph
    is a 3px border on a 14px dot against a dark field with no words next to it, and the muted
    lines were invisible there. Kept as its own token group rather than by brightening `risk`,
    which would make every badge in every table louder too.
    """
    tokens = (WEB.parent / "tailwind.config.js").read_text()
    assert "graph: {" in tokens, "the graph palette must live in the token file"
    css = (WEB / "index.css").read_text()
    for name in ("--graph-high", "--graph-medium", "--graph-low", "--graph-focus"):
        assert name in css, f"{name} must be re-exported for the canvas"
    # Pointed at the graph group, not at `risk` — the canvas cannot reach Tailwind classes,
    # so this indirection is the only thing keeping its colours in the token file at all.
    graph_block = css[css.index("--graph-page"):css.index("--graph-focus") + 80]
    assert "colors.risk" not in graph_block, (
        "the graph must not read the muted risk lines — that is what made it invisible")


def test_the_focused_node_is_drawn_so_it_cannot_be_lost():
    """The one node whose identity the reader already knows, in the middle of its own
    network."""
    source = (COMPONENTS / "NetworkGraphCanvas.tsx").read_text()
    assert "focus" in source and "--graph-focus" in source
    assert "n.id === focus" in source, "the focused node needs its own border and size"


# ------------------------------------------------------------------ the API reference screen
def test_the_api_reference_states_no_endpoint_of_its_own():
    """The screen renders what the API sends and invents nothing.

    A console that listed the endpoints itself would be a second copy of the route table, and
    the copy is what goes stale. A reader cannot tell a stale reference from a correct one
    until the request they wrote against it fails.
    """
    source = (PAGES / "ApiReference.tsx").read_text()
    assert "referenceApi" in source, "the screen must read the served document"
    assert '"/api/channels' not in source, "the screen is listing paths of its own"


def test_the_api_reference_does_not_keep_its_own_order_of_the_routers():
    """The order is the API's own, taken from the schema.

    A tag list kept on this screen is a second opinion about `app.py`'s mount order. The first
    draft kept one, guessed the router module names rather than the OpenAPI tags, and every
    group it did not recognise scored -1 from `indexOf` and silently sorted to the top of the
    list, the whole administration section included.
    """
    source = (PAGES / "ApiReference.tsx").read_text()
    assert "TAG_ORDER" not in source, (
        "a hardcoded tag order drifts from app.py, and an unrecognised tag sorts first")
    assert "groupsOf" in source, "the groups come from the document, in first-appearance order"


def test_the_api_reference_says_who_may_call_each_endpoint():
    """The one thing the generated OpenAPI cannot carry.

    Authorization lives inside the use case, so every route looks alike in the schema. An
    integrator who cannot see the guard writes a client for a call they will only find out
    about from a 403.
    """
    source = (PAGES / "api" / "EndpointDetail.tsx").read_text()
    assert "permission" in source and "roles" in source
    assert "withheld from a sister project" in source, (
        "an endpoint a service token cannot reach has to say so on its own row")


def test_the_example_request_is_built_from_the_schema():
    """A hand-written example describes a field the endpoint may have stopped taking."""
    source = (PAGES / "api" / "curl.ts").read_text()
    assert "paramsOf" in source and "bodyOf" in source, (
        "the example must be generated from the same schema the tables are drawn from")


def test_the_docstring_markers_are_rendered_rather_than_printed():
    """44 of the 79 described endpoints use `code` and 27 use bold.

    Printed literally, an endpoint's own explanation reads as asterisks and backticks in the
    middle of a sentence. Two markers are handled and no more: a markdown library would also
    interpret everything else a docstring happens to contain.
    """
    source = (PAGES / "api" / "Markdown.tsx").read_text()
    assert "Mono" in source and "strong" in source
    # One split rather than two passes, so neither marker can consume the other's.
    assert source.count(".split(") == 1, "two passes let one marker eat the other's"


# ------------------------------------------------------- the Control Center overview panels
def test_the_crawl_percentage_says_it_can_go_down():
    """The denominator grows with the numerator, so the bar can move backwards.

    Measured two hours apart on the live dataset while the crawl was working: 5,538 of 11,126
    (49.8%), then 5,924 of 11,981 (49.4%). 386 more channels read and the percentage FELL,
    because 855 more were discovered. A progress bar that goes backwards with no explanation
    is worse than no progress bar.
    """
    source = (PAGES / "control" / "ProgressPanel.tsx").read_text()
    assert "can fall" in source, "the panel must say the figure can go down"
    assert "discovers" in source


def test_channels_and_the_queue_are_reported_as_two_different_questions():
    """49% of channels read and 68% of the queue done are both true at once.

    One number would have to be an average of the two, and an average of them means nothing:
    a channel takes a resolve AND a fetch, and some jobs re-check channels already read.
    """
    source = (PAGES / "control" / "ProgressPanel.tsx").read_text()
    assert "Channels read" in source and "Queue worked through" in source
    assert "A different question" in source


def test_a_small_segment_still_appears_in_the_legend():
    """136 restricted channels out of 11,983 is under a pixel of bar.

    Failed and restricted counts are the ones somebody most needs to see, and they are always
    the smallest — so the legend lists every segment regardless of its width.
    """
    source = (COMPONENTS / "StackedBar.tsx").read_text()
    body = source[source.index("mt-2 flex flex-wrap"):]
    assert "segments.map" in body, "the legend must render every segment, not a filtered set"


def test_the_entity_totals_say_what_they_do_not_mean():
    """These are the denominators an absence is read against.

    "No wallet match" means one thing against 28,650 collected and something entirely
    different against zero — the same rule Reverse Lookup's empty sections follow.
    """
    source = (PAGES / "control" / "EntityPanel.tsx").read_text()
    assert "deduplicated" in source, "a reader will otherwise assume these are unique values"
    assert "never assumed a country code" in source, "phones carry their own caveat"


# ------------------------------------------------------------- the three Streamlit gaps closed
def test_the_backup_watchlist_is_a_tab_beside_the_risk_bands():
    """It answers the same question the bands do — "which channels" — and its rows appear in
    no band: they score low or Unassessed by design, most being empty. Listed only in a panel
    of its own, a reader scanning for a name would never find one."""
    bands = (PAGES / "dashboard" / "RiskBands.tsx").read_text()
    assert '{ key: "backup"' in bands, "the watchlist must be one of the tabs"
    assert "dashboard.watchlist()" in bands, (
        "the count is needed for the tab label before anybody opens it")
    dash = (PAGES / "Dashboard.tsx").read_text()
    assert "<Watchlist" not in dash, "it must not also stand alone on the Dashboard"


def test_the_case_overview_is_computed_on_the_server():
    """Two of its six figures are not row counts. "Websites" excludes mainstream platforms and
    suppressed domains, and "live" counts probe verdicts — an unprobed domain is not dead.
    Both rules live in the domain layer, and a screen re-deriving them in TypeScript would be
    a second definition that drifts from the report."""
    strip = (PAGES / "investigation" / "CaseOverviewStrip.tsx").read_text()
    assert "investigation.overview(" in strip
    for derived in ("is_noise_domain", "suppressed.includes", "filter((d)"):
        assert derived not in strip, (
            f"{derived!r} in the page means the domain rule was reimplemented here")


def test_executing_now_polls_and_shows_when_a_worker_has_gone_quiet():
    """A CLAIMED row does not mean a worker is working.

    Two workers sat hung for ten and a half hours while still reporting themselves running and
    still holding their claims; the only evidence anywhere was that progress had stopped
    advancing. The panel has to show that, and from the database's clock rather than the
    worker's — the machine that has gone quiet is the one whose timestamp cannot be trusted.
    """
    panel = (PAGES / "control" / "ExecutingNow.tsx").read_text()
    assert "setInterval" in panel, "the panel must refresh itself, not wait for Refresh"
    assert "control.active()" in panel, (
        "it must poll the cheap endpoint, not the six-table overview")
    assert "silent_for" in panel and "STALL_SECONDS" in panel, (
        "a stalled claim must be called out, not merely listed")


# ------------------------------------------------------------------ how the console reads
#: A bare dash standing in for a missing value in a table cell. Ordinary typography, kept.
EMPTY_CELL = re.compile(r"""["'`]—["'`]""")


def _visible_lines(path):
    """Lines of `path` outside comments. Block-comment state is tracked, because a JSX
    comment's continuation lines do not start with a marker and would otherwise read as code."""
    out, in_block = [], False
    for number, line in enumerate(path.read_text().splitlines(), 1):
        stripped = line.strip()
        boundary = in_block
        if not in_block and "/*" in line:
            in_block = "*/" not in line.split("/*", 1)[1]
            boundary = True
        elif in_block and "*/" in line:
            in_block, boundary = False, True
        if boundary or stripped.startswith(("*", "//")):
            continue
        out.append((number, line))
    return out


@pytest.mark.parametrize("path", _pages() + _sources(COMPONENTS), ids=lambda p: p.name)
def test_no_em_dash_in_anything_an_analyst_reads(path):
    """Punctuation that says what it means.

    An em dash can stand for a colon, a semicolon, a comma or a full stop, so a screen full of
    them is a screen where the writer never chose. Replaced across 107 occurrences with the
    punctuation each sentence actually wanted, and pinned here because they come back one
    convenient dash at a time.

    Code COMMENTS are exempt and deliberately still use them: this is about the product's
    voice, not the source's. The bare `"—"` placeholder for an empty table cell is also kept
    — it is a typographic convention, not prose.
    """
    offenders = [(n, line.strip()) for n, line in _visible_lines(path)
                 if line.count("—") > len(EMPTY_CELL.findall(line))]
    assert offenders == [], (
        f"{path.name} has an em dash in text an analyst reads: {offenders[:3]}. "
        "Use a colon, a semicolon, a comma or a full stop — whichever the sentence means.")


# ------------------------------------------------------- paging, and the download beside it
def test_a_band_is_paged_rather_than_truncated_at_the_first_screen():
    """200 of 7,675 rows with no way to reach the rest is a list that looks short.

    The offset is state on the panel and reaches the request, and the pager is the shared
    component rather than two buttons written in place.
    """
    source = (WEB / "pages" / "dashboard" / "RiskBands.tsx").read_text()
    assert "offset" in source and "setOffset" in source
    assert "limit: PAGE, offset" in source, "the page's offset never reaches the request"
    assert "<Pager" in source


def test_changing_the_band_returns_to_the_first_page():
    """Page 8 of High risk is not page 8 of Medium. Kept, the offset lands past the end of a
    smaller band and shows an empty table, which reads as a band with nothing in it."""
    source = (WEB / "pages" / "dashboard" / "RiskBands.tsx").read_text()
    reset = re.search(r"setOffset\(0\);\s*\}, \[([^\]]*)\]", source)
    assert reset, "nothing resets the offset"
    assert "active" in reset.group(1) and "indiaOnly" in reset.group(1)


def test_the_pager_states_the_range_and_the_total_not_only_the_buttons():
    """A reader has to be able to tell 201-400 of 7,675 from a table of 200."""
    source = (WEB / "components" / "Pager.tsx").read_text()
    assert "total.toLocaleString()" in source
    assert "first.toLocaleString()" in source and "last.toLocaleString()" in source


def test_the_pager_draws_nothing_when_everything_already_fits():
    """Two dead buttons and "1 to 12 of 12" is furniture."""
    source = (WEB / "components" / "Pager.tsx").read_text()
    assert "if (total <= limit) return null;" in source


def test_the_channel_csv_follows_the_tab_and_the_filter():
    """The download sits beside the table, so it has to hand over the rows on screen. It
    passes `band`, which the server resolves with the same rule that filled the table -- a
    score range written here would be a second definition of a band."""
    source = (WEB / "pages" / "dashboard" / "RiskBands.tsx").read_text()
    assert "band=${active}" in source
    assert "targets_india=true" in source, "the India checkbox does not reach the download"
    assert 'href="/api/exports/channels.csv"' not in source, (
        "the download is still hard-coded to the whole roster")


# ---------------------------------------------------- reading more of the channel on screen
def test_the_case_file_can_queue_a_fetch_without_leaving_the_page():
    source = (WEB / "pages" / "Investigation.tsx").read_text()
    assert "<FetchMore" in source


def test_the_fetch_panel_reuses_the_launch_form_rather_than_a_second_one():
    """The fetch window is a vocabulary with consequences: a search term stops the read
    re-scoring the channel, and skipping attachments is 58x faster. A simpler second form
    here would be a second definition of what a fetch is, and the one that goes stale."""
    source = (WEB / "pages" / "investigation" / "FetchMore.tsx").read_text()
    assert "LaunchForm" in source
    for control in ("oldest_first", "download_media", "before_date"):
        assert control not in source, (
            f"FetchMore builds its own {control}; the window belongs to LaunchForm")


def test_the_fetch_panel_is_collapsed_until_it_is_asked_for():
    """The launch controls were taken off this page because the first thing on a case file
    was a dozen inputs rather than the channel somebody came to read. The action belongs
    here; the open form does not."""
    source = (WEB / "pages" / "investigation" / "FetchMore.tsx").read_text()
    assert "useState(false)" in source
    assert "if (!open)" in source


def test_the_fetch_panel_costs_nothing_until_it_is_opened():
    """Two requests on every case file, for a panel most readers never open."""
    source = (WEB / "pages" / "investigation" / "FetchMore.tsx").read_text()
    assert "if (!open || options) return;" in source


def test_a_channel_with_no_handle_is_still_fetchable_from_its_case_file():
    """A bare number resolves as the channel itself, without spending the invite check that
    is the most rate-limited call Telegram offers."""
    source = (WEB / "pages" / "investigation" / "FetchMore.tsx").read_text()
    assert "String(channel.channel_id)" in source


def test_the_locked_target_cannot_be_edited_into_another_channel():
    """The case file IS the target. An editable box invites reading one channel while looking
    at another, and the launch is audited against whatever was typed."""
    source = (WEB / "pages" / "fetch" / "LaunchForm.tsx").read_text()
    assert "lockedTarget ? (" in source, "a locked target still renders the editable Field"


# --------------------------------------------------------- stopping a read that is running
def test_executing_now_can_stop_a_running_read():
    """A fetch reading a whole history holds an account for hours. The panel that shows it
    running is where somebody watching it decides to end it."""
    source = (WEB / "pages" / "control" / "ExecutingNow.tsx").read_text()
    assert "crawl.stop(" in source


def test_only_a_read_offers_a_stop_button():
    """`request_stop` scopes its UPDATE to FETCH_HISTORY, because a resolve or a join is one
    API call and is over before a flag could be seen. A button on any other row would report
    success and do nothing."""
    source = (WEB / "pages" / "control" / "ExecutingNow.tsx").read_text()
    assert 'const STOPPABLE = "FETCH_HISTORY";' in source
    assert "t.task_type !== STOPPABLE" in source


def test_a_task_already_stopping_is_not_offered_the_button_again():
    """The worker sees the flag on its next progress write, so there is a window in which a
    second press does nothing and reads as the first having failed."""
    source = (WEB / "pages" / "control" / "ExecutingNow.tsx").read_text()
    assert "t.stop_requested ?" in source


def test_the_panel_does_not_keep_its_own_copy_of_the_stop_interval():
    """The number is `progress.REPORT_EVERY_MESSAGES`, served with the tasks. Held here, the
    screen would go on quoting it after the worker's interval changed."""
    source = (WEB / "pages" / "control" / "ExecutingNow.tsx").read_text()
    assert "stop_checked_every" in source
    assert not re.search(r"CHECK_EVERY\s*=\s*\d+", source), "the interval is hard-coded"


def test_stopping_says_the_work_already_done_is_kept():
    """Stopping keeps every message read and scores the channel on them. Unsaid, "stop" reads
    as "throw this away", and somebody lets a two-million-message fetch run rather than risk
    it."""
    source = (WEB / "pages" / "control" / "ExecutingNow.tsx").read_text()
    assert "kept" in source


def test_a_row_that_cannot_be_stopped_says_so_rather_than_showing_nothing():
    """A blank cell reads as a button that failed to draw."""
    source = (WEB / "pages" / "control" / "ExecutingNow.tsx").read_text()
    assert "not a read" in source


# ------------------------------------------------- handing a channel from one screen to another
#: `navigate("/fetch?target=...")` and friends. The path and the query key it carries.
_HANDOVER = re.compile(r"""navigate\(\s*[`"']/(?P<path>[a-z-]+)\?(?P<key>[a-z_]+)=""")


def _handovers():
    for path in _pages():
        for match in _HANDOVER.finditer(path.read_text()):
            yield path.name, match.group("path"), match.group("key")


def test_every_screen_handover_lands_where_the_key_is_read():
    """A link to `/fetch?channel=5` is not an error anywhere. Fetch reads `launch` and
    `target`, so it opened an empty launch form having dropped the channel on the way, and
    nothing about the click said so -- the Dashboard's rows behaved like that for as long as
    Investigation was unported and for a while after.

    The destination file is the path with a capital: /investigation -> Investigation.tsx.
    """
    missing = []
    for source, path, key in _handovers():
        page = WEB / "pages" / f"{path.capitalize()}.tsx"
        if not page.exists():
            missing.append(f"{source} navigates to /{path}, which has no page file")
            continue
        if f'params.get("{key}")' not in page.read_text():
            missing.append(f"{source} sends /{path}?{key}=, which {page.name} never reads")
    assert missing == [], "\n".join(missing)


def test_opening_a_channel_opens_its_case_file():
    """Clicking a row on the Dashboard means "show me this channel", not "read it again".
    Reading more of it is a control on the case file itself.

    Read from the CODE, not the file: the comment above that line explains the old broken
    handover and names it, so a plain substring search fails on the explanation of the very
    thing it is checking was removed. This file has been bitten by that three times.
    """
    code = "\n".join(line for _n, line in _visible_lines(WEB / "pages" / "Dashboard.tsx"))
    assert "/investigation?channel=" in code
    assert "/fetch?channel=" not in code


def test_a_channel_row_offers_its_case_file_in_a_new_tab():
    """Clicking the title opens the case file in place, which loses the band an analyst is
    working down. The row carries a real `href` beside it so the browser's own new-tab and
    copy-link work, which a router push cannot offer."""
    source = (WEB / "components" / "ChannelTable.tsx").read_text()
    # The anchor itself, not the file. Asserting `target="_blank"` appears anywhere passes on
    # the Telegram link next to it, so removing it from THIS one left the test green -- caught
    # by a mutation that did exactly that.
    anchor = re.search(r"<a[^>]*?/investigation\?channel=\$\{row\.channel_id\}[^>]*?>",
                       source, re.S)
    assert anchor, "no link to the case file on a channel row"
    assert 'target="_blank"' in anchor.group(0), (
        "the case-file link does not open in a new tab, which is the whole point of it")


def test_each_link_on_a_channel_row_names_what_it_opens():
    """Two links reading "open" name neither destination. One goes to Telegram and one to the
    case file, and a person scanning a table has to be able to tell them apart."""
    source = (WEB / "components" / "ChannelTable.tsx").read_text()
    assert ">Telegram</a>" in source
    assert ">case file</a>" in source
    assert ">open</a>" not in source, "a link still says only 'open'"


def test_any_number_of_worker_logs_can_be_open_at_once():
    """One at a time meant an operator comparing two workers had to keep closing one. A set,
    and each panel still unmounts its poller when closed."""
    source = (WEB / "pages" / "control" / "WorkersTab.tsx").read_text()
    assert "useState<Set<string>>" in source
    assert "openLogs.has(a.session)" in source
