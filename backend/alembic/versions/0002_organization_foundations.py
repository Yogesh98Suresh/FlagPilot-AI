"""Add local organization ownership and race-safe pending proposal dedupe."""

from datetime import datetime, timezone
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

from app.core.proposal_dedupe import proposal_dedupe_key
from app.models.db_models import LOCAL_ORGANIZATION_ID

revision: str = "0002_organization_foundations"
down_revision: Union[str, None] = "0001_initial_schema"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TENANT_TABLES = ("investigations", "approvals", "feature_proposals", "audit_logs")


def upgrade() -> None:
    bind = op.get_bind()
    op.create_table(
        "organizations",
        sa.Column("id", sa.String(64), nullable=False),
        sa.Column("slug", sa.String(80), nullable=False),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("slug", name="uq_organizations_slug"),
    )
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    bind.execute(
        sa.text(
            "INSERT INTO organizations (id, slug, name, created_at, updated_at) "
            "VALUES (:id, :slug, :name, :created_at, :updated_at)"
        ),
        {
            "id": LOCAL_ORGANIZATION_ID,
            "slug": "local-development",
            "name": "Local Development",
            "created_at": now,
            "updated_at": now,
        },
    )

    for table in TENANT_TABLES:
        with op.batch_alter_table(table) as batch:
            batch.add_column(sa.Column("organization_id", sa.String(64), nullable=True))
            if table == "feature_proposals":
                batch.add_column(sa.Column("dedupe_key", sa.String(64), nullable=True))
        bind.execute(
            sa.text(f"UPDATE {table} SET organization_id = :org_id WHERE organization_id IS NULL"),
            {"org_id": LOCAL_ORGANIZATION_ID},
        )

    # Fingerprint every existing proposal so pending duplicates are blocked at the DB boundary too.
    proposals = sa.Table("feature_proposals", sa.MetaData(), autoload_with=bind)
    proposal_rows = bind.execute(sa.select(proposals)).mappings().all()
    fingerprints: dict[str, list[str]] = {}
    for row in proposal_rows:
        key = proposal_dedupe_key(
            organization_id=row["organization_id"],
            project_id=row["project_id"],
            feature_id=row["feature_id"],
            environment_key=row["environment_key"],
            change_enabled=bool(row["change_enabled"]),
            proposed_enabled=row["proposed_enabled"],
            change_value=bool(row["change_value"]),
            proposed_value=row["proposed_value_json"],
        )
        bind.execute(
            proposals.update().where(proposals.c.id == row["id"]).values(dedupe_key=key)
        )
        if row["status"] == "pending":
            fingerprints.setdefault(key, []).append(row["id"])
    collisions = [ids for ids in fingerprints.values() if len(ids) > 1]
    if collisions:
        raise RuntimeError(
            "Cannot add the pending-proposal uniqueness index; resolve identical pending proposals first: "
            + repr(collisions)
        )

    for table in TENANT_TABLES:
        with op.batch_alter_table(table, recreate="always") as batch:
            batch.alter_column("organization_id", existing_type=sa.String(64), nullable=False)
            batch.create_foreign_key(
                f"fk_{table}_organization_id_organizations",
                "organizations",
                ["organization_id"],
                ["id"],
                ondelete="RESTRICT",
            )
            batch.create_index(f"ix_{table}_organization_id", ["organization_id"])

    op.create_index(
        "uq_feature_proposals_pending_dedupe_key",
        "feature_proposals",
        ["dedupe_key"],
        unique=True,
        sqlite_where=sa.text("status = 'pending' AND dedupe_key IS NOT NULL"),
        postgresql_where=sa.text("status = 'pending' AND dedupe_key IS NOT NULL"),
    )

    if bind.dialect.name == "sqlite":
        violations = bind.exec_driver_sql("PRAGMA foreign_key_check").fetchall()
        if violations:
            raise RuntimeError(f"Tenant migration produced foreign-key violations: {violations!r}")


def downgrade() -> None:
    bind = op.get_bind()
    extra_orgs = bind.execute(
        sa.text("SELECT id FROM organizations WHERE id != :local_id"),
        {"local_id": LOCAL_ORGANIZATION_ID},
    ).scalars().all()
    if extra_orgs:
        raise RuntimeError(
            "Refusing to remove organization foundations while non-local organizations exist: "
            + repr(extra_orgs)
        )

    op.drop_index("uq_feature_proposals_pending_dedupe_key", table_name="feature_proposals")
    for table in reversed(TENANT_TABLES):
        with op.batch_alter_table(table, recreate="always") as batch:
            batch.drop_index(f"ix_{table}_organization_id")
            batch.drop_constraint(f"fk_{table}_organization_id_organizations", type_="foreignkey")
            batch.drop_column("organization_id")
            if table == "feature_proposals":
                batch.drop_column("dedupe_key")
    op.drop_table("organizations")
