"""Add resume parsing attempts and canonical candidate certifications.

Revision ID: 20261205_008
Revises: 20261205_007
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "20261205_008"
down_revision: Union[str, None] = "20261205_007"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

resume_parse_status = postgresql.ENUM(
    "queued",
    "processing",
    "completed",
    "failed",
    name="resume_parse_status",
    create_type=False,
)
json_data = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    bind = op.get_bind()
    resume_parse_status.create(bind, checkfirst=True)

    op.create_unique_constraint("uq_resume_org_id", "resumes", ["organization_id", "id"])

    op.add_column("candidate_educations", sa.Column("grade", sa.String(length=100), nullable=True))
    op.add_column(
        "candidate_experiences",
        sa.Column(
            "technologies",
            sa.JSON(),
            nullable=False,
            server_default=sa.text("'[]'"),
        ),
    )
    op.create_table(
        "candidate_certifications",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("candidate_id", sa.String(length=36), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("normalized_name", sa.String(length=255), nullable=False),
        sa.Column("issuer", sa.String(length=255), nullable=True),
        sa.Column(
            "normalized_issuer",
            sa.String(length=255),
            nullable=False,
            server_default=sa.text("''"),
        ),
        sa.Column("issued_date", sa.Date(), nullable=True),
        sa.ForeignKeyConstraint(
            ["organization_id", "candidate_id"],
            ["candidates.organization_id", "candidates.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "organization_id",
            "candidate_id",
            "normalized_name",
            "normalized_issuer",
            name="uq_candidate_certification",
        ),
    )
    op.create_index(
        "ix_candidate_certifications_organization_id",
        "candidate_certifications",
        ["organization_id"],
    )
    op.create_index(
        "ix_candidate_certifications_candidate_id",
        "candidate_certifications",
        ["candidate_id"],
    )

    op.create_table(
        "resume_parse_attempts",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("resume_id", sa.String(length=36), nullable=False),
        sa.Column("requested_by_id", sa.String(length=36), nullable=False),
        sa.Column("attempt_number", sa.Integer(), nullable=False),
        sa.Column("status", resume_parse_status, nullable=False),
        sa.Column("parser_version", sa.String(length=100), nullable=False),
        sa.Column("processing_token", sa.String(length=36), nullable=True),
        sa.Column(
            "queued_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("extracted_data", json_data, nullable=True),
        sa.Column("reviewed_by_id", sa.String(length=36), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("accepted_fields", sa.JSON(), nullable=True),
        sa.CheckConstraint("attempt_number > 0", name="ck_resume_parse_attempt_positive"),
        sa.ForeignKeyConstraint(
            ["organization_id", "resume_id"],
            ["resumes.organization_id", "resumes.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["requested_by_id"],
            ["users.id"],
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["reviewed_by_id"],
            ["users.id"],
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "organization_id",
            "resume_id",
            "attempt_number",
            name="uq_resume_parse_attempt_number",
        ),
    )
    op.create_index(
        "uq_resume_parse_active_attempt",
        "resume_parse_attempts",
        ["organization_id", "resume_id"],
        unique=True,
        postgresql_where=sa.text("status IN ('queued', 'processing')"),
        sqlite_where=sa.text("status IN ('queued', 'processing')"),
    )
    op.create_index(
        "ix_resume_parse_attempt_org_resume",
        "resume_parse_attempts",
        ["organization_id", "resume_id"],
    )
    op.create_index(
        "ix_resume_parse_attempt_status",
        "resume_parse_attempts",
        ["status"],
    )


def downgrade() -> None:
    op.drop_index("ix_resume_parse_attempt_status", table_name="resume_parse_attempts")
    op.drop_index("ix_resume_parse_attempt_org_resume", table_name="resume_parse_attempts")
    op.drop_index("uq_resume_parse_active_attempt", table_name="resume_parse_attempts")
    op.drop_table("resume_parse_attempts")
    op.drop_index(
        "ix_candidate_certifications_candidate_id",
        table_name="candidate_certifications",
    )
    op.drop_index(
        "ix_candidate_certifications_organization_id",
        table_name="candidate_certifications",
    )
    op.drop_table("candidate_certifications")
    op.drop_column("candidate_experiences", "technologies")
    op.drop_column("candidate_educations", "grade")
    op.drop_constraint("uq_resume_org_id", "resumes", type_="unique")
    resume_parse_status.drop(op.get_bind(), checkfirst=True)
