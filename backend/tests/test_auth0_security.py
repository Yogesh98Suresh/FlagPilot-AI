from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import HTTPException

from app.core import auth
from app.core.auth import verify_access_token
from app.core.config import Settings


@pytest.fixture
def signed_auth0(monkeypatch):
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
    settings = Settings(auth0_domain="tenant.example.auth0.com", auth0_audience="https://flagpilot-api", app_env="test")

    def issue(**claims):
        base = {
            "sub": "auth0|test",
            "iss": settings.resolved_auth0_issuer,
            "aud": settings.auth0_audience,
            "iat": datetime.now(timezone.utc),
            "exp": datetime.now(timezone.utc) + timedelta(minutes=5),
        }
        base.update(claims)
        return jwt.encode(base, private_key, algorithm="RS256", headers={"kid": "known"})

    invalid_private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return settings, issue, private_key, invalid_private_key


def test_valid_access_token(signed_auth0):
    settings, issue, _, _ = signed_auth0
    principal = verify_access_token(issue(email="person@example.test"), settings)
    assert principal.subject == "auth0|test"
    assert principal.claims["email"] == "person@example.test"


@pytest.mark.parametrize("claim", [
    {"exp": datetime.now(timezone.utc) - timedelta(minutes=2)},
    {"iss": "https://attacker.example/"},
    {"aud": "another-api"},
])
def test_expired_wrong_issuer_or_audience_rejected(signed_auth0, claim):
    settings, issue, _, _ = signed_auth0
    with pytest.raises(HTTPException) as error:
        verify_access_token(issue(**claim), settings)
    assert error.value.status_code == 401


def test_unknown_signing_key_and_malformed_tokens_rejected(signed_auth0):
    settings, issue, private_key, invalid_private_key = signed_auth0
    unknown_key = jwt.encode({"sub": "auth0|test", "iss": settings.resolved_auth0_issuer, "aud": settings.auth0_audience, "exp": datetime.now(timezone.utc) + timedelta(minutes=2)}, private_key, algorithm="RS256", headers={"kid": "unknown"})
    invalid_signature = jwt.encode({"sub": "auth0|test", "iss": settings.resolved_auth0_issuer, "aud": settings.auth0_audience, "exp": datetime.now(timezone.utc) + timedelta(minutes=2)}, invalid_private_key, algorithm="RS256", headers={"kid": "known"})
    for token in (unknown_key, invalid_signature, "malformed"):
        with pytest.raises(HTTPException) as error:
            verify_access_token(token, settings)
        assert error.value.status_code == 401


def test_unconfigured_auth_fails_closed():
    with pytest.raises(HTTPException) as error:
        verify_access_token("any-token", Settings(app_env="production", _env_file=None))
    assert error.value.status_code == 503
