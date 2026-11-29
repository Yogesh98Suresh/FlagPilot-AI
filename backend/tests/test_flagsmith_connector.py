"""Unit tests for FlagsmithConnector using httpx.MockTransport."""

import httpx
import pytest
from pydantic import SecretStr

from app.connectors.flagsmith import FlagsmithConnector, FlagsmithConnectorError
from tests.conftest import make_test_settings


@pytest.mark.asyncio
async def test_connection_success_and_environment_check():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers.get("Authorization") == "Api-Key test-org-token"
        if request.url.path.endswith("/organisations/"):
            return httpx.Response(200, json={"results": [{"id": 1, "name": "Acme"}]})
        if request.url.path.endswith("/projects/"):
            return httpx.Response(200, json={"results": [{"id": 10, "name": "Web"}]})
        if request.url.path.endswith("/environments/env-key-1/"):
            return httpx.Response(200, json={"id": 99, "name": "Production", "use_v2_feature_versioning": True})
        return httpx.Response(404)

    settings = make_test_settings(
        flagsmith_api_token=SecretStr("test-org-token"),
        flagsmith_environment_api_key="env-key-1",
    )
    connector = FlagsmithConnector(settings, transport=httpx.MockTransport(handler))
    res = await connector.test_connection()
    assert res.connected is True
    assert res.status == "connected"
    assert res.organisations_count == 1
    assert res.projects_count == 1
    assert "Production" in res.environments_checked


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "status_code,expected_status",
    [
        (401, "auth_failed"),
        (403, "permission_denied"),
        (429, "rate_limited"),
    ],
)
async def test_connection_error_statuses(status_code: int, expected_status: str):
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(status_code, headers={"Retry-After": "30"})

    settings = make_test_settings(flagsmith_api_token=SecretStr("bad-token"))
    connector = FlagsmithConnector(settings, transport=httpx.MockTransport(handler))
    res = await connector.test_connection()
    assert res.connected is False
    assert res.status == expected_status


@pytest.mark.asyncio
async def test_connection_timeout_handled_cleanly():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("Timed out", request=request)

    settings = make_test_settings(flagsmith_api_token=SecretStr("tok"))
    connector = FlagsmithConnector(settings, transport=httpx.MockTransport(handler))
    res = await connector.test_connection()
    assert res.connected is False
    assert res.status == "network_error"


@pytest.mark.asyncio
async def test_bundle_handles_missing_results_and_audit():
    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/api/v1/environments/env-1/experiments/exp-1/":
            return httpx.Response(
                200,
                json={
                    "id": "exp-1",
                    "name": "Header CTA",
                    "status": "running",
                    "feature": {"id": 55, "name": "header_cta"},
                    "variants": [
                        {"id": "v1", "name": "control", "percentage_allocation": 50},
                        {"id": "v2", "name": "treatment", "percentage_allocation": 50},
                    ],
                    "metrics": [],
                },
            )
        if path.endswith("/results/") or path.endswith("/exposures/"):
            return httpx.Response(404, json={"detail": "Not computed yet"})
        if path == "/api/v1/environments/env-1/":
            return httpx.Response(200, json={"id": 12, "name": "Prod", "project": 7})
        if path == "/api/v1/audit/":
            return httpx.Response(403, json={"detail": "Forbidden"})
        return httpx.Response(404)

    settings = make_test_settings(flagsmith_api_token=SecretStr("tok"), flagsmith_environment_api_key="env-1")
    connector = FlagsmithConnector(settings, transport=httpx.MockTransport(handler))
    bundle = await connector.get_experiment_bundle("exp-1", "env-1")
    detail = bundle.experiment_detail
    assert detail.id == "exp-1"
    assert detail.has_results is False
    assert detail.has_exposures is False
    assert any("experiment_metadata" in s for s in bundle.retrieved_sources)
    assert any("environment_metadata" in s for s in bundle.retrieved_sources)
    assert any("experiment_results" in s for s in detail.unavailable_sources)
    assert any("audit_logs" in s for s in detail.unavailable_sources)


def test_experiment_summary_counts_multivariate_control_and_options():
    raw = {
        "id": 2286,
        "name": "checkout_conversion_ab_test",
        "status": "running",
        "feature": {
            "id": 309151,
            "name": "checkout_experiment_ab",
            "type": "MULTIVARIATE",
            "initial_value": '{"variation":"control"}',
            "multivariate_options": [
                {
                    "id": 39553,
                    "key": "Variant_1",
                    "string_value": '{"variation":"treatment"}',
                    "default_percentage_allocation": 0.0,
                }
            ],
        },
        "metrics": [{"id": 3061}],
    }

    summary = FlagsmithConnector._normalize_experiment_summary(
        raw, "env-1", "Development"
    )

    assert summary.variant_count == 2
    assert summary.metric_count == 1


def test_experiment_detail_maps_control_and_treatment_without_inventing_split():
    settings = make_test_settings(
        flagsmith_api_token=SecretStr("tok"),
        flagsmith_environment_api_key="env-1",
    )
    connector = FlagsmithConnector(settings, transport=httpx.MockTransport(
        lambda _request: httpx.Response(200, json={})
    ))
    raw_experiment = {
        "id": 2286,
        "name": "checkout_conversion_ab_test",
        "status": "running",
        "feature": {
            "id": 309151,
            "name": "checkout_experiment_ab",
            "type": "MULTIVARIATE",
            "initial_value": '{"variation":"control"}',
            "multivariate_options": [
                {
                    "id": 39553,
                    "key": "Variant_1",
                    "string_value": '{"variation":"treatment"}',
                    "default_percentage_allocation": 0.0,
                }
            ],
        },
        "metrics": [
            {
                "id": 3061,
                "metric_name": "Completed Purchases",
                "aggregation": "count",
                "direction": "up",
            }
        ],
    }

    detail = connector._build_experiment_detail(
        raw_exp=raw_experiment,
        env_key="env-1",
        env_name="Development",
        raw_results=None,
        raw_exposures=None,
        raw_feature=None,
        raw_feature_states=[
            {
                "multivariate_feature_state_values": [
                    {
                        "multivariate_feature_option": 39553,
                        "percentage_allocation": 0.0,
                    }
                ]
            }
        ],
        raw_versions=[],
        raw_audit_logs=[],
        retrieved_sources=[],
        unavailable_sources=[],
    )

    assert len(detail.variants) == 2
    control, treatment = detail.variants
    assert control.variant_id == "control"
    assert control.name == "Control"
    assert control.is_control is True
    assert treatment.variant_id == "39553"
    assert treatment.name == "Variant_1"
    assert treatment.is_control is False

    # default_percentage_allocation is not proof of this experiment's split.
    assert control.expected_weight_pct is None
    assert treatment.expected_weight_pct is None

    # Flagsmith supplies metric_name rather than name.
    assert len(detail.metrics) == 1
    assert detail.metrics[0].name == "Completed Purchases"

    # No exposure or conversion telemetry was returned.
    assert control.actual_exposures is None
    assert treatment.actual_exposures is None
    assert control.conversions is None
    assert treatment.conversions is None


def test_experiment_detail_preserves_explicit_zero_allocation():
    settings = make_test_settings(flagsmith_api_token=SecretStr("tok"))
    connector = FlagsmithConnector(settings, transport=httpx.MockTransport(
        lambda _request: httpx.Response(200, json={})
    ))

    detail = connector._build_experiment_detail(
        raw_exp={
            "id": "zero-allocation-test",
            "name": "Zero allocation",
            "variants": [
                {"id": "v0", "name": "zero", "percentage_allocation": 0}
            ],
            "metrics": [],
        },
        env_key="env-1",
        env_name="Development",
        raw_results=None,
        raw_exposures=None,
        raw_feature=None,
        raw_feature_states=[],
        raw_versions=[],
        raw_audit_logs=[],
        retrieved_sources=[],
        unavailable_sources=[],
    )

    assert len(detail.variants) == 1
    assert detail.variants[0].expected_weight_pct == 0.0


@pytest.mark.asyncio
async def test_execute_lifecycle_action_and_verify():
    state = {"status": "running"}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST" and request.url.path.endswith("/pause/"):
            state["status"] = "paused"
            return httpx.Response(200, json={"id": "exp-1", "status": "paused"})
        if request.method == "GET" and request.url.path.endswith("/experiments/exp-1/"):
            return httpx.Response(200, json={"id": "exp-1", "status": state["status"]})
        return httpx.Response(404)

    settings = make_test_settings(flagsmith_api_token=SecretStr("tok"))
    connector = FlagsmithConnector(settings, transport=httpx.MockTransport(handler))
    exec_res, verified = await connector.execute_experiment_lifecycle_action("env-1", "exp-1", "pause_experiment")
    assert exec_res["status"] == "paused"
    assert verified["status"] == "paused"

    with pytest.raises(FlagsmithConnectorError):
        await connector.execute_experiment_lifecycle_action("env-1", "exp-1", "invalid_action")
