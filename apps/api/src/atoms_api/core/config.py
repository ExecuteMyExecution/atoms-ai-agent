import logging
from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger("atoms.config")

DEV_RUNNER_TOKEN = "atoms-runner-development-only"
DEV_S3_SECRET = "atoms-development-only"


class Settings(BaseSettings):
    app_env: str = "development"
    api_host: str = "0.0.0.0"
    api_port: int = 8000
    cors_origins: str = "http://localhost:5173"
    log_level: str = "INFO"
    log_format: Literal["json", "text"] = "json"

    llm_provider: Literal["demo", "openai", "deepseek"] = "demo"
    openai_api_key: str | None = None
    openai_model: str = "gpt-5.6"
    deepseek_api_key: str | None = None
    deepseek_model: str = "deepseek-v4-pro"
    deepseek_base_url: str = "https://api.deepseek.com"
    # A reasoning-capable model can spend minutes on the implementation prompt before it
    # emits a single token, so the first-token budget is generous while the idle budget
    # stays short: once text is flowing, a 45s gap really is a hang. The SDK request
    # timeout must exceed the first-token budget, otherwise httpx aborts the stream first
    # and the timeout above never gets a chance to report which stage stalled.
    llm_request_timeout: float = 300.0
    llm_first_token_timeout: float = 180.0
    llm_stream_idle_timeout: float = 45.0
    llm_max_retries: int = 2
    redis_url: str = "redis://localhost:6379/0"
    event_bus_mode: str = "auto"
    event_publish_timeout: float = 0.25

    # "postgres" keeps projects, files, snapshots and deployment slugs across restarts.
    persistence_mode: Literal["memory", "postgres"] = "memory"
    database_url: str = "postgresql+asyncpg://atoms:atoms@localhost:5432/atoms"

    auth_mode: str = "development"
    # Escape hatch for the public demo, which runs on purpose with an open tenant.
    allow_unsafe_defaults: bool = False
    dev_user_id: str = "local-user"
    dev_tenant_id: str = "local-tenant"
    supabase_url: str = "http://localhost:54321"
    supabase_jwt_issuer: str = "http://localhost:54321/auth/v1"
    supabase_jwt_audience: str = "authenticated"

    token_monthly_limit: int = 1_000_000
    token_default_output_budget: int = 4_096
    deployment_base_url: str = "http://localhost:8000/api/v1/sites"
    artifact_store_mode: str = "memory"
    s3_endpoint: str = "http://localhost:9000"
    s3_access_key: str = "atoms"
    s3_secret_key: str = "atoms-development-only"
    s3_bucket: str = "deployment-artifacts"

    runner_url: str | None = None
    runner_shared_token: str = "atoms-runner-development-only"
    runner_request_timeout: float = 135.0
    conversation_store_path: str = "data/conversations.json"

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def is_development(self) -> bool:
        return self.app_env == "development"

    def unsafe_defaults(self) -> list[str]:
        """Development conveniences that must never reach a non-development deployment."""
        problems: list[str] = []
        if self.auth_mode != "supabase":
            problems.append(
                f"AUTH_MODE={self.auth_mode!r} accepts every request as tenant "
                f"{self.dev_tenant_id!r}; set AUTH_MODE=supabase"
            )
        if self.runner_url and self.runner_shared_token == DEV_RUNNER_TOKEN:
            problems.append("RUNNER_SHARED_TOKEN is still the published development value")
        if self.artifact_store_mode == "minio" and self.s3_secret_key == DEV_S3_SECRET:
            problems.append("S3_SECRET_KEY is still the published development value")
        if "*" in self.cors_origin_list:
            problems.append("CORS_ORIGINS must not be a wildcard")
        if self.persistence_mode != "postgres":
            problems.append(
                "PERSISTENCE_MODE=memory loses every project on restart; set PERSISTENCE_MODE=postgres"
            )
        return problems

    def verify_environment(self) -> None:
        """Fail fast instead of silently serving an unauthenticated deployment."""
        if self.is_development:
            return
        problems = self.unsafe_defaults()
        if not problems:
            return
        if self.allow_unsafe_defaults:
            # The public demo runs on purpose with an open tenant; it must be opted into
            # explicitly and stay visible in the logs.
            for problem in problems:
                logger.warning("running with an unsafe default: %s", problem)
            return
        raise RuntimeError(
            f"Refusing to start with APP_ENV={self.app_env!r}: "
            + "; ".join(problems)
            + " (set ALLOW_UNSAFE_DEFAULTS=true to accept these risks deliberately)"
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
