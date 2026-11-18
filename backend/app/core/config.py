from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://orbit:orbit_dev@localhost:5433/orbit"
    secret_key: str
    file_key: str
    storage_dir: str = "storage"
    max_upload_bytes: int = 25 * 1024 * 1024
    cookie_secure: bool = True
    session_minutes: int = 60 * 8
    allow_org_signup: bool = False
    max_failed_logins: int = 5
    lockout_minutes: int = 15


settings = Settings()
