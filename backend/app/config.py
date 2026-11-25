from functools import lru_cache
from pathlib import Path
from typing import List, Literal, Optional

from cryptography.fernet import Fernet
from pydantic import ValidationError, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# backend/ directory (so .env and relative upload dirs resolve regardless of CWD)
BACKEND_DIR = Path(__file__).resolve().parents[1]

FERNET_GENERATE_CMD = (
    'uv run python -c "from cryptography.fernet import Fernet; '
    'print(Fernet.generate_key().decode())"'
)


class Settings(BaseSettings):
    """Pydantic Settings (.env loader)."""

    APP_NAME: str = "Social Studio API"
    APP_ENV: str = "development"
    DEBUG: bool = False
    CORS_ORIGINS: List[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]

    # Neon PostgreSQL (postgresql+psycopg://...?sslmode=require)
    DATABASE_URL: str = "postgresql+psycopg://postgres:postgres@localhost:5432/social_studio"

    # Fernet key used to encrypt user-supplied R2 credentials at rest
    ENCRYPTION_KEY: Optional[str] = None

    # Storage
    DEFAULT_STORAGE_MODE: Literal["local", "r2"] = "local"
    LOCAL_UPLOAD_DIR: str = "./tmp_uploads"
    BACKEND_PUBLIC_URL: str = "http://127.0.0.1:8000"

    # Optional env-level R2 credentials (seed the storage_settings row on first run)
    R2_ACCOUNT_ID: str | None = None
    R2_ACCESS_KEY_ID: str | None = None
    R2_SECRET_ACCESS_KEY: str | None = None
    R2_BUCKET_NAME: str | None = None
    R2_PUBLIC_BASE_URL: str | None = None

    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @field_validator("DATABASE_URL")
    @classmethod
    def _normalize_database_url(cls, value: str) -> str:
        """Neon dashboards hand out postgresql:// URIs; force the psycopg (v3) driver."""
        value = value.strip()
        for prefix in ("postgres://", "postgresql://"):
            if value.startswith(prefix):
                return "postgresql+psycopg://" + value[len(prefix):]
        return value

    @field_validator("BACKEND_PUBLIC_URL")
    @classmethod
    def _strip_trailing_slash(cls, value: str) -> str:
        return value.rstrip("/")

    @field_validator(
        "ENCRYPTION_KEY",
        "R2_ACCOUNT_ID",
        "R2_ACCESS_KEY_ID",
        "R2_SECRET_ACCESS_KEY",
        "R2_BUCKET_NAME",
        "R2_PUBLIC_BASE_URL",
        mode="before",
    )
    @classmethod
    def _blank_to_none(cls, value: Optional[str]) -> Optional[str]:
        if isinstance(value, str) and not value.strip():
            return None
        return value.strip() if isinstance(value, str) else value

    @model_validator(mode="after")
    def _require_encryption_key(self) -> "Settings":
        if not self.ENCRYPTION_KEY:
            raise ValueError(
                "ENCRYPTION_KEY is missing. Generate one with:\n"
                f"    {FERNET_GENERATE_CMD}\n"
                "and add it to backend/.env as ENCRYPTION_KEY=<generated key>"
            )
        try:
            Fernet(self.ENCRYPTION_KEY.encode())
        except Exception as exc:  # noqa: BLE001
            raise ValueError(
                "ENCRYPTION_KEY is not a valid Fernet key (must be 32 url-safe base64 bytes). "
                f"Generate a new one with:\n    {FERNET_GENERATE_CMD}"
            ) from exc
        return self


@lru_cache
def get_settings() -> Settings:
    try:
        return Settings()
    except ValidationError as exc:
        messages = "\n".join(f"- {err['msg']}" for err in exc.errors())
        raise RuntimeError(f"Invalid backend configuration:\n{messages}") from None


settings = get_settings()
