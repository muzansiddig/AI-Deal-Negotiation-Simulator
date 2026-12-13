from functools import lru_cache
import os
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "NexaNegotiation — AI Deal Negotiation Simulator API"
    app_env: str = Field(default="development", alias="APP_ENV")
    api_v1_prefix: str = "/api/v1"

    # Runtime connection uses non-superuser nexa_app so PostgreSQL RLS is enforced
    database_url: str = Field(
        default="postgresql+psycopg://nexa_app:nexa_app_dev_password@localhost:5433/nexanegotiation",
        alias="DATABASE_URL",
    )
    # Alembic DDL migrations use owner role nexa_admin
    migration_database_url: str = Field(
        default="postgresql+psycopg://nexa_admin:nexa_admin_dev_password@localhost:5433/nexanegotiation",
        alias="MIGRATION_DATABASE_URL",
    )

    jwt_secret_key: str = Field(
        default="dev-only-jwt-secret-key-change-in-production-32bytes",
        alias="JWT_SECRET_KEY",
    )
    jwt_algorithm: str = "HS256"
    access_token_ttl_minutes: int = 30
    refresh_token_ttl_days: int = 7

    credentials_encryption_key: str = Field(
        default="dev-only-encryption-secret-change-in-production",
        alias="CREDENTIALS_ENCRYPTION_KEY",
    )

    cors_origins: str = Field(
        default="http://localhost:5173,http://localhost:3000",
        alias="CORS_ORIGINS",
    )

    telegram_live_delivery: bool = Field(default=False, alias="TELEGRAM_LIVE_DELIVERY")
    public_webhook_base_url: str = Field(default="", alias="PUBLIC_WEBHOOK_BASE_URL")
    max_request_body_bytes: int = Field(default=6_291_456, alias="MAX_REQUEST_BODY_BYTES")
    rate_limit_enabled: bool = Field(default=True, alias="RATE_LIMIT_ENABLED")
    redis_url: str = Field(default="", alias="REDIS_URL")
    worker_poll_interval_seconds: float = Field(default=2.0, alias="WORKER_POLL_INTERVAL_SECONDS")
    otel_exporter_otlp_endpoint: str = Field(default="", alias="OTEL_EXPORTER_OTLP_ENDPOINT")
    otel_service_name: str = Field(default="nexanegotiation-api", alias="OTEL_SERVICE_NAME")
    metrics_auth_token: str = Field(default="", alias="METRICS_AUTH_TOKEN")
    enable_api_docs: bool | None = Field(default=None, alias="ENABLE_API_DOCS")
    demo_login_enabled: bool = Field(default=True, alias="DEMO_LOGIN_ENABLED")

    @property
    def is_hosted_production(self) -> bool:
        return (
            self.app_env.strip().lower() in ("production", "prod", "staging")
            or os.environ.get("VERCEL") == "1"
            or os.environ.get("VERCEL_ENV", "").lower() in ("production", "preview")
        )

    @property
    def docs_enabled(self) -> bool:
        if self.enable_api_docs is not None:
            return self.enable_api_docs
        return not self.is_hosted_production

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    def validate_production_security(self) -> None:
        """Fail fast if insecure default secrets are used in staging/production."""
        if self.app_env.strip().lower() not in ("production", "prod", "staging"):
            return
        if "dev-only" in self.jwt_secret_key.lower() or len(self.jwt_secret_key.strip()) < 32:
            raise RuntimeError(
                "SECURITY_FATAL: JWT_SECRET_KEY must be >= 32 chars and must not use a dev-only default in production."
            )
        if (
            "dev-only" in self.credentials_encryption_key.lower()
            or len(self.credentials_encryption_key.strip()) < 32
        ):
            raise RuntimeError(
                "SECURITY_FATAL: CREDENTIALS_ENCRYPTION_KEY must be >= 32 chars and must not use a dev-only default in production."
            )


@lru_cache
def get_settings() -> Settings:
    return Settings()
