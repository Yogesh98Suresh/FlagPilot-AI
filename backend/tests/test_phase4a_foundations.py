from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from fastapi import HTTPException

from app.api.routes import get_audit_logs, get_history, get_investigation
from app.connectors.flagsmith import FlagsmithConnectorError
from app.core.database import ensure_database_ready
from app.core.tenancy import (
    current_organization_id,
    get_organization_scoped,
    organization_context,
    scope_statement,
)
from app.models.db_models import (
    LOCAL_ORGANIZATION_ID,
    ApprovalRecord,
    AuditLogRecord,
    FeatureProposalRecord,
    InvestigationRecord,
    OrganizationRecord,
)
from app.services.feature_proposal_service import (
    get_feature_proposal,
    get_feature_proposal_analytics,
    list_feature_proposals,
)


def _insert_legacy_rows(path: Path) -> tuple[tuple[str, str], ...]:
    connection = sqlite3.connect(path)
    try:
        for i in range(12):
            connection.execute(
                "INSERT INTO investigations VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (f"inv-{i}", f"exp-{i}", f"Experiment {i}", "env-local", "demo", "review", "LOW", 0.8, 1, "{}", "2026-01-01 00:00:00"),
            )
        for i in range(14):
            connection.execute(
                "INSERT INTO approvals VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (f"apr-{i}", f"inv-{i % 12}", "pause_experiment", "Pause", f"exp-{i}", "env-local", "demo", "reason", "impact", 0, "pending", None, None, None, None, None, "2026-01-01 00:00:00"),
            )
        proposals = (
            ("proposal-approved", "approved"),
            ("proposal-rejected", "rejected"),
        )
        for proposal_id, status in proposals:
            connection.execute(
                """INSERT INTO feature_proposals (
                    id, project_id, feature_id, feature_name, feature_type, environment_key,
                    environment_name, feature_state_id, source_mode, baseline_snapshot_json,
                    change_enabled, current_enabled, proposed_enabled, change_value,
                    current_value_json, proposed_value_json, validation_status,
                    validation_messages_json, risk_level, risk_factors_json, ai_assessment_json,
                    reason, requested_by, status, decided_by, decision_note, decided_at,
                    execution_blocked_reason, created_at
                ) VALUES (?, 'project', 'feature', 'Feature', 'STANDARD', 'env-local',
                    'Local', 'state', 'live', '{}', 1, 0, 1, 0, 'false', 'false',
                    'valid', '[]', 'LOW', '[]', NULL, 'reason', 'operator', ?,
                    'reviewer', NULL, NULL, NULL, '2026-01-01 00:00:00')""",
                (proposal_id, status),
            )
        for i in range(16):
            connection.execute(
                "INSERT INTO audit_logs VALUES (?, ?, ?, ?, ?, ?, ?)",
                (f"log-{i}", "TEST", "operator", "test", f"{i}", "{}", "2026-01-01 00:00:00"),
            )
        connection.commit()
        return proposals
    finally:
        connection.close()


def _migration_config(path: Path) -> Config:
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    config.attributes["database_url"] = f"sqlite:///{path.resolve().as_posix()}"
    return config


def test_alembic_backfills_all_legacy_records_and_tenant_rollback_preserves_them(tmp_path: Path):
    database = tmp_path / "migration.db"
    config = _migration_config(database)
    command.upgrade(config, "0001_initial_schema")
    legacy_engine = create_engine(f"sqlite:///{database.resolve().as_posix()}")
    try:
        with Session(legacy_engine) as legacy_session:
            with pytest.raises(HTTPException) as migration_required:
                ensure_database_ready(legacy_session)
            assert migration_required.value.status_code == 503
    finally:
        legacy_engine.dispose()
    original_proposals = _insert_legacy_rows(database)
    connection = sqlite3.connect(database)
    try:
        connection.execute("DROP TABLE alembic_version")
        connection.commit()
    finally:
        connection.close()

    command.stamp(config, "0001_initial_schema")
    command.upgrade(config, "head")
    connection = sqlite3.connect(database)
    try:
        assert connection.execute("PRAGMA quick_check").fetchone()[0] == "ok"
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
        assert connection.execute("SELECT COUNT(*) FROM organizations").fetchone()[0] == 1
        assert connection.execute(
            "SELECT id, slug FROM organizations"
        ).fetchone() == (LOCAL_ORGANIZATION_ID, "local-development")
        for table, expected in (("investigations", 12), ("approvals", 14), ("feature_proposals", 2), ("audit_logs", 16)):
            assert connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == expected
            assert connection.execute(
                f"SELECT COUNT(*) FROM {table} WHERE organization_id = ?",
                (LOCAL_ORGANIZATION_ID,),
            ).fetchone()[0] == expected
        assert tuple(connection.execute("SELECT id, status FROM feature_proposals ORDER BY id")) == tuple(sorted(original_proposals))
        assert connection.execute(
            "SELECT COUNT(*) FROM feature_proposals WHERE dedupe_key IS NULL"
        ).fetchone()[0] == 0
    finally:
        connection.close()

    command.downgrade(config, "0001_initial_schema")
    connection = sqlite3.connect(database)
    try:
        assert connection.execute("PRAGMA quick_check").fetchone()[0] == "ok"
        assert connection.execute("SELECT COUNT(*) FROM investigations").fetchone()[0] == 12
        assert connection.execute("SELECT COUNT(*) FROM approvals").fetchone()[0] == 14
        assert connection.execute("SELECT COUNT(*) FROM feature_proposals").fetchone()[0] == 2
        assert connection.execute("SELECT COUNT(*) FROM audit_logs").fetchone()[0] == 16
        assert tuple(connection.execute("SELECT id, status FROM feature_proposals ORDER BY id")) == tuple(sorted(original_proposals))
        columns = {row[1] for row in connection.execute("PRAGMA table_info(feature_proposals)")}
        assert "organization_id" not in columns
    finally:
        connection.close()


def test_pending_proposal_fingerprint_has_database_uniqueness(tmp_path: Path):
    database = tmp_path / "dedupe.db"
    config = _migration_config(database)
    command.upgrade(config, "head")
    connection = sqlite3.connect(database)
    try:
        connection.execute(
            """INSERT INTO feature_proposals (
                id, organization_id, dedupe_key, project_id, feature_id, feature_name,
                environment_key, environment_name, source_mode, baseline_snapshot_json,
                change_enabled, change_value, validation_status, validation_messages_json,
                risk_level, risk_factors_json, reason, requested_by, status, created_at
            ) VALUES ('p1', ?, 'same-key', 'pr', 'f', 'F', 'env', 'Dev', 'live', '{}',
                1, 0, 'valid', '[]', 'LOW', '[]', 'reason', 'alice', 'pending', '2026-01-01')""",
            (LOCAL_ORGANIZATION_ID,),
        )
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute(
                """INSERT INTO feature_proposals (
                    id, organization_id, dedupe_key, project_id, feature_id, feature_name,
                    environment_key, environment_name, source_mode, baseline_snapshot_json,
                    change_enabled, change_value, validation_status, validation_messages_json,
                    risk_level, risk_factors_json, reason, requested_by, status, created_at
                ) VALUES ('p2', ?, 'same-key', 'pr', 'f', 'F', 'env', 'Dev', 'live', '{}',
                    1, 0, 'valid', '[]', 'LOW', '[]', 'reason', 'alice', 'pending', '2026-01-01')""",
                (LOCAL_ORGANIZATION_ID,),
            )
    finally:
        connection.close()


def _proposal(record_id: str, organization_id: str, status: str) -> FeatureProposalRecord:
    return FeatureProposalRecord(
        id=record_id,
        organization_id=organization_id,
        project_id="project",
        feature_id=record_id,
        feature_name=record_id,
        environment_key="env",
        environment_name="Development",
        source_mode="live",
        reason="test",
        requested_by="operator",
        status=status,
    )


def test_organization_scoped_service_queries_hide_other_organizations(db_session):
    local_id = LOCAL_ORGANIZATION_ID
    other_id = "org_other_test"
    db_session.add(OrganizationRecord(id=other_id, slug="other-test", name="Other Test"))
    db_session.add_all(
        [
            _proposal("proposal-local", local_id, "approved"),
            _proposal("proposal-other", other_id, "rejected"),
        ]
    )
    db_session.add_all(
        [
            InvestigationRecord(
                id="inv-local", organization_id=local_id, experiment_id="exp-local",
                experiment_name="Local", trust_verdict="CAUTION", risk_level="LOW",
                confidence_score=0.8, findings_count=0, payload_json={},
            ),
            InvestigationRecord(
                id="inv-other", organization_id=other_id, experiment_id="exp-other",
                experiment_name="Other", trust_verdict="CAUTION", risk_level="LOW",
                confidence_score=0.8, findings_count=0, payload_json={},
            ),
        ]
    )
    db_session.add_all(
        [
            AuditLogRecord(id="log-local", organization_id=local_id, event_type="TEST", actor="a", target_type="x", target_id="1"),
            AuditLogRecord(id="log-other", organization_id=other_id, event_type="TEST", actor="b", target_type="x", target_id="2"),
        ]
    )
    db_session.commit()

    assert current_organization_id() is None
    with organization_context(local_id):
        listed = list_feature_proposals(db_session, limit=20)
        assert [item.id for item in listed.proposals] == ["proposal-local"]
        assert get_feature_proposal_analytics(db_session).total == 1
        assert get_organization_scoped(db_session, FeatureProposalRecord, "proposal-other") is None
        with pytest.raises(FlagsmithConnectorError):
            get_feature_proposal(db_session, "proposal-other")
        scoped_logs = db_session.scalars(
            scope_statement(select(AuditLogRecord), AuditLogRecord)
        ).all()
        assert [row.id for row in scoped_logs] == ["log-local"]
        assert [row.id for row in get_audit_logs(limit=50, target_type=None, event_type=None, db=db_session)] == ["log-local"]
        assert [row.id for row in get_history(limit=50, db=db_session)] == ["inv-local"]
        with pytest.raises(HTTPException) as not_found:
            get_investigation("inv-other", db=db_session)
        assert not_found.value.status_code == 404
    assert current_organization_id() is None


def test_organization_slug_is_unique(db_session):
    db_session.add(OrganizationRecord(id="org-duplicate", slug="local-development", name="Duplicate"))
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()
