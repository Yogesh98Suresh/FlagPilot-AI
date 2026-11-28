"""Persist human review decisions and audit events without external execution."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import update
from sqlalchemy.orm import Session

from app.connectors.flagsmith import FlagsmithConnectorError
from app.core.config import Settings
from app.core.tenancy import current_organization_id, get_organization_scoped
from app.models.db_models import ApprovalRecord, AuditLogRecord, InvestigationRecord
from app.schemas.api_schemas import ApprovalDecisionRequest, ApprovalDecisionResponse


async def process_approval_decision(
    investigation_id: str,
    req: ApprovalDecisionRequest,
    db: Session,
    settings: Settings,
    connector=None,
    actor_subject: str | None = None,
) -> ApprovalDecisionResponse:
    """Atomically record an approval/rejection and actor audit event; never writes Flagsmith."""
    inv = get_organization_scoped(db, InvestigationRecord, investigation_id)
    if not inv:
        raise FlagsmithConnectorError("not_found", f"Investigation '{investigation_id}' not found.", 404)
    approval = get_organization_scoped(db, ApprovalRecord, req.approval_id)
    if not approval or approval.investigation_id != investigation_id or approval.organization_id != inv.organization_id:
        raise FlagsmithConnectorError("not_found", "Approval proposal not found for this investigation.", 404)
    if approval.status in {"executed", "rejected", "approved"}:
        raise FlagsmithConnectorError("conflict", f"Approval '{approval.id}' is already finalized.", 409)
    if actor_subject and inv.requested_by is None:
        raise FlagsmithConnectorError("creator_identity_unavailable", "This legacy investigation has no verified creator identity, so its approval decision is disabled.", 403)
    if actor_subject and inv.requested_by == actor_subject:
        raise FlagsmithConnectorError("self_approval", "Investigation creators cannot approve or reject their own action proposal.", 403)

    now = datetime.now(timezone.utc)
    target_status = "approved" if req.decision == "approve" else "rejected"
    actor = actor_subject or (req.decided_by.strip() or "operator")
    result = db.execute(
        update(ApprovalRecord)
        .where(
            ApprovalRecord.id == approval.id,
            ApprovalRecord.organization_id == (current_organization_id() or approval.organization_id),
            ApprovalRecord.status == approval.status,
        )
        .values(status=target_status, decided_by=actor, decision_note=req.decision_note.strip() or None, decided_at=now)
    )
    if result.rowcount != 1:
        db.rollback()
        raise FlagsmithConnectorError("conflict", "This approval was finalized by a concurrent request.", 409)
    inv_payload = dict(inv.payload_json or {})
    inv_payload["recommendations"] = [
        {**r, "approval_status": target_status, "execution_result": None, "verified_state": None}
        if isinstance(r, dict) and r.get("approval_id") == approval.id else r
        for r in (inv_payload.get("recommendations") or [])
    ]
    inv.payload_json = inv_payload
    db.add(AuditLogRecord(
        id=f"log-{uuid.uuid4().hex[:10]}", organization_id=approval.organization_id,
        event_type=f"APPROVAL_{target_status.upper()}", actor=actor, actor_subject=actor_subject,
        target_type="approval", target_id=approval.id,
        details_json={"investigation_id": investigation_id, "action_type": approval.action_type,
                      "decision": req.decision, "executed": False, "note": req.decision_note.strip() or None},
    ))
    try:
        db.commit()
    except Exception:
        db.rollback()
        raise
    db.refresh(approval)
    executed = False
    return ApprovalDecisionResponse(
        approval_id=approval.id, investigation_id=investigation_id, action_type=approval.action_type,
        status=approval.status, supported_for_execution=approval.supported_for_execution,
        executed=executed,
        message="Human decision recorded for audit only. No Flagsmith change was made.",
        execution_result=None, verified_state=None, decided_at=now.isoformat(),
    )
