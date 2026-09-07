# `.streamlit/` — the settings that must hold everywhere

`config.toml` holds the Streamlit settings that must be true on a developer machine and on
the hosted box.

Settings for the deployment only — the bind address, the port, how much of an error the
browser shows — are in `deploy/telegram-crawler-ui.service`. This split means that
`streamlit run app.py` on a developer machine still behaves like a development session.

## The three settings, and why each one is here

### `[theme] base = "dark"`

**This is not cosmetic.** Each view writes near-white text into its own CSS. `dashboard.py`
and `investigation.py` both set `h1..h6 { color: #f1f5f9 }`. The metric values are `#f8fafc`.
The evidence text is `#e2e8f0`. All of this assumes a dark background.

The default theme of Streamlit follows the preference of the **viewer's** operating system.
Without this line, an analyst on a laptop in light mode gets white text on a white page. The
headings, the metric numbers, the tab labels and the message evidence are all invisible.

The page looks correct on any machine that is already in dark mode. That is why the problem
lasted a long time.

### `[browser] gatherUsageStats = false`

No telemetry leaves this box. The queries and the channel names are case material.

### `[client] toolbarMode = "viewer"`

This hides the developer menu — rerun, clear cache, deploy — from **everyone**. The value
`auto` hides it only from a viewer who is not on localhost.

The reason is the shared cache. Streamlit serves each browser session from one process, so a
person who clears the cache from the toolbar affects each analyst who is connected. The
button "Refresh Database" on the Dashboard is the supported way to do it.
