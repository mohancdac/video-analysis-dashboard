"""The JSON form of a search result, defined once for both sides of the wire.

`api/app.py` writes it and `client/http.py` reads it. Two copies would drift, and the drift
would be invisible: the page would simply start rendering slightly different evidence.
"""

from datetime import datetime, timezone

from crawler.application.universal_search import Section, UniversalSearch
from crawler.domain.policy import bans, selectors
from crawler.domain.policy import risk as risk_policy


def iso(v):
    return v.isoformat() if hasattr(v, "isoformat") else v


def plain(value):
    """A JSON-safe copy. Dates become strings; tuples become lists."""
    if isinstance(value, dict):
        return {str(k): plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [plain(v) for v in value]
    return iso(value)


def channel_to_json(row, *, now=None):
    """One channel as both backends present it.

    `risk.applied` resolves the analyst override onto the classifier's value and attaches
    `risk_source` / `risk_set_by`. Provenance travels with the value, always — a bare number
    handed on is the failure CLAUDE.md spends a page on.

    Status is both halves or neither: `unchecked` means nobody has looked, not that the
    channel is fine, and `checked_by` names who established it.
    """
    resolved = risk_policy.applied(dict(row))
    status = bans.status(resolved, now=now or datetime.now(timezone.utc))
    return {
        "channel_id": resolved.get("channel_id"),
        "username": resolved.get("username"),
        "title": resolved.get("title"),
        "member_count": resolved.get("member_count"),
        "risk_score": resolved.get("risk_score"),
        "classifier_result": resolved.get("classifier_result"),
        "risk_source": resolved.get("risk_source"),
        "risk_set_by": resolved.get("risk_set_by"),
        "status": {
            "state": status.state,
            "label": status.label,
            "checked_at": iso(status.checked_at),
            "checked_by": resolved.get("status_checked_by"),
            "stale": status.is_stale,
            "ban": ({"category": status.ban.category,
                     "jurisdiction": status.ban.jurisdiction,
                     "label": status.ban.label} if status.ban else None),
        },
        # The same three, flat, under the names the CSV export uses. `search_to_json` serves
        # raw rows carrying exactly these, and there `status` is the *crawl* status -- so one
        # key meant two different things depending on which endpoint answered, and a client
        # reading `status.state` got the string "DONE". Flat is the shape both now share.
        "status_state": status.state,
        "status_checked_at": iso(status.checked_at),
        "status_checked_by": resolved.get("status_checked_by"),
        "tme_link": resolved.get("tme_link"),
        "last_crawled": iso(resolved.get("last_crawled")),
    }


def channel_detail_to_json(row, *, now=None):
    """`channel_to_json` plus the things only a single-channel read carries.

    `classifier_reasons` is why the score is what it is, and a case file that shows a number
    without it asks the reader to take the machine's word for it. `crawl_status` is the crawl's
    own state (DONE, RESTRICTED, ...) and is named apart from `status`, which on every channel
    row here is the liveness object -- one key meaning two things is what broke the Dashboard.
    """
    out = channel_to_json(row, now=now)
    out.update(aliases=list(row.get("aliases", ())), admins=plain(row.get("admins", ())),
               bots=plain(row.get("bots", ())), description=row.get("description"),
               classifier_reasons=plain(row.get("classifier_reasons") or ()),
               classifier_score=row.get("risk_score"),
               classifier_classification=row.get("classifier_result"),
               language=row.get("language"),
               crawl_status=row.get("status"),
               targets_india=bool(row.get("targets_india")),
               india_signals=list(row.get("india_signals") or ()),
               first_seen=iso(row.get("first_seen")),
               restricted=bool(row.get("restricted")),
               restriction_reason=row.get("restriction_reason"))
    return out


def search_to_json(result):
    """A `UniversalSearch` as JSON. Every field travels — an omitted one is a lost finding."""
    return {
        "raw": result.raw,
        "sections": [{"kind": s.kind, "rows": plain(s.rows), "total": s.total,
                      "corpus": s.corpus, "searched": s.searched, "note": s.note}
                     for s in result.sections],
        "readings": [{"kind": g.kind, "value": g.value, "why": g.why}
                     for g in result.readings],
        "matches": plain(result.matches),
        "channels": plain(result.channels),
        "shared": plain(result.shared),
        "statuses": plain(result.statuses),
        "suggestions": plain(result.suggestions),
        "notes": list(result.notes),
        "searched": result.searched,
        "sweep_total": result.sweep_total,
        "message_total": result.message_total,
        "searched_message_text": result.searched_message_text,
    }


def search_from_json(body):
    """The inverse. Returns a `UniversalSearch` a view cannot tell from a local one.

    Dates arrive as strings and stay strings: the page formats them, and re-parsing here
    would be a second date policy that could disagree with the local path's.
    """
    return UniversalSearch(
        raw=body.get("raw", ""),
        sections=tuple(Section(kind=s["kind"], rows=tuple(s.get("rows", ())),
                               total=s.get("total", 0), corpus=s.get("corpus", 0),
                               searched=s.get("searched", True), note=s.get("note", ""))
                       for s in body.get("sections", ())),
        readings=tuple(selectors.Guess(r["kind"], r["value"], r.get("why", ""))
                       for r in body.get("readings", ())),
        matches=tuple(body.get("matches", ())),
        channels=tuple(body.get("channels", ())),
        shared=tuple(body.get("shared", ())),
        statuses=dict(body.get("statuses", {})),
        suggestions=tuple(body.get("suggestions", ())),
        notes=tuple(body.get("notes", ())),
        searched=body.get("searched", 0),
        sweep_total=body.get("sweep_total", 0),
        message_total=body.get("message_total", 0),
        searched_message_text=body.get("searched_message_text", False),
    )
