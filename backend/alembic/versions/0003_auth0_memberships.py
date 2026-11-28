"""Add Auth0 user profiles, local organization memberships, and actor subjects."""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0003_auth0_memberships"
down_revision: Union[str, None] = "0002_organization_foundations"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.String(64), nullable=False),
        sa.Column("auth0_sub", sa.String(255), nullable=False),
        sa.Column("email", sa.String(320), nullable=True),
        sa.Column("display_name", sa.String(256), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("auth0_sub", name="uq_users_auth0_sub"),
    )
    op.create_table(
        "organization_memberships",
        sa.Column("id", sa.String(64), nullable=False),
        sa.Column("user_id", sa.String(64), nullable=False),
        sa.Column("organization_id", sa.String(64), nullable=False),
        sa.Column("role", sa.String(16), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint("role IN ('owner', 'admin', 'member')", name="ck_membership_role"),
        sa.CheckConstraint("status IN ('active', 'disabled')", name="ck_membership_status"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "organization_id", name="uq_membership_user_organization"),
    )
    op.create_index("ix_organization_memberships_user_id", "organization_memberships", ["user_id"])
    op.create_index("ix_organization_memberships_organization_id", "organization_memberships", ["organization_id"])
    op.create_index("ix_organization_memberships_status", "organization_memberships", ["status"])

    with op.batch_alter_table("investigations", recreate="always") as batch:
        batch.add_column(sa.Column("requested_by", sa.String(255), nullable=True))
        batch.create_index("ix_investigations_requested_by", ["requested_by"])
    with op.batch_alter_table("audit_logs", recreate="always") as batch:
        batch.add_column(sa.Column("actor_subject", sa.String(255), nullable=True))
        batch.alter_column("actor", existing_type=sa.String(128), type_=sa.String(255), nullable=False)
        batch.create_index("ix_audit_logs_actor_subject", ["actor_subject"])
    with op.batch_alter_table("approvals", recreate="always") as batch:
        batch.alter_column("decided_by", existing_type=sa.String(128), type_=sa.String(255), nullable=True)
    with op.batch_alter_table("feature_proposals", recreate="always") as batch:
        batch.alter_column("requested_by", existing_type=sa.String(128), type_=sa.String(255), nullable=False)
        batch.alter_column("decided_by", existing_type=sa.String(128), type_=sa.String(255), nullable=True)
        batch.create_index("ix_feature_proposals_requested_by", ["requested_by"])

    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        violations = bind.exec_driver_sql("PRAGMA foreign_key_check").fetchall()
        if violations:
            raise RuntimeError(f"Auth0 membership migration produced foreign-key violations: {violations!r}")


def downgrade() -> None:
    bind = op.get_bind()
    memberships = bind.execute(sa.text("SELECT COUNT(*) FROM organization_memberships")).scalar_one()
    users = bind.execute(sa.text("SELECT COUNT(*) FROM users")).scalar_one()
    actor_subjects = bind.execute(sa.text("SELECT COUNT(*) FROM audit_logs WHERE actor_subject IS NOT NULL")).scalar_one()
    investigation_actors = bind.execute(sa.text("SELECT COUNT(*) FROM investigations WHERE requested_by IS NOT NULL")).scalar_one()
    if memberships or users or actor_subjects or investigation_actors:
        raise RuntimeError(
            "Refusing to remove Phase 4B identity data. Export or explicitly resolve users, memberships, "
            "and verified actor fields before downgrading."
        )

    with op.batch_alter_table("feature_proposals", recreate="always") as batch:
        batch.drop_index("ix_feature_proposals_requested_by")
        batch.alter_column("requested_by", existing_type=sa.String(255), type_=sa.String(128), nullable=False)
        batch.alter_column("decided_by", existing_type=sa.String(255), type_=sa.String(128), nullable=True)
    with op.batch_alter_table("approvals", recreate="always") as batch:
        batch.alter_column("decided_by", existing_type=sa.String(255), type_=sa.String(128), nullable=True)
    with op.batch_alter_table("audit_logs", recreate="always") as batch:
        batch.drop_index("ix_audit_logs_actor_subject")
        batch.drop_column("actor_subject")
        batch.alter_column("actor", existing_type=sa.String(255), type_=sa.String(128), nullable=False)
    with op.batch_alter_table("investigations", recreate="always") as batch:
        batch.drop_index("ix_investigations_requested_by")
        batch.drop_column("requested_by")

    op.drop_index("ix_organization_memberships_status", table_name="organization_memberships")
    op.drop_index("ix_organization_memberships_organization_id", table_name="organization_memberships")
    op.drop_index("ix_organization_memberships_user_id", table_name="organization_memberships")
    op.drop_table("organization_memberships")
    op.drop_table("users")
