"""Baseline for the pre-Phase-4A SQLite schema.

Existing databases created before Alembic must be explicitly stamped at this
revision before upgrading. This revision is generated from the schema that
already existed in local development; it intentionally contains no data ops.
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0001_initial_schema"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "investigations",
        sa.Column("id", sa.String(64), nullable=False),
        sa.Column("experiment_id", sa.String(128), nullable=False),
        sa.Column("experiment_name", sa.String(256), nullable=False),
        sa.Column("environment_key", sa.String(128), nullable=False),
        sa.Column("source_mode", sa.String(32), nullable=False),
        sa.Column("trust_verdict", sa.String(64), nullable=False),
        sa.Column("risk_level", sa.String(32), nullable=False),
        sa.Column("confidence_score", sa.Float(), nullable=False),
        sa.Column("findings_count", sa.Integer(), nullable=False),
        sa.Column("payload_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_investigations_experiment_id", "investigations", ["experiment_id"])
    op.create_index("ix_investigations_trust_verdict", "investigations", ["trust_verdict"])
    op.create_index("ix_investigations_risk_level", "investigations", ["risk_level"])
    op.create_index("ix_investigations_created_at", "investigations", ["created_at"])

    op.create_table(
        "approvals",
        sa.Column("id", sa.String(64), nullable=False),
        sa.Column("investigation_id", sa.String(64), nullable=False),
        sa.Column("action_type", sa.String(64), nullable=False),
        sa.Column("title", sa.String(256), nullable=False),
        sa.Column("target_id", sa.String(128), nullable=False),
        sa.Column("environment_key", sa.String(128), nullable=False),
        sa.Column("source_mode", sa.String(32), nullable=False),
        sa.Column("reasoning", sa.Text(), nullable=False),
        sa.Column("expected_impact", sa.Text(), nullable=False),
        sa.Column("supported_for_execution", sa.Boolean(), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("decision_note", sa.Text(), nullable=True),
        sa.Column("decided_by", sa.String(128), nullable=True),
        sa.Column("decided_at", sa.DateTime(), nullable=True),
        sa.Column("execution_result_json", sa.JSON(), nullable=True),
        sa.Column("verified_state_json", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["investigation_id"], ["investigations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_approvals_investigation_id", "approvals", ["investigation_id"])
    op.create_index("ix_approvals_status", "approvals", ["status"])

    op.create_table(
        "audit_logs",
        sa.Column("id", sa.String(64), nullable=False),
        sa.Column("event_type", sa.String(64), nullable=False),
        sa.Column("actor", sa.String(128), nullable=False),
        sa.Column("target_type", sa.String(64), nullable=False),
        sa.Column("target_id", sa.String(128), nullable=False),
        sa.Column("details_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_audit_logs_event_type", "audit_logs", ["event_type"])
    op.create_index("ix_audit_logs_target_id", "audit_logs", ["target_id"])
    op.create_index("ix_audit_logs_created_at", "audit_logs", ["created_at"])

    op.create_table(
        "feature_proposals",
        sa.Column("id", sa.String(64), nullable=False),
        sa.Column("project_id", sa.String(128), nullable=False),
        sa.Column("feature_id", sa.String(128), nullable=False),
        sa.Column("feature_name", sa.String(256), nullable=False),
        sa.Column("feature_type", sa.String(64), nullable=True),
        sa.Column("environment_key", sa.String(128), nullable=False),
        sa.Column("environment_name", sa.String(128), nullable=False),
        sa.Column("feature_state_id", sa.String(128), nullable=True),
        sa.Column("source_mode", sa.String(32), nullable=False),
        sa.Column("baseline_snapshot_json", sa.JSON(), nullable=False),
        sa.Column("change_enabled", sa.Boolean(), nullable=False),
        sa.Column("current_enabled", sa.Boolean(), nullable=True),
        sa.Column("proposed_enabled", sa.Boolean(), nullable=True),
        sa.Column("change_value", sa.Boolean(), nullable=False),
        sa.Column("current_value_json", sa.JSON(), nullable=True),
        sa.Column("proposed_value_json", sa.JSON(), nullable=True),
        sa.Column("validation_status", sa.String(32), nullable=False),
        sa.Column("validation_messages_json", sa.JSON(), nullable=False),
        sa.Column("risk_level", sa.String(32), nullable=False),
        sa.Column("risk_factors_json", sa.JSON(), nullable=False),
        sa.Column("ai_assessment_json", sa.JSON(), nullable=True),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("requested_by", sa.String(128), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("decided_by", sa.String(128), nullable=True),
        sa.Column("decision_note", sa.Text(), nullable=True),
        sa.Column("decided_at", sa.DateTime(), nullable=True),
        sa.Column("execution_blocked_reason", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    for column in ("project_id", "feature_id", "environment_key", "risk_level", "status", "created_at"):
        op.create_index(f"ix_feature_proposals_{column}", "feature_proposals", [column])


def downgrade() -> None:
    op.drop_table("feature_proposals")
    op.drop_table("audit_logs")
    op.drop_table("approvals")
    op.drop_table("investigations")
