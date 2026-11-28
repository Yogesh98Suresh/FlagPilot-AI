"""End-to-end FastAPI integration tests."""


def test_full_investigation_history_overview_and_approval_flow(client, db_session):
    # 1. Connection test (auto -> demo ready when unconfigured)
    conn = client.post("/api/connection/test", json={"mode": "auto"})
    assert conn.status_code == 200
    assert conn.json()["connected"] is True
    assert conn.json()["mode"] == "demo"

    # 2. List experiments
    exps = client.get("/api/experiments?mode=demo")
    assert exps.status_code == 200
    exp_list = exps.json()["experiments"]
    assert len(exp_list) == 5

    # 3. Get experiment detail
    detail = client.get("/api/experiments/exp-demo-srm-checkout?mode=demo")
    assert detail.status_code == 200
    assert detail.json()["id"] == "exp-demo-srm-checkout"

    # 4. Run investigation
    inv_resp = client.post(
        "/api/investigations",
        json={"experiment_id": "exp-demo-srm-checkout", "mode": "demo", "include_ai_explanation": True},
    )
    assert inv_resp.status_code == 201
    inv = inv_resp.json()
    from app.models.db_models import InvestigationRecord
    db_session.get(InvestigationRecord, inv["id"]).requested_by = "auth0|proposal-creator"
    db_session.commit()
    assert inv["trust_verdict"] == "UNRELIABLE"
    assert inv["source_mode"] == "demo"
    assert inv["evidence_completeness_score"] == 1.0
    assert any(s.startswith("simulated_fixture:") for s in inv["retrieved_sources"])
    assert "e-" in inv["statistical_summary"]["srm"]["p_value_display"]
    assert len(inv["findings"]) >= 2
    assert len(inv["evidence_catalog"]) >= 2

    # 5. Fetch persisted investigation
    fetched = client.get(f"/api/investigations/{inv['id']}")
    assert fetched.status_code == 200
    assert fetched.json()["id"] == inv["id"]

    # 6. Reject recommendation via API
    rec = next(r for r in inv["recommendations"] if r["supported_for_execution"])
    reject_resp = client.post(
        f"/api/investigations/{inv['id']}/approve",
        json={"approval_id": rec["approval_id"], "decision": "reject", "decision_note": "Investigating manually first"},
    )
    assert reject_resp.status_code == 200
    assert reject_resp.json()["status"] == "rejected"
    assert reject_resp.json()["executed"] is False
    from app.models.db_models import AuditLogRecord
    decision_log = db_session.query(AuditLogRecord).filter_by(target_type="approval", target_id=rec["approval_id"]).one()
    assert decision_log.actor_subject == "auth0|test-actor"

    # 7. History, overview, and audit logs reflect persisted state
    hist = client.get("/api/history")
    assert hist.status_code == 200
    assert len(hist.json()) == 1
    assert hist.json()[0]["id"] == inv["id"]

    overview = client.get("/api/overview?mode=demo")
    assert overview.status_code == 200
    ov = overview.json()
    assert ov["investigations_count"] == 1
    assert ov["experiments_count"] == 5
    assert ov["trust_distribution"]["UNRELIABLE"] == 1

    logs = client.get("/api/audit-logs")
    assert logs.status_code == 200
    assert len(logs.json()) >= 2


def test_live_mode_without_token_fails_honestly(client):
    resp = client.post(
        "/api/investigations",
        json={"experiment_id": "exp-1", "mode": "live"},
    )
    assert resp.status_code in (400, 401, 502, 503)


def test_investigation_creator_cannot_approve_or_reject_own_action(client):
    created = client.post("/api/investigations", json={"experiment_id": "exp-demo-srm-checkout", "mode": "demo"})
    assert created.status_code == 201
    inv = created.json()
    recommendation = next(r for r in inv["recommendations"] if r["approval_id"])
    response = client.post(
        f"/api/investigations/{inv['id']}/approve",
        json={"approval_id": recommendation["approval_id"], "decision": "reject"},
    )
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "self_approval"
