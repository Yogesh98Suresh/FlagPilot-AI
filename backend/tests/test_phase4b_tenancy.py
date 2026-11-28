import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.connectors.flagsmith import FlagsmithConnectorError
from app.core.auth import VerifiedPrincipal, get_tenant_context, get_verified_principal, resolve_local_user
from app.core.config import Settings
from app.core.tenancy import get_organization_scoped, organization_context, scope_statement
from fastapi import HTTPException
from app.main import create_app
from app.models.db_models import ApprovalRecord, AuditLogRecord, FeatureProposalRecord, InvestigationRecord, OrganizationMembershipRecord, OrganizationRecord, UserRecord
from app.schemas.api_schemas import FeatureProposalDecisionRequest
from app.services.feature_proposal_service import decide_feature_proposal


def _investigation(identifier: str, organization_id: str) -> InvestigationRecord:
    return InvestigationRecord(id=identifier, organization_id=organization_id, experiment_id=identifier,
        experiment_name=identifier, environment_key="", source_mode="demo", trust_verdict="CAUTION",
        risk_level="LOW", confidence_score=0.5, findings_count=0, payload_json={})


def test_persistent_query_helpers_fail_closed_without_organization_context():
    with pytest.raises(HTTPException) as error:
        scope_statement(select(InvestigationRecord), InvestigationRecord)
    assert error.value.status_code == 403
    assert error.value.detail["code"] == "organization_context_required"


def test_organization_context_filters_list_and_direct_lookup(db_session):
    other = OrganizationRecord(id="org-b", slug="org-b", name="Org B")
    db_session.add(other)
    db_session.add_all([_investigation("inv-a", "org_local_development"), _investigation("inv-b", "org-b")])
    db_session.commit()
    with organization_context("org_local_development"):
        listed = db_session.scalars(scope_statement(select(InvestigationRecord), InvestigationRecord)).all()
        assert [row.id for row in listed] == ["inv-a"]
        assert get_organization_scoped(db_session, InvestigationRecord, "inv-b") is None
    with organization_context("org-b"):
        assert get_organization_scoped(db_session, InvestigationRecord, "inv-b").id == "inv-b"


def test_new_auth0_subject_creates_active_committed_local_user(db_session):
    principal = VerifiedPrincipal(
        "auth0|first-login",
        {"sub": "auth0|first-login", "email": "first@example.invalid", "name": "First Login"},
    )

    created = resolve_local_user(db_session, principal)

    assert created.is_active is True
    assert created.email == "first@example.invalid"
    assert created.display_name == "First Login"
    created_id = created.id
    db_session.expunge_all()
    persisted = db_session.scalar(select(UserRecord).where(UserRecord.auth0_sub == principal.subject))
    assert persisted is not None
    assert persisted.id == created_id
    assert persisted.is_active is True
    assert db_session.scalar(
        select(OrganizationMembershipRecord).where(OrganizationMembershipRecord.user_id == created_id)
    ) is None


def test_existing_active_local_user_is_reused_and_refreshed(db_session):
    principal = VerifiedPrincipal(
        "auth0|test-actor",
        {"sub": "auth0|test-actor", "email": "updated@example.invalid", "name": "Updated Actor"},
    )
    original_id = db_session.get(UserRecord, "usr-test").id

    resolved = resolve_local_user(db_session, principal)

    assert resolved.id == original_id
    assert resolved.is_active is True
    assert resolved.email == "updated@example.invalid"
    assert resolved.display_name == "Updated Actor"
    assert db_session.scalar(
        select(UserRecord.id).where(UserRecord.auth0_sub == principal.subject)
    ) == original_id


def test_disabled_local_user_remains_disabled_and_is_rejected(db_session):
    user = db_session.get(UserRecord, "usr-test")
    user.is_active = False
    db_session.commit()
    with pytest.raises(HTTPException) as error:
        resolve_local_user(db_session, VerifiedPrincipal("auth0|test-actor", {"sub": "auth0|test-actor"}))
    assert error.value.status_code == 403
    assert error.value.detail["code"] == "user_disabled"
    db_session.expire_all()
    assert db_session.get(UserRecord, "usr-test").is_active is False


def test_membership_unique_constraint_prevents_duplicate(db_session):
    db_session.add(OrganizationMembershipRecord(id="mem-duplicate", user_id="usr-test", organization_id="org_local_development", role="member", status="active"))
    with pytest.raises(Exception):
        db_session.commit()
    db_session.rollback()


def test_protected_routes_reject_missing_bearer_token_but_health_is_public():
    with TestClient(create_app()) as client:
        assert client.get("/api/health").status_code == 200
        assert client.get("/api/audit-logs").status_code == 401


def test_unowned_organization_selector_and_direct_ids_do_not_cross_tenants(client, db_session):
    org_b = OrganizationRecord(id="org-b", slug="org-b", name="Org B")
    inv_b = _investigation("inv-b", org_b.id)
    proposal_b = FeatureProposalRecord(
        id="proposal-b", organization_id=org_b.id, project_id="p", feature_id="f", feature_name="flag",
        environment_key="e", reason="test", requested_by="auth0|other", status="pending",
    )
    user_b = UserRecord(id="usr-b", auth0_sub="auth0|other")
    member_b = OrganizationMembershipRecord(id="mem-b", user_id=user_b.id, organization_id=org_b.id, role="member", status="active")
    approval_b = ApprovalRecord(
        id="approval-b", organization_id=org_b.id, investigation_id=inv_b.id, action_type="pause",
        title="Pause experiment", reasoning="test", expected_impact="test", status="pending",
    )
    audit_b = AuditLogRecord(
        id="audit-b", organization_id=org_b.id, event_type="TEST", actor="auth0|other",
        actor_subject="auth0|other", target_type="feature_proposal", target_id=proposal_b.id,
    )
    db_session.add_all([org_b, inv_b, proposal_b, user_b, member_b, approval_b, audit_b])
    db_session.commit()
    client.app.dependency_overrides.pop(get_tenant_context, None)
    client.app.dependency_overrides[get_verified_principal] = lambda: VerifiedPrincipal("auth0|test-actor", {"sub": "auth0|test-actor"})

    proposal_list = client.get("/api/feature-proposals")
    assert proposal_list.status_code == 200
    assert all(row["id"] != proposal_b.id for row in proposal_list.json()["proposals"])
    assert client.get("/api/feature-proposals", headers={"X-Organization-Id": "org-b"}).status_code == 404
    assert client.get("/api/feature-proposals/proposal-b").status_code == 404
    assert client.get("/api/feature-proposals/analytics").json()["total"] == 0
    proposal_decision = client.post("/api/feature-proposals/proposal-b/decide", json={"decision": "reject"})
    assert proposal_decision.status_code == 404
    assert client.get("/api/investigations/inv-b").status_code == 404
    assert client.post(
        "/api/investigations/inv-b/approve",
        json={"approval_id": approval_b.id, "decision": "reject"},
    ).status_code == 404
    assert all(row["id"] != member_b.id for row in client.get("/api/organization/members").json())
    assert client.get(f"/api/organization/members/{member_b.id}").status_code == 404
    assert all(row["id"] != audit_b.id for row in client.get("/api/audit-logs").json())


def test_member_role_cannot_read_audit_or_manage_members(client, db_session):
    db_session.get(OrganizationMembershipRecord, "mem-test").role = "member"
    db_session.commit()
    assert client.get("/api/audit-logs").status_code == 403
    assert client.get("/api/organization/members").status_code == 403


def test_last_active_owner_cannot_be_disabled(client):
    response = client.patch("/api/organization/members/mem-test", json={"status": "disabled"})
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "last_active_owner"


def test_multiple_authorized_organizations_require_explicit_selection(client, db_session):
    org_b = OrganizationRecord(id="org-b", slug="org-b", name="Org B")
    db_session.add(org_b)
    db_session.add(OrganizationMembershipRecord(id="mem-test-b", user_id="usr-test", organization_id="org-b", role="member", status="active"))
    db_session.commit()
    client.app.dependency_overrides.pop(get_tenant_context, None)
    client.app.dependency_overrides[get_verified_principal] = lambda: VerifiedPrincipal("auth0|test-actor", {"sub": "auth0|test-actor"})
    assert client.get("/api/feature-proposals").status_code == 400
    assert client.get("/api/feature-proposals", headers={"X-Organization-Id": "org_local_development"}).status_code == 200
    assert client.get("/api/feature-proposals", headers={"X-Organization-Id": "org-b"}).status_code == 200


@pytest.mark.asyncio
async def test_feature_proposal_creator_cannot_approve_or_reject_own_proposal(db_session):
    proposal = FeatureProposalRecord(
        id="self-proposal", organization_id="org_local_development", project_id="p", feature_id="f",
        feature_name="flag", environment_key="e", reason="test", requested_by="auth0|test-actor",
        status="pending",
    )
    db_session.add(proposal)
    db_session.commit()
    with organization_context("org_local_development"), pytest.raises(FlagsmithConnectorError) as error:
        await decide_feature_proposal(
            proposal_id=proposal.id,
            req=FeatureProposalDecisionRequest(decision="reject"),
            db=db_session,
            settings=Settings(app_env="test"),
            actor_subject="auth0|test-actor",
        )
    assert error.value.status_code == 403
    db_session.refresh(proposal)
    assert proposal.status == "pending"


@pytest.mark.asyncio
async def test_feature_decision_uses_verified_actor_for_record_and_audit(db_session):
    proposal = FeatureProposalRecord(
        id="verified-actor-proposal", organization_id="org_local_development", project_id="p",
        feature_id="f", feature_name="flag", environment_key="e", reason="test",
        requested_by="auth0|requester", requester_verified=True, status="pending",
    )
    db_session.add(proposal)
    db_session.commit()
    with organization_context("org_local_development"):
        await decide_feature_proposal(
            proposal_id=proposal.id,
            req=FeatureProposalDecisionRequest(decision="reject", decided_by="browser|spoofed"),
            db=db_session,
            settings=Settings(app_env="test"),
            actor_subject="auth0|verified-reviewer",
        )
    db_session.refresh(proposal)
    audit = db_session.scalar(select(AuditLogRecord).where(AuditLogRecord.target_id == proposal.id))
    assert proposal.decided_by == "auth0|verified-reviewer"
    assert audit.actor == "auth0|verified-reviewer"
    assert audit.actor_subject == "auth0|verified-reviewer"
