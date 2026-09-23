"""Investigation pipeline, Phase 1: complete the discovered-link model.

telegram_evidence_urls already IS the discovered-link table (raw and
normalized URL, classification, eligibility, exclusion reason, and a link
to the sub-work-item it became). The sub-work-item itself already exists
as investigation_targets.discovered_from_target_id. This migration fills
only what the pipeline still lacks:

  parent_work_item_id  The parent Work Item the link was discovered under.
                       Previously reachable only by joining through the
                       external job; a direct column makes "every link
                       found under Work Item X" a single indexed lookup,
                       and does not depend on a job existing. Backfilled
                       from each row's job, then made NOT NULL -- every
                       existing row has one.
  indicator_id         The canonical investigation target (the existing
                       indicators table -- NOT a new canonical system).
                       Nullable: a filtered link has no investigation
                       target. Backfilled from the linked sub-work-item.
  updated_at           Row audit timestamp.

Indexes added for the lookups the pipeline makes: by parent, by
sub-work-item (that foreign key had no index at all), by canonical target,
by normalized URL, and by classification + eligibility.

Deliberately NOT added: any unique constraint on the URL. The existing
(external_job_id, normalized_value) constraint stays -- it is scoped to one
job, so the same URL can still be discovered under many parent
investigations, as it legitimately is.

Additive and reversible. No existing column is renamed or retyped, and
no existing row loses any data.

Revision ID: 0059_discovered_link_parent
Revises: 0058_complaint_override
Create Date: 2026-09-22 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID as PGUUID

revision: str = "0059_discovered_link_parent"
down_revision: str | None = "0058_complaint_override"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE = "telegram_evidence_urls"


def upgrade() -> None:
    op.add_column(_TABLE, sa.Column("parent_work_item_id", PGUUID(as_uuid=True), nullable=True))
    op.add_column(_TABLE, sa.Column("indicator_id", PGUUID(as_uuid=True), nullable=True))
    op.add_column(
        _TABLE,
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )

    # Every existing row was written by a Telegram job, and that job's
    # Work Item IS the parent -- so the backfill is exact, not a guess.
    op.execute(
        f"""
        UPDATE {_TABLE} AS link
           SET parent_work_item_id = job.investigation_target_id
          FROM external_processing_jobs AS job
         WHERE job.id = link.external_job_id
        """
    )
    # Canonical target from the sub-work-item the link became, if any.
    op.execute(
        f"""
        UPDATE {_TABLE} AS link
           SET indicator_id = target.indicator_id
          FROM investigation_targets AS target
         WHERE target.id = link.investigation_target_id
           AND target.indicator_id IS NOT NULL
        """
    )
    op.alter_column(_TABLE, "parent_work_item_id", nullable=False)

    # CASCADE matches complaint_id and external_job_id on this table: the
    # link is evidence ABOUT the parent and means nothing without it.
    op.create_foreign_key(
        "fk_evidence_urls_parent_work_item", _TABLE, "investigation_targets",
        ["parent_work_item_id"], ["id"], ondelete="CASCADE",
    )
    # SET NULL: losing a canonical target must never delete the evidence.
    op.create_foreign_key(
        "fk_evidence_urls_indicator", _TABLE, "indicators",
        ["indicator_id"], ["id"], ondelete="SET NULL",
    )

    op.create_index("ix_evidence_urls_parent", _TABLE, ["parent_work_item_id"])
    op.create_index("ix_evidence_urls_sub_work_item", _TABLE, ["investigation_target_id"])
    op.create_index("ix_evidence_urls_indicator", _TABLE, ["indicator_id"])
    op.create_index("ix_evidence_urls_normalized", _TABLE, ["normalized_value"])
    op.create_index("ix_evidence_urls_classification", _TABLE, ["classification", "is_dispatchable"])


def downgrade() -> None:
    op.drop_index("ix_evidence_urls_classification", table_name=_TABLE)
    op.drop_index("ix_evidence_urls_normalized", table_name=_TABLE)
    op.drop_index("ix_evidence_urls_indicator", table_name=_TABLE)
    op.drop_index("ix_evidence_urls_sub_work_item", table_name=_TABLE)
    op.drop_index("ix_evidence_urls_parent", table_name=_TABLE)
    op.drop_constraint("fk_evidence_urls_indicator", _TABLE, type_="foreignkey")
    op.drop_constraint("fk_evidence_urls_parent_work_item", _TABLE, type_="foreignkey")
    op.drop_column(_TABLE, "updated_at")
    op.drop_column(_TABLE, "indicator_id")
    op.drop_column(_TABLE, "parent_work_item_id")
