"""Stage 3A FastAPI endpoint for Web Research (`POST /api/research/run`)."""

import uuid
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db.models import Post
from app.db.session import get_db
from app.graphs.research.web_research import run_web_research
from app.services.search_provider import get_active_search_config

router = APIRouter(prefix="/api/research", tags=["Research"])


class WebResearchRequest(BaseModel):
    post_id: uuid.UUID
    target_placements: List[str] = Field(default_factory=list)
    user_instructions: Optional[str] = None
    competitor_refs: List[str] = Field(default_factory=list)


@router.post("/run")
def execute_web_research(
    payload: WebResearchRequest, db: Session = Depends(get_db)
) -> Dict[str, Any]:
    """POST /api/research/run — Run Stage 3A Web Research on an ingested Post and save research_context."""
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

    try:
        state = run_web_research(
            post_id=str(post.id),
            content_brief=post.content_brief,
            search_cfg=search_cfg,
            target_placements=payload.target_placements,
            user_instructions=payload.user_instructions or post.master_caption or None,
            competitor_refs=clean_refs or (post.competitor_refs or []),
            language=post.language or "auto",
        )
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(
            status_code=500, detail=f"Web research failed: {exc}"
        ) from exc

    research_context = state.get("research_context") or {}
    post.research_context = research_context
    db.commit()

    llm_tel = state.get("llm_telemetry") or {}
    fetched_refs = state.get("fetched_refs") or []
    sources = research_context.get("sources") or []

    return {
        "post_id": str(post.id),
        "research_context": research_context,
        "planned_queries": state.get("planned_queries") or [],
        "telemetry": {
            "search_provider_used": state.get("search_provider_used", "none"),
            "fallback_triggered": bool(state.get("fallback_triggered", False)),
            "fallback_reason": state.get("fallback_reason"),
            "queries_run": len(state.get("planned_queries") or []),
            "sources_found": len(sources) or len(state.get("raw_hits") or []),
            "urls_fetched": sum(1 for r in fetched_refs if r.get("ok")),
            "llm_provider": llm_tel.get("llm_provider", "none"),
            "llm_model": llm_tel.get("llm_model", "none"),
            "timings_ms": state.get("timings_ms", {}),
        },
    }
