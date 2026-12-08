from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "HireFlow API"
    app_env: str = "development"
    debug: bool = True
    database_url: str = "postgresql+psycopg://hireflow:hireflow@localhost:5432/hireflow"
    jwt_secret_key: str = "change-this-in-development-to-a-64-character-random-secret-value"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 30
    refresh_token_expire_days: int = 7
    cors_origins: str = "http://localhost:5173"
    resume_storage_backend: Literal["local", "s3"] = "local"
    resume_local_storage_path: Path = Path("./var/resumes")
    resume_max_upload_bytes: int = Field(default=10 * 1024 * 1024, gt=0)
    resume_s3_bucket: str | None = None
    resume_s3_region: str | None = None
    resume_s3_endpoint_url: str | None = None
    resume_s3_prefix: str = "private-resumes"
    redis_url: str = "redis://localhost:6379/0"
    resume_parser_provider: Literal["deterministic", "openai_compatible"] = "deterministic"
    resume_parser_base_url: str | None = None
    resume_parser_model: str | None = None
    resume_parser_api_key: str | None = None
    resume_parser_timeout_seconds: int = Field(default=45, gt=0, le=120)

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
