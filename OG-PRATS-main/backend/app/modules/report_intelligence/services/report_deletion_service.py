"""Delete one ingested report from the Report Repository.

WHY. A report can be corrected after ingestion, and the correction often
arrives under a different filename -- Web-194-2026-...-RoyalWin.pdf
becomes ...-RoyalWin-Corrected.pdf. Identity is the file, so the system
sees a new report and the stale one stays in the repository forever.
This is the explicit way to remove it.

WHAT IT REMOVES. Only what belongs to this report:

    report_intelligence_documents      the repository record
    report_intelligence_iocs           parsed IOCs (ON DELETE CASCADE)
    report_intelligence_entities       classified entities (ON DELETE CASCADE)
    report_coverage                    (ON DELETE CASCADE)
    report_version_history             (ON DELETE CASCADE)
    work_item_reports                  deleted EXPLICITLY -- this FK is
                                       RESTRICT, so the delete would fail
                                       outright without this
    report_links.report_document_id    cleared (FK is NO ACTION)
    indicators.primary_report_id       cleared (NO ACTION)
    indicator_resolutions.*_report_id  cleared (NO ACTION)
    notifications.report_id            cleared (NO ACTION)
    documents.duplicate_of_document_id cleared (NO ACTION)

The constraint types were checked against the live schema rather than
assumed: only four child tables cascade. Everything else either blocks
the delete or would be orphaned, so each is handled by name.

WHAT IT NEVER TOUCHES. The Complaint, the Work Item, the analyst's
ReportLink row itself (the submission is a historical fact -- only its
pointer to the deleted document is cleared, so the Work Item returns to
"submitted, not yet ingested" and can be re-ingested), analyst
assignment, external jobs, and any other report.

ANALYSIS. Nothing to invalidate: every Analysis figure is aggregated at
request time from report_intelligence_entities, and those rows do
cascade. A deleted report stops counting the moment it is gone -- there
is no precomputed total to go stale.

FILES. The stored file is removed only when no OTHER document row
references the same path. A file shared by two report records is left
exactly where it is.
"""

from __future__ import annotations

import logging
from pathlib import Path
from uuid import UUID

from sqlalchemy import delete, func, select, text, update
from sqlalchemy.orm import Session

from app.models.report_intelligence_document import ReportIntelligenceDocument
from app.models.report_link import ReportLink
from app.models.work_item_report import WorkItemReport

logger = logging.getLogger(__name__)


def delete_ingested_report(session: Session, document_id: UUID, *, delete_file: bool = True) -> dict:
    """Remove one ingested report and everything derived from it."""

    document = session.get(ReportIntelligenceDocument, document_id)
    if document is None:
        raise LookupError("This report is no longer in the Report Repository.")

    file_path = document.file_path
    report_name = document.report_name or document.file_name

    work_item_links = session.scalar(
        select(func.count()).select_from(WorkItemReport).where(
            WorkItemReport.report_document_id == document_id
        )
    ) or 0

    # The analyst's submission row survives; only its pointer at this
    # document is cleared. The Work Item goes back to "report submitted,
    # not yet ingested" and the corrected file can be ingested over it --
    # which is the entire point of deleting.
    cleared_report_links = session.execute(
        update(ReportLink)
        .where(ReportLink.report_document_id == document_id)
        .values(report_document_id=None)
    ).rowcount or 0

    # work_item_reports is ON DELETE RESTRICT, so it must go first or the
    # delete is refused. These rows are associations only -- removing them
    # detaches the report from its Work Items and leaves both intact.
    session.execute(
        delete(WorkItemReport).where(WorkItemReport.report_document_id == document_id)
    )

    # Every remaining FK into this document is NO ACTION, which blocks the
    # delete just as firmly as RESTRICT. Each is cleared by name; a stray
    # pointer left behind would abort the whole operation.
    _clear_references(session, document_id)

    session.delete(document)
    session.flush()

    file_removed = False
    if delete_file and file_path:
        file_removed = _remove_file_if_unshared(session, file_path)

    logger.info(
        "report_deleted document_id=%s work_item_links=%s cleared_report_links=%s file_removed=%s",
        document_id, work_item_links, cleared_report_links, file_removed,
    )
    return {
        "deleted": True,
        "report_name": report_name,
        "work_item_associations_removed": work_item_links,
        "report_links_cleared": cleared_report_links,
        "file_removed": file_removed,
        "file_path": file_path,
    }


def _clear_references(session: Session, document_id: UUID) -> None:
    """Null out every non-cascading pointer at this document.

    Raw SQL keyed on the real column names, because these tables belong
    to other modules and importing all of them here would couple report
    deletion to half the schema. Each statement is a no-op when the table
    holds no matching row.
    """

    statements = (
        "UPDATE indicators SET primary_report_id = NULL WHERE primary_report_id = :id",
        "UPDATE indicator_resolutions SET primary_report_id = NULL WHERE primary_report_id = :id",
        "UPDATE indicator_resolutions SET related_report_id = NULL WHERE related_report_id = :id",
        "UPDATE notifications SET report_id = NULL WHERE report_id = :id",
        "UPDATE report_intelligence_documents SET duplicate_of_document_id = NULL "
        "WHERE duplicate_of_document_id = :id",
    )
    for statement in statements:
        session.execute(text(statement), {"id": str(document_id)})


def _remove_file_if_unshared(session: Session, file_path: str) -> bool:
    """Delete the stored file only if no other document points at it.

    Two report records can legitimately share a path (a re-index, or the
    same file ingested under two identities). Deleting one must never
    take the other's file with it.
    """

    still_referenced = session.scalar(
        select(func.count()).select_from(ReportIntelligenceDocument).where(
            ReportIntelligenceDocument.file_path == file_path
        )
    ) or 0
    if still_referenced:
        return False

    try:
        path = Path(file_path)
        if path.is_file():
            path.unlink()
            return True
    except OSError as exc:  # noqa: BLE001 - a stuck file must not fail the deletion
        logger.warning("report_file_delete_failed path=%s error=%s", file_path, exc)
    return False
