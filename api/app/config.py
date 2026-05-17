from pydantic_settings import BaseSettings, SettingsConfigDict
from typing import Literal


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Database
    database_url: str = "postgresql+asyncpg://obs:obs@localhost:5432/obs"
    redis_url: str = "redis://localhost:6379"

    # Auth
    jwt_secret: str = "change-me-in-production"
    jwt_algorithm: str = "HS256"
    jwt_expire_days: int = 30
    super_admin_secret: str = "change-me-super-admin"

    # LLM
    llm_provider: Literal["anthropic", "openai"] = "anthropic"
    anthropic_api_key: str = ""
    openai_api_key: str = ""
    llm_model_anthropic: str = "claude-sonnet-4-6"
    llm_model_openai: str = "gpt-4o"
    llm_timeout_seconds: int = 8

    # GitHub
    github_token: str = ""
    github_owner: str = ""
    github_repo: str = ""
    github_branch: str = "main"
    github_webhook_secret: str = ""

    # Slack
    slack_webhook_url: str = ""
    slack_signing_secret: str = ""

    # Detection
    detection_interval_seconds: int = 30
    zscore_threshold_low: float = 3.5
    zscore_threshold_medium: float = 3.0
    zscore_threshold_high: float = 2.5
    zscore_window_count: int = 3

    # Encryption (AES-256-GCM key, 32 bytes hex-encoded)
    credential_encryption_key: str = ""

    # Email (SMTP) — must be set in .env; no defaults to avoid accidental credential leaks
    smtp_host: str = "smtp.gmail.com"
    smtp_port: int = 587
    smtp_user: str = "sahil0000mac@gmail.com"
    smtp_password: str = "nxba ieos ixmq srtu"
    smtp_from: str = "sahil0000mac@gmail.com"

    app_base_url: str = "http://localhost:5173"  # override in prod: https://your-domain.com

    # SMS (Twilio) — optional
    twilio_account_sid: str = ""
    twilio_auth_token: str = ""
    twilio_from_number: str = ""

    # CORS
    cors_origin: str = "http://localhost:5173"

    # Ingestion
    ingest_stream_key: str = "obs:ingest"
    ingest_batch_size: int = 100

    # Retention (days before telemetry rows are deleted)
    log_retention_days: int = 90
    metric_retention_days: int = 90
    anomaly_retention_days: int = 180

    # No-data detection: minutes of silence before a NoData incident fires
    nodata_silence_minutes: int = 10

    # OpenTelemetry self-instrumentation
    # Set otel_exporter_endpoint to enable (e.g. http://otel-collector:4318). Empty = disabled.
    otel_exporter_endpoint: str = ""
    otel_service_name: str = "obs-platform-api"
    otel_service_namespace: str = "platform"
    otel_service_sensitivity: str = "MEDIUM"
    slow_query_threshold_ms: int = 500


settings = Settings()
