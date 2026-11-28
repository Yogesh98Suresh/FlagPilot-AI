"""Phase 1 tests for Feature Flag Change Proposals: persistence, read-only snapshots, validation, and risk."""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest
from pydantic import SecretStr
from sqlalchemy import create_engine, inspect, select
from sqlalchemy.orm import Session, sessionmaker

from app.connectors.flagsmith import FlagsmithConnector, FlagsmithConnectorError
from app.core.database import Base
from app.engine.feature_proposal_validator import (
    MAX_PROPOSED_VALUE_BYTES,
    validate_and_score_feature_proposal,
)
from app.models.db_models import ApprovalRecord, FeatureProposalRecord, InvestigationRecord
from app.schemas.api_schemas import FeatureProposalBaseline, FeatureProposalCreateRequest
from tests.conftest import make_test_settings


def _make_baseline(**overrides) -> FeatureProposalBaseline:
    defaults = {
        "feature_id": "306150",
        "feature_name": "checkout_one_click",
        "description": "One-click checkout feature",
        "feature_type": "STANDARD",
        "project_id": "77",
        "environment_key": "env-dev",
        "environment_name": "Development",
        "enabled": False,
        "value": False,
        "feature_state_id": "fs-100",
        "multivariate_options": [],
        "source_mode": "live",
        "captured_at": "2026-11-27T12:00:00+00:00",
        "warnings": [],
    }
    defaults.update(overrides)
    return FeatureProposalBaseline(**defaults)


def _make_request(**overrides) -> FeatureProposalCreateRequest:
    defaults = {
        "feature_id": "306150",
        "environment_key": "env-dev",
        "change_enabled": False,
        "proposed_enabled": None,
        "change_value": False,
        "proposed_value": None,
        "reason": "Enable feature after QA sign-off",
        "requested_by": "qa@team",
        "mode": "live",
        "include_ai_explanation": True,
    }
    defaults.update(overrides)
    return FeatureProposalCreateRequest(**defaults)


# ---------------------------------------------------------------------------
# 1. Database table creation & preservation of existing data + falsy values
# ---------------------------------------------------------------------------


def test_feature_proposals_table_created_without_disturbing_existing_records(tmp_path: Path):
    db_file = tmp_path / "existing_flagpilot.db"
    engine = create_engine(
        f"sqlite:///{db_file}",
        connect_args={"check_same_thread": False},
        future=True,
    )
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine, class_=Session)

    # Create pre-existing tables without feature_proposals first
    Base.metadata.create_all(
        bind=engine,
        tables=[InvestigationRecord.__table__, ApprovalRecord.__table__],
    )
    assert "feature_proposals" not in inspect(engine).get_table_names()

    with SessionLocal() as db:
        inv = InvestigationRecord(
            id="inv-existing-1",
            experiment_id="exp-1",
            experiment_name="Existing Experiment",
            environment_key="env-dev",
            source_mode="demo",
            trust_verdict="TRUSTWORTHY",
            risk_level="LOW",
            confidence_score=0.95,
            findings_count=0,
            payload_json={"id": "inv-existing-1"},
        )
        apr = ApprovalRecord(
            id="apr-existing-1",
            investigation_id="inv-existing-1",
            action_type="pause_experiment",
            title="Existing Approval",
            target_id="exp-1",
            environment_key="env-dev",
            source_mode="demo",
            reasoning="Keep intact",
            expected_impact="None",
            supported_for_execution=True,
            status="pending",
        )
        db.add_all([inv, apr])
        db.commit()

    # Running create_all again creates feature_proposals while preserving existing rows
    Base.metadata.create_all(bind=engine)
    assert "feature_proposals" in inspect(engine).get_table_names()

    with SessionLocal() as db:
        assert db.get(InvestigationRecord, "inv-existing-1") is not None
        assert db.get(ApprovalRecord, "apr-existing-1") is not None

        for idx, falsy_val in enumerate([False, 0, "", None]):
            db.add(
                FeatureProposalRecord(
                    id=f"fprop-{idx}",
                    project_id="77",
                    feature_id="306150",
                    feature_name="checkout_one_click",
                    feature_type="STANDARD",
                    environment_key="env-dev",
                    environment_name="Development",
                    feature_state_id="fs-100",
                    change_enabled=True,
                    current_enabled=False,
                    proposed_enabled=True,
                    change_value=True,
                    current_value_json=False,
                    proposed_value_json=falsy_val,
                    validation_status="valid",
                    validation_messages_json=[],
                    risk_level="LOW",
                    risk_factors_json=[],
                    reason="Falsy persistence check",
                )
            )
        db.commit()

        rows = db.scalars(select(FeatureProposalRecord).order_by(FeatureProposalRecord.id)).all()
        assert [r.proposed_value_json for r in rows] == [False, 0, "", None]
        assert rows[0].proposed_value_json is False
        assert rows[1].proposed_value_json == 0 and rows[1].proposed_value_json is not False
        assert rows[2].proposed_value_json == ""
        assert rows[3].proposed_value_json is None

    engine.dispose()


# ---------------------------------------------------------------------------
# 2. Read-only Flagsmith snapshot lookup, pagination & cross-project checks
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_snapshot_lookup_paginates_featurestates_and_uses_only_get():
    methods_seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        methods_seen.append(request.method)
        assert request.headers.get("Authorization") == "Api-Key fs-readonly"
        if request.url.path == "/api/v1/environments/env-dev/":
            return httpx.Response(200, json={"id": 10, "api_key": "env-dev", "name": "Development", "project": 77})
        if request.url.path == "/api/v1/projects/77/features/306150/":
            return httpx.Response(
                200,
                json={
                    "id": 306150,
                    "name": "checkout_one_click",
                    "description": "One-click checkout",
                    "type": "MULTIVARIATE",
                    "project": 77,
                    "multivariate_options": [{"id": 1, "string_value": "v1", "default_percentage_allocation": 50}],
                },
            )
        if request.url.path == "/api/v1/environments/env-dev/featurestates/":
            page = request.url.params.get("page")
            if page in (None, "1"):
                return httpx.Response(
                    200,
                    json={
                        "next": "https://api.flagsmith.com/api/v1/environments/env-dev/featurestates/?feature=306150&page=2",
                        "results": [
                            {
                                "id": 900,
                                "feature": 306150,
                                "feature_segment": 44,
                                "identity": None,
                                "enabled": True,
                                "feature_state_value": "segment-override",
                            }
                        ],
                    },
                )
            if page == "2":
                return httpx.Response(
                    200,
                    json={
                        "next": None,
                        "results": [
                            {
                                "id": 1882236,
                                "feature": {"id": 306150},
                                "feature_segment": None,
                                "identity": None,
                                "enabled": False,
                                "feature_state_value": 0,
                            }
                        ],
                    },
                )
        return httpx.Response(404)

    settings = make_test_settings(
        flagsmith_api_token=SecretStr("fs-readonly"),
        flagsmith_project_id="77",
        flagsmith_environment_api_key="",
    )
    connector = FlagsmithConnector(settings, transport=httpx.MockTransport(handler))
    snapshot = await connector.get_live_feature_snapshot("306150", "env-dev")

    assert methods_seen and all(m == "GET" for m in methods_seen)
    assert snapshot.project_id == "77"
    assert snapshot.feature_name == "checkout_one_click"
    assert snapshot.feature_type == "MULTIVARIATE"
    assert snapshot.environment_name == "Development"
    assert snapshot.enabled is False
    assert snapshot.value == 0 and snapshot.value is not False
    assert snapshot.feature_state_id == "1882236"
    assert len(snapshot.multivariate_options) == 1
    assert snapshot.warnings == []


@pytest.mark.asyncio
async def test_snapshot_rejects_cross_project_environment_and_feature():
    methods_seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        methods_seen.append(request.method)
        if request.url.path == "/api/v1/environments/env-other-project/":
            return httpx.Response(200, json={"id": 99, "api_key": "env-other-project", "name": "Other Prod", "project": 999})
        if request.url.path == "/api/v1/environments/env-dev/":
            return httpx.Response(200, json={"id": 10, "api_key": "env-dev", "name": "Development", "project": 77})
        if request.url.path == "/api/v1/projects/77/features/555/":
            return httpx.Response(200, json={"id": 555, "name": "rogue", "project": 888})
        return httpx.Response(404)

    settings = make_test_settings(
        flagsmith_api_token=SecretStr("fs-readonly"),
        flagsmith_project_id="77",
        flagsmith_environment_api_key="",
    )
    connector = FlagsmithConnector(settings, transport=httpx.MockTransport(handler))

    with pytest.raises(FlagsmithConnectorError) as env_exc:
        await connector.get_live_feature_snapshot("306150", "env-other-project")
    assert env_exc.value.code == "permission_denied"
    assert env_exc.value.status_code == 403

    with pytest.raises(FlagsmithConnectorError) as feat_exc:
        await connector.get_live_feature_snapshot("555", "env-dev")
    assert feat_exc.value.code == "permission_denied"
    assert feat_exc.value.status_code == 403
    assert all(m == "GET" for m in methods_seen)


@pytest.mark.asyncio
async def test_snapshot_rejects_missing_environment_missing_feature_and_derived_project_mismatch():
    methods_seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        methods_seen.append(request.method)
        if request.url.path == "/api/v1/environments/env-configured/":
            return httpx.Response(200, json={"id": 1, "api_key": "env-configured", "name": "Dev", "project": 77})
        if request.url.path == "/api/v1/environments/env-foreign/":
            return httpx.Response(200, json={"id": 2, "api_key": "env-foreign", "name": "Foreign", "project": 88})
        if request.url.path == "/api/v1/environments/env-dev/":
            return httpx.Response(200, json={"id": 3, "api_key": "env-dev", "name": "Dev", "project": 77})
        if request.url.path in {"/api/v1/environments/missing-env/", "/api/v1/projects/77/features/missing-feat/"}:
            return httpx.Response(404, json={"detail": "Not found"})
        return httpx.Response(404)

    settings_with_proj = make_test_settings(
        flagsmith_api_token=SecretStr("fs-readonly"),
        flagsmith_project_id="77",
        flagsmith_environment_api_key="",
    )
    conn1 = FlagsmithConnector(settings_with_proj, transport=httpx.MockTransport(handler))

    with pytest.raises(FlagsmithConnectorError) as missing_env:
        await conn1.get_live_feature_snapshot("306150", "missing-env")
    assert missing_env.value.code == "not_found"
    assert missing_env.value.status_code == 404

    with pytest.raises(FlagsmithConnectorError) as missing_feat:
        await conn1.get_live_feature_snapshot("missing-feat", "env-dev")
    assert missing_feat.value.code == "not_found"
    assert missing_feat.value.status_code == 404

    # Even when flagsmith_project_id is omitted, configured env key locks project ownership
    settings_env_only = make_test_settings(
        flagsmith_api_token=SecretStr("fs-readonly"),
        flagsmith_project_id="",
        flagsmith_environment_api_key="env-configured",
    )
    conn2 = FlagsmithConnector(settings_env_only, transport=httpx.MockTransport(handler))
    with pytest.raises(FlagsmithConnectorError) as derived_err:
        await conn2.get_live_feature_snapshot("306150", "env-foreign")
    assert derived_err.value.code == "permission_denied"
    assert all(m == "GET" for m in methods_seen)


# ---------------------------------------------------------------------------
# 3. Deterministic validation & risk scoring rules
# ---------------------------------------------------------------------------


def test_validator_accepts_valid_enabled_toggle_and_scores_dev_vs_prod():
    dev_baseline = _make_baseline(environment_name="Development", enabled=False)
    prod_baseline = _make_baseline(
        environment_key="env-prod",
        environment_name="Production",
        enabled=False,
    )
    req = _make_request(change_enabled=True, proposed_enabled=True)

    dev_res = validate_and_score_feature_proposal(req, dev_baseline)
    assert dev_res.is_valid is True
    assert dev_res.validation_status == "valid"
    assert dev_res.has_enabled_change is True
    assert dev_res.has_value_change is False
    assert dev_res.effective_proposed_enabled is True
    assert dev_res.risk_level == "LOW"

    prod_res = validate_and_score_feature_proposal(req, prod_baseline)
    assert prod_res.is_valid is True
    assert prod_res.risk_level == "HIGH"
    assert any("Production" in factor for factor in prod_res.risk_factors)


@pytest.mark.parametrize(
    ("baseline_val", "proposed_val", "expect_type_warning"),
    [
        ("default", False, True),
        ("default", 0, True),
        ("default", "", False),
        (False, "", True),
        ("default", None, False),
        (False, 0, True),  # Python False == 0 trap must NOT treat False -> 0 as no-op!
        (0, False, True),
    ],
)
def test_validator_preserves_falsy_value_changes_and_explicit_null(
    baseline_val, proposed_val, expect_type_warning: bool
):
    baseline = _make_baseline(value=baseline_val)
    req = _make_request(change_value=True, proposed_value=proposed_val)

    res = validate_and_score_feature_proposal(req, baseline)
    assert res.is_valid is True
    assert res.has_value_change is True
    assert res.effective_proposed_value is proposed_val or res.effective_proposed_value == proposed_val
    if expect_type_warning:
        assert res.validation_status == "warning"


def test_validator_distinguishes_unchanged_value_from_explicit_null_proposal():
    baseline = _make_baseline(enabled=False, value="some-config")

    # Toggle enabled only, leave value unchanged (change_value=False, proposed_value=None)
    unchanged_val_req = _make_request(
        change_enabled=True,
        proposed_enabled=True,
        change_value=False,
        proposed_value=None,
    )
    res1 = validate_and_score_feature_proposal(unchanged_val_req, baseline)
    assert res1.is_valid is True
    assert res1.has_value_change is False
    assert res1.effective_proposed_value == "some-config"

    # Explicitly propose setting value to null (change_value=True, proposed_value=None)
    explicit_null_req = _make_request(
        change_enabled=False,
        change_value=True,
        proposed_value=None,
    )
    res2 = validate_and_score_feature_proposal(explicit_null_req, baseline)
    assert res2.is_valid is True
    assert res2.has_value_change is True
    assert res2.effective_proposed_value is None


def test_validator_rejects_noop_and_incomplete_enabled_proposals():
    baseline = _make_baseline(enabled=False, value=False)

    # Neither change flag enabled
    res_empty = validate_and_score_feature_proposal(_make_request(), baseline)
    assert res_empty.is_valid is False
    assert res_empty.validation_status == "invalid"

    # Matching enabled state + no value change
    res_same_enabled = validate_and_score_feature_proposal(
        _make_request(change_enabled=True, proposed_enabled=False),
        baseline,
    )
    assert res_same_enabled.is_valid is False

    # Matching value + no enabled change
    res_same_value = validate_and_score_feature_proposal(
        _make_request(change_value=True, proposed_value=False),
        baseline,
    )
    assert res_same_value.is_valid is False

    # change_enabled=True with proposed_enabled=None
    res_null_enabled = validate_and_score_feature_proposal(
        _make_request(change_enabled=True, proposed_enabled=None),
        baseline,
    )
    assert res_null_enabled.is_valid is False


def test_validator_enforces_16kb_serialized_value_limit():
    baseline = _make_baseline(value="ok")

    # json.dumps("a" * (MAX_PROPOSED_VALUE_BYTES - 2)) is exact 16384 bytes (including quotes)
    exact_str = "a" * (MAX_PROPOSED_VALUE_BYTES - 2)
    res_exact = validate_and_score_feature_proposal(
        _make_request(change_value=True, proposed_value=exact_str),
        baseline,
    )
    assert res_exact.is_valid is True
    assert res_exact.serialized_value_bytes == MAX_PROPOSED_VALUE_BYTES

    over_str = "a" * (MAX_PROPOSED_VALUE_BYTES - 1)
    res_over = validate_and_score_feature_proposal(
        _make_request(change_value=True, proposed_value=over_str),
        baseline,
    )
    assert res_over.is_valid is False
    assert any("16 KB" in msg for msg in res_over.messages)


def test_validator_handles_multivariate_in_dev_and_production():
    mv_options = [{"id": 1, "string_value": "control", "default_percentage_allocation": 50}]
    dev_mv = _make_baseline(
        feature_type="MULTIVARIATE",
        environment_name="Development",
        multivariate_options=mv_options,
        value="control",
    )
    prod_mv = _make_baseline(
        feature_type="MULTIVARIATE",
        environment_key="env-prod",
        environment_name="Production",
        multivariate_options=mv_options,
        value="control",
    )

    req = _make_request(change_value=True, proposed_value="variant_a")
    dev_res = validate_and_score_feature_proposal(req, dev_mv)
    assert dev_res.is_valid is True
    assert dev_res.validation_status == "warning"
    assert dev_res.risk_level == "MEDIUM"
    assert any("MULTIVARIATE" in msg for msg in dev_res.warnings)

    prod_res = validate_and_score_feature_proposal(req, prod_mv)
    assert prod_res.is_valid is True
    assert prod_res.risk_level == "CRITICAL"
    assert any("CRITICAL" in factor for factor in prod_res.risk_factors)
