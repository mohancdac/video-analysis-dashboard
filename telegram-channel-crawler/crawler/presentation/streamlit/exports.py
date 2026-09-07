"""The channel CSV, re-exported from its home in the application layer.

Moved to `crawler/application/exports.py` when the HTTP API began serving the same file: two
copies of a 14-column header is how an export analysts diff against each other quietly stops
lining up, and a copy behind the API would be that failure with a transport in between.

Kept as a module so the views' `exports.channels_csv(...)` call sites read as they did.
"""

from crawler.application.exports import CHANNEL_COLUMNS, channel_row, channels_csv

__all__ = ["CHANNEL_COLUMNS", "channel_row", "channels_csv"]
