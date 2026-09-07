"""Complaint Intelligence: target normalization + previous-investigation search.

Whenever a Work Item is added and its Target Link is entered, this module
searches everything already indexed in PostgreSQL — other work items,
complaints, Report Intelligence PDF documents, and their extracted IOCs —
for prior work on the same or a similar real-world target. It never opens a
PDF or scans a folder: everything here is a database read.

It never blocks or alters complaint/target creation — purely a read-only,
informational lookup. Two tiers are returned:
  - "exact":   the normalized target is byte-for-byte identical to a prior one
  - "similar": a fuzzy-matched near-duplicate (typo/variant domains, etc.)

Report Intelligence itself (`app.models.report_intelligence_document`,
`app.models.report_intelligence_ioc`) is only ever read here, never written.
"""

from __future__ import annotations

import re
from difflib import SequenceMatcher
from typing import Any
from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models.complaint import Complaint
from app.models.investigation_target import InvestigationTarget
from app.models.report_intelligence_document import ReportIntelligenceDocument
from app.models.report_intelligence_ioc import ReportIntelligenceIoc
from app.models.report_link import ReportLink

# --------------------------------------------------------------------- #
# Target normalization
# --------------------------------------------------------------------- #

_TELEGRAM_RE = re.compile(r"^(?:https?://)?(?:www\.)?(?:t\.me|telegram\.me)/(@?)([a-z0-9_]+)/?$")

# IOC types (as extracted by Report Intelligence) that are relevant to each
# investigation-target platform.
_IOC_TYPES_BY_PLATFORM: dict[str, tuple[str, ...]] = {
    "website": ("domain", "url"),
    "telegram": ("telegram_link", "telegram"),
    "android": ("apk_package", "package_name", "sha256", "md5", "sha1"),
    "ios": ("bundle_id", "sha256", "md5", "sha1"),
}

_URL_LIKE_IOC_TYPES = {"domain", "url", "telegram_link", "telegram"}

# Below this fuzzy-match ratio, two targets are considered unrelated.
_SIMILARITY_THRESHOLD = 0.55


def normalize_target(platform: str, raw_value: str | None) -> str:
    """Canonicalize one target value so equivalent URLs compare equal.

    - Telegram: `https://t.me/channel`, `http://t.me/channel`,
      `telegram.me/channel`, and `t.me/channel/` all normalize to the bare
      handle `channel` (no `t.me/` prefix).
    - Website: protocol, `www.`, trailing slash(es), and case are ignored —
      `https://www.4rabet.com/` normalizes to `4rabet.com`.
    - Android/iOS: no URL scheme in play; just trimmed and lowercased so
      package/bundle IDs compare case-insensitively.
    """

    if not raw_value:
        return ""
    value = raw_value.strip().lower()
    if not value:
        return ""

    if platform == "telegram":
        match = _TELEGRAM_RE.match(value)
        if match:
            return match.group(2)
        return value.lstrip("@").rstrip("/")

    if platform == "website":
        value = re.sub(r"^https?://", "", value)
        value = re.sub(r"^www\.", "", value)
        return value.rstrip("/")

    return value.rstrip("/")


def _normalize_ioc_value(ioc_type: str, value: str) -> str:
    value = (value or "").strip().lower()
    if ioc_type in _URL_LIKE_IOC_TYPES:
        value = re.sub(r"^https?://", "", value)
        value = re.sub(r"^www\.", "", value)
        value = value.rstrip("/")
    return value


def _best_similarity(keys_a: set[str], keys_b: set[str]) -> float:
    """Highest fuzzy-match ratio between any pair of normalized strings."""

    best = 0.0
    for a in keys_a:
        for b in keys_b:
            if not a or not b:
                continue
            best = max(best, SequenceMatcher(None, a, b).ratio())
    return best


# --------------------------------------------------------------------- #
# Search
# --------------------------------------------------------------------- #

def search_previous_investigations(
    session: Session,
    *,
    platform: str,
    target_name: str,
    target_url: str | None = None,
    exclude_target_id: UUID | None = None,
    exclude_complaint_id: UUID | None = None,
) -> list[dict[str, Any]]:
    """Search every already-indexed HISTORICAL source for prior investigation
    of this target — never the complaint currently being worked on, and
    never other rows from the same not-yet-committed Bulk Import batch
    (those don't exist as real targets yet, so they can't match anyway; this
    parameter closes the other way a complaint could falsely match itself:
    its own existing title/remarks/targets).

    Returns matches grouped by complaint (chronological, oldest first). Each
    entry carries a `similarity_type` of "exact", "similar", or "partial" plus
    a human-readable `similarity` label. Read-only: raises nothing, blocks
    nothing, never prevents duplicates.
    """

    search_keys = {
        key
        for key in (normalize_target(platform, target_name), normalize_target(platform, target_url))
        if key
    }
    if not search_keys:
        return []

    results: dict[str, dict[str, Any]] = {}
    _TIER_RANK = {"exact": 0, "similar": 1, "partial": 2}

    def _upsert(complaint_number: str, entry: dict[str, Any]) -> None:
        """Only overwrite an existing entry with a higher-priority tier (exact > similar > partial)."""

        existing = results.get(complaint_number)
        if existing is None or _TIER_RANK[entry["similarity_type"]] < _TIER_RANK[existing["similarity_type"]]:
            results[complaint_number] = entry

    # --- 1: other work items on the same platform — exact AND fuzzy-similar --- #
    stmt = select(InvestigationTarget).where(
        InvestigationTarget.platform == platform, InvestigationTarget.deleted_at.is_(None)
    )
    if exclude_target_id is not None:
        stmt = stmt.where(InvestigationTarget.id != exclude_target_id)
    if exclude_complaint_id is not None:
        stmt = stmt.where(InvestigationTarget.complaint_id != exclude_complaint_id)
    candidates = list(session.scalars(stmt).all())

    candidate_matches: dict[UUID, tuple[InvestigationTarget, str, float]] = {}
    for candidate in candidates:
        candidate_keys = {
            k
            for k in (
                normalize_target(platform, candidate.target_name),
                normalize_target(platform, candidate.target_url),
            )
            if k
        }
        if not candidate_keys:
            continue
        if candidate_keys & search_keys:
            candidate_matches[candidate.id] = (candidate, "exact", 1.0)
        else:
            ratio = _best_similarity(search_keys, candidate_keys)
            if ratio >= _SIMILARITY_THRESHOLD:
                candidate_matches[candidate.id] = (candidate, "similar", ratio)

    if candidate_matches:
        complaint_ids = {t.complaint_id for t, _, _ in candidate_matches.values()}
        complaints_by_id = {
            c.id: c
            for c in session.scalars(
                select(Complaint).where(Complaint.id.in_(complaint_ids), Complaint.deleted_at.is_(None))
            ).all()
        }
        links_by_target = {
            link.investigation_target_id: link
            for link in session.scalars(
                select(ReportLink).where(ReportLink.investigation_target_id.in_(list(candidate_matches.keys())))
            ).all()
        }

        for target, tier, ratio in candidate_matches.values():
            complaint = complaints_by_id.get(target.complaint_id)
            if complaint is None:
                continue
            link = links_by_target.get(target.id)
            label = "Exact Match" if tier == "exact" else f"Similar ({round(ratio * 100)}% match)"
            _upsert(
                complaint.complaint_number,
                {
                    "complaint_id": str(complaint.id),
                    "complaint_number": complaint.complaint_number,
                    "platform": target.platform,
                    "matched_target": target.target_url or target.target_name,
                    "current_status": target.status,
                    "analyst_name": link.analyst_name if link else None,
                    "report_date": link.submission_date if link else None,
                    "google_doc_url": link.google_doc_url if link else None,
                    "report_intelligence": None,
                    "similarity": label,
                    "similarity_type": tier,
                    "sort_key": complaint.created_at,
                },
            )

    # --- 2: complaint free-text (subject/remarks) — the weakest, "partial" signal --- #
    like_clauses = [Complaint.title.ilike(f"%{key}%") for key in search_keys]
    like_clauses += [Complaint.remarks.ilike(f"%{key}%") for key in search_keys]
    free_text_stmt = select(Complaint).where(Complaint.deleted_at.is_(None), or_(*like_clauses))
    if exclude_complaint_id is not None:
        free_text_stmt = free_text_stmt.where(Complaint.id != exclude_complaint_id)
    for complaint in session.scalars(free_text_stmt).all():
        _upsert(
            complaint.complaint_number,
            {
                "complaint_id": str(complaint.id),
                "complaint_number": complaint.complaint_number,
                "platform": platform,
                "matched_target": target_url or target_name,
                "current_status": complaint.status,
                "analyst_name": None,
                "report_date": None,
                "google_doc_url": None,
                "report_intelligence": None,
                "similarity": "Partial Match (complaint text)",
                "similarity_type": "partial",
                "sort_key": complaint.created_at,
            },
        )

    # --- 3: extracted IOCs -> their source Report Intelligence documents --- #
    # Exact IOC-value matches, plus a fuzzy pass for near-duplicate IOC values.
    matched_document_ids: dict[UUID, str] = {}  # document_id -> tier ("exact"/"similar")
    ioc_types = _IOC_TYPES_BY_PLATFORM.get(platform, ())
    if ioc_types:
        for ioc in session.scalars(
            select(ReportIntelligenceIoc).where(ReportIntelligenceIoc.ioc_type.in_(ioc_types))
        ).all():
            normalized_ioc = _normalize_ioc_value(ioc.ioc_type, ioc.ioc_value)
            if not normalized_ioc:
                continue
            if normalized_ioc in search_keys:
                matched_document_ids[ioc.document_id] = "exact"
            elif ioc.document_id not in matched_document_ids:
                ratio = _best_similarity(search_keys, {normalized_ioc})
                if ratio >= _SIMILARITY_THRESHOLD:
                    matched_document_ids[ioc.document_id] = "similar"

    # --- 4: Report Intelligence documents — both IOC matches, and enrichment --- #
    # --- of complaint matches found above via complaint_number --- #
    excluded_complaint_number = None
    if exclude_complaint_id is not None:
        excluded_complaint_number = session.scalar(
            select(Complaint.complaint_number).where(Complaint.id == exclude_complaint_id)
        )

    known_complaint_numbers = set(results.keys())
    doc_filters = []
    if known_complaint_numbers:
        doc_filters.append(ReportIntelligenceDocument.complaint_number.in_(known_complaint_numbers))
    if matched_document_ids:
        doc_filters.append(ReportIntelligenceDocument.id.in_(list(matched_document_ids.keys())))

    if doc_filters:
        doc_stmt = select(ReportIntelligenceDocument).where(or_(*doc_filters))
        if excluded_complaint_number:
            doc_stmt = doc_stmt.where(ReportIntelligenceDocument.complaint_number != excluded_complaint_number)
        for doc in session.scalars(doc_stmt).all():
            doc_payload = {
                "document_id": str(doc.id),
                "report_name": doc.report_name,
                "file_path": doc.file_path,
                "platform": doc.platform,
                "report_submission_date": doc.report_submission_date,
            }
            key = doc.complaint_number or doc.report_name or str(doc.id)
            if key in results:
                results[key]["report_intelligence"] = doc_payload
                if results[key]["report_date"] is None:
                    results[key]["report_date"] = doc.report_submission_date
            else:
                tier = matched_document_ids.get(doc.id, "partial")
                label = {
                    "exact": "Exact Match",
                    "similar": "Similar (Report Intelligence)",
                    "partial": "Partial Match (Report Intelligence)",
                }[tier]
                _upsert(
                    key,
                    {
                        "complaint_id": None,
                        "complaint_number": doc.complaint_number or "Unknown",
                        "platform": doc.platform,
                        "matched_target": target_url or target_name,
                        "current_status": None,
                        "analyst_name": None,
                        "report_date": doc.report_submission_date,
                        "google_doc_url": None,
                        "report_intelligence": doc_payload,
                        "similarity": label,
                        "similarity_type": tier,
                        "sort_key": doc.created_at,
                    },
                )

    ordered = sorted(results.values(), key=lambda r: (r["sort_key"] is None, r["sort_key"]))
    for entry in ordered:
        entry.pop("sort_key", None)
    return ordered
