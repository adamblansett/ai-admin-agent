from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

_DEFAULT_DEV_SECRET = "dev-insecure-secret-change-in-production-32bytes"
_DEFAULT_TRAVEL_WEBHOOK_SECRET = "dev-travel-webhook-secret-change-in-production"


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_env: str = "development"
    app_name: str = "AI Administrative Agent"
    app_slug: str = "ai-admin-agent"
    api_v1_prefix: str = "/api/v1"
    log_level: str = "INFO"
    cors_origins: str = "http://localhost:5173,http://localhost:3000"

    database_url: str = "sqlite+aiosqlite:///./ai_admin_agent.db"
    redis_url: str = "redis://redis:6379/0"
    redis_rate_limit_enabled: bool = True

    llm_default_provider: Literal["mock", "ollama", "gemini"] = "mock"
    llm_fallback_providers: str = "ollama,gemini,mock"
    llm_redact_pii_for_cloud: bool = True
    ollama_base_url: str = "http://localhost:11434"
    ollama_default_model: str = "llama-3.1-8b-instruct"
    gemini_api_key: str = ""
    gemini_default_model: str = "gemini-2.5-flash"

    embedding_provider: Literal["deterministic", "ollama", "gemini"] = "deterministic"
    embedding_dimensions: int = 384

    auth_secret_key: str = _DEFAULT_DEV_SECRET
    auth_required: bool = True
    auth_access_token_expire_minutes: int = 480
    demo_seed_password: str = "AdminDemo2026!"

    rate_limit_enabled: bool = True
    rate_limit_requests_per_minute: int = 120
    default_executive_timezone: str = "America/New_York"
    auto_seed_demo_data: bool = True

    task_execution_mode: Literal["inline", "celery"] = "inline"
    celery_broker_url: str = ""
    celery_result_backend: str = ""
    celery_task_always_eager: bool = True
    background_scheduler_enabled: bool = False
    background_poll_interval_seconds: int = 300
    otel_enabled: bool = False

    calendar_provider: Literal["mock", "google", "microsoft_graph"] = "mock"
    google_calendar_access_token: str = ""
    google_calendar_id: str = "primary"
    ms_graph_access_token: str = ""

    email_provider: Literal["mock", "smtp", "gmail"] = "mock"
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_from_email: str = "noreply@acme-exec.example"
    smtp_use_tls: bool = True
    gmail_access_token: str = ""

    travel_provider: Literal["mock", "webhook"] = "mock"
    travel_webhook_url: str = ""
    travel_webhook_secret: str = _DEFAULT_TRAVEL_WEBHOOK_SECRET

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def llm_fallback_list(self) -> list[str]:
        return [
            provider.strip().lower()
            for provider in self.llm_fallback_providers.split(",")
            if provider.strip()
        ]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application settings."""
    return Settings()


def clear_settings_cache() -> None:
    """Clear cached settings for deterministic test overrides."""
    get_settings.cache_clear()


def validate_production_security(settings: Settings) -> None:
    """Fail fast at startup if insecure defaults remain active in production."""
    if settings.app_env.strip().lower() != "production":
        return

    errors: list[str] = []
    if settings.auth_secret_key == _DEFAULT_DEV_SECRET or len(settings.auth_secret_key) < 32:
        errors.append(
            "AUTH_SECRET_KEY must be overridden with a unique >=32-byte secret in production."
        )
    if "*" in settings.cors_origin_list:
        errors.append("CORS_ORIGINS must not contain wildcard '*' in production.")
    if not settings.auth_required:
        errors.append("AUTH_REQUIRED must be true in production.")
    if settings.travel_provider == "webhook" and (
        settings.travel_webhook_secret == _DEFAULT_TRAVEL_WEBHOOK_SECRET
        or len(settings.travel_webhook_secret) < 24
    ):
        errors.append(
            "TRAVEL_WEBHOOK_SECRET must be overridden with a >=24-byte secret when "
            "TRAVEL_PROVIDER=webhook in production."
        )
    if errors:
        raise RuntimeError("Production security validation failed: " + " | ".join(errors))
