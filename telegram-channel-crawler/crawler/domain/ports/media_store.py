"""What the crawl needs from wherever images end up living, stated without a filesystem.

Exists because the destination is already known to be temporary. Blobs sit on the crawler box
today and move to a NAS — or to the OCR machines themselves — later. That is a change of
adapter, and this is the seam it changes behind.

The interface is deliberately four methods. Anything richer (listing, iterating, deleting by
age) would be a housekeeping concern that a network share, an object store and a local disk
each express differently, and none of it is needed to crawl or to OCR.

`put` returns the `MediaObject` rather than a path, because the caller wants the content hash
— that is what links a blob to the messages carrying it and what makes the OCR queue
deduplicate. Where the bytes physically went is the adapter's business.
"""

from typing import Protocol, runtime_checkable


@runtime_checkable
class MediaStore(Protocol):
    """Somewhere to put downloaded media and get it back by content hash."""

    def put(self, data):
        """Store `data` and return its `MediaObject`.

        Must be idempotent: storing the same bytes twice is the normal case, not an error,
        because operators repost the same creative across every channel they run.
        """

    def get(self, sha256):
        """The stored bytes for a hash, or None if the store does not have them.

        None rather than an exception: a blob missing because it was never downloaded and one
        missing because a NAS is unmounted look the same to a caller that can only skip it,
        and an OCR task for a vanished blob should be marked skipped rather than crash a
        desktop.
        """

    def exists(self, sha256):
        """Whether the store already holds this hash.

        Separate from `get` so the crawl can skip a re-download without pulling megabytes off
        disk to find out.
        """

    def location(self, sha256):
        """An opaque, store-specific locator for logs and diagnostics.

        Never parsed by callers. A filesystem store returns a path, a future object store
        would return a key or URL, and nothing downstream may depend on which.
        """
