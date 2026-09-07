# `crawler/presentation/streamlit/` — the console

| Module | Contents |
|---|---|
| `context.py` | The state of each session: who signed in, and which run they look at. |
| `cookies.py` | Put the session cookie into the browser, and read it back. |
| `login.py` | The login gate. |
| `nav.py` | Navigation by role. `_PAGES` connects each page to the `Action` that gates it. |
| `deps.py` | Build the dependencies for a use case, for the length of one interaction. |
| `shell.py` | The parts that belong to each page, not to one page. |
| `exports.py` | The channel CSV. One definition. |
| `reports.py` | The controls for a finished report. Each page that makes one uses these. |
| `paths.py` | The workspace paths, resolved from this package. |
| [`views/`](views/) | One module for each screen. |

## WARNING: state for one user goes in `st.session_state`

Streamlit serves each browser session from **one process**. A module variable is therefore
shared by every analyst who is signed in.

Use `context.py`. Never a module variable.

## WARNING: never write a function directly above a decorated one

Python attaches a decorator to the `def` that comes after it. If you put a new function
between `@st.cache_data` and its target, **the new function becomes the cached one**. The
function that you wanted loses its cache.

This happened to `_render_banned` and `load_graph_data`:

- The render function started to replay its widgets from a cache that lasted 60 seconds.
- `load_graph_data` lost its cache, so the six-table read of the Dashboard ran on each rerun.

Neither half raises an exception. The second half reads only as a page that is slow.

`tests/test_no_cached_widgets.py` finds this. It walks the AST for a cached function that
draws a widget, and it holds `load_graph_data` in place as a cached function.

## How to add a view

1. Put the module in `views/`.
2. Give it a `main()`.
3. Register it in `nav._PAGES` with the `Action` that gates it.
4. **Make no `st.*` call at module level.** Streamlit imports a view module one time and runs
   `main()` on each rerun. A stylesheet at module level appears on the first load and then
   disappears. Keep the CSS in a `_CSS` constant and inject it inside `main()`.
5. `st.set_page_config` belongs to `app.py` alone.
6. **Restart Streamlit.** A rerun does not find the new page.

## The channel CSV has one definition

`exports.py` owns the columns that the Dashboard and the Reverse Lookup both export.

The first fourteen columns are fixed. `risk_source` and `risk_set_by` come after them,
because the export now carries the **effective** verdict and a file must not present the
judgement of a person as a measurement.

**A page with extra columns puts them after these, never between.** Analysts compare and join
these files.

## `launcher.py` — the panel that reads a channel

It is beside the views, not in `views/`. Each module in `views/` is a page with a `main()`,
and `nav` must not see this as a seventh page. `views/investigation.py` draws it.

Three things that it must do correctly. Each one is about the person who waits:

* **An account that cannot do the work appears, with a label.** To hide an account that is in
  a flood wait changes "why can I not select this" into "why is this absent", and the page has
  no answer to the second question.
* **A job in the queue is not a job that runs.** To put a row in a table is not to do work.
  Something must take it, and that needs a live worker for an account that can read the
  channel. The panel says which account before a person presses the button.
* **The panel asks the queue again each two seconds, and reports silence as silence.** When a
  task reports nothing for some minutes, the panel says so. It does not keep the last count on
  the screen as if it is current.

The panel starts a short worker only when no worker for that account runs. A Telethon session
is a SQLite database: a second process that opens the same `.session` file stops with
`database is locked`, and it stops quietly — the task stays PENDING and only the log shows the
cause. To wait costs nothing, because a live worker takes a fetch in seconds.
