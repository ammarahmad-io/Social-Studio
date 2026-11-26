"""Stage 3A FastAPI endpoint for SEO & Packaging Playbook Research (`POST /api/research/run`)."""

import uuid
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.config import settings
from app.db.models import Post
from app.db.session import get_db
from app.graphs.research.web_research import run_web_research
from app.services.playbook_cache import (
    build_playbook_cache_key,
    extract_query_list,
    get_cached_playbook,
    normalize_niche_bucket,
    upsert_cached_playbook,
)
from app.services.search_provider import get_active_search_config

router = APIRouter(prefix="/api/research", tags=["Research"])


class WebResearchRequest(BaseModel):
    post_id: uuid.UUID
    target_placements: List[str] = Field(default_factory=list)
    user_instructions: Optional[str] = None
    competitor_refs: List[str] = Field(default_factory=list)
    force_refresh: bool = False


@router.post("/run")
def execute_web_research(
    payload: WebResearchRequest, db: Session = Depends(get_db)
) -> Dict[str, Any]:
    """POST /api/research/run — Run Stage 3A SEO Playbook Research (with 7-day Neon cache)."""
    post = db.get(Post, payload.post_id)
    if post is None:
        raise HTTPException(status_code=404, detail="Post not found.")
    if not post.content_brief:
        raise HTTPException(
            status_code=400,
            detail="Post has no content_brief yet. Run Video or Image ingestion first.",
        )

    clean_refs = [u.strip() for u in payload.competitor_refs if u and u.strip()]
    if clean_refs:
        post.competitor_refs = clean_refs
        db.commit()

    search_cfg = get_active_search_config(db)

    niche_category = str(post.content_brief.get("niche_category") or "general")
    niche_bucket = normalize_niche_bucket(niche_category)
    post_type = post.post_type or "short_video"
    cache_key = build_playbook_cache_key(post_type, payload.target_placements, niche_category)
    can_use_cache = (
        (not payload.force_refresh)
        and (len(clean_refs) == 0)
        and (search_cfg.preferred_provider != "off")
    )

    if can_use_cache:
        cached = get_cached_playbook(db, cache_key)
        if cached is not None:
            playbook_data = dict(cached.playbook_data or {})
            post.research_context = playbook_data
            db.commit()

            sources = playbook_data.get("sources") or []
            planned_queries = extract_query_list(cached.planned_queries)
            return {
                "post_id": str(post.id),
                "research_context": playbook_data,
                "planned_queries": planned_queries,
                "telemetry": {
                    "cache_hit": True,
                    "cache_expires_at": cached.expires_at.isoformat(),
                    "niche_bucket": niche_bucket,
                    "search_provider_used": "cache",
                    "original_provider": cached.search_provider_used,
                    "fallback_triggered": False,
                    "fallback_reason": None,
                    "queries_run": 0,
                    "sources_found": len(sources),
                    "urls_fetched": 0,
                    "llm_provider": "cache",
                    "llm_model": "cached_playbook",
                    "timings_ms": {"total_ms": 0},
                },
            }

    try:
        state = run_web_research(
            post_id=str(post.id),
            content_brief=post.content_brief,
            search_cfg=search_cfg,
            target_placements=payload.target_placements,
            user_instructions=payload.user_instructions or post.master_caption or None,
            competitor_refs=clean_refs,
            language=post.language or "auto",
            post_type=post_type,
        )
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(
            status_code=500, detail=f"Web research failed: {exc}"
        ) from exc

    research_context = state.get("research_context") or {}
    search_provider_used = state.get("search_provider_used", "none")
    planned_queries_list = state.get("planned_queries") or []
    cache_expires_at: Optional[str] = None

    if search_provider_used not in ("off", "none") and len(clean_refs) == 0:
        planned_queries_payload = dict(state.get("planned_queries_obj") or {})
        planned_queries_payload["queries"] = planned_queries_list
        cached_row = upsert_cached_playbook(
            db,
            cache_key=cache_key,
            post_type=post_type,
            target_placements=payload.target_placements,
            niche_category=niche_category,
            planned_queries=planned_queries_payload,
            playbook_data=research_context,
            search_provider_used=search_provider_used,
            ttl_days=settings.PLAYBOOK_CACHE_TTL_DAYS,
        )
        cache_expires_at = cached_row.expires_at.isoformat()

    post.research_context = research_context
    db.commit()

    llm_tel = state.get("llm_telemetry") or {}
    fetched_refs = state.get("fetched_refs") or []
    sources = research_context.get("sources") or []

    return {
        "post_id": str(post.id),
        "research_context": research_context,
        "planned_queries": planned_queries_list,
        "telemetry": {
            "cache_hit": False,
            "cache_expires_at": cache_expires_at,
            "niche_bucket": niche_bucket,
            "search_provider_used": search_provider_used,
            "original_provider": search_provider_used,
            "fallback_triggered": bool(state.get("fallback_triggered", False)),
            "fallback_reason": state.get("fallback_reason"),
            "queries_run": len(planned_queries_list),
            "sources_found": len(sources) or len(state.get("raw_hits") or []),
            "urls_fetched": sum(1 for r in fetched_refs if r.get("ok")),
            "llm_provider": llm_tel.get("llm_provider", "none"),
            "llm_model": llm_tel.get("llm_model", "none"),
            "timings_ms": state.get("timings_ms", {}),
        },
    }
