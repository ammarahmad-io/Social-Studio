import os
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
    APP_PASSWORD: str | None = None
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

    # Stage 2: Agnes AI (Primary Structured LLM) & Groq (Whisper ASR + Text/Vision Fallback)
    AGNES_API_KEY: str | None = None
    AGNES_BASE_URL: str = "https://apihub.agnes-ai.com/v1"
    AGNES_MODEL: str = "agnes-3.0-flash"
    AGNES_VISION_MODEL: str = "agnes-3.0-flash"
    AGNES_RPM_LIMIT: int = 15

    GROQ_API_KEY: str | None = None
    GROQ_FALLBACK_TEXT_MODEL: str = "openai/gpt-oss-120b"
    GROQ_FALLBACK_VISION_MODEL: str = "qwen/qwen3.8-27b"
    GROQ_WHISPER_PRIMARY_MODEL: str = "whisper-large-v3-turbo"
    GROQ_WHISPER_ACCURATE_MODEL: str = "whisper-large-v3"
    GROQ_WHISPER_RPM_LIMIT: int = 15

    # Stage 2A: Vision image prep & carousel batching
    VISION_MAX_IMAGES_PER_BATCH: int = 3
    VISION_MAX_IMAGE_DIM: int = 1280
    VISION_JPEG_QUALITY: int = 82

    # Stage 3A: Web Research Layer (Wigolo Local + Tavily Cloud)
    DEFAULT_SEARCH_PROVIDER: Literal["wigolo", "tavily", "off"] = "wigolo"
    WIGOLO_BASE_URL: str = "http://127.0.0.1:3333"
    WIGOLO_TIMEOUT_SEC: float = 20.0
    TAVILY_API_KEY: str | None = None
    RESEARCH_MAX_QUERIES: int = 3
    RESEARCH_MAX_RESULTS_PER_QUERY: int = 5
    RESEARCH_MAX_REFERENCE_URLS: int = 3
    PLAYBOOK_CACHE_TTL_DAYS: int = 7
    # SEO writer: automatic rewrites when a draft scores below the pass mark (stops at the first pass)
    SEO_MAX_REVISIONS: int = 6

    # Stage 4: LangGraph Checkpointer Security & Observability
    LANGGRAPH_STRICT_MSGPACK: bool = True

    # Optional LangSmith observability
    LANGSMITH_TRACING: bool = False
    LANGSMITH_API_KEY: str | None = None
    LANGSMITH_PROJECT: str = "social-studio"

    # Stage 6A: YouTube OAuth 2.0 & Resumable Publishing
    GOOGLE_CLIENT_ID: str | None = None
    GOOGLE_CLIENT_SECRET: str | None = None
    YOUTUBE_REDIRECT_URI: str = "http://localhost:8000/api/oauth/youtube/callback"
    FRONTEND_URL: str = "http://localhost:5173"
    YOUTUBE_DEFAULT_CATEGORY_ID: str = "22"

    # Saved competitor channels (YouTube Data API v3, read-only API key)
    YOUTUBE_API_KEY: str | None = None
    COMPETITOR_MAX_SAVED: int = 5
    COMPETITOR_MAX_PER_RUN: int = 3
    COMPETITOR_CACHE_HOURS: int = 24
    COMPETITOR_VIDEOS_SAMPLED: int = 50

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

    @field_validator("BACKEND_PUBLIC_URL", "AGNES_BASE_URL", "WIGOLO_BASE_URL", "FRONTEND_URL")
    @classmethod
    def _strip_trailing_slash(cls, value: str) -> str:
        return value.rstrip("/")

    @field_validator(
        "ENCRYPTION_KEY",
        "APP_PASSWORD",
        "R2_ACCOUNT_ID",
        "R2_ACCESS_KEY_ID",
        "R2_SECRET_ACCESS_KEY",
        "R2_BUCKET_NAME",
        "R2_PUBLIC_BASE_URL",
        "AGNES_API_KEY",
        "GROQ_API_KEY",
        "TAVILY_API_KEY",
        "LANGSMITH_API_KEY",
        "GOOGLE_CLIENT_ID",
        "GOOGLE_CLIENT_SECRET",
        "YOUTUBE_API_KEY",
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

# Export LangGraph strict msgpack security flag & LangSmith tracing variables
# into os.environ at startup BEFORE any LangGraph graph is compiled.
if settings.LANGGRAPH_STRICT_MSGPACK:
    os.environ["LANGGRAPH_STRICT_MSGPACK"] = "true"

if settings.LANGSMITH_TRACING and settings.LANGSMITH_API_KEY:
    os.environ["LANGSMITH_TRACING"] = "true"
    os.environ["LANGSMITH_API_KEY"] = settings.LANGSMITH_API_KEY
    os.environ["LANGSMITH_PROJECT"] = settings.LANGSMITH_PROJECT

