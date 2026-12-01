"""Saved competitor channels (`/api/competitors`). They stay until the creator removes them."""

import uuid
from typing import Any, Dict, List

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.db.models import CompetitorChannel
from app.db.session import get_db
from app.services import youtube_data as yt
from app.services.competitor_insights import refresh_channel

router = APIRouter(prefix="/api/competitors", tags=["Competitors"])


class CompetitorAdd(BaseModel):
    channel: str  # @handle or channel URL


class CompetitorUpdate(BaseModel):
    enabled: bool


def _serialize(c: CompetitorChannel) -> Dict[str, Any]:
    return {
        "id": str(c.id),
        "platform": c.platform,
        "channel_id": c.channel_id,
        "handle": c.handle,
        "title": c.title,
        "avatar_url": c.avatar_url,
        "channel_url": f"https://www.youtube.com/{c.handle}" if c.handle else f"https://www.youtube.com/channel/{c.channel_id}",
        "subscriber_count": c.subscriber_count,
        "video_count": c.video_count,
        "enabled": bool(c.enabled),
        "stats": c.stats,
        "top_videos": list(c.top_videos or [])[:8],
        "insights": c.insights,
        "analyzed_at": c.analyzed_at.isoformat() if c.analyzed_at else None,
        "analysis_error": c.analysis_error,
        "created_at": c.created_at.isoformat() if c.created_at else None,
    }


def _all(db: Session) -> List[CompetitorChannel]:
    return list(db.scalars(select(CompetitorChannel).order_by(CompetitorChannel.created_at)))


def _get_or_404(db: Session, competitor_id: uuid.UUID) -> CompetitorChannel:
    row = db.get(CompetitorChannel, competitor_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Competitor not found.")
    return row


@router.get("")
def list_competitors(db: Session = Depends(get_db)) -> Dict[str, Any]:
    return {
        "competitors": [_serialize(c) for c in _all(db)],
        "has_api_key": bool(settings.YOUTUBE_API_KEY),
        "max_saved": settings.COMPETITOR_MAX_SAVED,
        "max_per_run": settings.COMPETITOR_MAX_PER_RUN,
        "cache_hours": settings.COMPETITOR_CACHE_HOURS,
    }


@router.post("")
def add_competitor(payload: CompetitorAdd, db: Session = Depends(get_db)) -> Dict[str, Any]:
    """Look the channel up on YouTube, save it, and analyse it right away."""
    if len(_all(db)) >= settings.COMPETITOR_MAX_SAVED:
        raise HTTPException(
            status_code=400,
            detail=f"You can save up to {settings.COMPETITOR_MAX_SAVED} competitors. Remove one first.",
        )
    try:
        ref = yt.parse_channel_input(payload.channel)
        info = yt.fetch_channel(ref, settings.YOUTUBE_API_KEY)
    except yt.YouTubeDataError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    existing = db.scalars(
        select(CompetitorChannel).where(CompetitorChannel.channel_id == info["channel_id"])
    ).first()
    if existing is not None:
        raise HTTPException(status_code=409, detail=f"{existing.title} is already saved.")

    row = CompetitorChannel(
        platform="youtube",
        channel_id=info["channel_id"],
        handle=info.get("handle"),
        title=info["title"],
        avatar_url=info.get("avatar_url"),
        subscriber_count=info.get("subscriber_count"),
        video_count=info.get("video_count"),
        uploads_playlist_id=info.get("uploads_playlist_id"),
        enabled=True,
    )
    db.add(row)
    db.commit()

    refresh_channel(row, settings.YOUTUBE_API_KEY)
    db.commit()
    db.refresh(row)
    return _serialize(row)


@router.patch("/{competitor_id}")
def update_competitor(
    competitor_id: uuid.UUID, payload: CompetitorUpdate, db: Session = Depends(get_db)
) -> Dict[str, Any]:
    row = _get_or_404(db, competitor_id)
    row.enabled = payload.enabled
    db.commit()
    db.refresh(row)
    return _serialize(row)


@router.post("/{competitor_id}/refresh")
def refresh_competitor(competitor_id: uuid.UUID, db: Session = Depends(get_db)) -> Dict[str, Any]:
    row = _get_or_404(db, competitor_id)
    refresh_channel(row, settings.YOUTUBE_API_KEY)
    db.commit()
    db.refresh(row)
    if row.analysis_error and not row.insights:
        raise HTTPException(status_code=502, detail=row.analysis_error)
    return _serialize(row)


@router.delete("/{competitor_id}")
def delete_competitor(competitor_id: uuid.UUID, db: Session = Depends(get_db)) -> Dict[str, Any]:
    row = _get_or_404(db, competitor_id)
    db.delete(row)
    db.commit()
    return {"ok": True, "id": str(competitor_id)}
