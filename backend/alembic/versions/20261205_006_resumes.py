"""Add secure, tenant-scoped resume metadata.

Revision ID: 20261205_006
Revises: 20261205_005
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "20261205_006"
down_revision: Union[str, None] = "20261205_005"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

resume_file_type = postgresql.ENUM("pdf", "docx", name="resume_file_type", create_type=False)
resume_upload_status = postgresql.ENUM(
    "uploading",
    "available",
    "failed",
    "delete_pending",
    "deleted",
    name="resume_upload_status",
    create_type=False,
)
resume_processing_status = postgresql.ENUM(
    "not_started",
    "queued",
    "processing",
    "completed",
    "failed",
    name="resume_processing_status",
    create_type=False,
)


def upgrade() -> None:
    bind = op.get_bind()
    resume_file_type.create(bind, checkfirst=True)
    resume_upload_status.create(bind, checkfirst=True)
    resume_processing_status.create(bind, checkfirst=True)

    op.create_table(
        "resumes",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("candidate_id", sa.String(length=36), nullable=False),
        sa.Column("uploaded_by_id", sa.String(length=36), nullable=False),
        sa.Column("original_filename", sa.String(length=255), nullable=False),
        sa.Column("storage_key", sa.String(length=512), nullable=False),
        sa.Column("file_type", resume_file_type, nullable=False),
        sa.Column("file_size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("upload_status", resume_upload_status, nullable=False, server_default="uploading"),
        sa.Column(
            "processing_status",
            resume_processing_status,
            nullable=False,
            server_default="not_started",
        ),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("uploaded_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("file_size_bytes > 0", name="ck_resume_file_size_positive"),
        sa.CheckConstraint("version_number > 0", name="ck_resume_version_positive"),
        sa.CheckConstraint(
            "NOT is_active OR (upload_status = 'available' AND deleted_at IS NULL)",
            name="ck_resume_active_available",
        ),
        sa.CheckConstraint(
            "(deleted_at IS NULL AND upload_status NOT IN ('delete_pending', 'deleted')) OR "
            "(deleted_at IS NOT NULL AND upload_status IN ('delete_pending', 'deleted'))",
            name="ck_resume_deleted_status",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"], ["organizations.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "candidate_id"],
            ["candidates.organization_id", "candidates.id"],
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(["uploaded_by_id"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("storage_key", name="uq_resume_storage_key"),
        sa.UniqueConstraint(
            "organization_id",
            "candidate_id",
            "version_number",
            name="uq_resume_candidate_version",
        ),
    )
    op.create_index(
        "uq_resume_active_candidate",
        "resumes",
        ["organization_id", "candidate_id"],
        unique=True,
        postgresql_where=sa.text("is_active IS TRUE AND deleted_at IS NULL"),
    )
    op.create_index(
        "ix_resumes_org_candidate", "resumes", ["organization_id", "candidate_id"]
    )
    op.create_index("ix_resumes_upload_status", "resumes", ["upload_status"])
    op.create_index("ix_resumes_uploaded_at", "resumes", ["uploaded_at"])


def downgrade() -> None:
    op.drop_index("ix_resumes_uploaded_at", table_name="resumes")
    op.drop_index("ix_resumes_upload_status", table_name="resumes")
    op.drop_index("ix_resumes_org_candidate", table_name="resumes")
    op.drop_index("uq_resume_active_candidate", table_name="resumes")
    op.drop_table("resumes")
    resume_processing_status.drop(op.get_bind(), checkfirst=True)
    resume_upload_status.drop(op.get_bind(), checkfirst=True)
    resume_file_type.drop(op.get_bind(), checkfirst=True)
