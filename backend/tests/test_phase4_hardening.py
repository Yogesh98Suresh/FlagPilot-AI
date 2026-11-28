"""Phase 4 tests: DB durability/path stability, analytics, audit filters, drift recovery, duplicates, and security readiness."""

from __future__ import annotations

import json
import os
from pathlib import Path

import httpx
import pytest
from pydantic import SecretStr
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import BACKEND_DIR, resolve_database_url
from app.core.database import Base, create_engine_for_url, init_db
from app.models.db_models import ApprovalRecord, AuditLogRecord, FeatureProposalRecord, InvestigationRecord
from tests.conftest import make_test_settings


def test_resolve_database_url_anchors_relative_sqlite_regardless_of_cwd(tmp_path: Path, monkeypatch):
    expected_abs = f"sqlite:///{(BACKEND_DIR / 'flagpilot.db').resolve().as_posix()}"

    monkeypatch.chdir(tmp_path)
    assert resolve_database_url("sqlite:///./flagpilot.db") == expected_abs
    assert resolve_database_url("sqlite:///flagpilot.db") == expected_abs

    # Preserve :memory:, absolute Windows/POSIX paths, and PostgreSQL URLs untouched
    assert resolve_database_url("sqlite:///:memory:") == "sqlite:///:memory:"
    assert resolve_database_url("sqlite:///C:/temp/custom.db") == "sqlite:///C:/temp/custom.db"
    assert resolve_database_url("sqlite:////var/lib/flagpilot.db") == "sqlite:////var/lib/flagpilot.db"
    assert (
        resolve_database_url("postgresql+psycopg://u:p@localhost:5432/flagpilot")
        == "postgresql+psycopg://u:p@localhost:5432/flagpilot"
    )


def test_sqlite_engine_enables_durability_pragmas_and_persists_across_restarts(tmp_path: Path):
    db_file = tmp_path / "restart_durability.db"
    db_url = f"sqlite:///{db_file.as_posix()}"

    # Simulated Process Run #1
    eng1 = create_engine_for_url(db_url)
    init_db(target_engine=eng1)
    Session1 = sessionmaker(autocommit=False, autoflush=False, bind=eng1, class_=Session)
    with Session1() as s1:
        fk_enabled = s1.execute(text("PRAGMA foreign_keys;")).scalar()
        journal_mode = str(s1.execute(text("PRAGMA journal_mode;")).scalar() or "").lower()
        busy_timeout = s1.execute(text("PRAGMA busy_timeout;")).scalar()
        assert fk_enabled == 1
        assert journal_mode == "wal"
        assert busy_timeout == 5000

        s1.add(
            FeatureProposalRecord(
                id="fprop-persist-1",
                project_id="77",
                feature_id="306150",
                feature_name="checkout_one_click",
                feature_type="STANDARD",
                environment_key="env-dev",
                environment_name="Development",
                feature_state_id="fs-1",
                change_enabled=True,
                current_enabled=False,
                proposed_enabled=True,
                change_value=False,
                current_value_json=False,
                proposed_value_json=False,
                validation_status="valid",
                validation_messages_json=[],
                risk_level="LOW",
                risk_factors_json=[],
                reason="Persist across restart check",
                status="approved",
                decided_by="reviewer",
            )
        )
        s1.add(
            AuditLogRecord(
                id="log-persist-1",
                event_type="FEATURE_PROPOSAL_APPROVED",
                actor="reviewer",
                target_type="feature_proposal",
                target_id="fprop-persist-1",
                details_json={"proposal_id": "fprop-persist-1", "executed": False},
            )
        )
        s1.commit()
    eng1.dispose()

    # Simulated Process Restart (#2): init_db must preserve existing records
    eng2 = create_engine_for_url(db_url)
    init_db(target_engine=eng2)
    Session2 = sessionmaker(autocommit=False, autoflush=False, bind=eng2, class_=Session)
    with Session2() as s2:
        row = s2.get(FeatureProposalRecord, "fprop-persist-1")
        assert row is not None
        assert row.status == "approved"
        assert s2.get(AuditLogRecord, "log-persist-1") is not None
    eng2.dispose()


def test_duplicate_proposal_rejection_analytics_audit_filters_and_drift_recovery(
    client, db_session, monkeypatch
):
    state_box = {"state_id": 1882236, "enabled": False, "value": False}
    methods_seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        methods_seen.append(request.method)
        p = request.url.path
        if p == "/api/v1/environments/env-dev/":
            return httpx.Response(200, json={"id": 10, "api_key": "env-dev", "name": "Development", "project": 77})
        if p == "/api/v1/projects/77/features/306150/":
            return httpx.Response(
                200,
                json={"id": 306150, "name": "checkout_one_click", "type": "STANDARD", "project": 77},
            )
        if p == "/api/v1/environments/env-dev/featurestates/":
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": state_box["state_id"],
                            "feature": 306150,
                            "feature_segment": None,
                            "identity": None,
                            "enabled": state_box["enabled"],
                            "feature_state_value": state_box["value"],
                        }
                    ]
                },
            )
        return httpx.Response(404)

    orig_async_client = httpx.AsyncClient
    live_settings = make_test_settings(
        flagsmith_api_token=SecretStr("fs-phase4-tok"),
        flagsmith_project_id="77",
        flagsmith_environment_api_key="",
        ai_provider="none",
        allow_flagsmith_writes=False,
    )
    from app.core.config import get_settings

    client.app.dependency_overrides[get_settings] = lambda: live_settings
    monkeypatch.setattr(
        "app.connectors.flagsmith.httpx.AsyncClient",
        lambda **kwargs: orig_async_client(**{**kwargs, "transport": httpx.MockTransport(handler)}),
    )

    # 1. Create pending proposal
    r1 = client.post(
        "/api/feature-proposals",
        json={
            "feature_id": "306150",
            "environment_key": "env-dev",
            "change_enabled": True,
            "proposed_enabled": True,
            "reason": "Initial QA enable",
            "requested_by": "alice",
        },
    )
    assert r1.status_code == 201
    p1_id = r1.json()["id"]
    db_session.get(FeatureProposalRecord, p1_id).requested_by = "auth0|proposal-creator"
    db_session.commit()

    # 2. Duplicate identical pending proposal is blocked with 409 duplicate_proposal
    r_dup = client.post(
        "/api/feature-proposals",
        json={
            "feature_id": "306150",
            "environment_key": "env-dev",
            "change_enabled": True,
            "proposed_enabled": True,
            "reason": "Accidental double-click",
            "requested_by": "alice",
        },
    )
    assert r_dup.status_code == 409
    assert r_dup.json()["detail"]["code"] == "duplicate_proposal"

    # 3. Simulate Flagsmith live drift -> approve fails with 409 baseline_drift and keeps audit clean
    state_box["value"] = "external-hotfix"
    drift_resp = client.post(
        f"/api/feature-proposals/{p1_id}/decide",
        json={"decision": "approve", "decision_note": "Reviewer note kept", "decided_by": "bob"},
    )
    assert drift_resp.status_code == 409
    assert drift_resp.json()["detail"]["code"] == "baseline_drift"
    assert client.get(f"/api/feature-proposals/{p1_id}").json()["status"] == "pending"

    # 4. Recovery: reject stale proposal cleanly, then create new proposal against refreshed baseline
    rej_resp = client.post(
        f"/api/feature-proposals/{p1_id}/decide",
        json={"decision": "reject", "decision_note": "Rejected due to drift", "decided_by": "bob"},
    )
    assert rej_resp.status_code == 200
    assert rej_resp.json()["status"] == "rejected"

    r2 = client.post(
        "/api/feature-proposals",
        json={
            "feature_id": "306150",
            "environment_key": "env-dev",
            "change_enabled": True,
            "proposed_enabled": True,
            "reason": "Recreate after baseline refresh",
            "requested_by": "alice",
        },
    )
    assert r2.status_code == 201
    p2 = r2.json()
    assert p2["current_value"] == "external-hotfix"

    # 5. Analytics endpoint returns authoritative full-dataset totals & scope
    analytics_resp = client.get("/api/feature-proposals/analytics")
    assert analytics_resp.status_code == 200
    analytics = analytics_resp.json()
    assert analytics["total"] == 2
    assert analytics["by_status"]["pending"] == 1
    assert analytics["by_status"]["rejected"] == 1
    assert analytics["by_risk"]["LOW"] == 2
    assert analytics["scope"] == "organization"
    assert "2 persisted" in analytics["scope_note"]

    # 6. Audit logs endpoint supports target_type & event_type filtering
    # Also run a demo investigation so non-proposal audit logs exist in DB
    client.post(
        "/api/investigations",
        json={"experiment_id": "exp-demo-srm-checkout", "mode": "demo", "include_ai_explanation": False},
    )
    prop_logs = client.get("/api/audit-logs?target_type=feature_proposal&limit=50")
    assert prop_logs.status_code == 200
    assert len(prop_logs.json()) == 3
    assert all(item["target_type"] == "feature_proposal" for item in prop_logs.json())

    rej_logs = client.get("/api/audit-logs?target_type=feature_proposal&event_type=FEATURE_PROPOSAL_REJECTED")
    assert rej_logs.status_code == 200
    assert len(rej_logs.json()) == 1
    assert rej_logs.json()[0]["target_id"] == p1_id

    # 7. GET-only Flagsmith access & no secret leakage
    assert methods_seen and all(m == "GET" for m in methods_seen)
    assert "fs-phase4-tok" not in json.dumps(analytics)
    assert "fs-phase4-tok" not in prop_logs.text


def test_settings_reports_security_readiness_honestly_without_claiming_auth(client):
    resp = client.get("/api/settings")
    assert resp.status_code == 200
    data = resp.json()
    assert data["allow_flagsmith_writes"] is False
    sec = data["security"]
    assert sec["authentication_configured"] is False
    assert sec["authorization_enforced"] is False
    assert sec["tenant_isolation_enabled"] is False
    assert sec["production_ready"] is False
    assert sec["identity_mode"] == "configuration_required"
    assert sec["supported_roles_planned"] == ["owner", "admin", "member"]
    assert any("Auth0 is not configured" in w for w in sec["warnings"])


def test_failed_audit_insert_rolls_back_proposal_atomically(db_session):
    proposal = FeatureProposalRecord(
        id="fprop-rollback-1",
        project_id="77",
        feature_id="306150",
        feature_name="checkout_one_click",
        feature_type="STANDARD",
        environment_key="env-dev",
        environment_name="Development",
        feature_state_id="1",
        change_enabled=True,
        current_enabled=False,
        proposed_enabled=True,
        change_value=False,
        current_value_json=False,
        proposed_value_json=False,
        validation_status="valid",
        validation_messages_json=[],
        risk_level="LOW",
        risk_factors_json=[],
        reason="Atomic rollback test",
        status="pending",
    )
    db_session.add(proposal)
    db_session.commit()

    # Start atomic transaction, modify proposal, and force a constraint failure on AuditLogRecord (duplicate PK / None id)
    db_session.add(
        AuditLogRecord(
            id="log-dup",
            event_type="TEST_SEED",
            actor="system",
            target_type="feature_proposal",
            target_id="fprop-rollback-1",
            details_json={},
        )
    )
    db_session.commit()

    proposal.status = "approved"
    # Duplicate primary key 'log-dup' forces IntegrityError on commit
    db_session.add(
        AuditLogRecord(
            id="log-dup",
            event_type="FEATURE_PROPOSAL_APPROVED",
            actor="reviewer",
            target_type="feature_proposal",
            target_id="fprop-rollback-1",
            details_json={},
        )
    )
    with pytest.raises(Exception):
        db_session.commit()
    db_session.rollback()

    refreshed = db_session.get(FeatureProposalRecord, "fprop-rollback-1")
    assert refreshed is not None
    assert refreshed.status == "pending"
    count_logs = db_session.scalar(
        select(func.count(AuditLogRecord.id)).where(AuditLogRecord.target_id == "fprop-rollback-1")
    )
    assert count_logs == 1
