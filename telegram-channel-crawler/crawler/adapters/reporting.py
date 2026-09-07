"""HTML to PDF, via headless Chrome.

**Why a browser and not a PDF library.** This data is written in every script the operators
use: Devanagari (`व्हाट्सएप संपर्क`), Cyrillic (`Банки, деньги`), CJK (`抖音`), emoji, and the
mathematical-bold alphabets gambling channels title themselves in (`𝐌𝐀𝐇𝐀𝐃𝐄𝐕 𝐁𝐎𝐎𝐊`). A
PDF toolkit renders what its embedded font covers and silently draws blank boxes for the rest
— on this corpus that would quietly empty the parts of a report that identify the operator.
A browser does system-wide font fallback. Verified on this machine: DejaVuSans, Lohit
Devanagari, NotoSansCJKjp and NotoColorEmoji all embed into the output, and every sample
above survives a round trip through `pdftotext`.

It is also the only option already installed — there is no Python PDF library in the venv,
and adding one would not fix the font problem anyway.

**The page must be self-contained.** Chrome is run with no network access to the document
beyond the local file, so a stylesheet, webfont or image referenced by URL will not load and
the report will come out missing them *without anything failing*. Everything is inlined or a
`data:` URI. See `application/channel_report`.
"""

import os
import shutil
import subprocess
import tempfile

#: Tried in order. `google-chrome` is what this deployment has; the rest are the same engine
#: under the names other distributions use.
CHROME_BINARIES = ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser",
                   "chrome")

#: Generous: a report with a 200-image contact sheet is a few megabytes of base64 for the
#: renderer to decode and lay out. Bounded all the same — this runs inside a Streamlit
#: request, and a hung browser would otherwise hold the worker thread until the tab is closed.
DEFAULT_TIMEOUT = 180


class ReportRenderError(RuntimeError):
    """Rendering failed. Carries something a user can act on, not a raw traceback."""


def find_chrome(env=None):
    """The browser to render with, or None. Honours `REPORT_CHROME` for an unusual install."""
    env = os.environ if env is None else env
    override = (env.get("REPORT_CHROME") or "").strip()
    if override:
        return override if os.path.isfile(override) else shutil.which(override)
    for name in CHROME_BINARIES:
        found = shutil.which(name)
        if found:
            return found
    return None


class ChromePdfRenderer:
    """Renders a self-contained HTML document to PDF bytes."""

    #: Declared so the use case can record which container it produced and the view can name
    #: the file. `DocxRenderer` in `adapters/docx_report.py` carries the same three.
    FORMAT = "pdf"
    EXTENSION = "pdf"
    MIME = "application/pdf"

    def __init__(self, *, binary=None, timeout=DEFAULT_TIMEOUT):
        self._binary = binary or find_chrome()
        self._timeout = timeout

    @property
    def available(self):
        return bool(self._binary)

    def render(self, document):
        """PDF bytes for `document`. Raises `ReportRenderError` with a usable message."""
        if not self._binary:
            raise ReportRenderError(
                "No Chrome or Chromium was found on this machine, so PDF reports cannot be "
                "produced. Install one, or set REPORT_CHROME to its path. The HTML and JSON "
                "case-file exports are unaffected.")
        if not document:
            raise ReportRenderError("There is nothing to render.")

        # A private profile directory per render. Without it Chrome writes to $HOME, which a
        # systemd unit may not have or may share between concurrent renders — two analysts
        # generating reports at once would collide on the same profile lock.
        with tempfile.TemporaryDirectory(prefix="report-") as workdir:
            source = os.path.join(workdir, "report.html")
            target = os.path.join(workdir, "report.pdf")
            with open(source, "w", encoding="utf-8") as handle:
                handle.write(document)

            command = [
                self._binary,
                "--headless=new",
                # The console runs as a service account, frequently as root in a container;
                # Chrome's sandbox needs privileges it will not have there and refuses to
                # start. Nothing untrusted is executed: the input is a local file this
                # process just wrote, with no network access.
                "--no-sandbox",
                "--disable-gpu",
                "--disable-dev-shm-usage",   # /dev/shm is small in containers; crashes without
                "--no-pdf-header-footer",    # the document carries its own provenance block
                "--run-all-compositor-stages-before-draw",
                "--virtual-time-budget=10000",
                f"--user-data-dir={os.path.join(workdir, 'profile')}",
                f"--print-to-pdf={target}",
                _file_url(source),
            ]
            try:
                result = subprocess.run(command, capture_output=True, timeout=self._timeout,
                                        check=False)
            except subprocess.TimeoutExpired:
                raise ReportRenderError(
                    f"Rendering timed out after {self._timeout}s. A very large image "
                    "contact sheet is the usual cause.") from None
            except OSError as exc:
                raise ReportRenderError(f"Could not start the renderer: {exc}") from exc

            if not os.path.exists(target) or os.path.getsize(target) == 0:
                # Chrome logs a great deal of harmless noise to stderr even on success, so it
                # is only worth surfacing when there is no output to show for it.
                detail = (result.stderr or b"").decode("utf-8", "replace").strip()
                tail = detail.splitlines()[-3:] if detail else []
                raise ReportRenderError(
                    "The renderer produced no PDF."
                    + (f" It reported: {' / '.join(tail)}" if tail else ""))

            with open(target, "rb") as handle:
                return handle.read()


def _file_url(path):
    from urllib.parse import quote
    return "file://" + quote(os.path.abspath(path))
