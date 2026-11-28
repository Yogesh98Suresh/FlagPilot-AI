"""Tests for dynamic Gemini discovery, selection, retry, fallback, caching, and safety."""

from __future__ import annotations

import json
import logging

import httpx
import pytest
from pydantic import SecretStr

from app.connectors.demo_fixtures import get_demo_experiment_bundle
from app.engine.ai_agent import generate_ai_explanation
from app.engine.analyzer import analyze_experiment_bundle
from app.engine.gemini_models import (
    clear_gemini_cache_and_runtime,
    discover_gemini_models,
    normalize_model_name,
    select_candidate_models,
)
from app.schemas.api_schemas import AIExplanation, InvestigationResponse
from tests.conftest import make_test_settings


@pytest.fixture(autouse=True)
def _reset_gemini_state():
    clear_gemini_cache_and_runtime()
    yield
    clear_gemini_cache_and_runtime()


def _valid_ai_payload(summary: str = "SRM invalidated the apparent lift.") -> dict:
    content = json.dumps(
        {
            "executive_summary": summary,
            "what_happened": "Traffic skewed 66/34 after an override.",
            "uncertainty_notes": ["SDK cache TTLs could amplify skew."],
            "implications": ["Do not ship treatment."],
            "recommended_next_steps": ["Pause experiment and inspect segment rules."],
        }
    )
    return {"candidates": [{"content": {"parts": [{"text": content}]}}]}


def _sample_catalogue_payload() -> dict:
    return {
        "models": [
            {
                "name": "models/gemini-2.5-flash",
                "displayName": "Gemini 2.5 Flash",
                "supportedGenerationMethods": ["generateContent", "countTokens"],
            },
            {
                "name": "models/gemini-2.5-flash-lite",
                "displayName": "Gemini 2.5 Flash-Lite",
                "supportedGenerationMethods": ["generateContent"],
            },
            {
                "name": "models/gemini-2.5-pro",
                "displayName": "Gemini 2.5 Pro",
                "supportedGenerationMethods": ["generateContent"],
            },
            {
                "name": "models/gemini-2.5-flash-preview-09-2025",
                "displayName": "Gemini 2.5 Flash Preview",
                "supportedGenerationMethods": ["generateContent"],
            },
            # Incompatible / specialized models that MUST be excluded
            {
                "name": "models/gemini-2.5-flash-image",
                "displayName": "Gemini 2.5 Flash Image",
                "supportedGenerationMethods": ["generateContent"],
            },
            {
                "name": "models/gemini-2.5-flash-preview-tts",
                "displayName": "Gemini 2.5 Flash TTS",
                "supportedGenerationMethods": ["generateContent"],
            },
            {
                "name": "models/gemini-2.5-flash-native-audio-dialog",
                "displayName": "Gemini Native Audio",
                "supportedGenerationMethods": ["generateContent"],
            },
            {
                "name": "models/text-embedding-004",
                "displayName": "Text Embedding",
                "supportedGenerationMethods": ["embedContent"],
            },
            {
                "name": "models/imagen-3.0-generate-002",
                "displayName": "Imagen 3",
                "supportedGenerationMethods": ["predict"],
            },
        ]
    }


@pytest.mark.asyncio
async def test_ai_fallback_when_unconfigured():
    bundle = get_demo_experiment_bundle("exp-demo-srm-checkout")
    analysis = analyze_experiment_bundle(bundle)
    settings = make_test_settings(ai_provider="gemini", gemini_api_key=SecretStr(""))
    explanation = await generate_ai_explanation(bundle.experiment_detail, analysis, settings)
    assert explanation.status == "fallback_deterministic"
    assert explanation.fallback_used is True
    assert explanation.actual_model == "flagpilot-rule-engine-v1"
    assert explanation.error_category == "missing_api_key"
    assert "UNRELIABLE" in explanation.what_happened


@pytest.mark.asyncio
async def test_gemini_primary_model_success():
    bundle = get_demo_experiment_bundle("exp-demo-srm-checkout")
    analysis = analyze_experiment_bundle(bundle)
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        if request.url.path == "/v1beta/models":
            return httpx.Response(200, json=_sample_catalogue_payload())
        if request.url.path == "/v1beta/models/gemini-2.5-flash:generateContent":
            return httpx.Response(200, json=_valid_ai_payload("Primary succeeded."))
        return httpx.Response(404)

    settings = make_test_settings(
        ai_provider="gemini",
        ai_model="models/gemini-2.5-flash",
        gemini_api_key=SecretStr("secret-gem-key-123"),
    )
    explanation = await generate_ai_explanation(
        bundle.experiment_detail,
        analysis,
        settings,
        transport=httpx.MockTransport(handler),
    )
    assert explanation.status == "generated"
    assert explanation.provider == "gemini"
    assert explanation.requested_model == "gemini-2.5-flash"
    assert explanation.actual_model == "gemini-2.5-flash"
    assert explanation.model == "gemini-2.5-flash"
    assert explanation.fallback_used is False
    assert explanation.attempts_count == 1
    assert explanation.generated_at is not None
    assert "Primary succeeded." in explanation.executive_summary
    assert "secret-gem-key-123" not in explanation.model_dump_json()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "primary_status,expected_category_or_none",
    [
        (503, None),
        (429, None),
        (404, None),
    ],
)
async def test_gemini_primary_503_429_404_falls_back_to_secondary(primary_status: int, expected_category_or_none):
    bundle = get_demo_experiment_bundle("exp-demo-srm-checkout")
    analysis = analyze_experiment_bundle(bundle)
    attempted_models: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v1beta/models":
            return httpx.Response(200, json=_sample_catalogue_payload())
        if request.url.path == "/v1beta/models/gemini-2.5-flash:generateContent":
            attempted_models.append("gemini-2.5-flash")
            return httpx.Response(primary_status, json={"error": {"message": "temporary or missing"}})
        if request.url.path == "/v1beta/models/gemini-2.5-flash-lite:generateContent":
            attempted_models.append("gemini-2.5-flash-lite")
            return httpx.Response(200, json=_valid_ai_payload("Secondary flash-lite succeeded."))
        return httpx.Response(500)

    settings = make_test_settings(
        ai_provider="gemini",
        ai_model="gemini-2.5-flash",
        ai_retry_backoff_seconds=0.0,
        gemini_api_key=SecretStr("secret-gem-key-456"),
    )
    explanation = await generate_ai_explanation(
        bundle.experiment_detail,
        analysis,
        settings,
        transport=httpx.MockTransport(handler),
    )
    assert explanation.status == "generated"
    assert explanation.requested_model == "gemini-2.5-flash"
    assert explanation.actual_model == "gemini-2.5-flash-lite"
    assert explanation.fallback_used is True
    assert explanation.attempts_count == 2
    assert explanation.error_category == expected_category_or_none
    assert attempted_models == ["gemini-2.5-flash", "gemini-2.5-flash-lite"]
    assert analysis.trust_verdict == "UNRELIABLE"


@pytest.mark.asyncio
async def test_gemini_all_models_fail_falls_back_to_deterministic():
    bundle = get_demo_experiment_bundle("exp-demo-srm-checkout")
    analysis = analyze_experiment_bundle(bundle)
    attempted: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v1beta/models":
            return httpx.Response(200, json=_sample_catalogue_payload())
        attempted.append(request.url.path)
        return httpx.Response(503, json={"error": {"message": "overloaded"}})

    settings = make_test_settings(
        ai_provider="gemini",
        ai_model="gemini-2.5-flash",
        ai_max_fallback_models=3,
        ai_retry_backoff_seconds=0.0,
        gemini_api_key=SecretStr("secret-gem-key-789"),
    )
    explanation = await generate_ai_explanation(
        bundle.experiment_detail,
        analysis,
        settings,
        transport=httpx.MockTransport(handler),
    )
    assert explanation.status == "unavailable"
    assert explanation.fallback_used is True
    assert explanation.actual_model == "flagpilot-rule-engine-v1"
    assert explanation.attempts_count == 3
    assert len(set(attempted)) == 3  # Never retried the same model repeatedly
    assert explanation.error_category == "server_error"
    assert "secret-gem-key-789" not in explanation.model_dump_json()


@pytest.mark.asyncio
@pytest.mark.parametrize("status_code", [401, 403])
async def test_gemini_invalid_api_key_stops_immediately_without_retries(status_code: int):
    bundle = get_demo_experiment_bundle("exp-demo-srm-checkout")
    analysis = analyze_experiment_bundle(bundle)
    request_count = 0

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal request_count
        request_count += 1
        return httpx.Response(status_code, json={"error": {"message": "API key invalid"}})

    settings = make_test_settings(
        ai_provider="gemini",
        ai_model="gemini-2.5-flash",
        gemini_api_key=SecretStr("bad-key-xyz"),
    )
    explanation = await generate_ai_explanation(
        bundle.experiment_detail,
        analysis,
        settings,
        transport=httpx.MockTransport(handler),
    )
    assert request_count == 1
    assert explanation.status == "unavailable"
    assert explanation.attempts_count == 0
    assert explanation.error_category == "auth_error"
    assert "bad-key-xyz" not in explanation.model_dump_json()


@pytest.mark.asyncio
async def test_gemini_catalogue_caching_and_filtering():
    catalogue_hits = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal catalogue_hits
        if request.url.path == "/v1beta/models":
            catalogue_hits += 1
            return httpx.Response(200, json=_sample_catalogue_payload())
        return httpx.Response(404)

    settings = make_test_settings(
        ai_provider="gemini",
        ai_model="gemini-2.5-flash",
        gemini_catalogue_cache_ttl_seconds=1800,
        gemini_api_key=SecretStr("cache-key-abc"),
    )
    transport = httpx.MockTransport(handler)
    first = await discover_gemini_models(settings, transport=transport)
    second = await discover_gemini_models(settings, transport=transport)

    assert catalogue_hits == 1
    assert first.from_cache is False
    assert second.from_cache is True

    names = {m.name for m in first.models}
    assert "gemini-2.5-flash" in names
    assert "gemini-2.5-flash-lite" in names
    assert "gemini-2.5-pro" in names
    # Specialized / non-text models excluded
    assert "gemini-2.5-flash-image" not in names
    assert "gemini-2.5-flash-preview-tts" not in names
    assert "gemini-2.5-flash-native-audio-dialog" not in names
    assert "text-embedding-004" not in names
    assert "imagen-3.0-generate-002" not in names

    ordered = select_candidate_models(first.models, primary_model="models/gemini-2.5-flash", max_candidates=4)
    assert [m.name for m in ordered] == [
        "gemini-2.5-flash",
        "gemini-2.5-flash-lite",
        "gemini-2.5-pro",
        "gemini-2.5-flash-preview-09-2025",
    ]
    assert normalize_model_name("models/gemini-2.5-flash") == "gemini-2.5-flash"


@pytest.mark.asyncio
async def test_gemini_catalogue_failure_tries_primary_once_then_deterministic():
    bundle = get_demo_experiment_bundle("exp-demo-srm-checkout")
    analysis = analyze_experiment_bundle(bundle)
    paths: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        paths.append(request.url.path)
        if request.url.path == "/v1beta/models":
            return httpx.Response(500, json={"error": {"message": "catalogue down"}})
        if request.url.path == "/v1beta/models/gemini-2.5-flash:generateContent":
            return httpx.Response(200, json=_valid_ai_payload("Primary worked despite catalogue failure."))
        return httpx.Response(404)

    settings = make_test_settings(
        ai_provider="gemini",
        ai_model="gemini-2.5-flash",
        gemini_api_key=SecretStr("cat-fail-key"),
    )
    explanation = await generate_ai_explanation(
        bundle.experiment_detail,
        analysis,
        settings,
        transport=httpx.MockTransport(handler),
    )
    assert explanation.status == "generated"
    assert explanation.actual_model == "gemini-2.5-flash"
    assert explanation.attempts_count == 1
    assert paths == ["/v1beta/models", "/v1beta/models/gemini-2.5-flash:generateContent"]


@pytest.mark.asyncio
async def test_ai_provider_failure_never_breaks_investigation():
    bundle = get_demo_experiment_bundle("exp-demo-underpowered")
    analysis = analyze_experiment_bundle(bundle)

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={"error": "upstream down"})

    settings = make_test_settings(ai_provider="openai", openai_api_key=SecretStr("fake-openai-key"))
    explanation = await generate_ai_explanation(
        bundle.experiment_detail,
        analysis,
        settings,
        transport=httpx.MockTransport(handler),
    )
    assert explanation.status == "unavailable"
    assert "CAUTION" in explanation.what_happened
    assert "fake-openai-key" not in explanation.model_dump_json()


@pytest.mark.asyncio
async def test_secrets_never_appear_in_logs_or_settings_or_models_endpoint(client, caplog, monkeypatch):
    caplog.set_level(logging.DEBUG)
    secret_settings = make_test_settings(
        ai_provider="gemini",
        ai_model="gemini-2.5-flash",
        gemini_api_key=SecretStr("AIza-secret-never-leak-999"),
        flagsmith_api_token=SecretStr("fs-secret-never-leak-888"),
    )
    client.app.dependency_overrides[
        __import__("app.core.config", fromlist=["get_settings"]).get_settings
    ] = lambda: secret_settings

    # Ensure no live network call is made while still executing the real Gemini discovery client + httpx logging
    orig_async_client = httpx.AsyncClient

    def mock_handler(request: httpx.Request) -> httpx.Response:
        assert request.headers.get("x-goog-api-key") == "AIza-secret-never-leak-999"
        assert "AIza-secret-never-leak-999" not in str(request.url)
        return httpx.Response(200, json=_sample_catalogue_payload())

    monkeypatch.setattr(
        "app.engine.gemini_models.httpx.AsyncClient",
        lambda **kwargs: orig_async_client(**{**kwargs, "transport": httpx.MockTransport(mock_handler)}),
    )

    settings_resp = client.get("/api/settings")
    assert settings_resp.status_code == 200
    assert "AIza-secret-never-leak-999" not in settings_resp.text
    assert settings_resp.json()["ai"]["auto_fallback_enabled"] is True
    assert settings_resp.json()["allow_flagsmith_writes"] is False

    models_resp = client.get("/api/ai/models")
    assert models_resp.status_code == 200
    assert "AIza-secret-never-leak-999" not in models_resp.text
    assert "AIza-secret-never-leak-999" not in caplog.text
    assert "fs-secret-never-leak-888" not in caplog.text


def test_legacy_ai_explanation_payload_backward_compatible():
    legacy = {
        "provider": "gemini",
        "model": "gemini-2.0-flash",
        "status": "generated",
        "executive_summary": "Summary",
        "what_happened": "Details",
    }
    parsed = AIExplanation.model_validate(legacy)
    assert parsed.requested_model == "gemini-2.0-flash"
    assert parsed.actual_model == "gemini-2.0-flash"

    inv_legacy = {
        "id": "inv-old-ai",
        "experiment_id": "exp-1",
        "experiment_name": "Legacy",
        "environment_key": "env",
        "source_mode": "demo",
        "trust_verdict": "UNRELIABLE",
        "risk_level": "CRITICAL",
        "confidence_score": 0.9,
        "headline": "Headline",
        "created_at": "2026-01-01T00:00:00Z",
        "ai_explanation": legacy,
    }
    inv_parsed = InvestigationResponse.model_validate(inv_legacy)
    assert inv_parsed.ai_explanation.actual_model == "gemini-2.0-flash"
