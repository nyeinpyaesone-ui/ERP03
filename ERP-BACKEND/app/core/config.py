"""Typed application settings with environment-based auto-tuning."""

from __future__ import annotations

import logging
from functools import lru_cache
from typing import Any
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger("erp03.config")


class Settings(BaseSettings):
    """Canonical settings with environment-driven auto-tuning.

    Database pool sizing scales with environment tier (development/staging/production)
    so operators only need to set ENVIRONMENT; pool parameters follow automatically.
    """

    model_config = SettingsConfigDict(
        env_file=".env", env_prefix="", extra="forbid", case_sensitive=False
    )

    # --- Core ---
    secret_key: SecretStr = SecretStr("development-only-change-me")
    app_name: str = "ERP03 API"
    version: str = "1.1.0"
    environment: str = "unknown"
    process_role: str = "api"
    log_level: str = "INFO"
    cors_origins: str = "http://localhost:3000,http://localhost:5173"
    database_url: str = Field(default="sqlite+aiosqlite:////app/.local/erp03.sqlite3")
    database_path: str = "./.local/erp03.sqlite3"

    # --- Database pool (auto-tuned by environment) ---
    # Kubernetes HPA permits up to 10 API pods. Keep each process at <=6
    # connections (4 pooled + 2 overflow) to cap API demand at 60 and reserve
    # headroom in PostgreSQL max_connections for migrations and operations.
    db_pool_size: int = Field(default=4, ge=1, le=500)
    db_max_overflow: int = Field(default=2, ge=0, le=1000)
    db_pool_recycle: int = Field(default=1800, ge=60)
    db_pool_timeout: int = Field(default=30, ge=1, le=300)
    db_echo: bool = False
    operation_worker_poll_seconds: float = Field(default=1.0, ge=0.1, le=30)
    operation_worker_heartbeat_seconds: int = Field(default=30, ge=5, le=120)
    operation_worker_stale_seconds: int = Field(default=300, ge=30, le=3600)

    # --- TypeSafe System One ---
    typesafe_enabled: bool = Field(default=False)
    typesafe_api_key: SecretStr | None = Field(default=None)

    # --- JWT ---
    jwt_expiry_minutes: int = Field(default=480, ge=1, le=44640)

    # --- Redis (optional, for caching/sessions/rate-limiting) ---
    redis_url: str | None = Field(default=None)
    redis_password: str | None = Field(default=None)
    redis_db: int = Field(default=0)
    redis_max_connections: int = Field(default=50, ge=1, le=1000)

    # --- API metadata ---
    api_v1_prefix: str = Field(default="/api/v1")
    api_title: str = Field(default="ERP03 API")
    api_version: str = Field(default="1.1.0")
    api_docs_url: str = Field(default="/docs")
    api_redoc_url: str = Field(default="/redoc")

    # --- Auth ---
    access_token_expire_minutes: int = Field(default=30, ge=1, le=1440)
    refresh_token_expire_days: int = Field(default=7, ge=1, le=365)
    password_min_length: int = Field(default=12, ge=4, le=128)
    bcrypt_rounds: int = Field(default=12, ge=4, le=31)

    # --- Idempotency ---
    idempotency_ttl_hours: int = Field(default=24, ge=1, le=168)
    idempotency_cleanup_interval: int = Field(default=3600, ge=60)

    # --- Rate limiting ---
    rate_limit_enabled: bool = Field(default=True)
    rate_limit_requests: int = Field(default=100, ge=1)
    rate_limit_window: int = Field(default=60, ge=1)
    trusted_proxies: str = Field(default="")

    # --- Webhooks ---
    webhook_secret: SecretStr | None = Field(default=None)
    webhook_timeout: int = Field(default=30, ge=1, le=300)

    # --- Observability ---
    otel_enabled: bool = Field(default=False)
    otel_exporter_otlp_endpoint: str | None = Field(default=None)

    # --- Debug ---
    debug: bool = Field(default=False)

    # Optional Supabase Auth bridge; only the public publishable key is accepted.
    supabase_url: str | None = Field(default=None)
    supabase_publishable_key: SecretStr | None = Field(default=None)

    @field_validator("typesafe_api_key", mode="before")
    @classmethod
    def _parse_typesafe_api_key(cls, value: Any) -> Any:
        if value is None or value == "":
            return None
        return value

    @field_validator("process_role")
    @classmethod
    def validate_process_role(cls, value: str) -> str:
        role = value.strip().lower()
        if role not in {"api", "worker"}:
            raise ValueError("PROCESS_ROLE must be api or worker")
        return role

    @field_validator("log_level")
    @classmethod
    def validate_log_level(cls, value: str) -> str:
        upper = value.upper()
        if upper not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
            raise ValueError("log_level must be one of DEBUG, INFO, WARNING, ERROR, CRITICAL")
        return upper

    @field_validator("cors_origins")
    @classmethod
    def validate_cors_origins(cls, value: str) -> str:
        origins = [o.strip() for o in value.split(",") if o.strip()]
        if not origins:
            raise ValueError("CORS_ORIGINS must contain at least one origin")
        for origin in origins:
            if "://" not in origin:
                raise ValueError(f"CORS origin '{origin}' must include scheme")
        return ",".join(origins)

    @model_validator(mode="after")
    def validate_operation_worker_intervals(self) -> Settings:
        if self.operation_worker_heartbeat_seconds >= self.operation_worker_stale_seconds:
            raise ValueError(
                "OPERATION_WORKER_HEARTBEAT_SECONDS must be less than "
                "OPERATION_WORKER_STALE_SECONDS"
            )
        return self

    @model_validator(mode="after")
    def validate_production_security(self) -> Settings:
        env = self.environment.lower()
        has_supabase_url = bool(self.supabase_url and self.supabase_url.strip())
        has_supabase_key = bool(
            self.supabase_publishable_key
            and self.supabase_publishable_key.get_secret_value().strip()
        )
        if has_supabase_url != has_supabase_key:
            raise ValueError(
                "SUPABASE_URL and SUPABASE_PUBLISHABLE_KEY must be configured together"
            )
        if has_supabase_url:
            parsed = urlsplit(self.supabase_url or "")
            host = parsed.hostname
            no_credentials_or_path = (
                parsed.username is None
                and parsed.password is None
                and parsed.path in {"", "/"}
                and not parsed.query
                and not parsed.fragment
                and not any(character.isspace() for character in (self.supabase_url or ""))
            )
            is_loopback_http = (
                parsed.scheme == "http"
                and host in {"localhost", "127.0.0.1"}
                and no_credentials_or_path
                and env not in {"production", "prod"}
            )
            is_secure_https = (
                parsed.scheme == "https"
                and bool(host)
                and no_credentials_or_path
            )
            if not (is_loopback_http or is_secure_https):
                raise ValueError(
                    "SUPABASE_URL must use HTTPS, except for localhost/127.0.0.1 "
                    "in non-production environments"
                )
        if env in {"production", "prod"}:
            secret = self.secret_key.get_secret_value()
            if (
                secret in ("", "development-only-change-me", "change-me-in-production")
                or len(secret) < 32
            ):
                raise ValueError(
                    "SECRET_KEY must be explicitly configured with at least "
                    "32 characters in production"
                )
            if any(
                o.startswith(("http://localhost", "http://127.0.0.1"))
                for o in self.cors_origin_list
            ):
                raise ValueError("Production CORS_ORIGINS must not contain localhost/127.0.0.1")
            if any(o.startswith("http://") for o in self.cors_origin_list):
                raise ValueError("Production CORS_ORIGINS must use HTTPS")
            if "sqlite" in self.database_url.lower():
                raise ValueError("Production must use PostgreSQL DATABASE_URL, not SQLite")
        return self

    @model_validator(mode="after")
    def auto_tune_pool(self) -> Settings:
        """Auto-tune pool sizing based on environment tier."""
        env = self.environment.lower()
        if self.process_role == "worker":
            # The worker is a separate process; keep its DB footprint bounded
            # instead of inheriting the API replica's production pool budget.
            self.db_pool_size = min(self.db_pool_size, 2)
            self.db_max_overflow = min(self.db_max_overflow, 2)
            self.db_pool_recycle = min(self.db_pool_recycle, 900)
            return self
        if env in {"production", "prod"}:
            self.db_pool_size = min(self.db_pool_size, 4)
            self.db_max_overflow = min(self.db_max_overflow, 2)
            self.db_pool_recycle = max(self.db_pool_recycle, 3600)
        elif env in {"staging", "stage"}:
            self.db_pool_size = min(self.db_pool_size, 4)
            self.db_max_overflow = min(self.db_max_overflow, 2)
            self.db_pool_recycle = max(self.db_pool_recycle, 1800)
        else:
            self.db_pool_size = min(self.db_pool_size, 4)
            self.db_max_overflow = min(self.db_max_overflow, 2)
            self.db_pool_recycle = min(self.db_pool_recycle, 900)
        return self

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def redis_url_parsed(self) -> str | None:
        return self.redis_url

    @property
    def supabase_auth_enabled(self) -> bool:
        return bool(
            self.supabase_url
            and self.supabase_url.strip()
            and self.supabase_publishable_key
            and self.supabase_publishable_key.get_secret_value().strip()
        )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Resolve settings once per process (cached)."""
    try:
        return Settings()
    except Exception as exc:
        logger.exception("Failed to load Settings: %s", exc)
        raise


settings: Settings = get_settings()
