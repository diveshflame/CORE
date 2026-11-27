from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    google_cloud_project: str = "core-dev-project"
    google_cloud_location: str = "us-central1"
    gemini_api_key: str = ""
    database_url: str = "postgresql+psycopg://postgres:postgres@localhost:5432/core"
    frontend_origin: str = "http://localhost:5173"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()
