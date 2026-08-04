from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_env: str = "development"
    api_host: str = "0.0.0.0"
    api_port: int = 8000
    cors_origins: str = "http://localhost:5173"

    llm_provider: Literal["demo", "openai", "deepseek"] = "demo"
    openai_api_key: str | None = None
    openai_model: str = "gpt-5.6"
    deepseek_api_key: str | None = None
    deepseek_model: str = "deepseek-v4-pro"
    deepseek_base_url: str = "https://api.deepseek.com"
    redis_url: str = "redis://localhost:6379/0"
    event_bus_mode: str = "auto"
    event_publish_timeout: float = 0.25

    auth_mode: str = "development"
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


@lru_cache
def get_settings() -> Settings:
    return Settings()
