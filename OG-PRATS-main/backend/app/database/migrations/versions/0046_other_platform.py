"""Allow 'other' as a valid platform and indicator_type.

Two existing CHECK constraints enumerate the allowed values and both
need the same new option added:

- investigation_targets.platform (a Work Item's platform)
- indicators.indicator_type (the canonical target-identity registry
  duplicate detection and normalization both key off)

Purely additive -- no existing row's platform/indicator_type changes,
and nothing that was valid before stops being valid. A CHECK constraint
can't be altered in place in Postgres, so each is dropped and
re-created with the widened list.

Revision ID: 0046_other_platform
Revises: 0045_report_link_co_submission
Create Date: 2026-09-03 00:00:00
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0046_other_platform"
down_revision: str | None = "0045_report_link_co_submission"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TARGET_CONSTRAINT = "ck_investigation_targets_investigation_targets_platform_valid"
_INDICATOR_CONSTRAINT = "ck_indicators_indicators_type_valid"


def upgrade() -> None:
    op.drop_constraint(op.f(_TARGET_CONSTRAINT), "investigation_targets", type_="check")
    op.create_check_constraint(
        op.f(_TARGET_CONSTRAINT), "investigation_targets",
        "platform IN ('website', 'telegram', 'android', 'ios', 'other')",
    )

    op.drop_constraint(op.f(_INDICATOR_CONSTRAINT), "indicators", type_="check")
    op.create_check_constraint(
        op.f(_INDICATOR_CONSTRAINT), "indicators",
        "indicator_type IN ('website', 'telegram', 'android', 'ios', 'game_name', 'other')",
    )


def downgrade() -> None:
    op.drop_constraint(op.f(_INDICATOR_CONSTRAINT), "indicators", type_="check")
    op.create_check_constraint(
        op.f(_INDICATOR_CONSTRAINT), "indicators",
        "indicator_type IN ('website', 'telegram', 'android', 'ios', 'game_name')",
    )

    op.drop_constraint(op.f(_TARGET_CONSTRAINT), "investigation_targets", type_="check")
    op.create_check_constraint(
        op.f(_TARGET_CONSTRAINT), "investigation_targets",
        "platform IN ('website', 'telegram', 'android', 'ios')",
    )
