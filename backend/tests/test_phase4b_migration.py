from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text


def _config(database: Path) -> Config:
    config = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    config.attributes["database_url"] = f"sqlite:///{database.as_posix()}"
    return config


def test_auth_migration_up_down_is_reversible_on_disposable_database(tmp_path):
    database = tmp_path / "migration-test.db"
    config = _config(database)
    command.upgrade(config, "0002_organization_foundations")
    engine = create_engine(f"sqlite:///{database.as_posix()}")
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO investigations (id, organization_id, experiment_id, experiment_name, environment_key, source_mode, trust_verdict, risk_level, confidence_score, findings_count, payload_json, created_at) VALUES ('inv-keep', 'org_local_development', 'exp', 'Experiment', '', 'demo', 'uncertain', 'low', 0, 0, '{}', CURRENT_TIMESTAMP)"))
        conn.execute(text("INSERT INTO feature_proposals (id, organization_id, project_id, feature_id, feature_name, environment_key, environment_name, source_mode, baseline_snapshot_json, change_enabled, change_value, validation_status, validation_messages_json, risk_level, risk_factors_json, reason, requested_by, status, created_at) VALUES ('proposal-legacy', 'org_local_development', 'p', 'f', 'Flag', 'e', 'Env', 'live', '{}', 0, 0, 'valid', '[]', 'LOW', '[]', 'legacy', 'legacy-client-name', 'pending', CURRENT_TIMESTAMP)"))
    command.upgrade(config, "head")
    with engine.connect() as conn:
        assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == "0004_verified_proposal_requesters"
        assert conn.execute(text("SELECT id, organization_id FROM investigations WHERE id='inv-keep'")).one() == ("inv-keep", "org_local_development")
        assert conn.execute(text("SELECT id, requested_by, requester_verified, status FROM feature_proposals WHERE id='proposal-legacy'")).one() == ("proposal-legacy", "legacy-client-name", 0, "pending")
        assert {row[0] for row in conn.execute(text("SELECT name FROM sqlite_master WHERE type='table'"))} >= {"users", "organization_memberships"}
        assert conn.exec_driver_sql("PRAGMA foreign_key_check").all() == []
    command.downgrade(config, "0002_organization_foundations")
    with engine.connect() as conn:
        assert conn.execute(text("SELECT id FROM investigations WHERE id='inv-keep'")).scalar_one() == "inv-keep"
        assert conn.execute(text("SELECT id, requested_by, status FROM feature_proposals WHERE id='proposal-legacy'")).one() == ("proposal-legacy", "legacy-client-name", "pending")
        assert "users" not in {row[0] for row in conn.execute(text("SELECT name FROM sqlite_master WHERE type='table'"))}
    engine.dispose()


def test_auth_migration_refuses_to_discard_identity_data(tmp_path):
    database = tmp_path / "migration-guard.db"
    config = _config(database)
    command.upgrade(config, "head")
    engine = create_engine(f"sqlite:///{database.as_posix()}")
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO users (id, auth0_sub, is_active, created_at, updated_at) VALUES ('user1', 'auth0|1', 1, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"))
    with pytest.raises(RuntimeError, match="Refusing to remove Phase 4B identity data"):
        command.downgrade(config, "0002_organization_foundations")
    engine.dispose()


def test_verified_requester_migration_downgrade_refuses_to_discard_attribution(tmp_path):
    database = tmp_path / "verified-requester-guard.db"
    config = _config(database)
    command.upgrade(config, "head")
    engine = create_engine(f"sqlite:///{database.as_posix()}")
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO feature_proposals (id, organization_id, project_id, feature_id, feature_name, environment_key, environment_name, source_mode, baseline_snapshot_json, change_enabled, change_value, validation_status, validation_messages_json, risk_level, risk_factors_json, reason, requested_by, requester_verified, status, created_at) VALUES ('proposal-verified', 'org_local_development', 'p', 'f', 'Flag', 'e', 'Env', 'live', '{}', 0, 0, 'valid', '[]', 'LOW', '[]', 'verified', 'auth0|subject', 1, 'pending', CURRENT_TIMESTAMP)"))
    with pytest.raises(RuntimeError, match="Refusing to discard verified proposal creator attribution"):
        command.downgrade(config, "0003_auth0_memberships")
    engine.dispose()
