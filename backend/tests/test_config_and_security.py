"""Security and configuration tests ensuring secrets never leak."""

from tests.conftest import make_test_settings


def test_secrets_not_leaked_in_public_status(client):
    secret_settings = make_test_settings(
        flagsmith_api_token="fs-super-secret-token-999",
        gemini_api_key="AIza-super-secret-gemini-key",
        openai_api_key="sk-super-secret-openai-key",
        ai_provider="gemini",
    )
    client.app.dependency_overrides[
        __import__("app.core.config", fromlist=["get_settings"]).get_settings
    ] = lambda: secret_settings

    resp = client.get("/api/settings")
    assert resp.status_code == 200
    body_text = resp.text
    assert "fs-super-secret-token-999" not in body_text
    assert "AIza-super-secret-gemini-key" not in body_text
    assert "sk-super-secret-openai-key" not in body_text

    data = resp.json()
    assert data["flagsmith"]["token_configured"] is True
    assert data["ai"]["credentials_configured"] is True
    assert data["allow_flagsmith_writes"] is False


def test_health_endpoint_does_not_leak_secrets(client):
    resp = client.get("/api/health")
    assert resp.status_code == 200
    payload = resp.json()
    assert payload["status"] == "ok"
    assert payload["flagsmith_configured"] is False
    assert payload["demo_mode_enabled"] is True
