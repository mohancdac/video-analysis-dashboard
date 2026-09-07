"""The desktop client loop.

It holds no state — no queue file, no local database — because if this process dies mid-batch
the leases expire and the server reissues the work. Most of these tests are about that
property holding: every failure path must report or abandon cleanly, never retry locally and
never lose the rest of the batch.

The reader tests run the real tesseract binary where it is installed and skip otherwise, so
they exercise the actual engine rather than a mock of it.
"""

import shutil

import pytest

from ocr_client import __main__ as client
from ocr_client.api import OcrApiError
from ocr_client.readers import (
    CompositeReader,
    Reader,
    ReaderUnavailable,
    TesseractReader,
)

HAS_TESSERACT = shutil.which("tesseract") is not None


class FakeApi:
    def __init__(self, blobs=None, accept=True, blob_error=None):
        self.blobs = blobs if blobs is not None else {}
        self.submitted = []
        self.failures = []
        self.accept = accept
        self._blob_error = blob_error

    def blob(self, sha):
        if self._blob_error:
            raise self._blob_error
        return self.blobs.get(sha)

    def submit(self, sha, findings, engine=None):
        self.submitted.append((sha, findings, engine))
        return self.accept

    def report_failure(self, sha, error):
        self.failures.append((sha, str(error)))
        return True


class FakeReader:
    name = "fake"

    def __init__(self, findings=None, error=None):
        self._findings = findings if findings is not None else [
            {"kind": "ocr_text", "text": "MAHADEV BOOK"}]
        self._error = error

    def read(self, data):
        if self._error:
            raise self._error
        return self._findings


def _tasks(*shas):
    return [{"sha256": s} for s in shas]


@pytest.fixture(autouse=True)
def not_stopping(monkeypatch):
    monkeypatch.setattr(client, "_stopping", False)


# ============================================================================== the loop
def test_a_read_image_is_submitted():
    api = FakeApi(blobs={"a" * 64: b"bytes"})
    done, failed = client.process_batch(api, FakeReader(), _tasks("a" * 64))
    assert (done, failed) == (1, 0)
    sha, findings, engine = api.submitted[0]
    assert findings[0]["text"] == "MAHADEV BOOK"
    assert engine == "fake"


def test_one_unreadable_image_does_not_stop_the_rest_of_the_batch():
    """A desktop that gave up on the whole batch for one bad image would hand the rest back
    to the queue for no reason."""
    api = FakeApi(blobs={"a" * 64: b"x", "b" * 64: b"y"})

    class Fussy:
        name = "fussy"
        def read(self, data):
            if data == b"x":
                raise RuntimeError("cannot read this one")
            return [{"kind": "ocr_text", "text": "fine"}]

    done, failed = client.process_batch(api, Fussy(), _tasks("a" * 64, "b" * 64))
    assert (done, failed) == (1, 1)
    assert api.failures[0][0] == "a" * 64


def test_an_unreadable_image_is_reported_rather_than_retried_locally():
    """Reporting lets the server count the attempt and eventually mark it FAILED. Retrying
    here would hide a broken engine and burn the lease."""
    api = FakeApi(blobs={"a" * 64: b"x"})
    client.process_batch(api, FakeReader(error=RuntimeError("boom")), _tasks("a" * 64))
    assert api.failures == [("a" * 64, "boom")]
    assert api.submitted == []


def test_a_missing_blob_is_reported_so_the_next_desktop_does_not_repeat_it():
    api = FakeApi(blobs={})
    done, failed = client.process_batch(api, FakeReader(), _tasks("a" * 64))
    assert (done, failed) == (0, 1)
    assert "no longer has these bytes" in api.failures[0][1]


def test_a_lapsed_lease_is_discarded_quietly_not_treated_as_a_failure():
    """Expected under load: another desktop owns it now. The work is not lost and nothing
    should be reported as broken."""
    api = FakeApi(blobs={"a" * 64: b"x"}, accept=False)
    done, failed = client.process_batch(api, FakeReader(), _tasks("a" * 64))
    assert (done, failed) == (0, 0)
    assert api.failures == []


def test_an_image_with_no_text_is_still_a_completed_result():
    """Empty findings mean DONE, not a retry on two more desktops that will also find
    nothing."""
    api = FakeApi(blobs={"a" * 64: b"x"})
    done, failed = client.process_batch(api, FakeReader(findings=[]), _tasks("a" * 64))
    assert (done, failed) == (1, 0)
    assert api.submitted[0][1] == []


def test_a_fetch_error_counts_as_a_failure_without_crashing():
    api = FakeApi(blob_error=OcrApiError("connection reset"))
    done, failed = client.process_batch(api, FakeReader(), _tasks("a" * 64))
    assert (done, failed) == (0, 1)


def test_a_task_without_a_hash_is_skipped():
    api = FakeApi()
    assert client.process_batch(api, FakeReader(), [{}, {"sha256": None}]) == (0, 0)


def test_a_stop_signal_ends_the_batch_early(monkeypatch):
    """Graceful shutdown: finish the image in hand, abandon the rest. The abandoned work comes
    back on lease expiry."""
    api = FakeApi(blobs={s * 64: b"x" for s in "abc"})
    monkeypatch.setattr(client, "_stopping", True)
    assert client.process_batch(api, FakeReader(), _tasks("a" * 64, "b" * 64)) == (0, 0)


# ============================================================================ certificates
def test_the_bundled_certificate_is_used_by_default():
    """A fresh desktop verifies the server out of the box, without anyone installing a cert."""
    resolved = client.resolve_ca(None)
    assert resolved is None or resolved.endswith("crawler-console.crt")


def test_the_system_store_can_be_chosen_explicitly():
    """For when the server gets a properly issued certificate."""
    assert client.resolve_ca("system") is None


def test_an_explicit_certificate_path_wins():
    assert client.resolve_ca("/etc/ssl/certs/other.crt") == "/etc/ssl/certs/other.crt"


def test_there_is_no_way_to_switch_verification_off():
    """Deliberate. The client sends a bearer token on every claim, so a flag that sends it to
    anything answering on that address is not a flag worth having."""
    parser = client.build_parser()
    flags = {action.dest for action in parser._actions}
    assert not {"insecure", "no_verify", "verify"} & flags
    for bad in ("false", "no", "0", "", "none"):
        assert client.resolve_ca(bad) != False  # noqa: E712 - never the bool


# ================================================================================= startup
def test_both_the_server_and_a_token_are_required():
    assert client.main(["--api", "https://x/ocr"]) == 2
    assert client.main(["--token", "abc"]) == 2


def test_a_missing_engine_stops_the_desktop_before_it_claims_anything(monkeypatch):
    """A desktop that claimed work and failed every task would burn the retry budget on blobs
    that are perfectly readable elsewhere."""
    def explode(self):
        raise ReaderUnavailable("tesseract is not on PATH")
    monkeypatch.setattr(TesseractReader, "check", explode)
    assert client.main(["--api", "https://x/ocr", "--token", "t" * 43]) == 1


# ================================================================================= readers
def test_the_tesseract_reader_satisfies_the_protocol():
    assert isinstance(TesseractReader(), Reader)


def test_a_missing_binary_is_a_clear_message_not_an_import_error():
    reader = TesseractReader(binary="definitely-not-installed-xyz")
    with pytest.raises(ReaderUnavailable, match="apt install"):
        reader.check()


@pytest.mark.skipif(not HAS_TESSERACT, reason="tesseract is not installed")
def test_the_real_engine_reads_a_real_image():
    from PIL import Image, ImageDraw
    import io
    img = Image.new("RGB", (700, 160), "white")
    ImageDraw.Draw(img).text((20, 60), "MAHADEV BOOK 9876543210@ybl", fill="black")
    buf = io.BytesIO(); img.save(buf, format="PNG")

    findings = TesseractReader().read(buf.getvalue())
    assert findings and findings[0]["kind"] == "ocr_text"
    assert "MAHADEV" in findings[0]["text"].upper()


@pytest.mark.skipif(not HAS_TESSERACT, reason="tesseract is not installed")
def test_a_blank_image_yields_no_findings_rather_than_an_error():
    from PIL import Image
    import io
    buf = io.BytesIO(); Image.new("RGB", (300, 120), "white").save(buf, format="PNG")
    assert TesseractReader().read(buf.getvalue()) == []


def test_a_composite_keeps_what_worked_when_one_reader_fails():
    """QR decoding choking on a photograph must not discard perfectly good OCR text."""
    class Broken:
        name = "broken"
        def read(self, data): raise RuntimeError("engine exploded")

    composite = CompositeReader([FakeReader(), Broken()])
    assert len(composite.read(b"x")) == 1


def test_a_composite_raises_only_when_everything_failed():
    class Broken:
        name = "broken"
        def read(self, data): raise RuntimeError("nope")

    with pytest.raises(RuntimeError):
        CompositeReader([Broken(), Broken()]).read(b"x")


def test_a_composite_names_every_engine_it_used():
    """The name is stored as ocr_engine, so a result stays reproducible."""
    assert CompositeReader([FakeReader(), FakeReader()]).name == "fake+fake"


# ============================================ one core per tesseract, because it was measured
def test_tesseract_runs_with_one_thread_by_default():
    """Not a preference — a measurement. Tesseract 4 spreads one image over every core it can
    see, which gains nothing here and makes several copies *slower than one*: 16 real images on
    12 cores took 13.60s with one process, 6.39s with four pinned to one thread each, and
    15.39s with four unpinned. The obvious way to go faster is the one arrangement that is
    slower than doing nothing, so the client does not leave it to whoever starts it."""
    from ocr_client.readers import TesseractReader
    assert TesseractReader()._env()["OMP_THREAD_LIMIT"] == "1"


def test_an_operator_can_override_the_thread_limit(monkeypatch):
    """`setdefault`, not assignment: somebody who exports it has said what they want."""
    from ocr_client.readers import TesseractReader
    monkeypatch.setenv("OMP_THREAD_LIMIT", "4")
    assert TesseractReader()._env()["OMP_THREAD_LIMIT"] == "4"


def test_the_rest_of_the_environment_survives():
    """`env=` replaces the whole environment, so PATH has to come through or the binary is not
    found at all."""
    from ocr_client.readers import TesseractReader
    assert "PATH" in TesseractReader()._env()


def test_the_thread_limit_actually_reaches_the_subprocess(monkeypatch):
    from ocr_client.readers import TesseractReader
    seen = {}

    class Result:
        returncode = 0
        stdout = b"text"
        stderr = b""

    def fake_run(command, **kwargs):
        seen.update(kwargs)
        return Result()

    monkeypatch.setattr("ocr_client.readers.subprocess.run", fake_run)
    TesseractReader().read(b"\x89PNG")
    assert seen["env"]["OMP_THREAD_LIMIT"] == "1"
