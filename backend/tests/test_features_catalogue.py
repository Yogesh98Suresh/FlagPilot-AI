"""Unit and API route tests for the read-only Flagsmith Feature Flags Catalogue."""

from __future__ import annotations

import httpx
import pytest
from pydantic import SecretStr

from app.connectors.flagsmith import FlagsmithConnector, FlagsmithConnectorError
from tests.conftest import make_test_settings


@pytest.mark.asyncio
async def test_list_features_success_with_boolean_false_and_disabled_flags():
    methods_seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        methods_seen.append(request.method)
        assert request.headers.get("Authorization") == "Api-Key fs-token-readonly"
        if request.url.path == "/api/v1/environments/env-prod/":
            return httpx.Response(200, json={"id": 10, "api_key": "env-prod", "name": "Production", "project": 77})
        if request.url.path == "/api/v1/projects/77/features/":
            return httpx.Response(
                200,
                json={
                    "results": [
                        {"id": 101, "name": "new_checkout", "description": "Bool disabled flag", "type": "STANDARD"},
                        {"id": 102, "name": "dark_mode_flag", "description": "False value", "type": "STANDARD"},
                        {"id": 103, "name": "zero_limit", "description": "Zero int value", "type": "STANDARD"},
                        {"id": 104, "name": "empty_banner", "description": "Empty string value", "type": "STANDARD"},
                    ]
                },
            )
        if request.url.path == "/api/v1/environments/env-prod/featurestates/":
            return httpx.Response(
                200,
                json={
                    "results": [
                        # Segment override appears first; environment-default (feature_segment=None) must win
                        {
                            "id": 999,
                            "feature": 101,
                            "feature_segment": 55,
                            "identity": None,
                            "enabled": True,
                            "feature_state_value": True,
                        },
                        {
                            "id": 501,
                            "feature": 101,
                            "feature_segment": None,
                            "identity": None,
                            "enabled": False,
                            "feature_state_value": False,
                        },
                        {
                            "id": 502,
                            "feature": {"id": 102},
                            "feature_segment": None,
                            "identity": None,
                            "enabled": False,
                            "feature_state_value": None,
                            "value": False,
                        },
                        {
                            "id": 503,
                            "feature": 103,
                            "enabled": True,
                            "feature_state_value": 0,
                        },
                        {
                            "id": 504,
                            "feature": 104,
                            "enabled": True,
                            "feature_state_value": "",
                        },
                    ]
                },
            )
        return httpx.Response(404)

    settings = make_test_settings(
        flagsmith_api_token=SecretStr("fs-token-readonly"),
        flagsmith_project_id="77",
        flagsmith_environment_api_key="env-prod",
    )
    connector = FlagsmithConnector(settings, transport=httpx.MockTransport(handler))
    features, warnings = await connector.list_features()

    assert warnings == []
    assert all(m == "GET" for m in methods_seen)
    assert len(features) == 4

    by_id = {f.id: f for f in features}
    assert by_id["101"].enabled is False
    assert by_id["101"].value is False
    assert by_id["101"].feature_state_id == "501"
    assert by_id["101"].environment_name == "Production"
    assert by_id["101"].source_mode == "live"

    assert by_id["102"].enabled is False
    assert by_id["102"].value is False
    assert by_id["102"].feature_state_id == "502"

    assert by_id["103"].enabled is True
    assert by_id["103"].value == 0

    assert by_id["104"].enabled is True
    assert by_id["104"].value == ""


@pytest.mark.asyncio
async def test_list_features_missing_feature_states():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v1/projects/77/features/":
            return httpx.Response(
                200,
                json={"results": [{"id": 201, "name": "alpha_feature", "type": "STANDARD"}]},
            )
        if request.url.path == "/api/v1/environments/env-stg/featurestates/":
            return httpx.Response(404, json={"detail": "Not found"})
        return httpx.Response(404)

    settings = make_test_settings(
        flagsmith_api_token=SecretStr("fs-token"),
        flagsmith_project_id="77",
    )
    connector = FlagsmithConnector(settings, transport=httpx.MockTransport(handler))
    features, warnings = await connector.list_features(environment_key="env-stg")

    assert len(features) == 1
    assert features[0].id == "201"
    assert features[0].enabled is None
    assert features[0].value is None
    assert features[0].feature_state_id is None
    assert any("Feature states unavailable" in w for w in warnings)


@pytest.mark.asyncio
async def test_list_features_empty_results():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v1/projects/77/features/":
            return httpx.Response(200, json={"results": []})
        return httpx.Response(404)

    settings = make_test_settings(
        flagsmith_api_token=SecretStr("fs-token"),
        flagsmith_project_id="77",
    )
    connector = FlagsmithConnector(settings, transport=httpx.MockTransport(handler))
    features, warnings = await connector.list_features(environment_key="env-prod")
    assert features == []
    assert warnings == []


@pytest.mark.asyncio
async def test_list_features_empty_environments():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v1/environments/":
            return httpx.Response(200, json={"results": []})
        return httpx.Response(404)

    settings = make_test_settings(
        flagsmith_api_token=SecretStr("fs-token"),
        flagsmith_project_id="77",
        flagsmith_environment_api_key="",
    )
    connector = FlagsmithConnector(settings, transport=httpx.MockTransport(handler))
    features, warnings = await connector.list_features()
    assert features == []
    assert any("No Flagsmith environments discovered" in w for w in warnings)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "status_code,expected_code",
    [
        (401, "auth_failed"),
        (403, "permission_denied"),
        (429, "rate_limited"),
    ],
)
async def test_list_features_connector_http_errors(status_code: int, expected_code: str):
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(status_code, headers={"Retry-After": "10"})

    settings = make_test_settings(
        flagsmith_api_token=SecretStr("bad-token"),
        flagsmith_project_id="77",
    )
    connector = FlagsmithConnector(settings, transport=httpx.MockTransport(handler))
    with pytest.raises(FlagsmithConnectorError) as exc_info:
        await connector.list_features(environment_key="env-prod")
    assert exc_info.value.code == expected_code


@pytest.mark.asyncio
async def test_list_features_network_timeout_and_missing_config():
    def timeout_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("Timed out", request=request)

    settings = make_test_settings(
        flagsmith_api_token=SecretStr("fs-token"),
        flagsmith_project_id="77",
    )
    connector = FlagsmithConnector(settings, transport=httpx.MockTransport(timeout_handler))
    with pytest.raises(FlagsmithConnectorError) as exc_info:
        await connector.list_features(environment_key="env-prod")
    assert exc_info.value.code == "network_error"

    no_token = make_test_settings(flagsmith_api_token=SecretStr(""), flagsmith_project_id="77")
    with pytest.raises(FlagsmithConnectorError) as exc_no_tok:
        await FlagsmithConnector(no_token).list_features(environment_key="env-prod")
    assert exc_no_tok.value.code == "unconfigured"

    no_project = make_test_settings(flagsmith_api_token=SecretStr("fs-token"), flagsmith_project_id="")
    with pytest.raises(FlagsmithConnectorError) as exc_no_proj:
        await FlagsmithConnector(
            no_project,
            transport=httpx.MockTransport(lambda _r: httpx.Response(404)),
        ).list_features(environment_key="env-prod")
    assert exc_no_proj.value.code == "unconfigured"


def test_api_features_route_modes_and_live_retrieval(client, monkeypatch):
    # 1. Demo / auto without token -> live-only empty catalogue with explicit notice
    demo_resp = client.get("/api/features?mode=demo")
    assert demo_resp.status_code == 200
    assert demo_resp.json()["mode"] == "demo"
    assert demo_resp.json()["features"] == []
    assert any("live-only" in w for w in demo_resp.json()["warnings"])

    auto_resp = client.get("/api/features?mode=auto")
    assert auto_resp.status_code == 200
    assert auto_resp.json()["mode"] == "demo"

    # 2. Live mode without token -> honest 503 error
    live_unconfigured = client.get("/api/features?mode=live")
    assert live_unconfigured.status_code == 503
    assert live_unconfigured.json()["detail"]["code"] == "unconfigured"

    # 3. Unconfigured mode when demo is disabled
    from app.core.config import get_settings

    client.app.dependency_overrides[get_settings] = lambda: make_test_settings(demo_mode_enabled=False)
    unconf_resp = client.get("/api/features?mode=auto")
    assert unconf_resp.status_code == 200
    assert unconf_resp.json()["mode"] == "unconfigured"
    assert unconf_resp.json()["features"] == []

    # 4. Live mode with mocked Flagsmith HTTP transport & optional environment_key
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v1/projects/88/features/":
            return httpx.Response(
                200,
                json={"results": [{"id": 301, "name": "beta_flag", "type": "STANDARD"}]},
            )
        if request.url.path == "/api/v1/environments/env-custom/featurestates/":
            return httpx.Response(
                200,
                json={"results": [{"id": 701, "feature": 301, "enabled": False, "feature_state_value": False}]},
            )
        return httpx.Response(404)

    live_settings = make_test_settings(
        flagsmith_api_token=SecretStr("fs-live-secret-999"),
        flagsmith_project_id="88",
        flagsmith_environment_api_key="",
    )
    client.app.dependency_overrides[get_settings] = lambda: live_settings

    orig_connector = FlagsmithConnector
    monkeypatch.setattr(
        "app.services.investigation_service.FlagsmithConnector",
        lambda s: orig_connector(s, transport=httpx.MockTransport(handler)),
    )

    live_resp = client.get("/api/features?mode=live&environment_key=env-custom")
    assert live_resp.status_code == 200
    payload = live_resp.json()
    assert payload["mode"] == "live"
    assert len(payload["features"]) == 1
    assert payload["features"][0]["id"] == "301"
    assert payload["features"][0]["enabled"] is False
    assert payload["features"][0]["value"] is False
    assert payload["features"][0]["environment_key"] == "env-custom"
    assert "fs-live-secret-999" not in live_resp.text


@pytest.mark.asyncio
async def test_list_features_paginates_features_and_states_with_empty_final_page():
    methods_seen: list[str] = []
    urls_seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        methods_seen.append(request.method)
        urls_seen.append(str(request.url))
        query = request.url.params.get("page")

        if request.url.path == "/api/v1/projects/77/features/":
            if query is None:
                return httpx.Response(
                    200,
                    json={
                        "next": "https://api.flagsmith.com/api/v1/projects/77/features/?page=2",
                        "results": [
                            {"id": 1, "name": "flag_page_1", "type": "STANDARD"},
                        ],
                    },
                )
            if query == "2":
                return httpx.Response(
                    200,
                    json={
                        "next": "/api/v1/projects/77/features/?page=3",
                        "results": [
                            {"id": 2, "name": "flag_page_2", "type": "STANDARD"},
                        ],
                    },
                )
            if query == "3":
                # Empty final page
                return httpx.Response(200, json={"next": None, "results": []})

        if request.url.path == "/api/v1/environments/env-prod/featurestates/":
            if query is None:
                return httpx.Response(
                    200,
                    json={
                        "next": "https://api.flagsmith.com/api/v1/environments/env-prod/featurestates/?page=2",
                        "results": [
                            {
                                "id": 11,
                                "feature": 1,
                                "feature_segment": 99,
                                "identity": None,
                                "enabled": True,
                                "feature_state_value": True,
                            },
                            {
                                "id": 12,
                                "feature": 1,
                                "feature_segment": None,
                                "identity": None,
                                "enabled": False,
                                "feature_state_value": False,
                            },
                        ],
                    },
                )
            if query == "2":
                return httpx.Response(
                    200,
                    json={
                        "next": None,
                        "results": [
                            {"id": 21, "feature": 2, "enabled": True, "feature_state_value": 0},
                        ],
                    },
                )

        return httpx.Response(404)

    settings = make_test_settings(
        flagsmith_api_token=SecretStr("fs-token"),
        flagsmith_project_id="77",
        flagsmith_environment_api_key="",
    )
    connector = FlagsmithConnector(settings, transport=httpx.MockTransport(handler))
    features, warnings = await connector.list_features(environment_key="env-prod")

    assert warnings == []
    assert all(m == "GET" for m in methods_seen)
    assert len(features) == 2
    by_id = {f.id: f for f in features}
    assert by_id["1"].name == "flag_page_1"
    assert by_id["1"].enabled is False
    assert by_id["1"].value is False
    assert by_id["1"].feature_state_id == "12"
    assert by_id["2"].name == "flag_page_2"
    assert by_id["2"].enabled is True
    assert by_id["2"].value == 0


@pytest.mark.asyncio
async def test_list_features_plain_list_and_no_next_link_compatibility():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v1/projects/77/features/":
            # Plain list payload
            return httpx.Response(
                200,
                json=[{"id": 41, "name": "plain_list_flag", "type": "STANDARD"}],
            )
        if request.url.path == "/api/v1/environments/env-prod/featurestates/":
            # Dict without `next` key
            return httpx.Response(
                200,
                json={"results": [{"id": 401, "feature": 41, "enabled": False, "feature_state_value": ""}]},
            )
        return httpx.Response(404)

    settings = make_test_settings(
        flagsmith_api_token=SecretStr("fs-token"),
        flagsmith_project_id="77",
        flagsmith_environment_api_key="",
    )
    connector = FlagsmithConnector(settings, transport=httpx.MockTransport(handler))
    features, warnings = await connector.list_features(environment_key="env-prod")

    assert warnings == []
    assert len(features) == 1
    assert features[0].id == "41"
    assert features[0].enabled is False
    assert features[0].value == ""


@pytest.mark.asyncio
async def test_list_features_stops_on_repeated_pagination_url():
    feature_calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal feature_calls
        if request.url.path == "/api/v1/projects/77/features/":
            feature_calls += 1
            return httpx.Response(
                200,
                json={
                    "next": "https://api.flagsmith.com/api/v1/projects/77/features/",
                    "results": [{"id": 51, "name": "loop_flag", "type": "STANDARD"}],
                },
            )
        if request.url.path == "/api/v1/environments/env-prod/featurestates/":
            return httpx.Response(200, json={"results": []})
        return httpx.Response(404)

    settings = make_test_settings(
        flagsmith_api_token=SecretStr("fs-token"),
        flagsmith_project_id="77",
        flagsmith_environment_api_key="",
    )
    connector = FlagsmithConnector(settings, transport=httpx.MockTransport(handler))
    features, warnings = await connector.list_features(environment_key="env-prod")

    assert feature_calls == 1
    assert len(features) == 1
    assert any("repeated pagination URL" in w for w in warnings)


@pytest.mark.asyncio
async def test_list_features_rejects_external_or_malformed_pagination_links():
    external_hosts_called: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host != "api.flagsmith.com":
            external_hosts_called.append(request.url.host)
            return httpx.Response(500)
        if request.url.path == "/api/v1/projects/77/features/":
            return httpx.Response(
                200,
                json={
                    "next": "https://evil.example.com/api/v1/projects/77/features/?page=2",
                    "results": [{"id": 61, "name": "safe_flag", "type": "STANDARD"}],
                },
            )
        if request.url.path == "/api/v1/environments/env-prod/featurestates/":
            return httpx.Response(
                200,
                json={
                    "next": "//attacker.example.com/steal-token",
                    "results": [{"id": 601, "feature": 61, "enabled": True, "feature_state_value": "ok"}],
                },
            )
        return httpx.Response(404)

    settings = make_test_settings(
        flagsmith_api_token=SecretStr("fs-token"),
        flagsmith_project_id="77",
        flagsmith_environment_api_key="",
    )
    connector = FlagsmithConnector(settings, transport=httpx.MockTransport(handler))
    features, warnings = await connector.list_features(environment_key="env-prod")

    assert external_hosts_called == []
    assert len(features) == 1
    assert features[0].value == "ok"
    assert sum("outside the configured Flagsmith origin" in w for w in warnings) == 2
