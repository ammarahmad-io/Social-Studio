import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class SocialAccount(Base):
    """Connected social platform accounts (OAuth)."""

    __tablename__ = "social_accounts"
    __table_args__ = (
        UniqueConstraint("platform", "external_account_id", name="uq_platform_external_account"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    platform: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    account_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    account_handle: Mapped[str] = mapped_column(String(255), nullable=False)
    external_account_id: Mapped[str] = mapped_column(String(255), nullable=False)
    avatar_url: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    access_token_encrypted: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    refresh_token_encrypted: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    token_expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    scopes: Mapped[Optional[List[str]]] = mapped_column(JSONB, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    targets: Mapped[List["PostTarget"]] = relationship(back_populates="social_account")


class StorageSetting(Base):
    """Singleton row holding the user-selected media storage provider and encrypted R2 credentials."""

    __tablename__ = "storage_settings"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    preferred_provider: Mapped[str] = mapped_column(String(16), default="local", nullable=False)  # r2 | local
    auto_fallback_to_local: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    r2_account_id: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    r2_bucket_name: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    r2_access_key_encrypted: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    r2_secret_key_encrypted: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    r2_public_base_url: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class SearchSetting(Base):
    """Singleton row holding the user-selected web search provider and Fernet-encrypted Tavily key."""

    __tablename__ = "search_settings"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    preferred_provider: Mapped[str] = mapped_column(String(16), default="wigolo", nullable=False)  # wigolo | tavily | off
    auto_fallback: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    wigolo_base_url: Mapped[str] = mapped_column(String(255), default="http://127.0.0.1:3333", nullable=False)
    tavily_api_key_encrypted: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    tavily_key_hint: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class SEOPlaybookCache(Base):
    """7-day Neon cache for Stage 3A Platform SEO & Packaging Playbooks."""

    __tablename__ = "seo_playbook_cache"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    cache_key: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    post_type: Mapped[str] = mapped_column(String(32), nullable=False)
    target_placements: Mapped[List[str]] = mapped_column(JSONB, nullable=False)
    niche_category: Mapped[str] = mapped_column(String(128), nullable=False)
    planned_queries: Mapped[Dict[str, Any]] = mapped_column(JSONB, nullable=False)
    playbook_data: Mapped[Dict[str, Any]] = mapped_column(JSONB, nullable=False)
    search_provider_used: Mapped[str] = mapped_column(String(32), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class CompetitorChannel(Base):
    """A saved YouTube competitor channel. Stays until the creator removes it.

    Its stats and AI analysis are cached (`analyzed_at`) and refreshed after
    COMPETITOR_CACHE_HOURS, which also keeps stored YouTube API data fresh.
    """

    __tablename__ = "competitor_channels"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    platform: Mapped[str] = mapped_column(String(16), default="youtube", nullable=False)
    channel_id: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    handle: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    avatar_url: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    subscriber_count: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    video_count: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    uploads_playlist_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    stats: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSONB, nullable=True)
    top_videos: Mapped[Optional[List[Dict[str, Any]]]] = mapped_column(JSONB, nullable=True)
    insights: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSONB, nullable=True)
    analyzed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    analysis_error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class MediaAsset(Base):
    """Uploaded media (images/videos) stored on R2 or Local Host, with preflight metadata."""

    __tablename__ = "media_assets"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    object_key: Mapped[str] = mapped_column(String(512), unique=True, nullable=False, index=True)
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(100), nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    storage_provider: Mapped[str] = mapped_column(String(16), default="local", nullable=False)  # r2 | local
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    width: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    height: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    duration_sec: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    fps: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    upload_status: Mapped[str] = mapped_column(String(32), default="pending", index=True)  # pending | confirmed | failed
    preflight_report: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    post_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("posts.id", ondelete="SET NULL"), nullable=True, index=True
    )
    post: Mapped[Optional["Post"]] = relationship(back_populates="media_assets")


class Post(Base):
    """Core social post draft / scheduled post (also the LangGraph workflow anchor)."""

    __tablename__ = "posts"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    title: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    master_caption: Mapped[str] = mapped_column(Text, default="")
    post_type: Mapped[str] = mapped_column(String(32), default="short_video", nullable=False)  # long_video | short_video | image_carousel | pdf_doc
    status: Mapped[str] = mapped_column(String(32), default="draft", index=True)  # draft | scheduled | publishing | published | failed
    scheduled_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    # LangGraph & AI ingestion
    thread_id: Mapped[Optional[str]] = mapped_column(String(64), unique=True, index=True, nullable=True)
    language: Mapped[str] = mapped_column(String(32), default="english", nullable=False)  # english | hinglish | auto
    content_brief: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSONB, nullable=True)
    competitor_refs: Mapped[Optional[List[str]]] = mapped_column(JSONB, nullable=True)
    research_context: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSONB, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    # Assets survive post deletion (FK is SET NULL), so no delete/delete-orphan cascade here.
    media_assets: Mapped[List["MediaAsset"]] = relationship(
        back_populates="post",
        cascade="save-update, merge",
        order_by="MediaAsset.sort_order",
    )
    targets: Mapped[List["PostTarget"]] = relationship(back_populates="post", cascade="all, delete-orphan")


class PostTarget(Base):
    """Per-platform placement configuration, AI SEO output, and publish state for a post."""

    __tablename__ = "post_targets"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    post_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("posts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    social_account_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("social_accounts.id", ondelete="SET NULL"), nullable=True, index=True
    )
    spec_key: Mapped[str] = mapped_column(String(64), nullable=False)  # e.g., instagram_reels, tiktok_video
    custom_caption: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Structured SEO output from the LangGraph workflow
    generated_metadata: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSONB, nullable=True)
    seo_score: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    publish_status: Mapped[str] = mapped_column(String(32), default="pending", index=True)
    external_post_id: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    published_url: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    published_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    post: Mapped["Post"] = relationship(back_populates="targets")
    social_account: Mapped[Optional["SocialAccount"]] = relationship(back_populates="targets")
