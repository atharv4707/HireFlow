"""Support organization-aware candidate onboarding.

Revision ID: 20261205_005
Revises: 20261204_004
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "20261205_005"
down_revision: Union[str, None] = "20261204_004"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("organizations", sa.Column("public_slug", sa.String(length=80), nullable=True))
    op.execute(
        "UPDATE organizations "
        "SET public_slug = 'org-' || replace(id, '-', '') "
        "WHERE public_slug IS NULL"
    )
    op.alter_column("organizations", "public_slug", nullable=False)
    op.create_unique_constraint("uq_organizations_public_slug", "organizations", ["public_slug"])

    op.add_column(
        "candidates",
        sa.Column("account_linked_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "candidates",
        sa.Column("account_linked_by_id", sa.String(length=36), nullable=True),
    )
    op.create_foreign_key(
        "fk_candidates_account_linked_by_id_users",
        "candidates",
        "users",
        ["account_linked_by_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.execute(
        "UPDATE candidates "
        "SET account_linked_at = created_at, account_linked_by_id = created_by_id "
        "WHERE user_id IS NOT NULL"
    )
    op.drop_constraint("uq_candidate_user_id", "candidates", type_="unique")
    op.create_unique_constraint(
        "uq_candidate_org_user", "candidates", ["organization_id", "user_id"]
    )
    op.create_check_constraint(
        "ck_candidate_account_link_audit",
        "candidates",
        "user_id IS NULL OR "
        "(account_linked_at IS NOT NULL AND account_linked_by_id IS NOT NULL)",
    )


def downgrade() -> None:
    op.drop_constraint("ck_candidate_account_link_audit", "candidates", type_="check")
    op.drop_constraint("uq_candidate_org_user", "candidates", type_="unique")
    op.create_unique_constraint("uq_candidate_user_id", "candidates", ["user_id"])
    op.drop_constraint("fk_candidates_account_linked_by_id_users", "candidates", type_="foreignkey")
    op.drop_column("candidates", "account_linked_by_id")
    op.drop_column("candidates", "account_linked_at")
    op.drop_constraint("uq_organizations_public_slug", "organizations", type_="unique")
    op.drop_column("organizations", "public_slug")
