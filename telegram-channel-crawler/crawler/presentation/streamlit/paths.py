"""Workspace paths, resolved from this package rather than from the caller's location.

The views used to compute the repo root themselves, with `Path(__file__).parent.parent`
from `pages/`. That is correct exactly where the file sits and silently wrong the moment it
moves — which it just did. Deriving it once, here, means a view can be relocated without
quietly starting to read the wrong `seeds.txt`.

Also replaces the CWD-relative `open("graph_canvas.html")` and `os.listdir("outputs")` in
the dashboard, which only worked because Streamlit happened to be launched from the repo
root.
"""

from pathlib import Path

# crawler/presentation/streamlit/paths.py -> parents[3] is the repo root
WORKSPACE_DIR = Path(__file__).resolve().parents[3]

OUTPUTS_DIR = WORKSPACE_DIR / "outputs"
RUNTIME_OVERRIDES_FILE = WORKSPACE_DIR / "runtime_overrides.json"
GRAPH_CANVAS_HTML = WORKSPACE_DIR / "graph_canvas.html"
