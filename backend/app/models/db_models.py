"""SQLAlchemy models for persisted investigations, human approvals, and audit trails."""

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


LOCAL_ORGANIZATION_ID = "org_local_development"


class OrganizationRecord(Base):
    __tablename__ = "organizations"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    slug: Mapped[str] = mapped_column(String(80), unique=True)
    name: Mapped[str] = mapped_column(String(160))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now
    )


class UserRecord(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    auth0_sub: Mapped[str] = mapped_column(String(255), unique=True)
    email: Mapped[str | None] = mapped_column(String(320), nullable=True)
    display_name: Mapped[str | None] = mapped_column(String(256), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now
    )

    memberships: Mapped[list["OrganizationMembershipRecord"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )


class OrganizationMembershipRecord(Base):
    __tablename__ = "organization_memberships"
    __table_args__ = (
        UniqueConstraint("user_id", "organization_id", name="uq_membership_user_organization"),
        CheckConstraint("role IN ('owner', 'admin', 'member')", name="ck_membership_role"),
        CheckConstraint("status IN ('active', 'disabled')", name="ck_membership_status"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("users.id", ondelete="RESTRICT"), index=True
    )
    organization_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("organizations.id", ondelete="RESTRICT"), index=True
    )
    role: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(16), default="active", index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now
    )

    user: Mapped[UserRecord] = relationship(back_populates="memberships")
    organization: Mapped[OrganizationRecord] = relationship()


class InvestigationRecord(Base):
    __tablename__ = "investigations"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    organization_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("organizations.id", ondelete="RESTRICT"), index=True,
        default=LOCAL_ORGANIZATION_ID,
    )
    requested_by: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    experiment_id: Mapped[str] = mapped_column(String(128), index=True)
    experiment_name: Mapped[str] = mapped_column(String(256))
    environment_key: Mapped[str] = mapped_column(String(128), default="")
    source_mode: Mapped[str] = mapped_column(String(32), default="live")  # live | demo
    trust_verdict: Mapped[str] = mapped_column(String(64), index=True)
    risk_level: Mapped[str] = mapped_column(String(32), index=True)
    confidence_score: Mapped[float] = mapped_column(Float, default=0.0)
    findings_count: Mapped[int] = mapped_column(default=0)
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, index=True)

    approvals: Mapped[list["ApprovalRecord"]] = relationship(
        back_populates="investigation",
        cascade="all, delete-orphan",
    )


class ApprovalRecord(Base):
    __tablename__ = "approvals"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    organization_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("organizations.id", ondelete="RESTRICT"), index=True,
        default=LOCAL_ORGANIZATION_ID,
    )
    investigation_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("investigations.id", ondelete="CASCADE"),
        index=True,
    )
    action_type: Mapped[str] = mapped_column(String(64))
    title: Mapped[str] = mapped_column(String(256))
    target_id: Mapped[str] = mapped_column(String(128), default="")
    environment_key: Mapped[str] = mapped_column(String(128), default="")
    source_mode: Mapped[str] = mapped_column(String(32), default="live")
    reasoning: Mapped[str] = mapped_column(Text)
    expected_impact: Mapped[str] = mapped_column(Text)
    supported_for_execution: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(32), default="pending", index=True)
    decision_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    decided_by: Mapped[str | None] = mapped_column(String(255), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    execution_result_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    verified_state_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    investigation: Mapped[InvestigationRecord] = relationship(back_populates="approvals")


class AuditLogRecord(Base):
    __tablename__ = "audit_logs"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    organization_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("organizations.id", ondelete="RESTRICT"), index=True,
        default=LOCAL_ORGANIZATION_ID,
    )
    actor_subject: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    event_type: Mapped[str] = mapped_column(String(64), index=True)
    actor: Mapped[str] = mapped_column(String(255), default="system")
    target_type: Mapped[str] = mapped_column(String(64))
    target_id: Mapped[str] = mapped_column(String(128), index=True)
    details_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, index=True)


class FeatureProposalRecord(Base):
    __tablename__ = "feature_proposals"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    organization_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("organizations.id", ondelete="RESTRICT"), index=True,
        default=LOCAL_ORGANIZATION_ID,
    )
    dedupe_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    project_id: Mapped[str] = mapped_column(String(128), index=True)
    feature_id: Mapped[str] = mapped_column(String(128), index=True)
    feature_name: Mapped[str] = mapped_column(String(256))
    feature_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    environment_key: Mapped[str] = mapped_column(String(128), index=True)
    environment_name: Mapped[str] = mapped_column(String(128), default="")
    feature_state_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    source_mode: Mapped[str] = mapped_column(String(32), default="live")

    baseline_snapshot_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    change_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    current_enabled: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    proposed_enabled: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    change_value: Mapped[bool] = mapped_column(Boolean, default=False)
    current_value_json: Mapped[Any | None] = mapped_column(JSON, nullable=True)
    proposed_value_json: Mapped[Any | None] = mapped_column(JSON, nullable=True)

    validation_status: Mapped[str] = mapped_column(String(32), default="valid")
    validation_messages_json: Mapped[list[str]] = mapped_column(JSON, default=list)
    risk_level: Mapped[str] = mapped_column(String(32), default="LOW", index=True)
    risk_factors_json: Mapped[list[str]] = mapped_column(JSON, default=list)
    ai_assessment_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)

    reason: Mapped[str] = mapped_column(Text)
    requested_by: Mapped[str] = mapped_column(String(255), default="operator", index=True)
    requester_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(32), default="pending", index=True)
    decided_by: Mapped[str | None] = mapped_column(String(255), nullable=True)
    decision_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    execution_blocked_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, index=True)


Index(
    "uq_feature_proposals_pending_dedupe_key",
    FeatureProposalRecord.dedupe_key,
    unique=True,
    sqlite_where=(FeatureProposalRecord.status == "pending") & FeatureProposalRecord.dedupe_key.is_not(None),
    postgresql_where=(FeatureProposalRecord.status == "pending") & FeatureProposalRecord.dedupe_key.is_not(None),
)
