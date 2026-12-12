from functools import lru_cache
from pathlib import Path
from typing import Annotated

from cryptography.fernet import Fernet, InvalidToken
from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    app_environment: str = "development"
    contact_email: str = "khemraj73@gmail.com"
    database_url: str = "sqlite:///./trendora.sqlite3"
    ollama_base_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "qwen2.5:7b"
    jwt_secret: str = "development-only-change-before-production-please"
    jwt_expiry_minutes: Annotated[int, Field(ge=5, le=1440)] = 60
    token_encryption_key: str = ""
    google_client_id: str = ""
    google_client_secret: str = ""
    google_redirect_uri: str = "http://localhost:8000/api/v1/oauth/google/callback"
    meta_client_id: str = ""
    meta_client_secret: str = ""
    meta_redirect_uri: str = "http://localhost:8000/api/v1/oauth/meta/callback"
    meta_api_version: str = "v22.0"
    youtube_data_api_key: str = ""
    public_api_base_url: str = "http://localhost:8000"
    trend_refresh_interval_minutes: Annotated[int, Field(ge=15, le=1440)] = 360
    media_storage_path: Path = Path("./data")
    max_video_upload_bytes: Annotated[int, Field(ge=1_000_000, le=2_000_000_000)] = 250_000_000
    ffmpeg_binary: str = "ffmpeg"
    ffprobe_binary: str = "ffprobe"
    render_max_duration_seconds: Annotated[int, Field(ge=5, le=180)] = 60
    render_timeout_seconds: Annotated[int, Field(ge=10, le=3600)] = 300
    render_max_output_bytes: Annotated[int, Field(ge=1_000_000, le=2_000_000_000)] = 500_000_000
    render_max_concurrency: Annotated[int, Field(ge=1, le=4)] = 1
    render_threads: Annotated[int, Field(ge=1, le=8)] = 2
    publishing_poll_seconds: Annotated[int, Field(ge=5, le=3600)] = 30
    publishing_batch_size: Annotated[int, Field(ge=1, le=50)] = 5
    analytics_sync_interval_minutes: Annotated[int, Field(ge=15, le=10080)] = 1440
    smtp_host: str = ""
    smtp_port: Annotated[int, Field(ge=1, le=65535)] = 587
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_from: str = ""
    smtp_use_tls: bool = True
    auth_rate_limit_per_minute: Annotated[int, Field(ge=1, le=1000)] = 30
    piper_binary: str = "piper"
    piper_voice_model: str = ""
    tts_timeout_seconds: Annotated[int, Field(ge=10, le=900)] = 120
    whisper_binary: str = "whisper-cli"
    whisper_model: str = ""
    whisper_timeout_seconds: Annotated[int, Field(ge=10, le=1800)] = 300
    tts_device: str = "cpu"
    pexels_api_key: str = ""
    object_storage_bucket: str = ""
    frontend_dist: str = ""
    image_generation_max_bytes: Annotated[int, Field(ge=100_000, le=100_000_000)] = 10_000_000
    cors_origins: Annotated[list[str], NoDecode] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ]

    @field_validator("cors_origins", mode="before")
    @classmethod
    def parse_cors_origins(cls, value: str | list[str]) -> list[str]:
        if isinstance(value, str):
            return [origin.strip() for origin in value.split(",") if origin.strip()]
        return value

    @model_validator(mode="after")
    def validate_production_secrets(self) -> "Settings":
        if self.app_environment.lower() == "production":
            if self.jwt_secret.startswith("development-only"):
                raise ValueError("JWT_SECRET must be configured for production")
            if len(self.jwt_secret) < 32:
                raise ValueError("JWT_SECRET must contain at least 32 characters")
            if not self.token_encryption_key:
                raise ValueError("TOKEN_ENCRYPTION_KEY must be configured for production")
            try:
                Fernet(self.token_encryption_key.encode("ascii"))
            except (ValueError, UnicodeEncodeError, InvalidToken) as exc:
                raise ValueError("TOKEN_ENCRYPTION_KEY must be a valid Fernet key") from exc
        return self

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
