"""Identifying and naming downloaded media.

Two things here are security-relevant rather than merely tidy, and both come from the same
fact: Telegram supplies the filename and the declared MIME type, and a channel we are crawling
is by definition hostile. So the format is sniffed from magic bytes, and the path a blob gets
is derived from a hash rather than from anything an operator chose.

The rest is about not wasting an OCR desktop's time on 400-byte thumbnails.
"""

import hashlib

import pytest

from crawler.domain.policy import media

JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 4000
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 4000
GIF = b"GIF89a" + b"\x00" * 4000
WEBP = b"RIFF" + b"\x00\x00\x00\x00" + b"WEBP" + b"\x00" * 4000
MP4 = b"\x00\x00\x00\x20" + b"ftyp" + b"isom" + b"\x00" * 4000
PDF = b"%PDF-1.7" + b"\x00" * 4000


# ============================================================================== sniffing
@pytest.mark.parametrize("data,expected", [
    (JPEG, "jpeg"), (PNG, "png"), (GIF, "gif"), (WEBP, "webp"),
    (MP4, "mp4"), (PDF, "pdf"),
    (b"BM" + b"\x00" * 4000, "bmp"),
    (b"II*\x00" + b"\x00" * 4000, "tiff"),
])
def test_formats_are_recognised_from_magic_bytes(data, expected):
    assert media.sniff_format(data) == expected


def test_webp_is_not_confused_with_another_riff_container():
    """WAV shares the RIFF prefix. Getting this wrong would store audio as an image and
    queue it for OCR."""
    wav = b"RIFF" + b"\x00\x00\x00\x00" + b"WAVE" + b"\x00" * 4000
    assert media.sniff_format(wav) == ""
    assert media.sniff_format(WEBP) == "webp"


def test_heic_is_told_apart_from_mp4_by_its_brand():
    """Both are ISO-BMFF with `ftyp` at offset 4; only the brand differs. iPhone screenshots
    forwarded into a channel arrive as HEIC."""
    heic = b"\x00\x00\x00\x20" + b"ftyp" + b"heic" + b"\x00" * 4000
    assert media.sniff_format(heic) == "heic"
    assert media.sniff_format(MP4) == "mp4"


@pytest.mark.parametrize("junk", [b"", None, b"short", b"not an image at all" * 10])
def test_unrecognised_data_returns_empty_rather_than_guessing(junk):
    assert media.sniff_format(junk) == ""


def test_an_unrecognised_blob_is_never_queued_for_ocr():
    """The safe outcome. Guessing from the filename Telegram supplied is how a crafted
    attachment picks its own path on disk."""
    obj = media.identify(b"not an image at all" * 10)
    assert obj.format == ""
    assert obj.extension == ".bin"
    eligible, reason = obj.ocr_eligible()
    assert not eligible and "unrecognised" in reason


# =========================================================================== identifying
def test_identify_hashes_the_bytes_exactly_as_downloaded():
    obj = media.identify(JPEG)
    assert obj.sha256 == hashlib.sha256(JPEG).hexdigest()
    assert obj.size == len(JPEG)


def test_identical_bytes_from_different_channels_collide_on_purpose():
    """The saving that makes this worth doing: one operator's creative reposted across forty
    channels is stored once and OCR'd once."""
    assert media.identify(JPEG).sha256 == media.identify(bytes(JPEG)).sha256


def test_a_re_encode_does_not_collide():
    assert media.identify(JPEG).sha256 != media.identify(JPEG + b"x").sha256


def test_the_extension_comes_from_the_content_not_from_a_filename():
    """A channel can attach `invoice.pdf.jpg`, or claim image/png for anything. The declared
    values never reach the path."""
    assert media.identify(PNG).extension == ".png"
    assert media.identify(MP4).extension == ".mp4"


def test_mime_is_derived_from_the_sniffed_format():
    assert media.identify(JPEG).mime == "image/jpeg"
    assert media.identify(b"junk" * 100).mime == "application/octet-stream"


# ================================================================================= paths
def test_the_storage_path_fans_out_two_levels():
    obj = media.identify(JPEG)
    path = obj.storage_path
    assert path == f"{obj.sha256[:2]}/{obj.sha256[2:4]}/{obj.sha256}.jpeg"


def test_the_path_is_entirely_derived_from_the_hash():
    """Nothing an operator supplies reaches it, so there is no traversal to construct."""
    path = media.identify(JPEG).storage_path
    assert ".." not in path
    assert not path.startswith("/")


def test_generated_paths_pass_the_safety_check():
    for data in (JPEG, PNG, WEBP, MP4, PDF):
        assert media.is_safe_relative_path(media.identify(data).storage_path)


def test_an_apk_is_stored_under_its_own_bucket():
    """Live malware does not sit interleaved with 616,000 promo images. Under one bucket it
    can be excluded from a backup, scanned, or mounted noexec as a single path."""
    obj = media.identify(_zip_bytes(b"AndroidManifest.xml"))
    assert obj.storage_path == f"apk/{obj.sha256[:2]}/{obj.sha256[2:4]}/{obj.sha256}.apk"
    assert media.is_safe_relative_path(obj.storage_path)


def test_the_bucket_is_chosen_from_the_bytes_not_the_name():
    """The whole sniffed-bytes rule, applied to the directory as well as the extension. A
    package that could name its own bucket would be choosing where on disk it lands."""
    assert media.identify(JPEG).storage_path.split("/")[0] != media.APK_BUCKET


@pytest.mark.parametrize("hostile", [
    "../../etc/passwd",
    "/etc/passwd",
    "ab/cd/../../../etc/passwd",
    "ab\\cd\\file.jpeg",
    "ab/cd/nothex.jpeg",
    "zz/cd/" + "a" * 64 + ".jpeg",            # non-hex fanout
    "ab/cd/" + "a" * 63 + ".jpeg",            # short hash
    "ab/" + "a" * 64 + ".jpeg",               # wrong depth
    "evil/ab/cd/" + "a" * 64 + ".apk",        # a bucket we do not have
    "apk/apk/ab/cd/" + "a" * 64 + ".apk",     # the bucket is stripped once, not repeatedly
    "apk/zz/cd/" + "a" * 64 + ".apk",         # bucketed, but the fanout is still checked
    "apk/" + "a" * 64 + ".apk",               # bucketed, wrong depth
    "", None, 42,
])
def test_paths_we_did_not_generate_are_refused(hostile):
    """Belt and braces for the blob endpoint: a desktop asks for a path, and only paths of
    the shape this module produces get joined to the store root."""
    assert media.is_safe_relative_path(hostile) is False


# ============================================================================ eligibility
def test_a_normal_image_is_worth_ocr():
    eligible, reason = media.identify(JPEG).ocr_eligible()
    assert eligible and reason == ""


def test_a_thumbnail_sized_image_is_skipped_with_a_reason():
    """Telegram thumbnails and 1x1 spacers carry no readable text; cheaper to reject here
    than to queue, ship over the network and OCR into an empty string."""
    tiny = b"\xff\xd8\xff\xe0" + b"\x00" * 100
    eligible, reason = media.identify(tiny).ocr_eligible()
    assert not eligible and "too small" in reason


def test_video_is_stored_but_not_queued():
    """Accepted so the crawl does not silently discard evidence; not OCR'd, because pulling
    frames is a separate job with a separate cost."""
    obj = media.identify(MP4)
    assert obj.format == "mp4"
    assert not obj.is_image
    eligible, reason = obj.ocr_eligible()
    assert not eligible and "not an image" in reason


def test_the_skip_reason_is_specific_enough_to_count():
    """"We OCR'd nothing from this channel" and "its images were all thumbnails" are
    different findings."""
    reasons = {media.identify(d).ocr_eligible()[1] for d in
               (MP4, b"\xff\xd8\xff\xe0" + b"\x00" * 50, b"junk" * 100)}
    assert len(reasons) == 3


def test_webp_counts_as_an_image_because_telegram_converts_stickers_to_it():
    """Gambling channels use sticker packs as promo material."""
    assert media.identify(WEBP).is_image
    assert media.identify(WEBP).ocr_eligible()[0]


# ================================================================================= limits
def test_an_oversized_declared_size_is_rejected_before_downloading():
    assert media.too_large(media.MAX_BYTES + 1)
    assert not media.too_large(media.MAX_BYTES)
    assert not media.too_large(None), "unknown size must not block the download"


def test_the_ocr_floor_is_below_the_ceiling():
    """A floor above the ceiling would reject everything while reading as a sensible pair —
    the same class of mistake as INVITE_CHECKS_PER_HOUR exceeding RESOLVES_PER_HOUR."""
    assert media.MIN_OCR_BYTES < media.MAX_BYTES


def test_every_ocr_format_is_a_known_format():
    assert media.OCR_FORMATS <= media.KNOWN_FORMATS


# ============================================================ android packages
def _zip_bytes(*names):
    """A minimal ZIP-looking blob containing the given entry names."""
    body = b"".join(b"PK\x03\x04" + b"\x00" * 22 + n for n in names)
    return b"PK\x03\x04" + b"\x00" * 22 + body


def test_an_apk_is_told_apart_from_an_ordinary_zip_by_its_manifest():
    """A `.apk` IS a zip, so the magic bytes alone cannot distinguish one. Without the
    manifest check a rar of holiday photos named `app.apk` would be indexed as an installer."""
    assert media.sniff_format(_zip_bytes(b"AndroidManifest.xml", b"classes.dex")) == "apk"
    assert media.sniff_format(_zip_bytes(b"holiday/IMG_001.JPG")) == "zip"


def test_the_apk_format_is_taken_from_bytes_not_from_the_filename():
    """The naming decision. A channel controls `file_name` and must not be able to make a
    JPEG land on disk as an installer, nor an APK hide as an image."""
    jpeg = b"\xff\xd8\xff" + b"\x00" * 32
    assert media.identify(jpeg).format == "jpeg"
    assert media.identify(jpeg).is_apk is False
    apk = media.identify(_zip_bytes(b"AndroidManifest.xml"))
    assert apk.is_apk and apk.extension == ".apk"


def test_an_apk_is_never_offered_to_ocr():
    """These are live malware samples. `ocr_eligible` refusing everything non-image is the
    only thing standing between the store and an OCR desktop being handed one."""
    apk = media.identify(_zip_bytes(b"AndroidManifest.xml") + b"\x00" * 5000)
    eligible, reason = apk.ocr_eligible()
    assert not eligible
    assert "apk" in reason


# --- the download decision -----------------------------------------------------------
APK_MIME = "application/octet-stream"   # what Telegram actually sends. Measured: always.


def test_apks_are_not_downloaded_unless_asked_for():
    ok, why = media.should_download("document", 50_000_000, APK_MIME,
                                    file_name="yesspin_Telegram.apk")
    assert not ok and "downloading is off" in why


def test_an_apk_is_recognised_from_its_filename_because_the_mime_never_says():
    """Not one APK in the corpus carries `application/vnd.android.package-archive`; all 17
    are `application/octet-stream`. Matching on the correct MIME would find nothing."""
    ok, _ = media.should_download("document", 50_000_000, APK_MIME,
                                  file_name="yesspin_Telegram.apk", want_apk=True)
    assert ok
    assert media.looks_like_apk("com.diwaslotwhl.app (1).apk", APK_MIME)
    assert media.looks_like_apk("anything", "application/vnd.android.package-archive")
    assert not media.looks_like_apk("promo.jpg", "image/jpeg")


def test_an_apk_is_measured_against_its_own_larger_ceiling():
    """12 of the 14 distinct APKs in the corpus exceed the image limit. Testing them against
    it would reject nearly all of them and the feature would look built while collecting
    nothing."""
    size = 60 * 1024 * 1024                      # a real betting app, over MAX_BYTES
    assert size > media.MAX_BYTES
    ok, _ = media.should_download("document", size, APK_MIME,
                                  file_name="bossrummy_9HFW26PV6KQ.apk", want_apk=True)
    assert ok

    huge = 353_607_482                           # the Douyin APK actually seen
    ok, why = media.should_download("document", huge, APK_MIME,
                                    file_name="douyin.apk", want_apk=True)
    assert not ok and "apk limit" in why


def test_turning_apks_on_does_not_turn_video_on():
    ok, why = media.should_download("document", 5_000_000, "video/mp4",
                                    file_name="clip.mp4", want_apk=True)
    assert not ok and "video" in why


def test_images_are_unaffected_by_the_apk_path():
    ok, _ = media.should_download("photo", 120_000, "", file_name="")
    assert ok
    ok, _ = media.should_download("document", 120_000, "image/jpeg", file_name="promo.jpg")
    assert ok
