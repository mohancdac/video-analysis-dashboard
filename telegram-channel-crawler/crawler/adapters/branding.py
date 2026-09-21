"""The letterhead: the two logos that sit in every report's running header.

An adapter because it reads files. `application/channel_report_use_case` composes the header
markup and may not open one -- the logos reach it through `meta`, the same way every other
piece of ambient fact does.

They are inlined as `data:` URIs rather than referenced by path, because the renderer prints
a local file with no network access: an `<img src="assets/…">` would silently not appear and
the report would come out unbranded without anything failing. See `adapters/reporting.py`.
"""

import base64
import functools
import os

#: Repository root, three levels up from this file.
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ASSETS = os.path.join(ROOT, "assets")

#: Logo name -> file. Both were taken from the reference report CDAC issues today, so the
#: generated document carries the same marks as the one it is modelled on.
LOGOS = {"cdac": "cdac-logo.png", "meity": "meity-logo.png"}


class BrandingUnavailable(RuntimeError):
    """An asset is missing. Raised rather than returning a blank, because a report that
    quietly loses its letterhead is one nobody notices until it has been sent."""


@functools.lru_cache(maxsize=1)
def logos():
    """`{"cdac": "data:image/png;base64,…", "meity": …}`.

    Cached for the life of the process: the files never change while it runs, and this is on
    the path of every report.
    """
    out = {}
    for name, filename in LOGOS.items():
        path = os.path.join(ASSETS, filename)
        try:
            with open(path, "rb") as handle:
                payload = handle.read()
        except OSError as exc:
            raise BrandingUnavailable(f"{path} could not be read: {exc}") from exc
        if not payload:
            raise BrandingUnavailable(f"{path} is empty")
        out[name] = "data:image/png;base64," + base64.b64encode(payload).decode("ascii")
    return out


__all__ = ["ASSETS", "LOGOS", "BrandingUnavailable", "logos"]
