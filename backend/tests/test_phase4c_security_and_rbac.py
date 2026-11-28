"""Comprehensive Phase 4C Security, RBAC, Tenant Isolation, and Negative Tests."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import auth
from app.core.auth import clear_revoked_tokens
from app.core.config import Settings
from app.core.database import get_db
from app.core.tenancy import organization_context
from app.main import create_app
from app.models.db_models import (
    LOCAL_ORGANIZATION_ID,
    ApprovalRecord,
    AuditLogRecord,
    FeatureProposalRecord,
    InvestigationRecord,
    OrganizationMembershipRecord,
    OrganizationRecord,
    UserRecord,
)


@pytest.fixture
def auth0_security_env(monkeypatch, db_session: Session):
    clear_revoked_tokens()
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public_key = private_key.public_key()

    class FakeJwks:
        def __init__(self, *args, **kwargs):
            pass

        def get_signing_key_from_jwt(self, token):
            kid = jwt.get_unverified_header(token).get("kid")
            if kid != "known":
                raise jwt.exceptions.PyJWKClientError("unknown kid")
            return SimpleNamespace(key=public_key)

    monkeypatch.setattr(auth, "PyJWKClient", FakeJwks)
    auth._jwks_clients.clear()

    settings = Settings(
        auth0_domain="tenant.example.auth0.com",
        auth0_audience="https://flagpilot-api",
        app_env="test",
        demo_mode_enabled=True,
    )

    def issue_token(sub: str, **extra_claims) -> str:
        payload = {
            "sub": sub,
            "iss": settings.resolved_auth0_issuer,
            "aud": settings.auth0_audience,
            "iat": datetime.now(timezone.utc),
            "exp": datetime.now(timezone.utc) + timedelta(minutes=15),
            "email": f"{sub.replace('|', '_')}@example.invalid",
            "name": f"User {sub}",
        }
        payload.update(extra_claims)
        return jwt.encode(payload, private_key, algorithm="RS256", headers={"kid": "known"})

    app = create_app()
    app.dependency_overrides[get_db] = lambda: db_session
    from app.core.config import get_settings
    app.dependency_overrides[get_settings] = lambda: settings

    # Ensure local org exists
    local_org = db_session.get(OrganizationRecord, LOCAL_ORGANIZATION_ID)
    if not local_org:
        local_org = OrganizationRecord(id=LOCAL_ORGANIZATION_ID, slug="local-development", name="Local Development")
        db_session.add(local_org)
        db_session.commit()

    with TestClient(app) as test_client:
        yield {
            "client": test_client,
            "db": db_session,
            "issue_token": issue_token,
            "settings": settings,
            "private_key": private_key,
        }
    clear_revoked_tokens()


def _setup_user_with_role(db: Session, sub: str, role: str, org_id: str = LOCAL_ORGANIZATION_ID, is_active: bool = True, status: str = "active") -> UserRecord:
    user = db.scalar(select(UserRecord).where(UserRecord.auth0_sub == sub))
    if not user:
        user = UserRecord(id=f"usr-{uuid.uuid4().hex[:8]}", auth0_sub=sub, email=f"{sub}@example.invalid", is_active=is_active)
        db.add(user)
        db.commit()
    else:
        user.is_active = is_active
        db.commit()

    membership = db.scalar(select(OrganizationMembershipRecord).where(OrganizationMembershipRecord.user_id == user.id, OrganizationMembershipRecord.organization_id == org_id))
    if not membership:
        membership = OrganizationMembershipRecord(id=f"mem-{uuid.uuid4().hex[:8]}", user_id=user.id, organization_id=org_id, role=role, status=status)
        db.add(membership)
    else:
        membership.role = role
        membership.status = status
    db.commit()
    return user


# ==============================================================================
# 1. Logout and Session Invalidation Tests
# ==============================================================================

def test_logout_endpoint_revokes_token_and_writes_audit_log(auth0_security_env):
    client = auth0_security_env["client"]
    db = auth0_security_env["db"]
    sub = "auth0|logout-user"
    _setup_user_with_role(db, sub, "member")
    token = auth0_security_env["issue_token"](sub)

    # 1. Access before logout succeeds
    headers = {"Authorization": f"Bearer {token}"}
    me_resp = client.get("/api/auth/me", headers=headers)
    assert me_resp.status_code == 200
    assert me_resp.json()["sub"] == sub

    # 2. Call logout
    logout_resp = client.post("/api/auth/logout", headers=headers)
    assert logout_resp.status_code == 200
    assert logout_resp.json()["status"] == "logged_out"
    assert logout_resp.json()["sub"] == sub

    # Verify audit log entry
    audit = db.scalar(
        select(AuditLogRecord).where(
            AuditLogRecord.actor_subject == sub,
            AuditLogRecord.event_type == "USER_LOGOUT",
        )
    )
    assert audit is not None
    assert audit.target_type == "user"

    # 3. Subsequent request with the same token is revoked
    revoked_me = client.get("/api/auth/me", headers=headers)
    assert revoked_me.status_code == 401
    assert revoked_me.json()["detail"]["code"] == "session_revoked"

    # 4. Another protected endpoint with the revoked token is also rejected
    revoked_feats = client.get("/api/features", headers=headers)
    assert revoked_feats.status_code == 401
    assert revoked_feats.json()["detail"]["code"] == "session_revoked"


def test_disabled_user_fails_immediately_on_all_endpoints(auth0_security_env):
    client = auth0_security_env["client"]
    db = auth0_security_env["db"]
    sub = "auth0|disabled-user"
    user = _setup_user_with_role(db, sub, "member", is_active=False)
    token = auth0_security_env["issue_token"](sub)
    headers = {"Authorization": f"Bearer {token}"}

    # Calling /api/auth/me fails
    res_me = client.get("/api/auth/me", headers=headers)
    assert res_me.status_code == 403
    assert res_me.json()["detail"]["code"] == "user_disabled"

    # Calling /api/organizations fails
    res_orgs = client.get("/api/organizations", headers=headers)
    assert res_orgs.status_code == 403
    assert res_orgs.json()["detail"]["code"] == "user_disabled"

    # Calling tenant-scoped endpoint fails
    res_feat = client.get("/api/features", headers=headers)
    assert res_feat.status_code == 403
    assert res_feat.json()["detail"]["code"] == "user_disabled"


def test_disabled_membership_fails_tenant_endpoints(auth0_security_env):
    client = auth0_security_env["client"]
    db = auth0_security_env["db"]
    sub = "auth0|disabled-member"
    _setup_user_with_role(db, sub, "member", is_active=True, status="disabled")
    token = auth0_security_env["issue_token"](sub)
    headers = {"Authorization": f"Bearer {token}"}

    # /api/auth/me still works (profile is valid)
    assert client.get("/api/auth/me", headers=headers).status_code == 200

    # /api/organizations returns empty list
    orgs = client.get("/api/organizations", headers=headers).json()
    assert len(orgs) == 0

    # Tenant-scoped endpoints fail with 403 organization_membership_required
    res = client.get("/api/features", headers=headers)
    assert res.status_code == 403
    assert res.json()["detail"]["code"] == "organization_membership_required"


# ==============================================================================
# 2. Role-Based Access Control (RBAC) Tests: Member, Admin, Owner
# ==============================================================================

def test_member_role_cannot_access_administrative_endpoints(auth0_security_env):
    client = auth0_security_env["client"]
    db = auth0_security_env["db"]
    sub = "auth0|regular-member"
    _setup_user_with_role(db, sub, "member")
    token = auth0_security_env["issue_token"](sub)
    headers = {"Authorization": f"Bearer {token}"}

    # 1. Audit logs -> 403
    assert client.get("/api/audit-logs", headers=headers).status_code == 403

    # 2. List members -> 403
    assert client.get("/api/organization/members", headers=headers).status_code == 403

    # 3. Add member -> 403
    assert client.post("/api/organization/members", json={"auth0_sub": "auth0|someone", "role": "member"}, headers=headers).status_code == 403

    # 4. Patch organization -> 403
    assert client.patch("/api/organization", json={"name": "Hacked Org"}, headers=headers).status_code == 403


def test_member_cannot_decide_proposals_or_investigations(auth0_security_env):
    client = auth0_security_env["client"]
    db = auth0_security_env["db"]
    sub_creator = "auth0|creator"
    sub_member = "auth0|other-member"
    _setup_user_with_role(db, sub_creator, "member")
    _setup_user_with_role(db, sub_member, "member")

    proposal = FeatureProposalRecord(
        id=f"prop-{uuid.uuid4().hex[:8]}",
        organization_id=LOCAL_ORGANIZATION_ID,
        project_id="proj",
        feature_id="feat",
        feature_name="feat",
        environment_key="env",
        reason="test",
        requested_by=sub_creator,
        requester_verified=True,
        status="pending",
    )
    inv = InvestigationRecord(
        id=f"inv-{uuid.uuid4().hex[:8]}",
        organization_id=LOCAL_ORGANIZATION_ID,
        experiment_id="exp-test",
        experiment_name="Test Exp",
        environment_key="env",
        source_mode="demo",
        trust_verdict="TRUSTWORTHY",
        risk_level="LOW",
        confidence_score=0.9,
        findings_count=0,
        requested_by=sub_creator,
        payload_json={"findings": [], "recommendations": []},
    )
    approval = ApprovalRecord(
        id=f"app-{uuid.uuid4().hex[:8]}",
        organization_id=LOCAL_ORGANIZATION_ID,
        investigation_id=inv.id,
        action_type="enable",
        title="Enable flag",
        reasoning="test",
        expected_impact="test",
        status="pending",
    )
    db.add_all([proposal, inv, approval])
    db.commit()

    member_token = auth0_security_env["issue_token"](sub_member)
    headers = {"Authorization": f"Bearer {member_token}"}

    # Member deciding feature proposal -> 403
    res_prop = client.post(f"/api/feature-proposals/{proposal.id}/decide", json={"decision": "reject"}, headers=headers)
    assert res_prop.status_code == 403
    assert res_prop.json()["detail"]["code"] == "permission_denied"

    # Member deciding investigation approval -> 403
    res_inv = client.post(f"/api/investigations/{inv.id}/approve", json={"approval_id": approval.id, "decision": "reject"}, headers=headers)
    assert res_inv.status_code == 403
    assert res_inv.json()["detail"]["code"] == "permission_denied"


def test_member_creator_limited_data_visibility(auth0_security_env):
    client = auth0_security_env["client"]
    db = auth0_security_env["db"]
    sub_a = "auth0|member-a"
    sub_b = "auth0|member-b"
    _setup_user_with_role(db, sub_a, "member")
    _setup_user_with_role(db, sub_b, "member")

    valid_payload_a = {
        "id": "inv-member-a",
        "experiment_id": "exp-a",
        "experiment_name": "Exp A",
        "environment_key": "env",
        "source_mode": "demo",
        "trust_verdict": "TRUSTWORTHY",
        "risk_level": "LOW",
        "evidence_completeness_score": 0.9,
        "headline": "Healthy",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "ai_explanation": {
            "provider": "deterministic",
            "model": "rule-engine",
            "status": "generated",
            "executive_summary": "All good",
            "what_happened": "No issues detected",
            "uncertainty_notes": [],
            "implications": [],
            "recommended_next_steps": [],
        },
        "findings": [],
        "recommendations": [],
        "statistical_summary": {"srm": {"p_value": 0.5, "p_value_display": "0.5", "is_significant": False, "observed": {}, "expected": {}}},
    }
    valid_payload_b = {
        "id": "inv-member-b",
        "experiment_id": "exp-b",
        "experiment_name": "Exp B",
        "environment_key": "env",
        "source_mode": "demo",
        "trust_verdict": "UNRELIABLE",
        "risk_level": "HIGH",
        "evidence_completeness_score": 0.2,
        "headline": "Unreliable",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "ai_explanation": {
            "provider": "deterministic",
            "model": "rule-engine",
            "status": "generated",
            "executive_summary": "SRM detected",
            "what_happened": "SRM detected in experiment traffic",
            "uncertainty_notes": [],
            "implications": [],
            "recommended_next_steps": [],
        },
        "findings": [{"finding_type": "srm", "severity": "high", "title": "SRM detected"}],
        "recommendations": [],
        "statistical_summary": {"srm": {"p_value": 0.001, "p_value_display": "0.001", "is_significant": True, "observed": {}, "expected": {}}},
    }

    inv_a = InvestigationRecord(
        id="inv-member-a",
        organization_id=LOCAL_ORGANIZATION_ID,
        experiment_id="exp-a",
        experiment_name="Exp A",
        environment_key="env",
        source_mode="demo",
        trust_verdict="TRUSTWORTHY",
        risk_level="LOW",
        confidence_score=0.9,
        findings_count=0,
        requested_by=sub_a,
        payload_json=valid_payload_a,
    )
    inv_b = InvestigationRecord(
        id="inv-member-b",
        organization_id=LOCAL_ORGANIZATION_ID,
        experiment_id="exp-b",
        experiment_name="Exp B",
        environment_key="env",
        source_mode="demo",
        trust_verdict="UNRELIABLE",
        risk_level="HIGH",
        confidence_score=0.2,
        findings_count=1,
        requested_by=sub_b,
        payload_json=valid_payload_b,
    )
    prop_a = FeatureProposalRecord(
        id="prop-member-a",
        organization_id=LOCAL_ORGANIZATION_ID,
        project_id="p",
        feature_id="f1",
        feature_name="F1",
        environment_key="e",
        reason="test A",
        requested_by=sub_a,
        requester_verified=True,
        status="pending",
    )
    prop_b = FeatureProposalRecord(
        id="prop-member-b",
        organization_id=LOCAL_ORGANIZATION_ID,
        project_id="p",
        feature_id="f2",
        feature_name="F2",
        environment_key="e",
        reason="test B",
        requested_by=sub_b,
        requester_verified=True,
        status="pending",
    )
    db.add_all([inv_a, inv_b, prop_a, prop_b])
    db.commit()

    token_a = auth0_security_env["issue_token"](sub_a)
    headers_a = {"Authorization": f"Bearer {token_a}"}

    # 1. /api/history returns only member A's investigation
    hist = client.get("/api/history", headers=headers_a).json()
    assert len(hist) == 1
    assert hist[0]["id"] == "inv-member-a"

    # 2. Member A cannot get Member B's investigation by ID -> 404
    assert client.get("/api/investigations/inv-member-b", headers=headers_a).status_code == 404
    assert client.get("/api/investigations/inv-member-a", headers=headers_a).status_code == 200

    # 3. /api/feature-proposals returns only Member A's proposal
    props = client.get("/api/feature-proposals", headers=headers_a).json()["proposals"]
    assert len(props) == 1
    assert props[0]["id"] == "prop-member-a"

    # 4. Member A cannot get Member B's proposal by ID -> 404
    assert client.get("/api/feature-proposals/prop-member-b", headers=headers_a).status_code == 404
    assert client.get("/api/feature-proposals/prop-member-a", headers=headers_a).status_code == 200

    # 5. Member A's overview reflects only Member A's items
    ov = client.get("/api/overview?mode=demo", headers=headers_a).json()
    assert ov["investigations_count"] == 1
    assert all(r["id"] != "inv-member-b" for r in ov["recent_investigations"])


def test_admin_role_authorization_and_boundaries(auth0_security_env):
    client = auth0_security_env["client"]
    db = auth0_security_env["db"]
    sub_admin = "auth0|admin-user"
    sub_target = "auth0|new-target-user"
    _setup_user_with_role(db, sub_admin, "admin")
    _setup_user_with_role(db, sub_target, "member")

    token_admin = auth0_security_env["issue_token"](sub_admin)
    headers = {"Authorization": f"Bearer {token_admin}"}

    # 1. Admin can read audit logs and members
    assert client.get("/api/audit-logs", headers=headers).status_code == 200
    assert client.get("/api/organization/members", headers=headers).status_code == 200

    # 2. Admin CANNOT assign owner
    target_new = "auth0|target-new"
    _setup_user_with_role(db, target_new, "member")
    res_add_owner = client.post("/api/organization/members", json={"auth0_sub": target_new, "role": "owner"}, headers=headers)
    assert res_add_owner.status_code == 403

    # 3. Admin CANNOT assign admin
    res_add_admin = client.post("/api/organization/members", json={"auth0_sub": target_new, "role": "admin"}, headers=headers)
    assert res_add_admin.status_code == 403

    # 4. Admin CANNOT update organization name
    assert client.patch("/api/organization", json={"name": "Admin Renamed"}, headers=headers).status_code == 403

    # 5. Admin CANNOT modify an Owner member
    sub_owner = "auth0|existing-owner"
    _setup_user_with_role(db, sub_owner, "owner")
    owner_mem = db.scalar(select(OrganizationMembershipRecord).where(OrganizationMembershipRecord.user_id == db.scalar(select(UserRecord.id).where(UserRecord.auth0_sub == sub_owner))))
    res_mod_owner = client.patch(f"/api/organization/members/{owner_mem.id}", json={"status": "disabled"}, headers=headers)
    assert res_mod_owner.status_code == 403


def test_owner_role_authorization_and_last_owner_protection(auth0_security_env):
    client = auth0_security_env["client"]
    db = auth0_security_env["db"]
    sub_owner = "auth0|primary-owner"
    # Ensure any initial test memberships from conftest are removed so sub_owner is the sole owner
    existing_members = db.scalars(select(OrganizationMembershipRecord).where(OrganizationMembershipRecord.organization_id == LOCAL_ORGANIZATION_ID)).all()
    for m in existing_members:
        db.delete(m)
    db.commit()

    _setup_user_with_role(db, sub_owner, "owner")

    token_owner = auth0_security_env["issue_token"](sub_owner)
    headers = {"Authorization": f"Bearer {token_owner}"}

    # 1. Owner can update organization settings
    update_org = client.patch("/api/organization", json={"name": "FlagPilot Verified Org"}, headers=headers)
    assert update_org.status_code == 200
    assert update_org.json()["name"] == "FlagPilot Verified Org"

    # 2. Owner can promote an existing user to admin
    sub_member = "auth0|member-to-promote"
    _setup_user_with_role(db, sub_member, "member")
    member_mem = db.scalar(select(OrganizationMembershipRecord).where(OrganizationMembershipRecord.user_id == db.scalar(select(UserRecord.id).where(UserRecord.auth0_sub == sub_member))))
    res_promote = client.patch(f"/api/organization/members/{member_mem.id}", json={"role": "admin"}, headers=headers)
    assert res_promote.status_code == 200
    assert res_promote.json()["role"] == "admin"

    # 3. Owner CANNOT disable or demote the last active owner
    owner_mem = db.scalar(select(OrganizationMembershipRecord).where(OrganizationMembershipRecord.user_id == db.scalar(select(UserRecord.id).where(UserRecord.auth0_sub == sub_owner))))
    res_disable = client.patch(f"/api/organization/members/{owner_mem.id}", json={"status": "disabled"}, headers=headers)
    assert res_disable.status_code == 409
    assert res_disable.json()["detail"]["code"] == "last_active_owner"

    res_demote = client.patch(f"/api/organization/members/{owner_mem.id}", json={"role": "member"}, headers=headers)
    assert res_demote.status_code == 409
    assert res_demote.json()["detail"]["code"] == "last_active_owner"


def test_self_approval_prevented_for_owner_and_admin(auth0_security_env):
    client = auth0_security_env["client"]
    db = auth0_security_env["db"]
    sub_owner = "auth0|self-approver-owner"
    _setup_user_with_role(db, sub_owner, "owner")

    prop = FeatureProposalRecord(
        id="prop-self-test",
        organization_id=LOCAL_ORGANIZATION_ID,
        project_id="p",
        feature_id="f",
        feature_name="F",
        environment_key="e",
        reason="test self",
        requested_by=sub_owner,
        requester_verified=True,
        status="pending",
    )
    inv = InvestigationRecord(
        id="inv-self-test",
        organization_id=LOCAL_ORGANIZATION_ID,
        experiment_id="exp-self",
        experiment_name="Exp Self",
        environment_key="e",
        source_mode="demo",
        trust_verdict="TRUSTWORTHY",
        risk_level="LOW",
        confidence_score=0.9,
        findings_count=0,
        requested_by=sub_owner,
        payload_json={"findings": [], "recommendations": []},
    )
    appr = ApprovalRecord(
        id="appr-self-test",
        organization_id=LOCAL_ORGANIZATION_ID,
        investigation_id=inv.id,
        action_type="enable",
        title="Enable",
        reasoning="test",
        expected_impact="test",
        status="pending",
    )
    db.add_all([prop, inv, appr])
    db.commit()

    token = auth0_security_env["issue_token"](sub_owner)
    headers = {"Authorization": f"Bearer {token}"}

    # Rejecting own proposal is blocked
    res_prop = client.post(f"/api/feature-proposals/{prop.id}/decide", json={"decision": "reject"}, headers=headers)
    assert res_prop.status_code == 403
    assert res_prop.json()["detail"]["code"] == "self_approval"

    # Approving own investigation is blocked
    res_inv = client.post(f"/api/investigations/{inv.id}/approve", json={"approval_id": appr.id, "decision": "approve"}, headers=headers)
    assert res_inv.status_code == 403
    assert res_inv.json()["detail"]["code"] == "self_approval"

    # Spoofing decided_by in body does NOT bypass self_approval check
    res_spoof = client.post(f"/api/feature-proposals/{prop.id}/decide", json={"decision": "reject", "decided_by": "auth0|someone-else"}, headers=headers)
    assert res_spoof.status_code == 403
    assert res_spoof.json()["detail"]["code"] == "self_approval"


# ==============================================================================
# 3. Cross-Organization Tenant Isolation Tests
# ==============================================================================

def test_cross_organization_tenant_isolation(auth0_security_env):
    client = auth0_security_env["client"]
    db = auth0_security_env["db"]

    # Create Org B
    org_b = OrganizationRecord(id="org-tenant-b", slug="tenant-b", name="Tenant B Corp")
    db.add(org_b)

    sub_user_a = "auth0|user-org-a"
    sub_user_b = "auth0|user-org-b"
    _setup_user_with_role(db, sub_user_a, "owner", org_id=LOCAL_ORGANIZATION_ID)
    _setup_user_with_role(db, sub_user_b, "owner", org_id=org_b.id)

    inv_b = InvestigationRecord(
        id="inv-org-b",
        organization_id=org_b.id,
        experiment_id="exp-b",
        experiment_name="Exp B",
        environment_key="e",
        source_mode="demo",
        trust_verdict="CAUTION",
        risk_level="MEDIUM",
        confidence_score=0.6,
        findings_count=0,
        requested_by=sub_user_b,
        payload_json={},
    )
    prop_b = FeatureProposalRecord(
        id="prop-org-b",
        organization_id=org_b.id,
        project_id="p",
        feature_id="f",
        feature_name="F",
        environment_key="e",
        reason="test B",
        requested_by=sub_user_b,
        requester_verified=True,
        status="pending",
    )
    audit_b = AuditLogRecord(
        id="log-org-b",
        organization_id=org_b.id,
        event_type="TEST_B",
        actor=sub_user_b,
        actor_subject=sub_user_b,
        target_type="feature_proposal",
        target_id=prop_b.id,
    )
    db.add_all([inv_b, prop_b, audit_b])
    db.commit()

    token_a = auth0_security_env["issue_token"](sub_user_a)
    headers_a = {"Authorization": f"Bearer {token_a}"}

    # 1. Specifying unauthorized organization selector -> 404
    res_bad_sel = client.get("/api/features", headers={**headers_a, "X-Organization-Id": org_b.id})
    assert res_bad_sel.status_code == 404
    assert res_bad_sel.json()["detail"]["code"] == "organization_not_found"

    # 2. Direct ID access to Org B's records from Org A returns 404
    assert client.get(f"/api/investigations/{inv_b.id}", headers=headers_a).status_code == 404
    assert client.get(f"/api/feature-proposals/{prop_b.id}", headers=headers_a).status_code == 404
    assert client.post(f"/api/feature-proposals/{prop_b.id}/decide", json={"decision": "reject"}, headers=headers_a).status_code == 404

    # 3. List endpoints do not contain Org B's records
    history_ids = [h["id"] for h in client.get("/api/history", headers=headers_a).json()]
    assert inv_b.id not in history_ids

    proposals_ids = [p["id"] for p in client.get("/api/feature-proposals", headers=headers_a).json()["proposals"]]
    assert prop_b.id not in proposals_ids

    audit_ids = [a["id"] for a in client.get("/api/audit-logs", headers=headers_a).json()]
    assert audit_b.id not in audit_ids

    # 4. User B calling Flagsmith external endpoints in Org B fails with 503 (no per-org credentials yet)
    token_b = auth0_security_env["issue_token"](sub_user_b)
    headers_b = {"Authorization": f"Bearer {token_b}"}
    res_flagsmith = client.get("/api/features", headers=headers_b)
    assert res_flagsmith.status_code == 503
    assert res_flagsmith.json()["detail"]["code"] == "organization_integration_unavailable"


# ==============================================================================
# 4. Negative Security Tests: Headers, Injection, Unverified Legacy
# ==============================================================================

def test_negative_security_malformed_and_tampered_headers(auth0_security_env):
    client = auth0_security_env["client"]
    db = auth0_security_env["db"]
    sub = "auth0|header-test-user"
    _setup_user_with_role(db, sub, "owner")
    token = auth0_security_env["issue_token"](sub)

    # 1. Missing Authorization header
    assert client.get("/api/features").status_code == 401

    # 2. Basic auth header instead of Bearer
    assert client.get("/api/features", headers={"Authorization": "Basic dXNlcjpwYXNz"}).status_code == 401

    # 3. Malformed Bearer token
    assert client.get("/api/features", headers={"Authorization": "Bearer not-a-valid-jwt"}).status_code == 401

    # 4. SQL Injection attempt in X-Organization-Id header
    sql_inj = client.get("/api/features", headers={"Authorization": f"Bearer {token}", "X-Organization-Id": "' OR 1=1 --"})
    assert sql_inj.status_code == 404
    assert sql_inj.json()["detail"]["code"] == "organization_not_found"

    # 5. Path traversal attempt in X-Organization-Id header
    traversal = client.get("/api/features", headers={"Authorization": f"Bearer {token}", "X-Organization-Id": "../../etc/passwd"})
    assert traversal.status_code == 404
    assert traversal.json()["detail"]["code"] == "organization_not_found"


def test_legacy_unverified_records_cannot_be_decided(auth0_security_env):
    client = auth0_security_env["client"]
    db = auth0_security_env["db"]
    sub_reviewer = "auth0|reviewer-owner"
    _setup_user_with_role(db, sub_reviewer, "owner")

    # Legacy proposal where requester_verified is False
    legacy_prop = FeatureProposalRecord(
        id="legacy-prop-pending",
        organization_id=LOCAL_ORGANIZATION_ID,
        project_id="p",
        feature_id="f",
        feature_name="F",
        environment_key="e",
        reason="legacy reason",
        requested_by="old-unverified-requester",
        requester_verified=False,
        status="pending",
    )
    # Legacy investigation where requested_by is None
    legacy_inv = InvestigationRecord(
        id="legacy-inv-pending",
        organization_id=LOCAL_ORGANIZATION_ID,
        experiment_id="exp-legacy",
        experiment_name="Exp Legacy",
        environment_key="e",
        source_mode="demo",
        trust_verdict="TRUSTWORTHY",
        risk_level="LOW",
        confidence_score=0.9,
        findings_count=0,
        requested_by=None,
        payload_json={"findings": [], "recommendations": []},
    )
    legacy_appr = ApprovalRecord(
        id="legacy-appr-pending",
        organization_id=LOCAL_ORGANIZATION_ID,
        investigation_id=legacy_inv.id,
        action_type="enable",
        title="Enable",
        reasoning="test",
        expected_impact="test",
        status="pending",
    )
    db.add_all([legacy_prop, legacy_inv, legacy_appr])
    db.commit()

    token = auth0_security_env["issue_token"](sub_reviewer)
    headers = {"Authorization": f"Bearer {token}"}

    # Attempt to decide legacy proposal fails closed with 403
    res_prop = client.post(f"/api/feature-proposals/{legacy_prop.id}/decide", json={"decision": "reject"}, headers=headers)
    assert res_prop.status_code == 403
    assert res_prop.json()["detail"]["code"] == "requester_identity_unavailable"

    # Attempt to decide legacy investigation approval fails closed with 403
    res_inv = client.post(f"/api/investigations/{legacy_inv.id}/approve", json={"approval_id": legacy_appr.id, "decision": "reject"}, headers=headers)
    assert res_inv.status_code == 403
    assert res_inv.json()["detail"]["code"] == "creator_identity_unavailable"
