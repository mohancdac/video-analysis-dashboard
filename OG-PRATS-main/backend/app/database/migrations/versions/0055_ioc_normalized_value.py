"""Add report_intelligence_iocs.normalized_value plus analysis indexes.

Cross-report correlation groups IOCs by canonical identity, not raw text:
"https://www.Example.com/login" and "example.com" are one website. That
normalization is Python (the project's single `normalize_indicator`), so
grouping by it in SQL requires the canonical value to be PERSISTED --
otherwise every aggregation would have to pull all IOC rows into the
application and normalize them per request, which is precisely the
whole-repository-in-memory behaviour the analysis must avoid.

Adds:
  * normalized_value  -- the canonical grouping key, nullable so a value
    carrying no usable identity stores NULL and is excluded from analysis
    rather than counted as an empty entity.
  * ix_..._type_normalized  -- serves every GROUP BY (ioc_type,
    normalized_value) aggregation and the entity-detail lookup.
  * ix_..._normalized  -- serves cross-type lookups for one value.

Backfills existing rows in batches so a large repository is not rewritten
in one statement. The raw ioc_value is never modified.

Revision ID: 0055_ioc_normalized_value
Revises: 0054_target_restricted_status
Create Date: 2026-09-16 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0055_ioc_normalized_value"
down_revision: str | None = "0054_target_restricted_status"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_BATCH_SIZE = 5_000


def upgrade() -> None:
    op.add_column(
        "report_intelligence_iocs",
        sa.Column("normalized_value", sa.Text(), nullable=True),
    )
    _backfill()
    op.create_index(
        "ix_report_intelligence_iocs_type_normalized",
        "report_intelligence_iocs", ["ioc_type", "normalized_value"],
    )
    op.create_index(
        "ix_report_intelligence_iocs_normalized",
        "report_intelligence_iocs", ["normalized_value"],
    )


def _backfill() -> None:
    """Normalize existing rows through the SAME function new ingestion
    uses, in batches, so old and new data group identically."""

    from app.modules.report_intelligence.services.ioc_normalization import normalize_ioc

    connection = op.get_bind()
    last_id = None

    while True:
        query = sa.text(
            "SELECT id, ioc_type, ioc_value FROM report_intelligence_iocs "
            + ("WHERE id > :last_id " if last_id else "")
            + "ORDER BY id LIMIT :limit"
        )
        params = {"limit": _BATCH_SIZE}
        if last_id:
            params["last_id"] = last_id
        rows = connection.execute(query, params).fetchall()
        if not rows:
            return

        updates = [
            {"row_id": row.id, "normalized": normalize_ioc(row.ioc_type, row.ioc_value)}
            for row in rows
        ]
        connection.execute(
            sa.text(
                "UPDATE report_intelligence_iocs SET normalized_value = :normalized "
                "WHERE id = :row_id"
            ),
            updates,
        )
        last_id = rows[-1].id


def downgrade() -> None:
    op.drop_index("ix_report_intelligence_iocs_normalized", table_name="report_intelligence_iocs")
    op.drop_index("ix_report_intelligence_iocs_type_normalized", table_name="report_intelligence_iocs")
    op.drop_column("report_intelligence_iocs", "normalized_value")
