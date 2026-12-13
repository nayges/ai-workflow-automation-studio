"""Application configuration loaded from environment variables (never from source code)."""
from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

# Used ONLY in demo mode when JWT_SECRET is unset. Production refuses to issue or accept tokens without JWT_SECRET.
DEMO_JWT_SECRET = "demo-mode-only-signing-secret-not-for-production"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "AI Workflow Automation Studio"
    # demo: one-click sign-in as a seeded FICTIONAL persona (POST /api/auth/demo-login). Bind to localhost only.
    # production: demo-login is disabled; users sign in with email + password and receive a JWT.
    app_mode: Literal["demo", "production"] = "demo"
    database_url: str = "postgresql+psycopg://wfstudio:wfstudio_local_dev@localhost:5433/wfstudio"

    jwt_secret: SecretStr | None = None
    jwt_issuer: str = "ai-workflow-automation-studio"
    jwt_ttl_minutes: int = Field(default=60, ge=1, le=24 * 60)
    password_hash_iterations: int = Field(default=310_000, ge=1_000)

    # AI steps: "mock" (deterministic, offline, default) or any OpenAI-compatible /chat/completions API.
    ai_provider: Literal["mock", "openai_compatible"] = "mock"
    ai_base_url: str = "https://api.openai.com/v1"
    ai_api_key: SecretStr | None = None
    ai_model: str = "gpt-4o-mini"
    ai_timeout_s: float = Field(default=20.0, gt=0, le=120)
    ai_max_input_chars: int = Field(default=6000, ge=50, le=50000)
    ai_cost_per_1k_tokens: float = Field(default=0.0006, ge=0)  # used for the *estimated* cost per run

    # HTTP request steps. Hosts ending in ".example" are answered by the built-in simulator (no network).
    # Any other host must be listed here, otherwise the step fails with "host not allowed" (SSRF guard).
    http_allowlist: str = ""
    http_timeout_s: float = Field(default=10.0, gt=0, le=60)

    # Background worker (in-process asyncio queue). Scales let tests and the seed skip real waiting.
    worker_concurrency: int = Field(default=2, ge=1, le=16)
    worker_enabled: bool = True
    scheduler_enabled: bool = True
    scheduler_tick_s: float = Field(default=30.0, gt=0)
    retry_backoff_scale: float = Field(default=1.0, ge=0)
    delay_scale: float = Field(default=1.0, ge=0)
    max_delay_s: float = Field(default=10.0, ge=0)
    compute_cost_per_run: float = Field(default=0.002, ge=0)  # flat infrastructure estimate per run (USD)
    webhook_tolerance_s: int = Field(default=300, ge=10)

    cors_origins: str = "http://localhost:5350,http://127.0.0.1:5350,http://localhost:8080"
    rate_limit_per_minute: int = Field(default=600, ge=1)
    login_rate_limit_per_minute: int = Field(default=20, ge=1)
    max_request_bytes: int = Field(default=2_000_000, ge=1024)

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def http_allowlist_hosts(self) -> set[str]:
        return {h.strip().lower() for h in self.http_allowlist.split(",") if h.strip()}

    def signing_secret(self) -> str | None:
        if self.jwt_secret and len(self.jwt_secret.get_secret_value()) >= 32:
            return self.jwt_secret.get_secret_value()
        return DEMO_JWT_SECRET if self.app_mode == "demo" else None


@lru_cache
def get_settings() -> Settings:
    return Settings()
