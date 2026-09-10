"""Content-addressed media on local disk.

The store that exists today. Blobs live under a root directory, named by content hash and
fanned out two levels — see `domain/policy/media.py` for why the layout is what it is. When
this moves to a NAS the root becomes a mount point and nothing else changes; when it moves to
an object store, this class is replaced and the `MediaStore` port stays.

**Writes are atomic.** Bytes go to a temporary file in the same directory and are then
`os.replace`d into place, which is atomic on POSIX within a filesystem. Two crawl workers
downloading the same image at the same moment is the normal case — operators repost creatives
across channels and the workers run in parallel — and without this, one would read a
half-written file while the other was still writing it. The same-directory detail matters:
`os.replace` across filesystems is not atomic, and a temp directory elsewhere would silently
reintroduce the race.

**Reads are bounded.** `get` refuses anything larger than the policy ceiling rather than
loading it, so a blob that grew wrong — or a path that somehow resolved outside the store —
cannot pull an unbounded amount into memory on an OCR desktop's request.
"""

import config

import os
import tempfile
from pathlib import Path

from crawler.domain.policy import media


class FilesystemMediaStore:
    """Media under a root directory, addressed by SHA-256."""

    def __init__(self, root):
        self._root = Path(root).expanduser().resolve()

    @property
    def root(self):
        return self._root

    # ------------------------------------------------------------------------- writing
    def put(self, data):
        """Store bytes and return the `MediaObject`. Idempotent by construction.

        A blob already present is left exactly as it is rather than rewritten: the content
        hash guarantees the bytes are identical, so rewriting would burn IO to produce the
        same file while giving a concurrent reader a window in which it does not exist.
        """
        obj = media.identify(data)
        target = self._path_for(obj.storage_path)
        if target.exists():
            return obj

        target.parent.mkdir(parents=True, exist_ok=True)
        # Same directory as the target: os.replace is only atomic within one filesystem.
        handle, temp_name = tempfile.mkstemp(dir=str(target.parent), suffix=".part")
        try:
            with os.fdopen(handle, "wb") as out:
                out.write(data)
                out.flush()
                # The rename can otherwise land before the contents, leaving a
                # correctly-named empty file after a crash — the worst outcome, because the
                # hash then vouches for bytes that are not there.
                os.fsync(out.fileno())
            os.replace(temp_name, target)
        except BaseException:
            _discard(temp_name)
            raise
        return obj

    # ------------------------------------------------------------------------- reading
    def get(self, sha256, *, max_bytes=media.MAX_BYTES):
        """The bytes for a hash, or None. Never raises for a missing or unreadable blob."""
        path = self._resolve(sha256)
        if path is None:
            return None
        try:
            if path.stat().st_size > max_bytes:
                return None
            return path.read_bytes()
        except OSError:
            # Unmounted share, permissions, a file removed between the check and the read.
            # All of them mean "not available", which the caller can only skip.
            return None

    def exists(self, sha256):
        return self._resolve(sha256) is not None

    def location(self, sha256):
        """The path a blob would occupy, whether or not it is there. Diagnostics only."""
        path = self._resolve(sha256)
        return str(path) if path else None

    # ------------------------------------------------------------------------ internals
    def _resolve(self, sha256):
        """The existing file for a hash, or None.

        The extension is not known from the hash alone, so the fanout directory is scanned
        for the one file whose stem matches. That is a listing of a directory holding a
        handful of entries, not of the whole store.

        **Neither is the bucket**, so both are tried. APKs live under `apk/` (see
        `media.APK_BUCKET`) and everything else at the root, and a hash says nothing about
        which — a lookup that knew would have to be told the format by its caller, and the
        OCR desktops fetching blobs hold only the hash.

        The order is the whole cost of the split: 616,000 images resolve on the first try and
        pay nothing, and the handful of packages pay one extra listing of a near-empty
        directory. Reversing it would tax every image to save five APKs a syscall.
        """
        if not _is_hash(sha256):
            return None
        shard = Path(sha256[:2]) / sha256[2:4]
        for directory in (self._root / shard, self._root / media.APK_BUCKET / shard):
            try:
                for entry in directory.iterdir():
                    if entry.is_file() and entry.stem == sha256:
                        return entry
            except OSError:
                continue
        return None

    def _path_for(self, relative):
        """Join a policy-generated relative path to the root, refusing anything else.

        The path here is always one this process just generated, so the check is redundant
        today. It is present because the blob-serving endpoint will take a path from an OCR
        desktop, and the moment that happens this becomes the only thing between a request
        and the filesystem.
        """
        if not media.is_safe_relative_path(relative):
            raise ValueError(f"refusing a path this store did not generate: {relative!r}")
        resolved = (self._root / relative).resolve()
        if not resolved.is_relative_to(self._root):
            raise ValueError(f"path escapes the store root: {relative!r}")
        return resolved


def _is_hash(value):
    return (isinstance(value, str) and len(value) == 64
            and all(c in "0123456789abcdef" for c in value))


def _discard(path):
    try:
        os.unlink(path)
    except OSError:
        pass


def open_media_store():
    """The media store, or None when downloading is switched off.

    Returns None rather than a no-op store so the call site reads as a decision: media is off,
    nothing is attempted, and no directory is created on a box that did not ask for one.
    """
    if not getattr(config, "DOWNLOAD_MEDIA", False):
        return None
    return FilesystemMediaStore(config.MEDIA_ROOT)
