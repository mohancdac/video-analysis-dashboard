"""RBAC foundation: refresh tokens, target assignment, and the two system roles.

Revision ID: 0007_rbac_foundation
Revises: 0006_report_link_analyst
Create Date: 2026-08-05 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0007_rbac_foundation"
down_revision: str | None = "0006_report_link_analyst"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # --- exactly two system roles; safe to re-run --- #
    op.execute(
        """
        INSERT INTO roles (id, code, name, description, is_system)
        VALUES
            (gen_random_uuid(), 'admin', 'Admin', 'Full administrative access to the complaint operations tool.', true),
            (gen_random_uuid(), 'analyst', 'Analyst', 'Works only the investigation targets assigned to them.', true)
        ON CONFLICT (lower(code)) WHERE deleted_at IS NULL DO NOTHING
        """
    )

    # --- refresh_tokens (enables real logout/revocation for JWT auth) --- #
    op.create_table(
        "refresh_tokens",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_refresh_tokens_user_id_users", ondelete="CASCADE"),
        sa.UniqueConstraint("token_hash", name="uq_refresh_tokens_token_hash"),
        sa.PrimaryKeyConstraint("id", name="pk_refresh_tokens"),
    )
    op.create_index("ix_refresh_tokens_user_id", "refresh_tokens", ["user_id"])

    # --- investigation_targets.assigned_to_user_id (one analyst per target) --- #
    op.add_column(
        "investigation_targets",
        sa.Column("assigned_to_user_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.create_foreign_key(
        "fk_investigation_targets_assigned_to_user_id_users",
        "investigation_targets", "users", ["assigned_to_user_id"], ["id"], ondelete="SET NULL",
    )
    op.create_index(
        "ix_investigation_targets_assigned_to_active", "investigation_targets", ["assigned_to_user_id"],
        postgresql_where=sa.text("deleted_at IS NULL"),
    )


def downgrade() -> None:
    op.drop_index("ix_investigation_targets_assigned_to_active", table_name="investigation_targets")
    op.drop_constraint(
        "fk_investigation_targets_assigned_to_user_id_users", "investigation_targets", type_="foreignkey"
    )
    op.drop_column("investigation_targets", "assigned_to_user_id")

    op.drop_index("ix_refresh_tokens_user_id", table_name="refresh_tokens")
    op.drop_table("refresh_tokens")

    op.execute("DELETE FROM roles WHERE code IN ('admin', 'analyst') AND is_system = true")
