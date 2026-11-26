from typing import Generator

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import settings


class Base(DeclarativeBase):
    """Base declarative class for SQLAlchemy ORM models."""


# Neon suspends idle compute; pre-ping detects dead connections and
# pool_recycle drops pooled connections before Neon's idle timeout kills them.
engine = create_engine(
    settings.DATABASE_URL,
    pool_pre_ping=True,
    pool_recycle=300,
    pool_size=5,
    max_overflow=10,
    echo=False,
)

SessionLocal = sessionmaker(
    bind=engine,
    autocommit=False,
    autoflush=False,
    expire_on_commit=False,
)


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency that yields a SQLAlchemy database session."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    """Create all tables (idempotent) and ensure new Stage 1 columns exist."""
    from sqlalchemy import text
    from app.db import models  # noqa: F401  (registers models on Base.metadata)

    Base.metadata.create_all(bind=engine)
    with engine.begin() as conn:
        conn.execute(
            text(
                "ALTER TABLE posts ADD COLUMN IF NOT EXISTS "
                "post_type VARCHAR(32) NOT NULL DEFAULT 'short_video'"
            )
        )
        conn.execute(
            text(
                "ALTER TABLE posts ADD COLUMN IF NOT EXISTS "
                "research_context JSONB"
            )
        )
        # Stage 6A: idempotent column migrations for social_accounts & post_targets
        conn.execute(
            text(
                "ALTER TABLE social_accounts ADD COLUMN IF NOT EXISTS "
                "account_name VARCHAR(255)"
            )
        )
        conn.execute(
            text(
                "ALTER TABLE social_accounts ADD COLUMN IF NOT EXISTS "
                "avatar_url TEXT"
            )
        )
        conn.execute(
            text(
                "ALTER TABLE social_accounts ADD COLUMN IF NOT EXISTS "
                "scopes JSONB"
            )
        )
        conn.execute(
            text(
                "ALTER TABLE social_accounts ADD COLUMN IF NOT EXISTS "
                "is_active BOOLEAN NOT NULL DEFAULT TRUE"
            )
        )
        conn.execute(
            text(
                "ALTER TABLE post_targets ADD COLUMN IF NOT EXISTS "
                "external_post_id VARCHAR(255)"
            )
        )
        conn.execute(
            text(
                "ALTER TABLE post_targets ADD COLUMN IF NOT EXISTS "
                "published_url TEXT"
            )
        )
        conn.execute(
            text(
                "ALTER TABLE post_targets ADD COLUMN IF NOT EXISTS "
                "error_message TEXT"
            )
        )
        conn.execute(
            text(
                "ALTER TABLE post_targets ADD COLUMN IF NOT EXISTS "
                "published_at TIMESTAMPTZ"
            )
        )
