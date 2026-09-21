"""The investigation case file: every fact held on one channel, as one plain dict.

Assembly only -- it takes already-loaded rows and returns a dict, so it does no I/O and both
presentations can build the same case. It used to live inside the Investigation view, which
meant the report could only be produced by one screen.
"""

from datetime import datetime, timezone

from crawler.domain.extraction import extractors
from crawler.domain.policy import risk as risk_policy


INSTALLER_EXT = (".apk", ".exe", ".msi", ".bat", ".scr", ".jar", ".ipa", ".dmg", ".sh")
DOCUMENT_EXT = (".pdf", ".doc", ".docx", ".xls", ".xlsx", ".csv", ".txt", ".ppt", ".pptx",
                ".zip", ".rar", ".7z")


def file_flag(file_name, mime):
    """A short warning label for notable attachment types, or ""."""
    name = (file_name or "").lower()
    mime = (mime or "").lower()
    if name.endswith(INSTALLER_EXT) or "android.package" in mime or "msdownload" in mime:
        return "⚠️ installer / executable"
    if name.endswith(DOCUMENT_EXT) or mime.startswith(("application/pdf", "application/vnd")):
        return "📄 document"
    return ""


# Telegram ships photos, videos, voice notes, GIFs, stickers and real file attachments all as
# one "document" type; only the attribute list tells them apart. An investigator asking "were
# documents attached" means the last of those -- a file someone could download and run.
def classify_media(row):
    """(kind, file_name, detail) for one stored media payload."""
    mtype = row.get("media_type") or ""
    if mtype == "MessageMediaPhoto":
        return "photo", None, "Image"
    if mtype == "MessageMediaWebPage":
        return "webpage", None, row.get("webpage_url") or "Link preview"
    if mtype == "MessageMediaPoll":
        return "poll", None, "Poll"
    if mtype == "MessageMediaContact":
        return "contact", None, "Shared contact card"
    if mtype in ("MessageMediaGeo", "MessageMediaGeoLive", "MessageMediaVenue"):
        return "geo", None, "Location"
    if mtype == "MessageMediaStory":
        return "story", None, "Forwarded story"
    if mtype in ("MessageMediaGiveaway", "MessageMediaGiveawayResults"):
        return "giveaway", None, "Giveaway"
    if mtype == "MessageMediaPaidMedia":
        return "paid", None, "Paid media"
    if mtype != "MessageMediaDocument":
        return "other", None, mtype.replace("MessageMedia", "") or "Unknown"

    attrs = row.get("attrs") or []
    kinds = {a.get("_") for a in attrs if isinstance(a, dict)}
    file_name = next((a.get("file_name") for a in attrs
                      if isinstance(a, dict) and a.get("_") == "DocumentAttributeFilename"), None)
    mime = row.get("mime_type") or ""
    if "DocumentAttributeSticker" in kinds or "DocumentAttributeCustomEmoji" in kinds:
        return "sticker", file_name, "Sticker / emoji"
    if "DocumentAttributeAnimated" in kinds:
        return "gif", file_name, "Animation (GIF)"
    if any(isinstance(a, dict) and a.get("_") == "DocumentAttributeAudio" and a.get("voice")
           for a in attrs):
        return "voice", file_name, "Voice note"
    if "DocumentAttributeAudio" in kinds:
        return "audio", file_name, mime or "Audio"
    if "DocumentAttributeVideo" in kinds:
        return "video", file_name, mime or "Video"
    return "file", file_name, mime or "File"


def media_rows_and_counts(media):
    """`(rows, counts)` for a case file: every payload classified, and a tally by kind.

    One definition, because the console and the API must produce the same `attachments` block
    for the same channel -- and "byte-identical report" is the property Stage C is measured by.
    """
    counts, rows = {}, []
    for row in media:
        kind, file_name, detail = classify_media(row)
        counts[kind] = counts.get(kind, 0) + 1
        rows.append({**row, "kind": kind, "file_name": file_name, "detail": detail})
    return rows, counts


def reason_text(r):
    """Flattens one reason (structured dict or legacy string) into a short human string."""
    if isinstance(r, dict):
        cat = r.get("category") or r.get("detail") or ""
        matched = r.get("matched") or []
        return f"{cat}: {', '.join(map(str, matched))}" if matched else cat
    return str(r)


def reasons_norm(reasons):
    """Normalizes classifier_reasons to structured dicts, tolerating the legacy list[str]."""
    norm = []
    for r in (reasons or []):
        if isinstance(r, dict):
            norm.append(r)
        else:  # legacy flat string
            norm.append({"severity": "info", "category": "", "detail": str(r),
                         "matched": [], "points": 0})
    return norm


def build_case_file(ch, websites, statuses, media_rows, media_counts, messages, suppressed,
                    iocs=None, network=None, images=None):
    """The whole investigation as one plain dict — what gets exported and shared.

    `iocs`, `network` and `images` are optional because the JSON and HTML exports have never
    carried them and adding megabytes of base64 to a JSON download would be a regression. The
    PDF report passes all three; everything else gets the shape it always had.
    """
    _verdict = risk_policy.effective(ch)
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "channel": {
            "channel_id": ch["channel_id"], "title": ch.get("title"),
            "username": ch.get("username"), "tme_link": ch.get("tme_link") or None,
            "aliases": ch.get("aliases"), "members": ch.get("member_count"),
            "language": ch.get("language"), "status": ch.get("status"),
            "restricted": bool(ch.get("restricted")),
            "restriction_reason": ch.get("restriction_reason"),
            # The liveness columns. Without these the report cannot say whether the channel
            # is still up, only whether Telegram has acted — and those are different
            # questions. `bans.status` reads all three.
            "status_state": ch.get("status_state"),
            "status_checked_at": ch.get("status_checked_at"),
            "status_checked_by": ch.get("status_checked_by"),
            "last_crawled": ch.get("last_crawled"),
            "targets_india": bool(ch.get("targets_india")),
            "india_signals": ch.get("india_signals") or [],
            "description": ch.get("description"),
        },
        # The effective verdict, with the provenance beside it. A report is the document that
        # leaves the building, so it is the last place that may present an analyst's judgement
        # as a measurement — `channel_report` prints who set it. The classifier's own numbers
        # are kept alongside rather than discarded: "the model said 12, we say 85" is the
        # finding, and dropping half of it makes the override unreviewable.
        "verdict": {"classification": _verdict.classification,
                    "risk_score": _verdict.score,
                    "risk_source": _verdict.source,
                    "risk_set_by": _verdict.set_by,
                    "risk_reason": _verdict.reason,
                    "risk_set_at": _verdict.set_at.isoformat(timespec="seconds")
                                   if hasattr(_verdict.set_at, "isoformat") else None,
                    "classifier_classification": ch.get("classifier_result"),
                    "classifier_risk_score": ch.get("risk_score"),
                    "signals": reasons_norm(ch.get("classifier_reasons"))},
        "operators": ch.get("admins"), "bots": ch.get("bots"),
        # Every domain is exported, noise included — a case file must not silently drop
        # evidence — but each carries the flag the UI filters on, so a reader can separate
        # the operator's infrastructure from the platforms every channel links to.
        "websites": [
            {"domain": d["value"], "mentions": d["mentions"],
             "also_in_channels": d.get("also_channels") or 0,
             "mainstream_platform": extractors.is_noise_domain(d["value"]),
             "suppressed": d["value"].lower() in suppressed,
             "link_shortener": d["value"].lower() in extractors.LINK_SHORTENERS,
             # `last_live_at` / `last_dead_at` travel beside the verdict because the verdict
             # alone cannot say whether a dead site died last week or never existed, and a
             # live one does not say whether it has ever been down. The report prints all
             # three; a reader given only the current answer cannot date it.
             **{k: (statuses.get(d["value"]) or {}).get(k)
                for k in ("verdict", "detail", "http_status", "final_url", "page_title",
                          "checked_at", "last_live_at", "last_dead_at", "ip_addresses",
                          "ip_providers", "ip_ptr", "cert_sha256")}}
            for d in websites["domains"]],
        "urls": [{"url": u["value"], "mentions": u["mentions"],
                  "verdict": (statuses.get(u["value"]) or {}).get("verdict")}
                 for u in websites["urls"]],
        "attachments": {
            "counts": media_counts,
            "files": [{"msg_id": r["msg_id"], "date": r.get("message_date"),
                       "file_name": r["file_name"], "mime_type": r.get("mime_type"),
                       "size": r.get("file_size"), "flag": file_flag(r["file_name"], r.get("mime_type"))}
                      for r in media_rows if r["kind"] in ("file", "audio")]},
        "messages": [{"message_id": m["message_id"], "date": m.get("message_date"),
                      "has_media": m.get("has_media"), "text": m.get("raw_text")}
                     for m in messages],
        "iocs": iocs or {},
        "network": network or {},
        "images": images or [],
    }
