import os
from typing import Literal

from cryptography.fernet import Fernet
from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

SECRETS_DIR = os.environ.get("SECRETS_DIR", "/run/secrets")


class Settings(BaseSettings):
    # Docker/Kubernetes secrets: un archivo por variable (secret_key, file_key...) en SECRETS_DIR; una variable de entorno
    # con el mismo nombre tiene prioridad. Asi las claves no quedan en `docker inspect` ni en el entorno del proceso.
    model_config = SettingsConfigDict(env_file=".env", extra="ignore",
                                      secrets_dir=SECRETS_DIR if os.path.isdir(SECRETS_DIR) else None)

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
    mfa_required: bool = False
    app_url: str = "http://localhost:3000"
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_user: str | None = None
    smtp_password: str | None = None
    smtp_from: str = "no-reply@orbit.local"
    reset_token_minutes: int = 30
    notify_email: bool = False
    ocr_lang: str = "spa"
    ocr_max_pages: int = 200
    llm_enabled: bool = False
    llm_provider: Literal["anthropic", "openai_compatible"] = "anthropic"
    llm_api_key: str | None = None
    anthropic_api_key: str | None = None
    llm_base_url: str | None = None
    llm_model: str | None = None
    llm_max_tool_rounds: int = 20
    # Solo proveedores openai_compatible: "low", "medium" o "high" (Gemini y gpt-oss lo aceptan).
    llm_reasoning_effort: str | None = None
    # Incluye el razonamiento en Gemini. Groq gratis cuenta este tope contra su limite por minuto: el respaldo usa el minimo.
    llm_max_output_tokens: int = 4096
    # Segundo proveedor openai_compatible que se usa si el principal falla o agota su cuota (por ejemplo Groq tras Gemini).
    llm_fallback_base_url: str | None = None
    llm_fallback_api_key: str | None = None
    llm_fallback_model: str | None = None
    llm_extraction_enabled: bool = False
    llm_extraction_max_chars: int = 6000
    llm_extraction_max_windows: int = 1
    llm_pseudonymize_pii: bool = True
    assistant_episode_retention_days: int = 365
    public_search_enabled: bool = False
    public_search_api_key: str | None = None
    public_search_domains: list[str] = ["bcn.cl", "leychile.cl", "pjud.cl", "tribunalconstitucional.cl", "contraloria.cl",
                                        "diariooficial.interior.gob.cl"]
    embeddings_enabled: bool = False
    embeddings_model: str = "sentence-transformers/paraphrase-multilingual-mpnet-base-v2"
    embeddings_cache_dir: str | None = None
    semantic_min_similarity: float = 0.38
    reranker_enabled: bool = False
    reranker_model: str = "jinaai/jina-reranker-v2-base-multilingual"
    reranker_min_score: float | None = None
    stuck_minutes: int = 5
    process_inline: bool = True
    max_processing_attempts: int = 4
    db_pool_size: int = 10
    db_max_overflow: int = 20
    retry_base_seconds: int = 30
    clamav_host: str | None = None
    clamav_port: int = 3310
    trusted_proxy_hops: int = 0
    redis_url: str | None = None
    metrics_token: str | None = None
    # Canal WhatsApp (Cloud API de Meta), solo lectura: ver docs/ASISTENTE_WHATSAPP_VOZ.md.
    whatsapp_enabled: bool = False
    whatsapp_verify_token: str | None = None
    whatsapp_app_secret: str | None = None
    whatsapp_access_token: str | None = None
    whatsapp_phone_number_id: str | None = None
    whatsapp_api_base: str = "https://graph.facebook.com/v26.0"
    whatsapp_session_minutes: int = 30
    whatsapp_retention_days: int = 365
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

    @model_validator(mode="after")
    def llm_is_fully_configured(self) -> "Settings":
        # Con el LLM activo, una configuracion incompleta debe fallar al arrancar, no en la primera pregunta.
        if self.llm_enabled:
            if not self.effective_llm_key:
                raise ValueError("LLM_ENABLED requiere LLM_API_KEY")
            if self.llm_provider == "openai_compatible" and not (self.llm_base_url and self.llm_model):
                raise ValueError("El proveedor openai_compatible requiere LLM_BASE_URL y LLM_MODEL")
        return self

    @model_validator(mode="after")
    def whatsapp_is_fully_configured(self) -> "Settings":
        if self.whatsapp_enabled:
            missing = [name for name in ("whatsapp_verify_token", "whatsapp_app_secret", "whatsapp_access_token",
                                         "whatsapp_phone_number_id") if not getattr(self, name)]
            if missing:
                raise ValueError(f"WHATSAPP_ENABLED requiere {', '.join(m.upper() for m in missing)}")
        return self

    @model_validator(mode="after")
    def public_search_has_key(self) -> "Settings":
        if self.public_search_enabled and not self.public_search_api_key:
            raise ValueError("PUBLIC_SEARCH_ENABLED requiere PUBLIC_SEARCH_API_KEY (Brave Search API)")
        return self

    @model_validator(mode="after")
    def embeddings_dependency_present(self) -> "Settings":
        if self.embeddings_enabled or self.reranker_enabled:
            try:
                import fastembed  # noqa: F401
            except ImportError as exc:
                raise ValueError("EMBEDDINGS_ENABLED / RERANKER_ENABLED requieren instalar: pip install '.[embeddings]'") from exc
        return self

    @property
    def effective_llm_key(self) -> str | None:
        return self.llm_api_key or self.anthropic_api_key

    @property
    def effective_llm_model(self) -> str | None:
        return self.llm_model or ("claude-sonnet-5-5" if self.llm_provider == "anthropic" else None)

    @property
    def previous_file_keys(self) -> list[str]:
        return [k.strip() for k in (self.file_key_previous or "").split(",") if k.strip()]


settings = Settings()
