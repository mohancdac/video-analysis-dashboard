"""The channel CSV, in one place.

Extracted when the Reverse Lookup page needed the same columns the Dashboard exports. Two
copies of a 14-column header list is how an export that analysts diff against each other
quietly stops lining up — a column added on one page and not the other produces two files
that look comparable and are not.

So `CHANNEL_COLUMNS` is the single definition, and both pages build rows through
`channel_row`. A page with extra columns of its own appends them *after* these, never
between: a reader (or a spreadsheet) can then treat the first 14 fields of any channel
export from this app as the same thing.

It decides how a channel is written down for someone outside the system. It lives in the
application layer rather than under `presentation/streamlit/` because the HTTP API serves the
same file, and a second copy behind the API would be the exact failure described above with an
extra transport in between. It does no I/O -- the rows it consumes are plain dicts from
whichever query produced them.
"""

import csv
import io
from datetime import datetime, timezone

from crawler.domain.policy import bans
from crawler.application import channel_case

#: The channel export, in order. Adding a column here changes every page that exports
#: channels, which is the point.
CHANNEL_COLUMNS = [
    "channel_id",
    "username",
    "tme_link",
    "title",
    "member_count",
    "risk_score",
    "classifier_result",
    "classifier_reasons",
    "linked_domains",
    "evidence_message_count",
    "status",
    "niche_match",
    "language",
    "description",
    # Appended, deliberately, at the end. `risk_score` and `classifier_result` above are the
    # *effective* verdict — an analyst's override where one exists, the classifier's otherwise
    # — so without these two the file would present a human judgement as a measurement, which
    # is the one thing `domain/policy/risk.py` exists to prevent. Blank means the classifier.
    # Last rather than beside them because every earlier column keeps its position, so a diff
    # against a file exported before this change still lines up column for column.
    "risk_source",
    "risk_set_by",
    # Liveness. Appended after the provenance pair for the same reason that pair was appended
    # after the original fourteen: every earlier column keeps its index.
    #
    # These two are the reason the file is worth handing on at all. The request behind this
    # system is to keep the channels that have **not** been taken down reverse-searchable, and
    # a list that presents a dead channel and a live one identically cannot serve it. Blank
    # means nobody has checked -- which is most of them, and saying so is the point.
    "status_state",
    "status_checked_at",
]


def _liveness(channel):
    """The channel's liveness state, or "" when nothing has been established.

    Blank rather than "unchecked" for the unchecked majority: a column repeating one word on
    5,000 of 5,700 rows hides the few hundred that carry a finding. A blank cell and the
    header together already say nobody looked.
    """
    state = bans.status(channel, now=datetime.now(timezone.utc))
    return state.state if state.is_known else ""


def _stamp(when):
    """An ISO date for a timestamp, or "" — `bans.status` may hand back either a datetime or
    the ISO string the intel index stored."""
    if not when:
        return ""
    return when.isoformat(timespec="seconds") if hasattr(when, "isoformat") else str(when)


def _joined(values, separator=", "):
    """A list column as one cell, blank-free and order-preserving."""
    return separator.join(str(v) for v in (values or ()) if v not in (None, ""))


def channel_row(channel, extra=None):
    """One channel as an ordered dict of CSV cells.

    **`.get(key, default)`, never `or default`.** The distinction decides what an unknown
    member count looks like in an evidence file: a channel whose `member_count` is NULL
    (never resolved, or a private channel that hides it) comes out as an empty cell, not as
    `0`. Writing `0` would assert "this channel has no members", which is a different claim
    from "we do not know", and it is the exported file that gets handed on. It also keeps
    this byte-identical to the Dashboard export it was lifted from — see
    `tests/test_channel_export.py`, which pins that against the live database.

    Tolerant of missing keys, because the Dashboard assembles channel dicts by hand from
    `load_graph_data` while the Reverse Lookup gets them from one SQL projection.

    `extra` is appended after the shared columns — see the module docstring.
    """
    row = {
        "channel_id": channel.get("channel_id", ""),
        "username": channel.get("username", ""),
        "tme_link": channel.get("tme_link", ""),
        "title": channel.get("title", ""),
        "member_count": channel.get("member_count", 0),
        "risk_score": channel.get("risk_score", 0),
        "classifier_result": channel.get("classifier_result", ""),
        "classifier_reasons": " | ".join(
            channel_case.reason_text(r) for r in (channel.get("classifier_reasons") or [])),
        # `_joined` rather than a bare join: the Reverse Lookup's SQL returns NULL for a
        # channel with no domains at all, and `", ".join(None)` raises.
        "linked_domains": _joined(channel.get("linked_domains")),
        # Named `evidence_message_count` in the file but `evidence_count` in every query.
        # Both spellings are read rather than renaming a column analysts already have
        # scripts against.
        "evidence_message_count": channel.get("evidence_message_count",
                                              channel.get("evidence_count", 0)),
        "status": channel.get("status", ""),
        "niche_match": channel.get("niche_match", 0),
        "language": channel.get("language", ""),
        "description": channel.get("description", ""),
        # `""`, not `"classifier"`, for the ordinary case: 2,982 of 2,997 rows would otherwise
        # carry a word that says nothing, and a blank cell reads correctly as "nobody
        # overruled this". The 15 that do carry a value are the ones worth noticing.
        "risk_source": channel.get("risk_source") if channel.get("risk_source") == "analyst"
                       else "",
        "risk_set_by": channel.get("risk_set_by", ""),
        # From `bans.status`, not from the raw column: it returns "unchecked" rather than
        # "live" when nothing has verified the channel, and an evidence file must not assert
        # that a channel is up because nothing said otherwise.
        "status_state": _liveness(channel),
        "status_checked_at": _stamp(channel.get("status_checked_at")),
    }
    if extra:
        row.update(extra)
    return row


def channels_csv(channels, extra_columns=None, extra_for=None):
    """A CSV of `channels` using the shared columns, plus any page-specific ones.

    `extra_for(channel)` returns the extra cells for one channel; `extra_columns` names them
    and fixes their order. Both or neither.
    """
    fieldnames = CHANNEL_COLUMNS + list(extra_columns or [])
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=fieldnames, extrasaction="ignore")
    writer.writeheader()
    for channel in channels or ():
        extra = extra_for(channel) if extra_for is not None else None
        writer.writerow(channel_row(channel, extra))
    return buffer.getvalue()
