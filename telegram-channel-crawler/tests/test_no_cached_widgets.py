"""No render function may be cached, in any view.

This exists because of a bug no other test could see. A function was added directly above a
`@st.cache_data`-decorated one, which put the new definition *between* the decorator and its
intended target: the render function silently became the cached one, and `load_graph_data` —
the Dashboard's heaviest query, six full-table reads — silently lost its cache.

Both halves are invisible at import time and neither raises. The first surfaces only as
Streamlit's `CachedWidgetWarning` at runtime, on the one tab that happens to hit it; the second
surfaces as the page just being slower, which is indistinguishable from the database being
busy. The AST is the only place the mistake is legible.

Static analysis rather than execution: importing a view module is enough to define the
functions, and the decorators are visible in the source without a Streamlit runtime.
"""

import ast
import pathlib

import pytest

VIEWS = pathlib.Path(__file__).resolve().parents[1] / "crawler/presentation/streamlit/views"

#: What Streamlit memoizes. A function wearing one of these is called only on a cache miss.
CACHE_DECORATORS = ("cache_data", "cache_resource")

#: Prefixes for functions whose whole job is to emit widgets. A cached one is always a bug:
#: on a hit its `st.*` calls never run, so the controls vanish or replay stale state.
RENDER_PREFIXES = ("_render", "render", "_draw", "draw")


def _view_files():
    return sorted(p for p in VIEWS.glob("*.py") if p.name != "__init__.py")


def _cached_functions(path):
    """`[(function name, decorator source, line)]` for every memoized def in `path`."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found = []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for decorator in node.decorator_list:
            source = ast.unparse(decorator)
            if any(name in source for name in CACHE_DECORATORS):
                found.append((node.name, source, node.lineno))
    return found


@pytest.mark.parametrize("path", _view_files(), ids=lambda p: p.name)
def test_no_render_function_is_cached(path):
    """A cached render function draws nothing on a cache hit."""
    offenders = [(name, dec, line) for name, dec, line in _cached_functions(path)
                 if name.startswith(RENDER_PREFIXES)]
    assert not offenders, (
        f"{path.name}: these draw widgets but are memoized — most likely a definition was "
        f"inserted between a decorator and the function it was written for: " + ", ".join(
            f"{name} at line {line} ({dec})" for name, dec, line in offenders))


#: Streamlit calls that put a control on the page. Cheap to extend; the list only has to cover
#: what these views actually use, and a miss costs a warning rather than a wrong answer.
WIDGET_CALLS = {
    "button", "download_button", "form_submit_button", "link_button", "checkbox", "radio",
    "selectbox", "multiselect", "slider", "select_slider", "text_input", "text_area",
    "number_input", "date_input", "time_input", "file_uploader", "color_picker",
    "camera_input", "toggle", "data_editor", "chat_input", "pills", "segmented_control",
    "feedback",
}


def _widget_calls_inside(node):
    """`st.<widget>` calls anywhere in a function body, by name."""
    found = set()
    for child in ast.walk(node):
        if not isinstance(child, ast.Call):
            continue
        func = child.func
        if isinstance(func, ast.Attribute) and func.attr in WIDGET_CALLS:
            found.add(func.attr)
    return found


@pytest.mark.parametrize("path", _view_files(), ids=lambda p: p.name)
def test_no_cached_function_emits_a_widget(path):
    """The mechanism itself, rather than a naming convention.

    A memoized function runs only on a cache miss, so any control it draws exists on the first
    render and silently disappears on every hit — or worse, replays a stale value. Naming is a
    proxy; this is the actual failure, and it catches the case regardless of what the function
    is called or how the decorator ended up attached to it.
    """
    tree = ast.parse(path.read_text(encoding="utf-8"))
    offenders = []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if not any(name in ast.unparse(d) for d in node.decorator_list
                   for name in CACHE_DECORATORS):
            continue
        widgets = _widget_calls_inside(node)
        if widgets:
            offenders.append((node.name, node.lineno, sorted(widgets)))

    assert not offenders, (
        f"{path.name}: cached functions that draw widgets — they render once and then vanish "
        f"on every cache hit: " + ", ".join(
            f"{name} at line {line} calls {', '.join(w)}" for name, line, w in offenders))


def test_the_dashboards_heaviest_query_is_still_cached():
    """`load_graph_data` reads channels, edges, message_evidence and three IOC join tables in
    full. It lost its decorator to exactly the bug above, which cost a cache on every rerun
    and read as the page being slow."""
    dashboard = VIEWS / "dashboard.py"
    cached = {name for name, _dec, _line in _cached_functions(dashboard)}
    assert "load_graph_data" in cached
