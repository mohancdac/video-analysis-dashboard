"""How a downloaded image is identified, named and judged worth keeping.

Pure: bytes in, decisions out. No filesystem, no database — the adapter does the writing, this
decides what should be written and where, which is the same division as `frontier.py`.

**Content addressing, not message addressing.** A blob is named by the SHA-256 of its bytes,
so the same promo image reposted across forty channels is stored once and — the point —
**OCR'd once**. On this dataset that is not a marginal saving: gambling networks repost
identical creatives across every channel an operator runs, and identical creatives are exactly
what identifies an operator. Storing per message would multiply both disk and OCR cost by the
repost factor while losing the signal that two channels posted the *same* image.

**The type is sniffed, never taken from Telegram.** `document.file_name` and the declared MIME
type are attacker-controlled: a channel can attach `invoice.pdf.jpg` or claim `image/png` for
anything at all. Since the extension picked here ends up as a filename on disk, trusting the
declared value is how `../../etc/cron.d/x` becomes a path. Magic bytes are the only input.

`imghdr` would have done the sniffing, but it was removed in Python 3.13 and this runs on
3.14, so the signatures are inline. That is four lines of table rather than a dependency.
"""

import hashlib
from dataclasses import dataclass

#: Formats worth handing to OCR. WEBP is included because Telegram converts many stickers and
#: forwarded images to it, and gambling channels use sticker packs as promo material.
OCR_FORMATS = frozenset({"jpeg", "png", "webp", "bmp", "tiff", "gif"})

#: Everything the store will hold. Video is accepted so the crawl does not silently discard
#: evidence, but it is not queued for OCR — pulling frames is a separate job with a separate
#: cost, and nothing downstream is ready to consume it yet.
#:
#: HEIC is stored and not OCR'd for a different reason: iPhone screenshots forwarded into a
#: channel really do arrive in it, but Tesseract cannot read it without a conversion step. It
#: belongs here rather than in OCR_FORMATS until that step exists — recognised, kept, and
#: honestly reported as skipped rather than queued and silently failing on every desktop.
KNOWN_FORMATS = OCR_FORMATS | frozenset({"mp4", "webm", "pdf", "heic", "apk", "zip"})

#: Below this, an image carries no readable text — Telegram thumbnails, tracking pixels, and
#: the 1x1 spacers some channels pad posts with. Cheaper to reject here than to queue, ship
#: over the network and OCR into an empty string.
MIN_OCR_BYTES = 2 * 1024

#: Above this, something is wrong or it is a video mislabelled as an image. A promo creative
#: is tens of kilobytes; 25MB is generous and still bounds one message's cost.
MAX_BYTES = 25 * 1024 * 1024

#: APKs get their own, larger ceiling. Measured on the stored corpus: of the 14 distinct APKs
#: these channels have attached, **12 are over MAX_BYTES** — a betting app is 40-85MB, so the
#: image limit would have rejected almost every one and the feature would have looked built
#: while collecting nothing. 100MB covers 12 of the 14; the two above it are a 195MB and a
#: 353MB Chinese video app, which are not what this is for.
APK_MAX_BYTES = 100 * 1024 * 1024

#: Filename suffixes that make an attachment worth treating as an Android package for the
#: *cost* decision. Telegram declares APKs `application/octet-stream` — measured across the
#: whole corpus, **not one** carries `application/vnd.android.package-archive` — so the
#: declared MIME cannot identify them and the filename is the only signal available before
#: the bytes arrive. That is safe here and nowhere else: see `should_download`.
APK_EXTENSIONS = (".apk", ".apks", ".xapk", ".apkm")

#: What Telegram sends for an Android package when it says anything at all.
APK_MIMES = ("application/vnd.android.package-archive", "application/x-authorware-bin")

#: The entry every Android package contains. A `.apk` is an ordinary ZIP, so the magic bytes
#: alone cannot tell one from a rar-of-holiday-photos named `app.apk`.
_APK_MARKER = b"AndroidManifest.xml"

#: Two levels of 256-way fanout: 65,536 leaf directories, so a hundred thousand blobs average
#: under two files per directory. One flat directory would work on ext4 and make every `ls`,
#: backup and rsync miserable.
_FANOUT = 2
_FANOUT_WIDTH = 2

#: The one subdirectory that is not a hash shard. An Android package is live malware sitting
#: on the crawler box, and a betting APK interleaved with 616,000 promo images cannot be
#: excluded from an rsync, pointed at an antivirus policy, or mounted `noexec` without naming
#: every file individually. Under a bucket all three are one path.
#:
#: A prefix rather than a second store root: `storage_path` has one caller and `_resolve` one
#: reader, so the layout stays one decision in one place -- and `media/apk` can *become* a
#: separate mount later with no code change at all, which is the same argument the store makes
#: for the root itself becoming a NAS mount.
APK_BUCKET = "apk"

#: (offset, signature, format). Ordered: WEBP and several others share the RIFF prefix, so the
#: more specific test has to come first.
_SIGNATURES = (
    (0, b"\xff\xd8\xff", "jpeg"),
    (0, b"\x89PNG\r\n\x1a\n", "png"),
    (0, b"GIF87a", "gif"),
    (0, b"GIF89a", "gif"),
    (0, b"BM", "bmp"),
    (0, b"II*\x00", "tiff"),
    (0, b"MM\x00*", "tiff"),
    (0, b"%PDF-", "pdf"),
    (0, b"\x1a\x45\xdf\xa3", "webm"),
)

_MIME = {
    "jpeg": "image/jpeg", "png": "image/png", "gif": "image/gif", "webp": "image/webp",
    "bmp": "image/bmp", "tiff": "image/tiff", "mp4": "video/mp4", "webm": "video/webm",
    "pdf": "application/pdf", "heic": "image/heic",
    "apk": "application/vnd.android.package-archive", "zip": "application/zip",
}


@dataclass(frozen=True)
class MediaObject:
    """An identified blob, before anything has been written.

    Carries no bytes: the caller already has them, and threading megabytes through a value
    object invites it being kept alive in a list somewhere for the length of a crawl.
    """

    sha256: str
    size: int
    format: str = ""

    @property
    def mime(self):
        return _MIME.get(self.format, "application/octet-stream")

    @property
    def extension(self):
        """Filename suffix. Derived from the sniffed format, never from Telegram."""
        return f".{self.format}" if self.format else ".bin"

    @property
    def is_image(self):
        return self.format in OCR_FORMATS

    @property
    def is_apk(self):
        """An Android package, confirmed from the bytes rather than the filename.

        Kept distinct from `is_image` on purpose: an APK must never reach OCR (see
        `ocr_eligible`, which refuses everything that is not an image), and a caller asking
        "is this a creative" must not get True for an installer.
        """
        return self.format == "apk"

    @property
    def storage_path(self):
        """Relative path under the store root: `ab/cd/abcd….jpeg`, or `apk/ab/cd/…` for a
        package.

        The bucket is chosen from `is_apk`, which is the SNIFFED format -- so a betting app
        named `photo.jpg` is still bucketed as what it is. Deciding it from `file_name` would
        let an attachment pick which directory it lands in, which is the failure the whole
        sniffed-bytes rule exists to prevent.
        """
        parts = [self.sha256[i * _FANOUT_WIDTH:(i + 1) * _FANOUT_WIDTH]
                 for i in range(_FANOUT)]
        if self.is_apk:
            parts.insert(0, APK_BUCKET)
        return "/".join(parts + [self.sha256 + self.extension])

    def ocr_eligible(self, *, min_bytes=MIN_OCR_BYTES):
        """Whether this is worth an OCR desktop's time.

        Returns (bool, reason) rather than a bare bool so a skip can be recorded and counted.
        "We OCR'd nothing from this channel" and "this channel's images were all 400-byte
        thumbnails" are different findings.
        """
        if not self.format:
            return False, "unrecognised format"
        if not self.is_image:
            return False, f"{self.format} is not an image"
        if self.size < min_bytes:
            return False, f"too small ({self.size} bytes)"
        return True, ""


def sniff_format(data):
    """The format of `data` from its magic bytes, or "" if unrecognised.

    Deliberately narrow. An unrecognised blob is stored with no extension and never queued,
    which is the safe outcome — the alternative, guessing from a filename Telegram supplied,
    is how a crafted attachment picks its own path on disk.
    """
    if not data or len(data) < 12:
        return ""
    for offset, signature, name in _SIGNATURES:
        if data[offset:offset + len(signature)] == signature:
            return name
    # RIFF container: WEBP and WAV share the prefix, so the subtype decides.
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    # ISO-BMFF: the `ftyp` box sits at offset 4, and the brand distinguishes MP4 from HEIC.
    if data[4:8] == b"ftyp":
        brand = data[8:12]
        if brand in (b"heic", b"heix", b"hevc", b"mif1"):
            return "heic"
        return "mp4"
    # ZIP container. An Android package is an ordinary ZIP, so the magic bytes cannot tell one
    # from any other archive — the manifest entry is what distinguishes them. This is the
    # naming decision, so it is taken from the bytes and never from `file_name`: a channel can
    # attach anything at all called `app.apk`, and the sniffed format is what ends up as an
    # extension on disk.
    if data[:4] in (b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08"):
        return "apk" if _APK_MARKER in data else "zip"
    return ""


def identify(data):
    """A `MediaObject` for these bytes.

    The hash covers the bytes exactly as downloaded, so two channels posting a byte-identical
    image collide on purpose and a re-encode does not.
    """
    return MediaObject(sha256=hashlib.sha256(data or b"").hexdigest(),
                       size=len(data or b""),
                       format=sniff_format(data))


def looks_like_apk(file_name, mime):
    """Whether an attachment claims to be an Android package.

    **Declared metadata only** — this runs before any bytes exist. Telegram sends APKs as
    `application/octet-stream` (measured: not one of the APKs in the corpus carries the
    Android MIME type), so the filename is the only thing to go on, and the filename is
    written by the channel.

    That is acceptable precisely because the answer is only ever used to decide whether to
    *spend bandwidth*. A channel that names a JPEG `payout.apk` costs one download and is then
    sniffed correctly on arrival; it cannot make `sniff_format` agree, and so it cannot choose
    what the file is called on disk. Never use this to decide what something *is*.
    """
    name = (file_name or "").lower().strip()
    declared = (mime or "").lower().strip()
    return name.endswith(APK_EXTENSIONS) or declared in APK_MIMES


def should_download(kind, size, mime, *, file_name="", want_video=False, want_apk=False,
                    limit=MAX_BYTES, apk_limit=APK_MAX_BYTES):
    """Whether an attachment is worth the bandwidth. Returns (bool, reason).

    Decided from Telegram's *declared* metadata, because that is all there is before the
    bytes arrive. The distinction that makes this safe: declared metadata is fine for a **cost**
    decision and never used for a **naming** one. A channel claiming `image/png` for a 20MB
    video wastes a download here and still gets sniffed correctly on arrival, which is the
    right way round — the reverse, trusting the claim to pick a filename, is how a crafted
    attachment chooses its own path on disk.

    Video is excluded by default. Gambling channels post a lot of it, it is one to two orders
    of magnitude larger than a creative, and nothing downstream can read it — OCR over frames
    is a separate job. Turning it on is a config change, not a code change.

    APKs are excluded by default too, and for a different reason: downloading one is
    collecting a live malware sample, which is a decision an operator makes deliberately.
    They are checked **before** the general size limit because they have their own, larger
    one — 12 of the 14 APKs in this corpus exceed the image ceiling, so testing them against
    it first would reject nearly all of them regardless of `want_apk`.
    """
    if looks_like_apk(file_name, mime):
        if not want_apk:
            return False, "android package (downloading is off)"
        if too_large(size, limit=apk_limit):
            return False, f"declared size {size} exceeds apk limit {apk_limit}"
        return True, ""

    if too_large(size, limit=limit):
        return False, f"declared size {size} exceeds {limit}"

    if kind == "photo":
        # Telegram photos are always images; there is no MIME to consult.
        return True, ""

    declared = (mime or "").lower().strip()
    if declared.startswith("image/"):
        return True, ""
    if declared.startswith("video/"):
        return (True, "") if want_video else (False, f"video ({declared})")
    if not declared:
        return False, "no declared type"
    return False, f"not an image ({declared})"


def too_large(size, *, limit=MAX_BYTES):
    """Whether a declared size should stop us downloading at all.

    Checked before the download where Telegram tells us the size up front, so an oversized
    file costs nothing rather than costing the transfer and then being discarded.
    """
    return size is not None and size > limit


def is_safe_relative_path(path):
    """Whether a stored path is one we generated.

    Belt and braces for the blob-serving endpoint: whatever a desktop asks for gets checked
    against this before it is joined to the store root. A content hash is 64 hex characters
    and cannot contain a dot or a slash, so anything that does was not produced here.
    """
    if not path or not isinstance(path, str):
        return False
    if path.startswith("/") or "\\" in path or ".." in path:
        return False
    parts = path.split("/")
    # Exactly one bucket name is legal, and it is stripped before the shards are checked. The
    # alternative -- relaxing the segment count -- would accept any leading directory a caller
    # cared to invent, and this guard is the last thing between an OCR desktop's request and
    # the filesystem.
    if parts[:1] == [APK_BUCKET]:
        parts = parts[1:]
    if len(parts) != _FANOUT + 1:
        return False
    for part in parts[:_FANOUT]:
        if len(part) != _FANOUT_WIDTH or not _is_hex(part):
            return False
    name = parts[-1]
    stem, _, suffix = name.partition(".")
    return len(stem) == 64 and _is_hex(stem) and suffix.isalnum()


def _is_hex(text):
    return all(c in "0123456789abcdef" for c in text)
