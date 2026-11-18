from cryptography.fernet import Fernet
from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://orbit_app:orbit_app_dev@localhost:5433/orbit"
    migration_database_url: str | None = None
    secret_key: str
    file_key: str
    file_key_previous: str | None = None
    storage_dir: str = "storage"
    max_upload_bytes: int = 25 * 1024 * 1024
    cookie_secure: bool = True
    session_minutes: int = 60 * 8
    allow_org_signup: bool = False
    app_url: str = "http://localhost:3000"
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_user: str | None = None
    smtp_password: str | None = None
    smtp_from: str = "no-reply@orbit.local"
    reset_token_minutes: int = 30
    notify_email: bool = False
    ocr_lang: str = "spa"
    llm_enabled: bool = False
    anthropic_api_key: str | None = None
    llm_model: str = "claude-sonnet-5-5"
    llm_max_tool_rounds: int = 4
    stuck_minutes: int = 5
    process_inline: bool = True
    clamav_host: str | None = None
    clamav_port: int = 3310
    trusted_proxy_hops: int = 0
    redis_url: str | None = None
    metrics_token: str | None = None
    max_failed_logins: int = 5
    lockout_minutes: int = 15

    @field_validator("secret_key")
    @classmethod
    def long_secret(cls, v: str) -> str:
        if len(v) < 32:
            raise ValueError("SECRET_KEY debe tener al menos 32 caracteres")
        return v

    @field_validator("file_key")
    @classmethod
    def valid_fernet_key(cls, v: str) -> str:
        Fernet(v.encode())
        return v

    @field_validator("file_key_previous")
    @classmethod
    def valid_previous_keys(cls, v: str | None) -> str | None:
        for key in (v or "").split(","):
            if key.strip():
                Fernet(key.strip().encode())
        return v

    @property
    def previous_file_keys(self) -> list[str]:
        return [k.strip() for k in (self.file_key_previous or "").split(",") if k.strip()]


settings = Settings()
