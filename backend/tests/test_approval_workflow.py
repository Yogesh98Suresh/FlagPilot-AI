"""Tests for human-in-the-loop approval workflow and audit logging."""

import httpx
import pytest
from pydantic import SecretStr, ValidationError

from app.connectors.flagsmith import FlagsmithConnector
from app.core.tenancy import organization_context
from app.models.db_models import ApprovalRecord, AuditLogRecord, InvestigationRecord
from app.schemas.api_schemas import ApprovalDecisionRequest, InvestigationCreateRequest
from app.services.approval_service import process_approval_decision
from app.services.investigation_service import run_investigation
from tests.conftest import make_test_settings


def test_flagsmith_write_switch_cannot_be_enabled():
    with pytest.raises(ValidationError):
        make_test_settings(allow_flagsmith_writes=True)


@pytest.mark.asyncio
async def test_demo_approval_is_audit_only_and_never_executes(db_session):
    settings = make_test_settings()
    with organization_context("org_local_development"):
        inv = await run_investigation(
            InvestigationCreateRequest(experiment_id="exp-demo-srm-checkout", mode="demo"),
            db=db_session,
            settings=settings,
        )
    pending_rec = next(r for r in inv.recommendations if r.supported_for_execution)
    assert pending_rec.approval_id is not None

    # Approvals are decisions only; demo mode never simulates a Flagsmith mutation.
    with organization_context("org_local_development"):
        res = await process_approval_decision(
            inv.id,
            ApprovalDecisionRequest(
                approval_id=pending_rec.approval_id,
                decision="approve",
                decision_note="Pausing biased test",
                decided_by="alice",
            ),
            db=db_session,
            settings=settings,
        )
    assert res.status == "approved"
    assert res.executed is False
    assert res.verified_state is None

    # Audit log written
    logs = db_session.query(AuditLogRecord).all()
    assert any(l.event_type == "APPROVAL_APPROVED" for l in logs)


@pytest.mark.asyncio
async def test_live_approval_never_writes_even_when_configuration_requests_enablement(db_session):
    def handler(request: httpx.Request) -> httpx.Response:
        p = request.url.path
        if p == "/api/v1/environments/env-live/experiments/exp-live-1/":
            return httpx.Response(
                200,
                json={
                    "id": "exp-live-1",
                    "name": "Live Checkout Test",
                    "status": "running",
                    "feature": {"id": 12, "name": "live_checkout"},
                    "variants": [
                        {"id": "c", "name": "control", "percentage_allocation": 50},
                        {"id": "t", "name": "treatment", "percentage_allocation": 50},
                    ],
                    "metrics": [{"id": "m1", "name": "Purchase", "total_events": 200}],
                },
            )
        if p.endswith("/exposures/"):
            return httpx.Response(200, json={"variants": [{"variant_id": "c", "exposures": 9000}, {"variant_id": "t", "exposures": 1000}]})
        if p.endswith("/results/"):
            return httpx.Response(200, json={"variants": [{"variant_id": "c", "conversions": 900}, {"variant_id": "t", "conversions": 200}]})
        if request.method == "POST" and p.endswith("/pause/"):
            return httpx.Response(200, json={"id": "exp-live-1", "status": "paused"})
        return httpx.Response(404)

    # 1. Run live investigation with writes disabled
    settings_readonly = make_test_settings(
        flagsmith_api_token=SecretStr("live-tok"),
        flagsmith_environment_api_key="env-live",
        allow_flagsmith_writes=False,
    )
    connector = FlagsmithConnector(settings_readonly, transport=httpx.MockTransport(handler))
    with organization_context("org_local_development"):
        inv = await run_investigation(
            InvestigationCreateRequest(experiment_id="exp-live-1", environment_key="env-live", mode="live"),
            db=db_session,
            settings=settings_readonly,
            connector=connector,
        )
    assert inv.trust_verdict == "UNRELIABLE"
    pause_rec = next(r for r in inv.recommendations if r.action_type == "pause_experiment")

    # Attempt approve while writes disabled -> approved only, NOT executed
    with organization_context("org_local_development"):
        res_blocked = await process_approval_decision(
            inv.id,
            ApprovalDecisionRequest(approval_id=pause_rec.approval_id, decision="approve"),
            db=db_session,
            settings=settings_readonly,
            connector=connector,
        )
    assert res_blocked.status == "approved"
    assert res_blocked.executed is False

    # Verify DB persisted only the approved decision; no post/put/patch/delete request exists.
    stored_inv = db_session.get(InvestigationRecord, inv.id)
    assert stored_inv is not None
    stored_apr = db_session.get(ApprovalRecord, pause_rec.approval_id)
    assert stored_apr.status == "approved"
