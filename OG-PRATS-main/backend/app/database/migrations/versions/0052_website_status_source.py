"""Add investigation_targets.website_status_source.

Records WHO last set website_status: "analyst" (a person decided) or
"auto" (a Re-Resolution check decided).

Without it, the re-verification engine could not tell its own earlier
verdict from a person's deliberate decision. So when an analyst marked a
website Not Available and the site later responded to an automated check,
the engine treated it as a "recovery", flipped the status back to
Reachable, and derive_target_status then reset the Work Item to Pending
-- silently discarding the analyst's decision on every restart.

Purely additive: a nullable column, no existing row changes. Existing
rows stay NULL, which is treated as "auto" -- the conservative reading,
since an analyst decision made before this column existed is
indistinguishable from an automated one and this migration must not
invent provenance it cannot know.

Revision ID: 0052_website_status_source
Revises: 0051_telegram_evidence_urls
Create Date: 2026-09-09
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0052_website_status_source"
down_revision: str | None = "0051_telegram_evidence_urls"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "investigation_targets",
        sa.Column("website_status_source", sa.String(length=20), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("investigation_targets", "website_status_source")
