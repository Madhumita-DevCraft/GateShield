"""Application configuration loaded from environment variables."""

from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Typed gateway settings populated from environment variables or `.env`."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "GateShield"
    app_env: Literal["development", "staging", "production", "test"] = "development"
    app_version: str = "0.1.0"
    debug: bool = False
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    host: str = "127.0.0.1"
    port: int = Field(default=8000, ge=1, le=65535)

    # Reverse proxy / upstream settings
    upstream_base_url: str = "http://127.0.0.1:8001"
    upstream_urls: list[str] = Field(default_factory=list)
    upstream_timeout_seconds: float = Field(default=5.0, gt=0.0, le=120.0)
    proxy_max_connections: int = Field(default=100, ge=1, le=1000)
    proxy_max_keepalive_connections: int = Field(default=20, ge=1, le=500)

    # Load balancer & active health-check settings
    health_check_enabled: bool = True
    health_check_path: str = "/health"
    health_check_interval_seconds: float = Field(default=10.0, gt=0.0, le=300.0)
    health_check_timeout_seconds: float = Field(default=2.0, gt=0.0, le=30.0)

    # Circuit breaker settings (in-memory per gateway instance)
    circuit_breaker_enabled: bool = True
    circuit_breaker_failure_threshold: int = Field(default=5, ge=1, le=100)
    circuit_breaker_recovery_timeout_seconds: float = Field(default=30.0, gt=0.0, le=600.0)

    # Database settings (PostgreSQL in production/Docker, async SQLite in local/test)
    database_url: str = "sqlite+aiosqlite:///./gateshield.db"
    database_echo: bool = False

    # Redis & rate limiting settings
    redis_url: str = "redis://127.0.0.1:6379/0"
    rate_limit_enabled: bool = True
    rate_limit_default_requests: int = Field(default=60, ge=1)
    rate_limit_default_window_seconds: int = Field(default=60, ge=1)
    rate_limit_routes: dict[str, dict[str, int]] = Field(default_factory=dict)
    rate_limit_fail_policy: Literal["fail_open", "fail_closed"] = "fail_open"
    rate_limit_redis_retries: int = Field(default=1, ge=0, le=3)
    rate_limit_retry_delay_seconds: float = Field(default=0.05, ge=0.0, le=2.0)
    rate_limit_config_path: str | None = None

    # Authentication & security settings
    auth_required: bool = True
    api_key_hash_secret: str = "dev-only-change-in-production"
    admin_api_key: str = ""
    security_headers_enabled: bool = True
    demo_mode: bool = False

    # Isolated AI/ML intelligence settings
    ai_enabled: bool = True
    ai_window_seconds: int = Field(default=60, ge=10, le=3600)
    ai_contamination: float = Field(default=0.05, gt=0.0, lt=0.5)
    ai_model_path: str | None = None
    ai_assistant_llm_url: str | None = None
    ai_assistant_llm_api_key: str | None = None
    ai_assistant_llm_model: str = "gpt-4o-mini"

    @property
    def resolved_upstream_urls(self) -> list[str]:
        """Return configured upstream URLs or fallback to single upstream_base_url."""
        if self.upstream_urls:
            return [url.rstrip("/") for url in self.upstream_urls if url.strip()]
        return [self.upstream_base_url.rstrip("/")]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return a cached Settings instance."""
    return Settings()
