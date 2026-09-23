"""Cross-report, cross-complaint analysis over every parsed report.

The Report Repository answers "what is in THIS report". This answers
"what repeats across ALL of them" -- which indicators recur, which
complaints they connect, and which reports therefore relate to each other.

WHAT THE DATA ACTUALLY CONTAINS. Analysis is built strictly on IOC types
the parser really produces (see ioc_normalization.ALL_IOC_TYPES):
domains/URLs, Telegram handles, SHA-256, SHA-1, MD5, Android package
names, phone numbers, emails and IP addresses. Nothing else is inferred
or synthesised.

HOW A REPORT REACHES A COMPLAINT. Two routes, unioned in `_doc_scope`:

    report_intelligence_documents
        |-- work_item_reports -> investigation_targets -> complaints   (relational)
        `-- complaint_number  -> complaints.complaint_number           (historical)

The relational route is authoritative and carries the Work Item and its
platform. The string route exists because historical reports were indexed
with a complaint number long before Work Item associations existed, and
dropping them would silently exclude most of the archive from the very
analysis it is most useful for.

PERFORMANCE. Every figure here is computed by the database. Nothing pulls
report text or whole IOC sets into Python: the endpoints run a fixed
number of aggregate queries regardless of how many reports exist, grouped
on the indexed (ioc_type, normalized_value) pair. There are no per-row
follow-up queries anywhere in this module.

A KNOWN LIMIT, stated rather than papered over: report_intelligence_iocs
is UNIQUE on (document_id, ioc_type, ioc_value) and the parser
deduplicates before writing, so an indicator is stored ONCE per report.
Occurrences WITHIN a report are not recorded anywhere, so "appeared 42
times in this report" cannot be computed from this data. `reports` is
therefore the true occurrence count, and `complaints` is the figure that
actually matters for correlation.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import Select, and_, distinct, func, or_, select, tuple_, union_all
from sqlalchemy.orm import Session

from app.models.complaint import Complaint
from app.models.investigation_target import InvestigationTarget
from app.models.report_intelligence_document import ReportIntelligenceDocument
from app.models.report_intelligence_entity import ReportIntelligenceEntity
from app.models.work_item_report import WorkItemReport
from app.modules.report_intelligence.services.intelligence_extraction_service import (
    CATEGORIES,
    ENTITY_LABELS,
    ENTITY_TELEGRAM_CHANNEL,
    ENTITY_WEBSITE,
    ROLE_TARGET,
)

ALL_IOC_TYPES = tuple(ENTITY_LABELS)
IOC_TYPE_LABELS = ENTITY_LABELS
IOC_TYPE_DOMAIN_URL = ENTITY_WEBSITE
IOC_TYPE_TELEGRAM = ENTITY_TELEGRAM_CHANNEL

#: Entities the spec asks about that this parser does not produce. Surfaced
#: through the API so the UI can say so plainly instead of rendering an
#: empty table that looks like "no matches found".
UNAVAILABLE_ENTITIES = [
    {
        "entity": "Crypto wallet address",
        "reason": "No BTC/ETH/TRON address pattern exists in the extractor yet. "
                  "Nothing in the sampled reports showed one, so no pattern was "
                  "guessed at -- say the word and it can be added to the "
                  "intelligence extractor and backfilled from stored report text.",
    },
    {
        "entity": "Payment gateway name",
        "reason": "Gateway names appear as free prose rather than in a labelled "
                  "field, so there is no reliable value to extract. Merchant and "
                  "bank names have the same problem: they are recorded as the "
                  "section CONTEXT of a UPI ID or account number instead.",
    },
    {
        "entity": "Unclassified SHA-256",
        "reason": "A 64-hex hash with no nearby APK or SSL/website wording, in a "
                  "report whose platform does not settle it either, is kept as "
                  "'SHA-256 (unclassified)' rather than being guessed into the "
                  "APK or website bucket.",
    },
]


# --------------------------------------------------------------------- #
# The one scope definition every query below builds on
# --------------------------------------------------------------------- #

def _doc_scope() -> Select:
    """(document_id, complaint_id, target_id, platform) for every way a
    report is attached to a complaint.

    Defined once and reused by every aggregate, so "which complaints does
    this report belong to" has exactly one answer across the whole module.
    """

    relational = select(
        WorkItemReport.report_document_id.label("document_id"),
        InvestigationTarget.complaint_id.label("complaint_id"),
        InvestigationTarget.id.label("target_id"),
        InvestigationTarget.platform.label("platform"),
    ).join(
        InvestigationTarget, InvestigationTarget.id == WorkItemReport.investigation_target_id
    ).where(InvestigationTarget.deleted_at.is_(None))

    by_number = select(
        ReportIntelligenceDocument.id.label("document_id"),
        Complaint.id.label("complaint_id"),
        func.cast(None, InvestigationTarget.id.type).label("target_id"),
        func.cast(None, InvestigationTarget.platform.type).label("platform"),
    ).join(
        Complaint, Complaint.complaint_number == ReportIntelligenceDocument.complaint_number
    ).where(
        ReportIntelligenceDocument.complaint_number.is_not(None),
        Complaint.deleted_at.is_(None),
    )

    return union_all(relational, by_number).subquery()


def _ioc_base(session: Session, filters: dict[str, Any] | None = None):
    """Classified entity rows joined to their document and complaint scope.

    Two things make this different from the previous version, and they are
    the whole reason the old Analysis was noise:

      * It reads report_intelligence_entities (typed and classified), not
        report_intelligence_iocs (every string in the PDF).
      * It filters to role = target by DEFAULT. drive.google.com,
        fonts.googleapis.com and telegram.me are still stored, with their
        real counts -- they are simply never ranked as intelligence.
        Pass include_infrastructure=True to see them deliberately.
    """

    scope = _doc_scope()
    filters = filters or {}

    stmt = (
        select(
            ReportIntelligenceEntity.entity_type.label("ioc_type"),
            ReportIntelligenceEntity.normalized_value.label("normalized_value"),
            ReportIntelligenceEntity.raw_value.label("raw_value"),
            ReportIntelligenceEntity.occurrence_count.label("occurrences"),
            ReportIntelligenceEntity.role.label("role"),
            ReportIntelligenceEntity.source_section.label("source_section"),
            ReportIntelligenceEntity.document_id.label("document_id"),
            scope.c.complaint_id.label("complaint_id"),
            scope.c.target_id.label("target_id"),
            scope.c.platform.label("platform"),
            ReportIntelligenceDocument.platform.label("report_platform"),
            ReportIntelligenceDocument.report_submission_date.label("report_date"),
            ReportIntelligenceDocument.created_at.label("indexed_at"),
        )
        .join(
            ReportIntelligenceDocument,
            ReportIntelligenceDocument.id == ReportIntelligenceEntity.document_id,
        )
        .outerjoin(scope, scope.c.document_id == ReportIntelligenceEntity.document_id)
        .where(
            ReportIntelligenceEntity.normalized_value.is_not(None),
            ReportIntelligenceEntity.normalized_value != "",
            ReportIntelligenceDocument.is_duplicate.is_(False),
        )
    )

    if not filters.get("include_infrastructure"):
        stmt = stmt.where(ReportIntelligenceEntity.role == ROLE_TARGET)
    if filters.get("category"):
        stmt = stmt.where(
            ReportIntelligenceEntity.entity_type.in_(CATEGORIES.get(filters["category"], ()))
        )
    if filters.get("ioc_types"):
        stmt = stmt.where(ReportIntelligenceEntity.entity_type.in_(filters["ioc_types"]))
    if filters.get("platform"):
        stmt = stmt.where(scope.c.platform == filters["platform"])
    if filters.get("complaint_id"):
        stmt = stmt.where(scope.c.complaint_id == filters["complaint_id"])
    if filters.get("date_from"):
        stmt = stmt.where(
            or_(
                ReportIntelligenceDocument.report_submission_date >= filters["date_from"],
                and_(
                    ReportIntelligenceDocument.report_submission_date.is_(None),
                    func.date(ReportIntelligenceDocument.created_at) >= filters["date_from"],
                ),
            )
        )
    if filters.get("date_to"):
        stmt = stmt.where(
            or_(
                ReportIntelligenceDocument.report_submission_date <= filters["date_to"],
                and_(
                    ReportIntelligenceDocument.report_submission_date.is_(None),
                    func.date(ReportIntelligenceDocument.created_at) <= filters["date_to"],
                ),
            )
        )
    return stmt.subquery()


# --------------------------------------------------------------------- #
# 1. Overview
# --------------------------------------------------------------------- #

def analysis_overview(session: Session, filters: dict[str, Any] | None = None) -> dict[str, Any]:
    """Headline counts, every one of them a real parsed field.

    One grouped query for the per-type counts plus two scalars -- not one
    query per entity type.
    """

    base = _ioc_base(session, filters)

    per_type = session.execute(
        select(
            base.c.ioc_type,
            func.count(distinct(base.c.normalized_value)).label("unique_values"),
            func.count(distinct(base.c.document_id)).label("reports"),
            func.count(distinct(base.c.complaint_id)).label("complaints"),
        ).group_by(base.c.ioc_type)
    ).all()

    totals = session.execute(
        select(
            func.count(distinct(base.c.document_id)).label("reports"),
            func.count(distinct(base.c.complaint_id)).label("complaints"),
            func.count(distinct(base.c.target_id)).label("work_items"),
        )
    ).one()

    counts = {
        row.ioc_type: {
            "ioc_type": row.ioc_type,
            "label": IOC_TYPE_LABELS.get(row.ioc_type, row.ioc_type),
            "unique_values": row.unique_values,
            "reports": row.reports,
            "complaints": row.complaints,
        }
        for row in per_type
    }
    # Every parsed type is listed even at zero, so an empty category reads
    # as "none found" rather than looking unsupported.
    entity_counts = [
        counts.get(ioc_type, {
            "ioc_type": ioc_type, "label": IOC_TYPE_LABELS.get(ioc_type, ioc_type),
            "unique_values": 0, "reports": 0, "complaints": 0,
        })
        for ioc_type in ALL_IOC_TYPES
    ]

    return {
        "reports_analyzed": totals.reports or 0,
        "complaints_represented": totals.complaints or 0,
        "work_items_represented": totals.work_items or 0,
        "entity_counts": entity_counts,
        "unavailable_entities": UNAVAILABLE_ENTITIES,
    }


# --------------------------------------------------------------------- #
# 2, 10, 11, 12, 13. The repeated-indicator table
# --------------------------------------------------------------------- #

_SORTABLE = {
    "complaints": "complaints", "reports": "reports", "occurrences": "occurrences",
    "work_items": "work_items", "last_seen": "last_seen", "first_seen": "first_seen",
}


def repeated_indicators(
    session: Session, *, filters: dict[str, Any] | None = None,
    min_reports: int = 2, multi_complaint_only: bool = False,
    sort_by: str = "complaints", sort_order: str = "desc",
    limit: int = 100, offset: int = 0,
) -> dict[str, Any]:
    """Indicators ranked by how widely they recur.

    `min_reports` and `multi_complaint_only` are applied in HAVING, in the
    database -- the full table is never materialised in the application
    just to filter it afterwards.

    `multi_complaint_only` is the one that matters operationally (§12): an
    indicator in six reports on ONE complaint is one investigation, while
    an indicator across six complaints is a link between six of them.
    """

    base = _ioc_base(session, filters)

    # Occurrences are summed over DISTINCT (report, indicator) pairs, not
    # over the scope rows: a report attached to two Work Items appears
    # twice in the joined scope, and summing there counted its in-report
    # occurrences twice. Reports/complaints/work items were never affected
    # -- they are COUNT(DISTINCT ...) -- but the raw occurrence figure was.
    per_report = (
        select(
            base.c.ioc_type, base.c.normalized_value, base.c.document_id,
            func.max(base.c.occurrences).label("occ"),
        )
        .group_by(base.c.ioc_type, base.c.normalized_value, base.c.document_id)
        .subquery("per_report")
    )
    occurrence_totals = (
        select(
            per_report.c.ioc_type, per_report.c.normalized_value,
            func.coalesce(func.sum(per_report.c.occ), 0).label("occurrences"),
        )
        .group_by(per_report.c.ioc_type, per_report.c.normalized_value)
        .subquery("occurrence_totals")
    )

    grouped = (
        select(
            base.c.ioc_type,
            base.c.normalized_value,
            func.count(distinct(base.c.document_id)).label("reports"),
            func.count(distinct(base.c.complaint_id)).label("complaints"),
            func.count(distinct(base.c.target_id)).label("work_items"),
            func.count(distinct(base.c.raw_value)).label("raw_variants"),
            func.min(func.coalesce(base.c.report_date, func.date(base.c.indexed_at))).label("first_seen"),
            func.max(func.coalesce(base.c.report_date, func.date(base.c.indexed_at))).label("last_seen"),
            # The complaints this indicator links -- the point of the whole
            # view ("found in 94, 200 and 354"). Resolved to numbers below
            # in one query for the page, not one per row.
            func.array_agg(distinct(base.c.complaint_id)).label("complaint_ids"),
        )
        .group_by(base.c.ioc_type, base.c.normalized_value)
    )

    having = []
    if min_reports > 1:
        having.append(func.count(distinct(base.c.document_id)) >= min_reports)
    if multi_complaint_only:
        having.append(func.count(distinct(base.c.complaint_id)) > 1)
    if having:
        grouped = grouped.having(and_(*having))

    grouped_sub = grouped.subquery("grouped")
    sub = (
        select(grouped_sub, occurrence_totals.c.occurrences)
        .join(
            occurrence_totals,
            and_(
                occurrence_totals.c.ioc_type == grouped_sub.c.ioc_type,
                occurrence_totals.c.normalized_value == grouped_sub.c.normalized_value,
            ),
        )
        .subquery("ranked")
    )
    column = sub.c[_SORTABLE.get(sort_by, "complaints")]
    ordering = column.desc() if sort_order == "desc" else column.asc()

    total = session.scalar(select(func.count()).select_from(sub)) or 0
    rows = session.execute(
        select(sub).order_by(ordering, sub.c.reports.desc()).limit(limit).offset(offset)
    ).all()

    # One lookup for every complaint on this page.
    all_ids = {cid for row in rows for cid in (row.complaint_ids or []) if cid}
    number_by_id = dict(session.execute(
        select(Complaint.id, Complaint.complaint_number).where(Complaint.id.in_(all_ids))
    ).all()) if all_ids else {}

    return {
        "total": total,
        "items": [
            {
                "ioc_type": row.ioc_type,
                "label": IOC_TYPE_LABELS.get(row.ioc_type, row.ioc_type),
                "value": row.normalized_value,
                "occurrences": row.occurrences,
                "reports": row.reports,
                "complaints": row.complaints,
                "work_items": row.work_items,
                # For a domain this is how many distinct raw URLs sit under
                # the canonical domain -- example.com/login, /register, ...
                "raw_variants": row.raw_variants,
                "first_seen": row.first_seen,
                "last_seen": row.last_seen,
                "related_complaints": sorted(
                    (number_by_id[cid] for cid in (row.complaint_ids or []) if cid in number_by_id),
                    key=_complaint_number_key,
                ),
            }
            for row in rows
        ],
    }


def _complaint_number_key(number: str) -> tuple:
    """Numeric order for "94-2026" style numbers: 94 before 200 before 354."""

    leading = number.split("-", 1)[0] if number else ""
    return (int(leading), number) if leading.isdigit() else (float("inf"), number or "")


# --------------------------------------------------------------------- #
# 3, 7, 9. Entity detail -- where exactly did this appear?
# --------------------------------------------------------------------- #

def indicator_detail(
    session: Session, *, ioc_type: str, value: str, filters: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Every report, Work Item and complaint one indicator appears in.

    Two queries total: the occurrence rows, and (for a domain) the raw
    URL variants beneath the canonical domain.
    """

    base = _ioc_base(session, filters)

    rows = session.execute(
        select(
            base.c.document_id, base.c.complaint_id, base.c.target_id,
            base.c.platform, base.c.raw_value, base.c.report_date, base.c.indexed_at,
            ReportIntelligenceDocument.report_name, ReportIntelligenceDocument.file_name,
            Complaint.complaint_number, InvestigationTarget.target_name,
        )
        .join(ReportIntelligenceDocument, ReportIntelligenceDocument.id == base.c.document_id)
        .outerjoin(Complaint, Complaint.id == base.c.complaint_id)
        .outerjoin(InvestigationTarget, InvestigationTarget.id == base.c.target_id)
        .where(base.c.ioc_type == ioc_type, base.c.normalized_value == value)
        .order_by(func.coalesce(base.c.report_date, func.date(base.c.indexed_at)).desc())
    ).all()

    occurrences = [
        {
            "report_id": str(row.document_id),
            "report_name": row.report_name or row.file_name,
            "complaint_id": str(row.complaint_id) if row.complaint_id else None,
            "complaint_number": row.complaint_number,
            "work_item_id": str(row.target_id) if row.target_id else None,
            "work_item_name": row.target_name,
            "platform": row.platform,
            "raw_value": row.raw_value,
            "date": row.report_date or (row.indexed_at.date() if row.indexed_at else None),
        }
        for row in rows
    ]

    raw_variants: list[str] = []
    if ioc_type == IOC_TYPE_DOMAIN_URL:
        # §4: the canonical domain, and the full URLs recorded under it.
        raw_variants = sorted({o["raw_value"] for o in occurrences if o["raw_value"]})

    return {
        "ioc_type": ioc_type,
        "label": IOC_TYPE_LABELS.get(ioc_type, ioc_type),
        "value": value,
        "reports": len({o["report_id"] for o in occurrences}),
        "complaints": len({o["complaint_id"] for o in occurrences if o["complaint_id"]}),
        "work_items": len({o["work_item_id"] for o in occurrences if o["work_item_id"]}),
        "platforms": sorted({o["platform"] for o in occurrences if o["platform"]}),
        "raw_variants": raw_variants,
        "occurrences": occurrences,
    }


# --------------------------------------------------------------------- #
# 8. Telegram -> website relationships
# --------------------------------------------------------------------- #

def telegram_website_links(
    session: Session, *, min_channels: int = 2, limit: int = 50,
    filters: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Websites promoted through MORE THAN ONE Telegram channel.

    Built by self-joining IOC rows on the report they share: a domain and
    a Telegram handle appearing in the same report is the evidence that
    links them. This deliberately uses the parsed reports rather than the
    Work Item parent/child tree, because it also catches channels and
    domains that were only ever mentioned together inside a report and
    never became linked Work Items.
    """

    base = _ioc_base(session, filters)
    domains = select(base).subquery("d")
    channels = select(base).subquery("c")

    rows = session.execute(
        select(
            domains.c.normalized_value.label("domain"),
            func.count(distinct(channels.c.normalized_value)).label("channels"),
            func.count(distinct(domains.c.document_id)).label("reports"),
            func.count(distinct(domains.c.complaint_id)).label("complaints"),
            func.array_agg(distinct(channels.c.normalized_value)).label("channel_list"),
        )
        .select_from(domains)
        .join(channels, channels.c.document_id == domains.c.document_id)
        .where(
            domains.c.ioc_type == IOC_TYPE_DOMAIN_URL,
            channels.c.ioc_type == IOC_TYPE_TELEGRAM,
        )
        .group_by(domains.c.normalized_value)
        .having(func.count(distinct(channels.c.normalized_value)) >= min_channels)
        .order_by(func.count(distinct(channels.c.normalized_value)).desc())
        .limit(limit)
    ).all()

    return [
        {
            "domain": row.domain,
            "channel_count": row.channels,
            "channels": sorted(row.channel_list or []),
            "reports": row.reports,
            "complaints": row.complaints,
        }
        for row in rows
    ]


# --------------------------------------------------------------------- #
# 14, 15. One report's entities, and the reports it correlates with
# --------------------------------------------------------------------- #

def report_entities(session: Session, document_id: UUID) -> dict[str, Any]:
    """This report's indicators, each annotated with how far it reaches
    across the rest of the repository.

    One grouped query for the whole report -- not one lookup per entity.
    """

    base = _ioc_base(session)
    mine = select(base).subquery("m")

    rows = session.execute(
        select(
            mine.c.ioc_type, mine.c.normalized_value, mine.c.raw_value,
            func.count(distinct(base.c.document_id)).label("reports"),
            func.count(distinct(base.c.complaint_id)).label("complaints"),
        )
        .select_from(mine)
        .join(
            base,
            and_(base.c.ioc_type == mine.c.ioc_type,
                 base.c.normalized_value == mine.c.normalized_value),
        )
        .where(mine.c.document_id == document_id)
        .group_by(mine.c.ioc_type, mine.c.normalized_value, mine.c.raw_value)
        .order_by(func.count(distinct(base.c.complaint_id)).desc())
    ).all()

    grouped: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        grouped.setdefault(row.ioc_type, []).append({
            "value": row.normalized_value,
            "raw_value": row.raw_value,
            "reports": row.reports,
            "complaints": row.complaints,
            # The point of this view: an entity seen in only this report is
            # local; one seen in nine complaints is a lead.
            "shared": row.reports > 1,
        })

    return {
        "report_id": str(document_id),
        "entity_groups": [
            {"ioc_type": ioc_type, "label": IOC_TYPE_LABELS.get(ioc_type, ioc_type), "entities": entities}
            for ioc_type, entities in grouped.items()
        ],
    }


def correlated_reports(
    session: Session, document_id: UUID, *, limit: int = 25,
) -> list[dict[str, Any]]:
    """Other reports sharing indicators with this one.

    Exact normalized matching only -- no invented similarity score. The
    ranking is simply how many distinct indicators two reports share, and
    the shared indicators themselves are returned so the correlation can
    be judged rather than trusted.
    """

    base = _ioc_base(session)
    mine = select(base).subquery("m")
    others = select(base).subquery("o")

    rows = session.execute(
        select(
            others.c.document_id,
            func.count(distinct(
                func.concat(others.c.ioc_type, ":", others.c.normalized_value)
            )).label("shared_count"),
            func.array_agg(distinct(
                func.concat(others.c.ioc_type, ":", others.c.normalized_value)
            )).label("shared"),
            ReportIntelligenceDocument.report_name,
            ReportIntelligenceDocument.file_name,
            ReportIntelligenceDocument.complaint_number,
        )
        .select_from(mine)
        .join(
            others,
            and_(others.c.ioc_type == mine.c.ioc_type,
                 others.c.normalized_value == mine.c.normalized_value,
                 others.c.document_id != mine.c.document_id),
        )
        .join(ReportIntelligenceDocument, ReportIntelligenceDocument.id == others.c.document_id)
        .where(mine.c.document_id == document_id)
        .group_by(
            others.c.document_id, ReportIntelligenceDocument.report_name,
            ReportIntelligenceDocument.file_name, ReportIntelligenceDocument.complaint_number,
        )
        .order_by(func.count(distinct(
            func.concat(others.c.ioc_type, ":", others.c.normalized_value)
        )).desc())
        .limit(limit)
    ).all()

    return [
        {
            "report_id": str(row.document_id),
            "report_name": row.report_name or row.file_name,
            "complaint_number": row.complaint_number,
            "shared_count": row.shared_count,
            "shared_indicators": sorted(row.shared or [])[:25],
        }
        for row in rows
    ]


# --------------------------------------------------------------------- #
# Common-first summary -- the headline numbers of the Analysis page
# --------------------------------------------------------------------- #

#: An indicator is COMMON only when it appears in at least this many
#: DISTINCT reports. One report mentioning a UPI ID fifty times is still
#: one report, and is not cross-report intelligence.
COMMON_MIN_REPORTS = 2


def common_summary(session: Session, filters: dict[str, Any] | None = None) -> dict[str, Any]:
    """How much genuinely SHARED intelligence the repository holds.

    Unique counts ("4 unique UPI IDs") say what was extracted. These say
    what CONNECTS reports: how many indicators recur across 2+ distinct
    reports, how many of those span 2+ distinct complaints, and the same
    split per category. Two queries: one grouped pass over (type, value),
    one for the repository-wide totals.
    """

    base = _ioc_base(session, filters)

    per_indicator = session.execute(
        select(
            base.c.ioc_type,
            func.count(distinct(base.c.document_id)).label("reports"),
            func.count(distinct(base.c.complaint_id)).label("complaints"),
        )
        .group_by(base.c.ioc_type, base.c.normalized_value)
        .having(func.count(distinct(base.c.document_id)) >= COMMON_MIN_REPORTS)
    ).all()

    totals = session.execute(
        select(
            func.count(distinct(base.c.document_id)).label("reports"),
            func.count(distinct(base.c.complaint_id)).label("complaints"),
            func.count(distinct(base.c.target_id)).label("work_items"),
        )
    ).one()

    by_category: dict[str, dict[str, int]] = {
        category: {"common": 0, "cross_complaint": 0} for category in CATEGORIES
    }
    type_to_category = {
        entity_type: category
        for category, entity_types in CATEGORIES.items()
        for entity_type in entity_types
    }
    for row in per_indicator:
        category = type_to_category.get(row.ioc_type)
        if category is None:
            continue
        by_category[category]["common"] += 1
        if row.complaints >= 2:
            by_category[category]["cross_complaint"] += 1

    return {
        "reports_analyzed": totals.reports or 0,
        "complaints_represented": totals.complaints or 0,
        "work_items_represented": totals.work_items or 0,
        # In 2+ distinct reports.
        "common_indicators": len(per_indicator),
        # In 2+ distinct COMPLAINTS -- the strongest signal: two separate
        # complaints connected by the same payment detail / site / channel.
        "cross_complaint_matches": sum(1 for row in per_indicator if row.complaints >= 2),
        "by_category": by_category,
        "min_reports": COMMON_MIN_REPORTS,
    }


# --------------------------------------------------------------------- #
# Report x indicator matrix -- which reports share which indicators
# --------------------------------------------------------------------- #

def common_matrix(
    session: Session, *, filters: dict[str, Any] | None = None,
    max_indicators: int = 15, max_reports: int = 12,
) -> dict[str, Any]:
    """A grid of the most-connected common indicators against the reports
    they appear in: the "Report 94 <-> 200 <-> 354" view as a table.

    Exact normalized matching only -- a tick means the SAME indicator is
    in that report, never a similarity guess. Two queries: pick the top
    common indicators, then fetch every report they appear in.
    """

    base = _ioc_base(session, filters)

    top = session.execute(
        select(
            base.c.ioc_type, base.c.normalized_value,
            func.count(distinct(base.c.document_id)).label("reports"),
            func.count(distinct(base.c.complaint_id)).label("complaints"),
        )
        .group_by(base.c.ioc_type, base.c.normalized_value)
        .having(func.count(distinct(base.c.document_id)) >= COMMON_MIN_REPORTS)
        .order_by(
            func.count(distinct(base.c.complaint_id)).desc(),
            func.count(distinct(base.c.document_id)).desc(),
        )
        .limit(max_indicators)
    ).all()
    if not top:
        return {"indicators": [], "reports": [], "cells": []}

    wanted = {(row.ioc_type, row.normalized_value) for row in top}
    occurrences = session.execute(
        select(
            base.c.ioc_type, base.c.normalized_value, base.c.document_id,
            ReportIntelligenceDocument.report_name, ReportIntelligenceDocument.file_name,
            Complaint.complaint_number,
        )
        .join(ReportIntelligenceDocument, ReportIntelligenceDocument.id == base.c.document_id)
        .outerjoin(Complaint, Complaint.id == base.c.complaint_id)
        .where(
            tuple_(base.c.ioc_type, base.c.normalized_value).in_(list(wanted))
        )
        .distinct()
    ).all()

    # Columns: the reports that connect the MOST of these indicators first.
    report_meta: dict[str, dict[str, Any]] = {}
    report_hits: dict[str, int] = {}
    cells: set[tuple[str, str]] = set()
    for occ in occurrences:
        report_id = str(occ.document_id)
        key = f"{occ.ioc_type}:{occ.normalized_value}"
        if (key, report_id) not in cells:
            cells.add((key, report_id))
            report_hits[report_id] = report_hits.get(report_id, 0) + 1
        meta = report_meta.setdefault(report_id, {
            "report_id": report_id,
            "report_name": occ.report_name or occ.file_name,
            "complaint_numbers": set(),
        })
        if occ.complaint_number:
            meta["complaint_numbers"].add(occ.complaint_number)

    ordered_reports = sorted(report_meta, key=lambda r: -report_hits.get(r, 0))[:max_reports]
    shown = set(ordered_reports)

    return {
        "indicators": [
            {
                "key": f"{row.ioc_type}:{row.normalized_value}",
                "ioc_type": row.ioc_type,
                "label": IOC_TYPE_LABELS.get(row.ioc_type, row.ioc_type),
                "value": row.normalized_value,
                "reports": row.reports,
                "complaints": row.complaints,
            }
            for row in top
        ],
        "reports": [
            {
                "report_id": report_id,
                "report_name": report_meta[report_id]["report_name"],
                "complaint_numbers": sorted(
                    report_meta[report_id]["complaint_numbers"], key=_complaint_number_key,
                ),
            }
            for report_id in ordered_reports
        ],
        # Only cells inside the displayed columns; a tick means "this exact
        # indicator appears in this report".
        "cells": [
            {"indicator": key, "report_id": report_id}
            for key, report_id in sorted(cells) if report_id in shown
        ],
    }
