"""PostgreSQL repository for IOC artifacts linked to report-intelligence documents."""

from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models.report_intelligence_document import ReportIntelligenceDocument
from app.models.report_intelligence_ioc import ReportIntelligenceIoc


class ReportIntelligenceIocRepository:
    """Persist IOC artifacts against their owning report-intelligence document."""

    def __init__(self, session: Session) -> None:
        """Bind the repository to a caller-owned database session."""

        self._session = session

    def find_document_id_by_file_path(self, file_path: str) -> UUID | None:
        """Look up a previously-upserted document's ID by its stable absolute path."""

        statement = select(ReportIntelligenceDocument.id).where(
            ReportIntelligenceDocument.file_path == file_path
        )
        return self._session.execute(statement).scalar_one_or_none()

    def replace_iocs_for_document(self, document_id: UUID, iocs: Sequence[tuple[str, str]]) -> None:
        """Replace all IOC rows for a document with a freshly extracted set."""

        self._session.execute(
            delete(ReportIntelligenceIoc).where(ReportIntelligenceIoc.document_id == document_id)
        )
        if not iocs:
            return
        # normalized_value is computed at WRITE time, once, rather than on
        # every analysis query -- the whole reason the column exists.
        from app.modules.report_intelligence.services.ioc_normalization import normalize_ioc

        self._session.add_all(
            [
                ReportIntelligenceIoc(
                    document_id=document_id, ioc_type=ioc_type, ioc_value=ioc_value,
                    normalized_value=normalize_ioc(ioc_type, ioc_value),
                )
                for ioc_type, ioc_value in iocs
            ]
        )
