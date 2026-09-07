"""Create the Phase 1 database foundation.

Revision ID: 0001_database_foundation
Revises:
Create Date: 2026-07-30 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001_database_foundation"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create the Phase 1 PostgreSQL tables, constraints, and indexes."""

    op.execute("CREATE EXTENSION IF NOT EXISTS pgcrypto")

    op.create_table(
        "roles",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("code", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("is_system", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("btrim(code) <> ''", name="roles_code_not_blank"),
        sa.CheckConstraint("btrim(name) <> ''", name="roles_name_not_blank"),
        sa.PrimaryKeyConstraint("id", name="pk_roles"),
    )
    op.create_index(
        "uq_roles_code_active", "roles", [sa.text("lower(code)")], unique=True,
        postgresql_where=sa.text("deleted_at IS NULL")
    )
    op.create_index(
        "uq_roles_name_active", "roles", [sa.text("lower(name)")], unique=True,
        postgresql_where=sa.text("deleted_at IS NULL")
    )

    op.create_table(
        "users",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("role_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("username", sa.String(length=100), nullable=False),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("full_name", sa.String(length=200), nullable=False),
        sa.Column("password_hash", sa.Text(), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("btrim(username) <> ''", name="users_username_not_blank"),
        sa.CheckConstraint("btrim(email) <> ''", name="users_email_not_blank"),
        sa.CheckConstraint("btrim(full_name) <> ''", name="users_full_name_not_blank"),
        sa.ForeignKeyConstraint(["role_id"], ["roles.id"], name="fk_users_role_id_roles", ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id", name="pk_users"),
    )
    op.create_index(
        "uq_users_username_active", "users", [sa.text("lower(username)")], unique=True,
        postgresql_where=sa.text("deleted_at IS NULL")
    )
    op.create_index(
        "uq_users_email_active", "users", [sa.text("lower(email)")], unique=True,
        postgresql_where=sa.text("deleted_at IS NULL")
    )

    op.create_table(
        "complaints",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("complaint_number", sa.String(length=100), nullable=False),
        sa.Column("received_date", sa.Date(), nullable=False),
        sa.Column("title", sa.String(length=500), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=30), server_default=sa.text("'active'"), nullable=False),
        sa.Column("created_by_user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("btrim(complaint_number) <> ''", name="complaints_number_not_blank"),
        sa.CheckConstraint("status IN ('active', 'closed', 'archived')", name="complaints_status_valid"),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"], ["users.id"], name="fk_complaints_created_by_user_id_users", ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_complaints"),
    )
    op.create_index(
        "uq_complaints_number_active", "complaints", ["complaint_number"], unique=True,
        postgresql_where=sa.text("deleted_at IS NULL")
    )
    op.create_index(
        "ix_complaints_received_date_active", "complaints", ["received_date"],
        postgresql_where=sa.text("deleted_at IS NULL")
    )
    op.create_index(
        "ix_complaints_created_by_active", "complaints", ["created_by_user_id"],
        postgresql_where=sa.text("deleted_at IS NULL")
    )

    op.create_table(
        "reports",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("complaint_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("report_name", sa.Text(), nullable=False),
        sa.Column("report_submission_date", sa.Date(), nullable=True),
        sa.Column("uploaded_by_user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("file_type", sa.String(length=10), nullable=False),
        sa.Column("mime_type", sa.String(length=150), nullable=False),
        sa.Column("storage_path", sa.Text(), nullable=False),
        sa.Column("file_size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("checksum_sha256", sa.String(length=64), nullable=True),
        sa.Column("extracted_text", sa.Text(), nullable=True),
        sa.Column("extraction_status", sa.String(length=30), server_default=sa.text("'pending'"), nullable=False),
        sa.Column("extraction_error", sa.Text(), nullable=True),
        sa.Column("extracted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("extractor_version", sa.String(length=100), nullable=True),
        sa.Column("index_status", sa.String(length=30), server_default=sa.text("'pending'"), nullable=False),
        sa.Column("indexed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("btrim(report_name) <> ''", name="reports_name_not_blank"),
        sa.CheckConstraint("file_type IN ('pdf', 'docx')", name="reports_file_type_valid"),
        sa.CheckConstraint("file_size_bytes >= 0", name="reports_file_size_nonnegative"),
        sa.CheckConstraint(
            "checksum_sha256 IS NULL OR checksum_sha256 ~ '^[0-9a-f]{64}$'",
            name="reports_checksum_sha256_valid",
        ),
        sa.CheckConstraint(
            "extraction_status IN ('pending', 'processing', 'completed', 'failed')",
            name="reports_extraction_status_valid",
        ),
        sa.CheckConstraint("index_status IN ('pending', 'indexed', 'failed')", name="reports_index_status_valid"),
        sa.CheckConstraint(
            "index_status <> 'indexed' OR extraction_status = 'completed'",
            name="reports_index_requires_extraction",
        ),
        sa.ForeignKeyConstraint(["complaint_id"], ["complaints.id"], name="fk_reports_complaint_id_complaints", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["uploaded_by_user_id"], ["users.id"], name="fk_reports_uploaded_by_user_id_users", ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id", name="pk_reports"),
        sa.UniqueConstraint("storage_path", name="uq_reports_storage_path"),
    )
    op.create_index("ix_reports_complaint_created_active", "reports", ["complaint_id", "created_at"], postgresql_where=sa.text("deleted_at IS NULL"))
    op.create_index("ix_reports_uploaded_by_created_active", "reports", ["uploaded_by_user_id", "created_at"], postgresql_where=sa.text("deleted_at IS NULL"))
    op.create_index("ix_reports_submission_date_active", "reports", ["report_submission_date"], postgresql_where=sa.text("deleted_at IS NULL"))
    op.create_index("ix_reports_checksum_active", "reports", ["checksum_sha256"], postgresql_where=sa.text("checksum_sha256 IS NOT NULL AND deleted_at IS NULL"))

    op.create_table(
        "activity_logs",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("actor_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("action", sa.String(length=100), nullable=False),
        sa.Column("entity_type", sa.String(length=100), nullable=False),
        sa.Column("entity_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("request_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("ip_address", postgresql.INET(), nullable=True),
        sa.Column("user_agent", sa.Text(), nullable=True),
        sa.Column("details", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("success", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.CheckConstraint("btrim(action) <> ''", name="activity_logs_action_not_blank"),
        sa.CheckConstraint("btrim(entity_type) <> ''", name="activity_logs_entity_type_not_blank"),
        sa.ForeignKeyConstraint(["actor_user_id"], ["users.id"], name="fk_activity_logs_actor_user_id_users", ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name="pk_activity_logs"),
    )
    op.create_index("ix_activity_logs_occurred_at", "activity_logs", ["occurred_at"])
    op.create_index("ix_activity_logs_actor_occurred_at", "activity_logs", ["actor_user_id", "occurred_at"])
    op.create_index("ix_activity_logs_entity_occurred_at", "activity_logs", ["entity_type", "entity_id", "occurred_at"])
    op.create_index("ix_activity_logs_action_occurred_at", "activity_logs", ["action", "occurred_at"])


def downgrade() -> None:
    """Drop the Phase 1 database foundation tables in dependency order."""

    op.drop_table("activity_logs")
    op.drop_table("reports")
    op.drop_table("complaints")
    op.drop_table("users")
    op.drop_table("roles")
