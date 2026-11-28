"""Application configuration loaded securely from environment variables."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]


def resolve_database_url(raw_url: str, base_dir: Path = BACKEND_DIR) -> str:
    """Anchor relative sqlite:/// file URLs to BACKEND_DIR to avoid CWD-dependent DB splits."""
    if not raw_url.startswith("sqlite:///"):
        return raw_url
    raw_path = raw_url[len("sqlite:///") :]
    if not raw_path or raw_path.startswith(":memory:"):
        return raw_url
    # Preserve POSIX (/...) and Windows drive-letter (C:/... or C:\...) absolute paths
    if raw_path.startswith("/") or (len(raw_path) >= 2 and raw_path[1] == ":"):
        return raw_url
    resolved = (base_dir / raw_path).resolve()
    return f"sqlite:///{resolved.as_posix()}"


class Settings(BaseSettings):
    """Backend configuration. Secrets use SecretStr and are never exposed to clients."""

    model_config = SettingsConfigDict(
        env_file=str(BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "FlagPilot AI"
    app_env: str = "development"
    demo_mode_enabled: bool = True
    log_level: str = "INFO"
    database_url: str = "sqlite:///./flagpilot.db"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    auth0_domain: str = ""
    auth0_audience: str = ""
    auth0_issuer: str = ""

    # Flagsmith Management API (Backend Only)
    flagsmith_api_url: str = "https://api.flagsmith.com/api/v1"
    flagsmith_api_token: SecretStr = Field(default=SecretStr(""))
    flagsmith_organisation_id: str = ""
    flagsmith_project_id: str = ""
    flagsmith_environment_api_key: str = ""
    flagsmith_environment_id: str = ""
    flagsmith_timeout_seconds: float = 15.0

    # Runtime AI Provider (Backend Only)
    ai_provider: Literal["gemini", "openai", "none"] = "gemini"
    ai_model: str = "gemini-2.5-flash"
    ai_auto_fallback: bool = True
    gemini_catalogue_cache_ttl_seconds: int = 1800
    ai_max_fallback_models: int = 4
    ai_retry_backoff_seconds: float = 0.25
    gemini_api_key: SecretStr = Field(default=SecretStr(""))
    openai_api_key: SecretStr = Field(default=SecretStr(""))
    openai_base_url: str = "https://api.openai.com/v1"
    ai_timeout_seconds: float = 25.0

    # Human-approved external write guardrail
    allow_flagsmith_writes: bool = False

    @field_validator("allow_flagsmith_writes", mode="before")
    @classmethod
    def enforce_flagsmith_writes_disabled(cls, value):
        if value is False or (isinstance(value, str) and value.strip().lower() in {"false", "0", "no", "off", ""}):
            return False
        raise ValueError("ALLOW_FLAGSMITH_WRITES is disabled in this milestone.")

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def has_flagsmith_token(self) -> bool:
        return bool(self.flagsmith_api_token.get_secret_value().strip())

    @property
    def has_ai_credentials(self) -> bool:
        if self.ai_provider == "gemini":
            return bool(self.gemini_api_key.get_secret_value().strip())
        if self.ai_provider == "openai":
            return bool(self.openai_api_key.get_secret_value().strip())
        return False

    @property
    def resolved_database_url(self) -> str:
        return resolve_database_url(self.database_url)

    @property
    def resolved_auth0_issuer(self) -> str:
        if self.auth0_issuer.strip():
            return self.auth0_issuer.strip().rstrip("/") + "/"
        domain = self.auth0_domain.strip().removeprefix("https://").rstrip("/")
        return f"https://{domain}/" if domain else ""

    @property
    def auth0_configured(self) -> bool:
        return bool(self.auth0_domain.strip() and self.auth0_audience.strip() and self.resolved_auth0_issuer)

    def production_readiness_warnings(self) -> list[str]:
        warnings = [] if self.auth0_configured else ["Auth0 is not configured; protected API requests fail closed."]
        if not self.auth0_configured:
            warnings.append("Authenticated organization access and production tenant isolation are unavailable until Auth0 is configured and memberships are bootstrapped.")
        warnings.append("Production rollout still requires live Auth0 Dashboard configuration, a bootstrapped Owner, per-organization Flagsmith credentials, and reviewed deployment operations.")
        if self.resolved_database_url.startswith("sqlite"):
            warnings.append(
                "Using local SQLite storage; migrate to PostgreSQL with Alembic before multi-instance production deployment."
            )
        if self.app_env.lower() == "production":
            warnings.append("APP_ENV=production detected while authentication and tenancy remain unconfigured.")
        return warnings

    def public_settings_status(self) -> dict:
        """Return safe non-secret configuration state for Settings and Health endpoints."""
        from app.engine.gemini_models import get_ai_runtime_status

        runtime = get_ai_runtime_status(self)
        db_backend = "sqlite" if self.resolved_database_url.startswith("sqlite") else "external"
        return {
            "app_env": self.app_env,
            "demo_mode_enabled": self.demo_mode_enabled,
            "allow_flagsmith_writes": self.allow_flagsmith_writes,
            "flagsmith": {
                "api_url": self.flagsmith_api_url,
                "token_configured": self.has_flagsmith_token,
                "organisation_id": self.flagsmith_organisation_id or None,
                "project_id": self.flagsmith_project_id or None,
                "environment_api_key_configured": bool(self.flagsmith_environment_api_key.strip()),
                "environment_id": self.flagsmith_environment_id or None,
            },
            "ai": {
                "provider": self.ai_provider,
                "model": self.ai_model,
                "credentials_configured": self.has_ai_credentials,
                "auto_fallback_enabled": self.ai_auto_fallback,
                "catalogue_cache_ttl_seconds": self.gemini_catalogue_cache_ttl_seconds,
                "last_successful_model": runtime["last_successful_model"],
                "current_status": runtime["current_status"],
                "deterministic_fallback_active": runtime["deterministic_fallback_active"],
                "last_error_category": runtime["last_error_category"],
            },
            "security": {
                "authentication_configured": self.auth0_configured,
                "authorization_enforced": self.auth0_configured,
                "tenant_isolation_enabled": self.auth0_configured,
                "identity_mode": "auth0_access_token" if self.auth0_configured else "configuration_required",
                "production_ready": False,
                "supported_roles_planned": ["owner", "admin", "member"],
                "database_backend": db_backend,
                "warnings": self.production_readiness_warnings(),
            },
        }


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
