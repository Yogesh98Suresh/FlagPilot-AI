"""Service layer for Feature Flag Change Proposals: validation, persistence, review, and audit logs."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

import httpx
from sqlalchemy import desc, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.connectors.flagsmith import FlagsmithConnector, FlagsmithConnectorError
from app.core.config import Settings
from app.core.proposal_dedupe import proposal_dedupe_key
from app.core.tenancy import (
    current_organization_id,
    get_organization_scoped,
    organization_for_new_record,
    scope_statement,
)
from app.engine.ai_agent import generate_feature_proposal_assessment
from app.engine.feature_proposal_validator import (
    _strict_json_equal,
    validate_and_score_feature_proposal,
)
from app.models.db_models import AuditLogRecord, FeatureProposalRecord
from app.schemas.api_schemas import (
    FeatureProposalAnalyticsResponse,
    FeatureProposalCreateRequest,
    FeatureProposalDecisionRequest,
    FeatureProposalResponse,
    FeatureProposalsListResponse,
    FeatureProposalStatus,
    RiskLevel,
)


def _record_to_response(row: FeatureProposalRecord) -> FeatureProposalResponse:
    return FeatureProposalResponse(
        id=row.id,
        project_id=row.project_id,
        feature_id=row.feature_id,
        feature_name=row.feature_name,
        feature_type=row.feature_type,
        environment_key=row.environment_key,
        environment_name=row.environment_name,
        feature_state_id=row.feature_state_id,
        source_mode=row.source_mode,  # type: ignore[arg-type]
        change_enabled=bool(row.change_enabled),
        current_enabled=row.current_enabled,
        proposed_enabled=row.proposed_enabled,
        change_value=bool(row.change_value),
        current_value=row.current_value_json,
        proposed_value=row.proposed_value_json,
        validation_status=row.validation_status,  # type: ignore[arg-type]
        validation_messages=list(row.validation_messages_json or []),
        risk_level=row.risk_level,  # type: ignore[arg-type]
        risk_factors=list(row.risk_factors_json or []),
        ai_assessment=row.ai_assessment_json,
        reason=row.reason,
        requested_by=row.requested_by,
        status=row.status,  # type: ignore[arg-type]
        decided_by=row.decided_by,
        decision_note=row.decision_note,
        decided_at=row.decided_at.isoformat() if row.decided_at else None,
        execution_blocked_reason=row.execution_blocked_reason,
        created_at=row.created_at.isoformat(),
    )


def _detect_baseline_drift(
    proposal: FeatureProposalRecord,
    live_enabled: bool | None,
    live_value: object,
    live_feature_state_id: str | None,
    live_feature_type: str | None,
) -> list[str]:
    drifts: list[str] = []
    if live_enabled is not proposal.current_enabled:
        drifts.append(
            f"enabled changed from {proposal.current_enabled!r} to {live_enabled!r}"
        )
    if not _strict_json_equal(live_value, proposal.current_value_json):
        drifts.append(
            f"value changed from {proposal.current_value_json!r} to {live_value!r}"
        )
    if (live_feature_state_id or None) != (proposal.feature_state_id or None):
        drifts.append(
            f"feature_state_id changed from {proposal.feature_state_id!r} to {live_feature_state_id!r}"
        )
    if (live_feature_type or None) != (proposal.feature_type or None):
        drifts.append(
            f"feature_type changed from {proposal.feature_type!r} to {live_feature_type!r}"
        )
    return drifts


async def create_feature_proposal(
    req: FeatureProposalCreateRequest,
    db: Session,
    settings: Settings,
    connector: FlagsmithConnector | None = None,
    ai_transport: httpx.AsyncBaseTransport | None = None,
    requester_subject: str | None = None,
) -> FeatureProposalResponse:
    """Fetch authoritative Flagsmith snapshot, validate, assess risk/AI, and persist proposal."""
    if not settings.has_flagsmith_token:
        raise FlagsmithConnectorError(
            "unconfigured",
            "FLAGSMITH_API_TOKEN is required to create live feature flag change proposals.",
            status_code=503,
        )

    client = connector or FlagsmithConnector(settings)
    baseline = await client.get_live_feature_snapshot(
        feature_id=req.feature_id,
        environment_key=req.environment_key,
    )

    validation = validate_and_score_feature_proposal(req, baseline)
    if not validation.is_valid:
        raise FlagsmithConnectorError(
            "validation_error",
            " ".join(validation.messages),
            status_code=422,
        )

    # Prevent duplicate identical pending proposals for the same feature + environment
    existing_pending = db.scalars(
        scope_statement(select(FeatureProposalRecord).where(
            FeatureProposalRecord.status == "pending",
            FeatureProposalRecord.project_id == baseline.project_id,
            FeatureProposalRecord.feature_id == baseline.feature_id,
            FeatureProposalRecord.environment_key == baseline.environment_key,
            FeatureProposalRecord.change_enabled == validation.has_enabled_change,
            FeatureProposalRecord.change_value == validation.has_value_change,
        ), FeatureProposalRecord)
    ).all()
    for dup in existing_pending:
        if (
            dup.proposed_enabled is validation.effective_proposed_enabled
            and _strict_json_equal(dup.proposed_value_json, validation.effective_proposed_value)
        ):
            raise FlagsmithConnectorError(
                "duplicate_proposal",
                f"An identical pending proposal ('{dup.id}') already exists for '{baseline.feature_name}' in '{baseline.environment_name}'.",
                status_code=409,
            )

    ai_assessment = await generate_feature_proposal_assessment(
        req=req,
        baseline=baseline,
        validation=validation,
        settings=settings,
        include_ai=req.include_ai_explanation,
        transport=ai_transport,
    )

    proposal_id = f"fprop-{uuid.uuid4().hex[:12]}"
    requested_by = requester_subject or req.requested_by.strip() or "operator"
    clean_reason = req.reason.strip()
    now = datetime.now(timezone.utc)

    organization_id = organization_for_new_record()
    record = FeatureProposalRecord(
        id=proposal_id,
        organization_id=organization_id,
        dedupe_key=proposal_dedupe_key(
            organization_id=organization_id,
            project_id=baseline.project_id,
            feature_id=baseline.feature_id,
            environment_key=baseline.environment_key,
            change_enabled=validation.has_enabled_change,
            proposed_enabled=validation.effective_proposed_enabled,
            change_value=validation.has_value_change,
            proposed_value=validation.effective_proposed_value,
        ),
        project_id=baseline.project_id,
        feature_id=baseline.feature_id,
        feature_name=baseline.feature_name,
        feature_type=baseline.feature_type,
        environment_key=baseline.environment_key,
        environment_name=baseline.environment_name,
        feature_state_id=baseline.feature_state_id,
        source_mode=baseline.source_mode,
        baseline_snapshot_json=baseline.model_dump(),
        change_enabled=validation.has_enabled_change,
        current_enabled=baseline.enabled,
        proposed_enabled=validation.effective_proposed_enabled,
        change_value=validation.has_value_change,
        current_value_json=baseline.value,
        proposed_value_json=validation.effective_proposed_value,
        validation_status=validation.validation_status,
        validation_messages_json=list(validation.messages),
        risk_level=validation.risk_level,
        risk_factors_json=list(validation.risk_factors),
        ai_assessment_json=ai_assessment.model_dump(),
        reason=clean_reason,
        requested_by=requested_by,
        requester_verified=bool(requester_subject),
        status="pending",
        created_at=now,
    )

    db.add(record)
    db.add(
        AuditLogRecord(
            id=f"log-{uuid.uuid4().hex[:10]}",
            organization_id=record.organization_id,
            event_type="FEATURE_PROPOSAL_CREATED",
            actor=requested_by,
            actor_subject=requested_by,
            target_type="feature_proposal",
            target_id=proposal_id,
            details_json={
                "proposal_id": proposal_id,
                "project_id": baseline.project_id,
                "feature_id": baseline.feature_id,
                "feature_name": baseline.feature_name,
                "environment_name": baseline.environment_name,
                "change_enabled": validation.has_enabled_change,
                "current_enabled": baseline.enabled,
                "proposed_enabled": validation.effective_proposed_enabled,
                "change_value": validation.has_value_change,
                "risk_level": validation.risk_level,
                "validation_status": validation.validation_status,
                "reason": clean_reason,
            },
        )
    )
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if (
            "uq_feature_proposals_pending_dedupe_key" in str(exc)
            or "feature_proposals.dedupe_key" in str(exc)
        ):
            raise FlagsmithConnectorError(
                "duplicate_proposal",
                "An identical pending proposal already exists for this feature and environment.",
                status_code=409,
            ) from exc
        raise
    db.refresh(record)
    return _record_to_response(record)


def list_feature_proposals(
    db: Session,
    *,
    status: str | None = None,
    feature_id: str | None = None,
    environment_key: str | None = None,
    limit: int = 50,
    offset: int = 0,
    requested_by: str | None = None,
) -> FeatureProposalsListResponse:
    """List persisted feature flag change proposals with optional filtering and pagination."""
    filters = []
    if status:
        filters.append(FeatureProposalRecord.status == status.strip().lower())
    if feature_id:
        filters.append(FeatureProposalRecord.feature_id == feature_id.strip())
    if environment_key:
        filters.append(FeatureProposalRecord.environment_key == environment_key.strip())
    if requested_by:
        filters.append(FeatureProposalRecord.requested_by == requested_by)

    count_stmt = scope_statement(
        select(func.count(FeatureProposalRecord.id)).where(*filters), FeatureProposalRecord
    )
    total = int(db.scalar(count_stmt) or 0)

    list_stmt = (
        scope_statement(
            select(FeatureProposalRecord)
            .where(*filters)
            .order_by(desc(FeatureProposalRecord.created_at), desc(FeatureProposalRecord.id))
            .offset(offset)
            .limit(limit),
            FeatureProposalRecord,
        )
    )
    rows = db.scalars(list_stmt).all()
    return FeatureProposalsListResponse(
        proposals=[_record_to_response(row) for row in rows],
        total=total,
    )


def get_feature_proposal_analytics(db: Session, requested_by: str | None = None) -> FeatureProposalAnalyticsResponse:
    """Compute authoritative counts across all persisted feature proposals."""
    status_counts: dict[FeatureProposalStatus, int] = {
        "pending": 0,
        "approved": 0,
        "rejected": 0,
        "executed": 0,
        "failed": 0,
    }
    for st_val, cnt in db.execute(
        scope_statement(
            select(FeatureProposalRecord.status, func.count(FeatureProposalRecord.id)).where(
                FeatureProposalRecord.requested_by == requested_by if requested_by else True
            ).group_by(
                FeatureProposalRecord.status
            ),
            FeatureProposalRecord,
        )
    ).all():
        if st_val in status_counts:
            status_counts[st_val] = int(cnt)

    risk_counts: dict[RiskLevel, int] = {
        "LOW": 0,
        "MEDIUM": 0,
        "HIGH": 0,
        "CRITICAL": 0,
        "UNKNOWN": 0,
    }
    for rk_val, cnt in db.execute(
        scope_statement(
            select(FeatureProposalRecord.risk_level, func.count(FeatureProposalRecord.id)).where(
                FeatureProposalRecord.requested_by == requested_by if requested_by else True
            ).group_by(
                FeatureProposalRecord.risk_level
            ),
            FeatureProposalRecord,
        )
    ).all():
        key: RiskLevel = rk_val if rk_val in risk_counts else "UNKNOWN"
        risk_counts[key] += int(cnt)

    total = sum(status_counts.values())
    return FeatureProposalAnalyticsResponse(
        total=total,
        by_status=status_counts,
        by_risk=risk_counts,
        scope="organization" if current_organization_id() else "full_dataset",
        scope_note=(
            f"Organization-scoped metrics computed across {total} persisted feature proposal(s)."
            if current_organization_id()
            else f"Authoritative full-dataset metrics computed across all {total} persisted feature proposal(s)."
        ),
    )


def get_feature_proposal(db: Session, proposal_id: str) -> FeatureProposalResponse:
    """Fetch a single feature proposal by ID."""
    row = get_organization_scoped(db, FeatureProposalRecord, proposal_id)
    if not row:
        raise FlagsmithConnectorError(
            "not_found",
            f"Feature change proposal '{proposal_id}' not found.",
            status_code=404,
        )
    return _record_to_response(row)


async def decide_feature_proposal(
    proposal_id: str,
    req: FeatureProposalDecisionRequest,
    db: Session,
    settings: Settings,
    connector: FlagsmithConnector | None = None,
    actor_subject: str | None = None,
) -> FeatureProposalResponse:
    """Approve or reject a pending proposal using baseline drift detection and atomic state updates.

    Approving records human authorization and audit logs without executing Flagsmith writes.
    """
    proposal = get_organization_scoped(db, FeatureProposalRecord, proposal_id)
    if not proposal:
        raise FlagsmithConnectorError(
            "not_found",
            f"Feature change proposal '{proposal_id}' not found.",
            status_code=404,
        )

    if proposal.status != "pending":
        raise FlagsmithConnectorError(
            "conflict",
            f"Feature proposal '{proposal_id}' is already finalized with status '{proposal.status}'.",
            status_code=409,
        )

    if actor_subject and proposal.requested_by == actor_subject:
        raise FlagsmithConnectorError("self_approval", "Proposal creators cannot approve or reject their own proposal.", status_code=403)
    if actor_subject and not proposal.requester_verified:
        raise FlagsmithConnectorError(
            "requester_identity_unavailable",
            "This legacy proposal has no verified creator identity, so its decision is disabled.",
            status_code=403,
        )

    # An authenticated route supplies the verified Auth0 subject. A browser
    # supplied decided_by value must never override that identity.
    actor = actor_subject or (req.decided_by.strip() or "operator")
    note = req.decision_note.strip() or None
    now = datetime.now(timezone.utc)

    if req.decision == "reject":
        target_status = "rejected"
        blocked_reason = proposal.execution_blocked_reason
        audit_event_type = "FEATURE_PROPOSAL_REJECTED"
        drift_details: list[str] = []
    else:
        # Re-fetch authoritative live state before approval to detect baseline drift (GET-only)
        client = connector or FlagsmithConnector(settings)
        live_snapshot = await client.get_live_feature_snapshot(
            feature_id=proposal.feature_id,
            environment_key=proposal.environment_key,
        )
        drift_details = _detect_baseline_drift(
            proposal,
            live_enabled=live_snapshot.enabled,
            live_value=live_snapshot.value,
            live_feature_state_id=live_snapshot.feature_state_id,
            live_feature_type=live_snapshot.feature_type,
        )
        if drift_details:
            raise FlagsmithConnectorError(
                "baseline_drift",
                "Live Flagsmith feature state drifted since proposal creation ("
                + "; ".join(drift_details)
                + "). Reject this proposal and submit a new proposal against the current live state.",
                status_code=409,
            )

        target_status = "approved"
        blocked_reason = "Proposal approved for audit record only; Flagsmith writes are disabled in this milestone."
        audit_event_type = "FEATURE_PROPOSAL_APPROVED"

    # Atomic conditional state transition prevents concurrent double-decisions
    update_result = db.execute(
        scope_statement(update(FeatureProposalRecord), FeatureProposalRecord)
        .where(
            FeatureProposalRecord.id == proposal_id,
            FeatureProposalRecord.status == "pending",
        )
        .values(
            status=target_status,
            decided_by=actor,
            decision_note=note,
            decided_at=now,
            execution_blocked_reason=blocked_reason,
        )
    )
    if update_result.rowcount != 1:
        db.rollback()
        raise FlagsmithConnectorError(
            "conflict",
            f"Feature proposal '{proposal_id}' was already decided by a concurrent request.",
            status_code=409,
        )

    db.add(
        AuditLogRecord(
            id=f"log-{uuid.uuid4().hex[:10]}",
            organization_id=proposal.organization_id,
            event_type=audit_event_type,
            actor=actor,
            actor_subject=actor_subject,
            target_type="feature_proposal",
            target_id=proposal_id,
            details_json={
                "proposal_id": proposal_id,
                "project_id": proposal.project_id,
                "feature_id": proposal.feature_id,
                "feature_name": proposal.feature_name,
                "environment_name": proposal.environment_name,
                "decision": req.decision,
                "status": target_status,
                "executed": False,
                "allow_flagsmith_writes": False,
                "execution_blocked_reason": blocked_reason,
                "note": note,
            },
        )
    )
    db.commit()
    db.expire_all()

    updated = get_organization_scoped(db, FeatureProposalRecord, proposal_id)
    assert updated is not None
    return _record_to_response(updated)
