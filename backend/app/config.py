from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

_ROOT_ENV = Path(__file__).resolve().parents[2] / ".env"


class Settings(BaseSettings):
    google_cloud_project: str = "core-dev-project"
    google_cloud_location: str = "us-central1"
    gemini_api_key: str = ""
    gemini_fallback_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"
    gemini_fallback_model: str = ""
    gemini_live_model: str = "gemini-3.8-live"
    enable_voice_commit: bool = False
    gemini_embedding_model: str = "gemini-embedding-001"
    retriever_backend: str = "local"
    database_url: str = "postgresql+psycopg://postgres:postgres@localhost:5432/core"
    port: int = 8000
    frontend_origin: str = "http://localhost:5173"
    allowed_origins: str = ""
    static_dir: str = ""
    auth_secret: str = ""
    auth_required: bool = False
    auth_session_ttl_sec: int = 28800
    enable_judge_one_tap_login: bool = True
    demo_supervisor_username: str = "supervisor"
    demo_supervisor_password: str = "core-demo"
    demo_technician_username: str = "technician"
    demo_technician_password: str = "core-demo"

    model_config = SettingsConfigDict(
        env_file=(_ROOT_ENV, ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def gemini_api_keys(self) -> list[str]:
        """Return configured non-placeholder Gemini API keys in priority order (primary, fallback)."""
        placeholders = {"your-gemini-api-key", "your-fallback-gemini-api-key"}
        keys: list[str] = []
        for raw in (self.gemini_api_key, self.gemini_fallback_api_key):
            cleaned = (raw or "").strip()
            if cleaned and cleaned not in placeholders and cleaned not in keys:
                keys.append(cleaned)
        return keys

    @property
    def gemini_models(self) -> list[str]:
        """Return configured Gemini models in priority order (primary, then comma-separated fallbacks)."""
        models: list[str] = []
        primary = (self.gemini_model or "").strip()
        if primary:
            models.append(primary)
        for raw in (self.gemini_fallback_model or "").split(","):
            cleaned = raw.strip()
            if cleaned and cleaned not in models:
                models.append(cleaned)
        return models

    @property
    def cors_origins(self) -> list[str]:
        raw = self.allowed_origins.strip()
        if raw:
            return [origin.strip() for origin in raw.split(",") if origin.strip()]
        return [self.frontend_origin] if self.frontend_origin.strip() else []


settings = Settings()
