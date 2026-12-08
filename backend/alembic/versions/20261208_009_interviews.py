"""Add interview scheduling and feedback.

Revision ID: 20261208_009
Revises: 20261205_008
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "20261208_009"
down_revision: Union[str, None] = "20261205_008"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

interview_type = postgresql.ENUM(
    "video", "onsite", "phone", "other", name="interview_type", create_type=False
)
interview_status = postgresql.ENUM(
    "scheduled", "completed", "cancelled", name="interview_status", create_type=False
)


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        interview_type.create(bind, checkfirst=True)
        interview_status.create(bind, checkfirst=True)

    op.create_table(
        "interviews",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("application_id", sa.String(length=36), nullable=False),
        sa.Column("interviewer_user_id", sa.String(length=36), nullable=False),
        sa.Column("created_by_user_id", sa.String(length=36), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("interview_type", interview_type, nullable=False),
        sa.Column(
            "status",
            interview_status,
            server_default=sa.text("'scheduled'"),
            nullable=False,
        ),
        sa.Column("scheduled_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("scheduled_end", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "timezone",
            sa.String(length=64),
            server_default=sa.text("'UTC'"),
            nullable=False,
        ),
        sa.Column("meeting_url", sa.String(length=2048), nullable=True),
        sa.Column("location", sa.String(length=255), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "scheduled_end > scheduled_start",
            name="ck_interview_end_after_start",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "application_id"],
            ["applications.organization_id", "applications.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["interviewer_user_id"],
            ["users.id"],
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"],
            ["users.id"],
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("organization_id", "id", name="uq_interview_org_id"),
    )
    op.create_index(
        "ix_interviews_org_scheduled_start",
        "interviews",
        ["organization_id", "scheduled_start"],
    )
    op.create_index(
        "ix_interviews_org_interviewer_start",
        "interviews",
        ["organization_id", "interviewer_user_id", "scheduled_start"],
    )

    op.create_table(
        "interview_feedback",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("interview_id", sa.String(length=36), nullable=False),
        sa.Column("submitted_by_user_id", sa.String(length=36), nullable=False),
        sa.Column("rating", sa.Integer(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "rating >= 1 AND rating <= 5",
            name="ck_interview_feedback_rating",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "interview_id"],
            ["interviews.organization_id", "interviews.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["submitted_by_user_id"],
            ["users.id"],
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "organization_id",
            "interview_id",
            "submitted_by_user_id",
            name="uq_interview_feedback_submitter",
        ),
    )
    op.create_index(
        "ix_interview_feedback_org_interview",
        "interview_feedback",
        ["organization_id", "interview_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_interview_feedback_org_interview", table_name="interview_feedback")
    op.drop_table("interview_feedback")
    op.drop_index("ix_interviews_org_interviewer_start", table_name="interviews")
    op.drop_index("ix_interviews_org_scheduled_start", table_name="interviews")
    op.drop_table("interviews")
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        interview_status.drop(bind, checkfirst=True)
        interview_type.drop(bind, checkfirst=True)
