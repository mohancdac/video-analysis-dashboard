"""Content-addressed media on disk.

The concurrency test is the one that matters. Two crawl workers downloading the same image at
the same moment is the *normal* case here — operators repost creatives across every channel
they run, and the workers run in parallel — so a non-atomic write would routinely leave a
reader holding a half-written file that its own hash vouches for.
"""

import hashlib
import os
from concurrent.futures import ThreadPoolExecutor

import pytest

from crawler.adapters.storage.filesystem import FilesystemMediaStore
from crawler.domain.ports.media_store import MediaStore

JPEG = b"\xff\xd8\xff\xe0" + b"promo creative" * 300
PNG = b"\x89PNG\r\n\x1a\n" + b"another image" * 300


def _apk_bytes():
    """A real ZIP carrying the manifest entry, because the format is sniffed from the bytes —
    a hand-rolled `PK\x03\x04` prefix would be read as a plain zip and never bucketed."""
    import io
    import zipfile

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("AndroidManifest.xml", "x" * 400)
        archive.writestr("classes.dex", "y" * 400)
    return buffer.getvalue()


_APK = _apk_bytes()


@pytest.fixture
def store(tmp_path):
    return FilesystemMediaStore(tmp_path / "media")


def test_the_adapter_satisfies_the_port(store):
    assert isinstance(store, MediaStore)


def test_a_stored_blob_comes_back_byte_identical(store):
    obj = store.put(JPEG)
    assert store.get(obj.sha256) == JPEG


def test_the_hash_is_of_the_bytes(store):
    assert store.put(JPEG).sha256 == hashlib.sha256(JPEG).hexdigest()


def test_storing_the_same_bytes_twice_is_a_no_op(store):
    """The normal case, not an error: one operator's creative across forty channels."""
    first = store.put(JPEG)
    path = store.location(first.sha256)
    mtime = os.stat(path).st_mtime_ns
    second = store.put(JPEG)
    assert second.sha256 == first.sha256
    assert os.stat(path).st_mtime_ns == mtime, "the blob was needlessly rewritten"


def test_the_layout_fans_out_so_no_directory_holds_everything(store):
    obj = store.put(JPEG)
    relative = os.path.relpath(store.location(obj.sha256), store.root)
    assert relative.replace(os.sep, "/") == obj.storage_path


def test_an_apk_lands_in_its_own_bucket_and_is_still_found_by_hash(store):
    """The half that would break silently. Segregating the write is easy; a lookup holds only
    the hash, which says nothing about the bucket, so `_resolve` has to try both. Get this
    wrong and every stored package reads as missing -- and an OCR skip and a vanished blob
    look identical from the desktop."""
    obj = store.put(_APK)
    assert obj.is_apk
    relative = os.path.relpath(store.location(obj.sha256), store.root)
    assert relative.replace(os.sep, "/").startswith("apk/")
    assert store.get(obj.sha256) == _APK
    assert store.exists(obj.sha256)


def test_an_image_never_lands_in_the_apk_bucket(store):
    obj = store.put(JPEG)
    assert "apk" not in os.path.relpath(store.location(obj.sha256), store.root).split(os.sep)


def test_a_missing_blob_reads_as_none_rather_than_raising(store):
    """An OCR task for a vanished blob should be marked skipped, not crash a desktop."""
    assert store.get("a" * 64) is None
    assert store.exists("a" * 64) is False
    assert store.location("a" * 64) is None


@pytest.mark.parametrize("bad", ["", None, "nothex", "../../etc/passwd", "A" * 64, 42])
def test_a_hash_we_did_not_generate_is_refused(store, bad):
    assert store.get(bad) is None
    assert store.exists(bad) is False


def test_a_path_outside_the_store_is_refused(store):
    with pytest.raises(ValueError):
        store._path_for("../../etc/cron.d/x")
    with pytest.raises(ValueError):
        store._path_for("/etc/passwd")


def test_concurrent_writers_of_the_same_image_never_expose_a_partial_file(store):
    """Atomic write. Without the temp-then-replace, one worker reads what another is still
    writing — and the content hash makes that look authoritative."""
    big = b"\xff\xd8\xff\xe0" + os.urandom(2_000_000)
    expected = hashlib.sha256(big).hexdigest()

    def write_then_read():
        obj = store.put(big)
        return obj.sha256, store.get(obj.sha256)

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda _: write_then_read(), range(8)))

    for sha, data in results:
        assert sha == expected
        assert data == big, "a reader saw a partially written blob"


def test_no_part_files_are_left_behind(store):
    store.put(JPEG)
    store.put(PNG)
    leftovers = [p for p in store.root.rglob("*.part")]
    assert leftovers == []


def test_different_images_do_not_collide(store):
    assert store.put(JPEG).sha256 != store.put(PNG).sha256
    assert store.get(store.put(JPEG).sha256) == JPEG
    assert store.get(store.put(PNG).sha256) == PNG


def test_an_oversized_blob_is_not_loaded_into_memory(store):
    """Bounds what one OCR desktop's request can cost the crawler box."""
    obj = store.put(JPEG)
    assert store.get(obj.sha256, max_bytes=10) is None
    assert store.get(obj.sha256) == JPEG


def test_the_root_is_created_on_demand(tmp_path):
    store = FilesystemMediaStore(tmp_path / "does" / "not" / "exist" / "yet")
    obj = store.put(JPEG)
    assert store.get(obj.sha256) == JPEG


def test_an_unrecognised_blob_is_still_stored(store):
    """The crawl must not silently discard evidence just because we cannot name the format."""
    junk = b"whatever this is" * 500
    obj = store.put(junk)
    assert obj.format == ""
    assert store.get(obj.sha256) == junk
    assert not obj.ocr_eligible()[0]
