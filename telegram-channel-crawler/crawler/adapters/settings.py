"""The crawl-tuning overrides file.

`config.py` reads `runtime_overrides.json` at import and applies it with
`globals()[key] = value`, so these values become module globals in whatever process imported
config. That has two consequences worth stating plainly:

- A long-running Streamlit process keeps whatever it read at startup. Saving here changes
  what a **newly started worker** picks up, not what this process believes.
- The values are process-wide, so they are not per-analyst. One admin retuning the crawler
  retunes it for everyone. That is arguably correct for a shared crawler, but it is
  currently invisible — which is why saving is audited.

The eventual home is a settings table in the registry with `changed_by`/`changed_at`. This
adapter keeps the existing file format so nothing about worker startup has to change yet.
"""

import json


class RuntimeOverrides:
    """Reads and writes the overrides file. `path` is injected so tests use a temp file."""

    def __init__(self, path):
        self._path = path

    @property
    def path(self):
        return self._path

    def exists(self):
        return self._path.exists()

    def load(self):
        """Current overrides, or {} if the file is missing or unreadable.

        Never raises: a corrupted overrides file must not stop the Control Center from
        loading, since fixing it is exactly what the operator came to do.
        """
        try:
            with open(self._path, encoding="utf-8") as f:
                data = json.load(f)
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def raw(self):
        """The file as text, for display. Empty string if unreadable."""
        try:
            return self._path.read_text(encoding="utf-8")
        except OSError:
            return ""

    def save(self, values):
        """Overwrite the file with `values`. Raises OSError if it cannot be written."""
        with open(self._path, "w", encoding="utf-8") as f:
            json.dump(values, f, indent=2)
