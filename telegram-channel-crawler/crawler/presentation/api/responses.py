"""How a response says what it is a slice of, and how a timestamp is rendered.

Everything that can be large is paged: 366,533 URLs and 1,275,737 messages are not a response
body, and a caller shown twenty of six hundred has to be told which it is.
"""


def iso(value):
    return value.isoformat() if hasattr(value, "isoformat") else value


#: Page size ceiling. A caller wanting everything pages for it; nothing here will hand over
#: a third of a million rows because a query string asked.
MAX_PAGE = 500


def page(rows, total, limit, offset):
    """A slice plus what it is a slice of. `has_more` so a caller need not do the arithmetic."""
    return {"total": total, "limit": limit, "offset": offset,
            "has_more": offset + len(rows) < total, "items": rows}


