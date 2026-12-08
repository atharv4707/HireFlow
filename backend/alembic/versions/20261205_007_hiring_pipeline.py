"""Add application pipeline stages, history, notes, and interviewer access.

Revision ID: 20261205_007
Revises: 20261205_006
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "20261205_007"
down_revision: Union[str, None] = "20261205_006"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

application_status = postgresql.ENUM(
    "applied",
    "screening",
    "interview",
    "offer",
    "hired",
    "rejected",
    "withdrawn",
    name="application_status",
    create_type=False,
)


def upgrade() -> None:
    with op.get_context().autocommit_block():
        for value in ("screening", "interview", "offer", "hired", "rejected"):
            op.execute(
                sa.text(
                    "ALTER TYPE application_status "
                    f"ADD VALUE IF NOT EXISTS '{value}' BEFORE 'withdrawn'"
                )
            )

    op.create_unique_constraint("uq_application_org_id", "applications", ["organization_id", "id"])
    op.drop_constraint(
        "ck_application_withdrawal_timestamp",
        "applications",
        type_="check",
    )
    op.create_check_constraint(
        "ck_application_withdrawal_timestamp",
        "applications",
        "(status = 'withdrawn' AND withdrawn_at IS NOT NULL) OR "
        "(status <> 'withdrawn' AND withdrawn_at IS NULL)",
    )

    op.create_table(
        "application_stage_history",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("application_id", sa.String(length=36), nullable=False),
        sa.Column("previous_stage", application_status, nullable=True),
        sa.Column("new_stage", application_status, nullable=False),
        sa.Column("changed_by_user_id", sa.String(length=36), nullable=True),
        sa.Column(
            "changed_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("reason", sa.Text(), nullable=True),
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
            ["changed_by_user_id"],
            ["users.id"],
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_application_stage_history_org_application_changed",
        "application_stage_history",
        ["organization_id", "application_id", "changed_at"],
    )
    op.create_index(
        "ix_application_stage_history_org_stage_changed",
        "application_stage_history",
        ["organization_id", "new_stage", "changed_at"],
    )

    op.execute(
        sa.text(
            "INSERT INTO application_stage_history "
            "(id, organization_id, application_id, previous_stage, new_stage, "
            "changed_by_user_id, changed_at) "
            "SELECT gen_random_uuid()::text, organization_id, id, NULL, 'applied', "
            "created_by_user_id, applied_at FROM applications"
        )
    )
    op.execute(
        sa.text(
            "INSERT INTO application_stage_history "
            "(id, organization_id, application_id, previous_stage, new_stage, "
            "changed_by_user_id, changed_at) "
            "SELECT gen_random_uuid()::text, organization_id, id, 'applied', 'withdrawn', "
            "NULL, withdrawn_at FROM applications WHERE status = 'withdrawn'"
        )
    )

    op.create_table(
        "application_notes",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("application_id", sa.String(length=36), nullable=False),
        sa.Column("author_user_id", sa.String(length=36), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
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
            ["author_user_id"],
            ["users.id"],
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_application_notes_org_application",
        "application_notes",
        ["organization_id", "application_id"],
    )

    op.create_table(
        "application_interviewer_assignments",
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("application_id", sa.String(length=36), nullable=False),
        sa.Column("interviewer_user_id", sa.String(length=36), nullable=False),
        sa.Column("assigned_by_user_id", sa.String(length=36), nullable=False),
        sa.Column(
            "assigned_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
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
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["assigned_by_user_id"],
            ["users.id"],
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint(
            "organization_id",
            "application_id",
            "interviewer_user_id",
        ),
    )
    op.create_index(
        "ix_application_interviewer_assignments_interviewer",
        "application_interviewer_assignments",
        ["organization_id", "interviewer_user_id"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_application_interviewer_assignments_interviewer",
        table_name="application_interviewer_assignments",
    )
    op.drop_table("application_interviewer_assignments")
    op.drop_index("ix_application_notes_org_application", table_name="application_notes")
    op.drop_table("application_notes")
    op.drop_index(
        "ix_application_stage_history_org_stage_changed",
        table_name="application_stage_history",
    )
    op.drop_index(
        "ix_application_stage_history_org_application_changed",
        table_name="application_stage_history",
    )
    op.drop_table("application_stage_history")

    op.drop_constraint(
        "ck_application_withdrawal_timestamp",
        "applications",
        type_="check",
    )
    op.alter_column(
        "applications",
        "status",
        server_default=None,
        existing_type=application_status,
        existing_nullable=False,
    )
    op.execute(
        sa.text(
            "UPDATE applications SET status = 'applied' "
            "WHERE status IN ('screening', 'interview', 'offer', 'hired', 'rejected')"
        )
    )
    op.execute(sa.text("ALTER TYPE application_status RENAME TO application_status_pipeline"))
    old_application_status = postgresql.ENUM(
        "applied",
        "withdrawn",
        name="application_status",
    )
    old_application_status.create(op.get_bind())
    op.alter_column(
        "applications",
        "status",
        type_=old_application_status,
        existing_nullable=False,
        existing_server_default=None,
        postgresql_using="status::text::application_status",
    )
    op.alter_column(
        "applications",
        "status",
        server_default=sa.text("'applied'"),
        existing_type=old_application_status,
        existing_nullable=False,
    )
    op.drop_constraint("uq_application_org_id", "applications", type_="unique")
    op.create_check_constraint(
        "ck_application_withdrawal_timestamp",
        "applications",
        "(status = 'applied' AND withdrawn_at IS NULL) OR "
        "(status = 'withdrawn' AND withdrawn_at IS NOT NULL)",
    )
    op.execute(sa.text("DROP TYPE application_status_pipeline"))
