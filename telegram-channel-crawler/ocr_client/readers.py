"""Turning image bytes into findings.

The one seam in this client that earns its keep. Everything else here is a loop and an HTTP
call; *what reads the image* is the part that will change — a better engine, a GPU box, and
QR decoding, which is a second reader rather than a change to the first.

A finding is `{"kind": ..., "text"/"payload": ...}`, matching what the server accepts. Kinds
it does not understand are dropped server-side, so a desktop running a newer reader against an
older server still delivers what that server can use.

**Tesseract is driven as a subprocess, not through `pytesseract`.** That library is itself a
thin subprocess wrapper, and calling the binary directly means one less dependency to ship to
a machine someone else administers — which matters when the artifact is a zip that gets copied
around. It also makes the failure modes legible: a missing binary is `FileNotFoundError`, not
an import error three layers down.
"""

import os
import shutil
import subprocess
from typing import Protocol, runtime_checkable

#: Tesseract reads stdin and writes stdout when both filenames are `-`.
_STDIO = "-"

#: One core per tesseract, always — and this is a measurement, not a preference.
#:
#: Tesseract 4 is built with OpenMP and will spread a single image over every core it can see.
#: On this workload that buys nothing, and it makes running several copies actively worse,
#: because each copy tries to take the whole machine and they spend their time fighting.
#:
#: 16 real pending images, 12 cores, tesseract 4.1.1, 2026-08-11:
#:
#:     1 process, OpenMP unrestricted ......... 13.60 s
#:     1 process, OMP_THREAD_LIMIT=1 .......... 12.88 s   <- threading gains nothing
#:     4 processes, OMP_THREAD_LIMIT=1 ......... 6.39 s   <- 2.1x
#:     8 processes, OMP_THREAD_LIMIT=1 ......... 5.01 s   <- 2.7x
#:     4 processes, OpenMP unrestricted ....... 15.39 s   <- SLOWER than one process
#:
#: That last line is why this is set here rather than left to whoever starts the client. The
#: obvious way to go faster — open another terminal and run it again — is the one arrangement
#: that is slower than doing nothing, and nothing about it looks wrong from the outside.
#:
#: Overridable: an operator who exports OMP_THREAD_LIMIT gets what they asked for.
_OMP_THREAD_LIMIT = "1"

#: Long enough for a dense poster on a slow desktop, short enough that one pathological image
#: cannot wedge a worker for the length of its lease.
DEFAULT_TIMEOUT = 120


class ReaderUnavailable(RuntimeError):
    """The engine is not installed or not runnable. Fatal at startup, not per image."""


@runtime_checkable
class Reader(Protocol):
    """Anything that can turn image bytes into findings."""

    name: str

    def read(self, data):
        """Findings for these bytes. Raises on failure; returns [] for "nothing found"."""


class TesseractReader:
    """OCR via the tesseract binary.

    `languages` is passed straight through as `-l`. The default is `eng` because the target
    content is India-facing gambling promo, which is overwhelmingly English and Hinglish in
    Latin script even when the audience is Hindi-speaking. Add `hin` (and install
    `tesseract-ocr-hin`) if Devanagari creatives start showing up — it costs accuracy on Latin
    text, so it is not the default.
    """

    def __init__(self, languages="eng", psm=None, timeout=DEFAULT_TIMEOUT, binary="tesseract"):
        self._languages = languages
        self._psm = psm
        self._timeout = timeout
        self._binary = binary
        self.name = f"tesseract:{languages}"

    def check(self):
        """Confirm the engine is usable, or raise. Called once at startup.

        Failing here rather than on the first image means a misconfigured desktop is obvious
        immediately, instead of quietly claiming work and failing every task — which would
        burn the retry budget on blobs that are perfectly readable elsewhere.
        """
        if shutil.which(self._binary) is None:
            raise ReaderUnavailable(
                f"'{self._binary}' is not on PATH. Install it with:  "
                f"sudo apt install tesseract-ocr")
        try:
            out = subprocess.run([self._binary, "--version"], capture_output=True,
                                 timeout=30, check=True)
        except (OSError, subprocess.SubprocessError) as exc:
            raise ReaderUnavailable(f"could not run '{self._binary}': {exc}") from exc
        version = (out.stdout or b"").decode("utf-8", "replace").splitlines()
        return version[0].strip() if version else "unknown"

    def _env(self):
        """The environment tesseract runs in: one core, unless the operator said otherwise.

        `setdefault`, so an explicit `OMP_THREAD_LIMIT` in the caller's environment still wins.
        See the constant for the numbers behind the default.
        """
        env = dict(os.environ)
        env.setdefault("OMP_THREAD_LIMIT", _OMP_THREAD_LIMIT)
        return env

    def read(self, data):
        command = [self._binary, _STDIO, _STDIO, "-l", self._languages]
        if self._psm is not None:
            command += ["--psm", str(self._psm)]

        result = subprocess.run(command, input=data, capture_output=True,
                                timeout=self._timeout, env=self._env())
        if result.returncode != 0:
            detail = (result.stderr or b"").decode("utf-8", "replace").strip()
            raise RuntimeError(f"tesseract exited {result.returncode}: {detail[:300]}")

        text = (result.stdout or b"").decode("utf-8", "replace").strip()
        # An image with no text in it is a result, not a failure — reported as an empty
        # findings list so the server marks it DONE rather than retrying it on two more
        # desktops that will also find nothing.
        return [{"kind": "ocr_text", "text": text}] if text else []


class CompositeReader:
    """Several readers over the same bytes, findings concatenated.

    Exists so QR decoding can be added without touching the loop: construct
    `CompositeReader([TesseractReader(), QrReader()])` and the submission carries both kinds.
    One reader failing does not lose the others — a QR library choking on a photograph should
    not discard perfectly good OCR text.
    """

    def __init__(self, readers):
        self._readers = list(readers)
        self.name = "+".join(r.name for r in self._readers)

    def check(self):
        return "; ".join(str(r.check()) for r in self._readers if hasattr(r, "check"))

    def read(self, data):
        findings, failures = [], []
        for reader in self._readers:
            try:
                findings.extend(reader.read(data) or [])
            except Exception as exc:  # noqa: BLE001 - see the docstring
                failures.append(f"{reader.name}: {exc}")
        if failures and not findings:
            raise RuntimeError("; ".join(failures))
        return findings
