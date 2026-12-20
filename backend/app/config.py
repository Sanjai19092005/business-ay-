"""Application configuration loaded from environment variables."""
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent.parent
DATA_DIR = BASE_DIR / "data"
UPLOAD_DIR = DATA_DIR / "uploads"
REPORT_DIR = DATA_DIR / "reports"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=str(BASE_DIR / ".env"), extra="ignore")

    app_name: str = "AI-Powered Business Intelligence Analyst"
    environment: str = "development"

    # Database - defaults to local Postgres; override with DATABASE_URL (sqlite also works for dev)
    database_url: str = "postgresql+psycopg2://bi_user:bi_password@localhost:5432/bi_analyst"

    # JWT
    secret_key: str = "change-me-in-production"
    algorithm: str = "HS256"
    access_token_expire_minutes: int = 60 * 24  # 24h

    # Upload limits
    max_upload_mb: int = 25
    allowed_extensions: str = ".csv,.xlsx,.xls"

    # LLM provider: "openai" | "gemini" | "none"
    llm_provider: str = "none"
    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-1.5-flash"

    # CORS
    cors_origins: str = "http://localhost:8501,http://127.0.0.1:8501"

    @property
    def upload_dir(self) -> Path:
        UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
        return UPLOAD_DIR

    @property
    def report_dir(self) -> Path:
        REPORT_DIR.mkdir(parents=True, exist_ok=True)
        return REPORT_DIR

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
