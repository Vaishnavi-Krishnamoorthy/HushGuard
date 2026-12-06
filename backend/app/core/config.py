from functools import lru_cache

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "HushGuard API"
    app_version: str = "1.0.0"
    environment: str = "development"
    debug: bool = False
    database_url: str = "sqlite:///./hushguard.db"
    jwt_secret_key: SecretStr = SecretStr("development-only-change-this-secret-before-deploying")
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = Field(default=15, ge=1, le=60)
    refresh_token_days: int = Field(default=30, ge=1, le=180)
    ai_engine_token: SecretStr | None = None
    rate_limit_enabled: bool = True
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"
    evidence_storage_dir: str = "./data/evidence"
    audio_encryption_key: SecretStr | None = None
    device_token_encryption_key: SecretStr | None = None
    audio_retention_days_default: int = Field(default=7, ge=0, le=30)
    location_retention_days_default: int = Field(default=7, ge=0, le=30)
    notify_risk_levels: str = "HIGH,CRITICAL"
    twilio_account_sid: SecretStr | None = None
    twilio_auth_token: SecretStr | None = None
    twilio_from_number: str | None = None
    firebase_credentials_path: str | None = None
    smtp_host: str | None = None
    smtp_port: int = Field(default=587, ge=1, le=65535)
    smtp_username: SecretStr | None = None
    smtp_password: SecretStr | None = None
    smtp_from_address: str | None = None
    public_base_url: str = "http://localhost:8000"

    @field_validator(
        "ai_engine_token",
        "audio_encryption_key",
        "device_token_encryption_key",
        "twilio_account_sid",
        "twilio_auth_token",
        "twilio_from_number",
        "firebase_credentials_path",
        "smtp_host",
        "smtp_username",
        "smtp_password",
        "smtp_from_address",
        mode="before",
    )
    @classmethod
    def empty_optional_settings_become_none(cls, value):
        if value == "":
            return None
        return value

    @field_validator("jwt_algorithm")
    @classmethod
    def validate_algorithm(cls, value: str) -> str:
        if value not in {"HS256", "HS384", "HS512"}:
            raise ValueError("Only HMAC SHA-2 JWT algorithms are supported.")
        return value

    @field_validator("notify_risk_levels")
    @classmethod
    def validate_risk_levels(cls, value: str) -> str:
        allowed = {"NORMAL", "LOW", "ELEVATED", "HIGH", "CRITICAL"}
        configured = {level.strip().upper() for level in value.split(",") if level.strip()}
        if not configured or configured - allowed:
            raise ValueError("NOTIFY_RISK_LEVELS contains an unknown or empty risk level.")
        return ",".join(sorted(configured))

    @property
    def allowed_origins(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def notification_risk_levels(self) -> set[str]:
        return {level.strip().upper() for level in self.notify_risk_levels.split(",") if level.strip()}

    def validate_deployment_secrets(self) -> None:
        if self.environment.lower() in {"production", "prod"}:
            if self.jwt_secret_key.get_secret_value().startswith("development-only-"):
                raise RuntimeError("JWT_SECRET_KEY must be configured in production.")
            if len(self.jwt_secret_key.get_secret_value()) < 32:
                raise RuntimeError("JWT_SECRET_KEY must contain at least 32 characters.")
            if self.ai_engine_token and len(self.ai_engine_token.get_secret_value()) < 32:
                raise RuntimeError("AI_ENGINE_TOKEN must contain at least 32 characters when configured.")


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
