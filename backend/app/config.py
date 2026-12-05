from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

_ROOT_ENV = Path(__file__).resolve().parents[2] / ".env"


class Settings(BaseSettings):
    google_cloud_project: str = "core-dev-project"
    google_cloud_location: str = "us-central1"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"
    gemini_live_model: str = "gemini-3.8-live"
    enable_voice_commit: bool = False
    gemini_embedding_model: str = "gemini-embedding-001"
    retriever_backend: str = "local"
    database_url: str = "postgresql+psycopg://postgres:postgres@localhost:5432/core"
    port: int = 8000
    frontend_origin: str = "http://localhost:5173"
    allowed_origins: str = ""
    static_dir: str = ""

    model_config = SettingsConfigDict(
        env_file=(_ROOT_ENV, ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def cors_origins(self) -> list[str]:
        raw = self.allowed_origins.strip()
        if raw:
            return [origin.strip() for origin in raw.split(",") if origin.strip()]
        return [self.frontend_origin] if self.frontend_origin.strip() else []


settings = Settings()
