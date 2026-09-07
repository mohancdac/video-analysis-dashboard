"""The finished-report controls, shared by every page that produces one.

Both the Investigation page and Reverse Lookup build the same two documents from the same
renderers, so they get the same controls rather than two implementations that drift in wording
and behaviour.

Two things here are less obvious than they look and are why this is not three lines inline:

* **A blob URL, not a `data:` URI.** Chrome refuses top-level navigation to `data:`, so
  "open in a new tab" would open a blank tab with nothing said about why. The bytes cross as
  base64 inside the component and become a Blob in the browser.
* **`window.open` from a real click.** Without a user gesture every popup blocker stops it
  silently. A plain download link sits beside it regardless, because a blocker that ignores
  the gesture is not something this page can detect or argue with.

A `.docx` gets a plain download instead: no browser renders one, so offering to open it would
be a download with extra steps.
"""

import base64
import html
import io

import streamlit as st
import streamlit.components.v1 as components



OPENER = """
<style>
  .rpt {{ font-family: "Source Sans Pro", system-ui, sans-serif; display: flex; gap: 8px;
         align-items: center; }}
  .rpt a, .rpt button {{ font: inherit; font-size: 14px; padding: 8px 14px; border-radius: 8px;
      /* Visible on dark and light backgrounds */
      background: rgba(255,255,255,0.06); color: #fff; border: 1px solid rgba(255,255,255,0.18);
      cursor: pointer; text-decoration: none; }}
  .rpt button {{ flex: 1; color: #111; background: #fff; border-color: rgba(0,0,0,0.08); }}
  /* Hover keeps accent but remains visible on dark backgrounds */
  .rpt button:hover, .rpt a:hover {{ border-color: #ff4b4b; color: #ff4b4b; background: rgba(255,255,255,0.08); }}
  .rpt .nm {{ font-size: 11px; opacity: .6; }}
</style>
<div class="rpt">
  <button id="open">Open report in a new tab</button>
  <a id="dl" download="{name}">⬇ Save</a>
</div>
<div class="rpt nm">{name} · {size}</div>
<script>
  const bytes = Uint8Array.from(atob("{payload}"), c => c.charCodeAt(0));
  const url = URL.createObjectURL(new Blob([bytes], {{type: "application/pdf"}}));
  document.getElementById("dl").href = url;
  document.getElementById("open").addEventListener("click", () => window.open(url, "_blank"));
</script>
"""
def render_opener(pdf, name):
    """Show the finished report: open it in a tab, or save it."""
    payload = base64.b64encode(pdf).decode("ascii")
    components.html(
        OPENER.format(payload=payload, name=html.escape(name),
                              size=_size(len(pdf))),
        height=78)


def render_download(data, name, mime, *, key, caption=""):
    """The Word half: a plain download, with the size stated."""
    st.download_button(f"⬇ Save {name}", data, file_name=name, mime=mime,
                       use_container_width=True, key=key)
    st.caption(caption or f"{_size(len(data))}")


#: Contact-sheet thumbnails. 240px JPEG rather than the page's 360px PNG, and that is the
#: difference between a usable document and an unusable one: measured over the stored blobs, a
#: 360px PNG is 127KB of base64 against 11KB for this — sixteen times the size for a picture
#: nobody reads text off. See `investigation.report_images`, which uses the same figures.
THUMB_BOX = 240
THUMB_QUALITY = 75


def thumbnail_uris(sha256s, *, box=THUMB_BOX, quality=THUMB_QUALITY):
    """`{sha256: data URI}` for stored blobs, skipping any that cannot be read.

    Keyed by hash rather than returned in order, so a caller can look up the ones it got and
    render the rest without a picture — one unreadable blob must never cost the whole report.

    **`data:` URIs, not paths.** Both renderers work from a self-contained document: Chrome
    prints a local file with no network access, and a Word file has to survive being emailed.
    Anything referenced by URL would silently not appear.
    """
    import base64

    from PIL import Image

    import config
    from crawler.adapters.storage.filesystem import FilesystemMediaStore

    store = FilesystemMediaStore(config.MEDIA_ROOT)
    out = {}
    for sha256 in sha256s or ():
        data = store.get(sha256)
        if not data:
            continue
        try:
            image = Image.open(io.BytesIO(data))
            image.thumbnail((box, box))
            if image.mode not in ("RGB", "L"):
                image = image.convert("RGB")
            buffer = io.BytesIO()
            image.save(buffer, format="JPEG", quality=quality, optimize=True)
        except Exception:  # noqa: BLE001 - a corrupt or exotic blob is not worth a lost report
            continue
        encoded = base64.b64encode(buffer.getvalue()).decode("ascii")
        out[sha256] = f"data:image/jpeg;base64,{encoded}"
    return out


def _size(count):
    """Bytes as something a person reads. Local rather than imported: a presentation helper
    reaching into the legacy flat modules for one line of formatting is not worth the edge."""
    step = 1024.0
    for unit in ("B", "KB", "MB", "GB"):
        if count < step or unit == "GB":
            return f"{count:.0f} {unit}" if unit == "B" else f"{count:.1f} {unit}"
        count /= step
    return f"{count:.1f} GB"


__all__ = ["OPENER", "THUMB_BOX", "THUMB_QUALITY", "render_download",
           "render_opener", "thumbnail_uris"]
