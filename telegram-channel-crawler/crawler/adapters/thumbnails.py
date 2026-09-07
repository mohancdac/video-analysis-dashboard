"""Contact-sheet thumbnails for a report, read from the blob store and inlined as data URIs.

An adapter because it opens stored blobs and decodes images. Shared by the console and the
HTTP API so the same channel yields the same contact sheet in both.
"""

import base64
import io


#: JPEG at 240px rather than the page's 360px PNG, and that is the difference between a usable
#: document and an unusable one: measured over the stored blobs, a 360px PNG is 127KB of base64
#: against 11KB for this -- sixteen times the size for a picture nobody reads text off. Two
#: hundred of these is about 2MB of PDF; the same count as PNG would be 25MB.
BOX = 240
QUALITY = 75


def scaled(data, box=BOX, quality=QUALITY):
    """`data` re-encoded as a JPEG no larger than `box` on its longest side, or None.

    None for anything Pillow cannot open, which the caller serves as the original rather than
    failing: a blob that will not decode is still evidence, and the point of this is bandwidth.
    """
    from PIL import Image

    try:
        image = Image.open(io.BytesIO(data))
        image.thumbnail((box, box))
        if image.mode not in ("RGB", "L"):
            image = image.convert("RGB")
        buf = io.BytesIO()
        image.save(buf, format="JPEG", quality=quality, optimize=True)
        return buf.getvalue()
    except Exception:  # noqa: BLE001 - an unreadable blob is served whole, not lost
        return None


def contact_sheet(rows, store, limit):
    """`[{sha256, thumbnail, ...}]` for the report's image section.

    Embedded as `data:` URIs because the renderer prints a local file with no network, so
    anything referenced by URL would silently not appear.

    One unreadable blob is skipped rather than raising: a corrupt image must not cost the whole
    report, and the section already states how many were omitted.
    """
    from PIL import Image

    out = []
    for row in list(rows)[:limit]:
        data = store.get(row["sha256"])
        if not data:
            continue
        try:
            image = Image.open(io.BytesIO(data))
            image.thumbnail((BOX, BOX))
            if image.mode not in ("RGB", "L"):
                image = image.convert("RGB")
            buf = io.BytesIO()
            image.save(buf, format="JPEG", quality=QUALITY, optimize=True)
        except Exception:  # noqa: BLE001 - one unreadable blob must not lose the report
            continue
        out.append({
            "sha256": row["sha256"],
            "thumbnail": "data:image/jpeg;base64,"
                         + base64.b64encode(buf.getvalue()).decode("ascii"),
            "posted_times": row.get("posted_times"),
            "also_channels": row.get("also_channels"),
            "ocr_text": row.get("ocr_text"),
        })
    return out
