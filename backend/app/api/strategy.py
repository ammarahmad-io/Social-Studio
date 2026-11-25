"""Stage 3B FastAPI endpoint for Spec-Driven SEO Generation (`POST /api/strategy/generate`)."""

import time
import uuid
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Post, PostTarget
from app.db.session import get_db
from app.graphs.strategy import run_seo_strategy_for_placement
from app.specs.registry import PLATFORM_SPECS_REGISTRY

router = APIRouter(prefix="/api/strategy", tags=["SEO Strategy"])


class SEOGenerateRequest(BaseModel):
    post_id: uuid.UUID
    target_placements: List[str] = Field(..., min_length=1)
    user_instructions: Optional[str] = None


@router.post("/generate")
def generate_seo_packages(
    payload: SEOGenerateRequest, db: Session = Depends(get_db)
) -> Dict[str, Any]:
    """POST /api/strategy/generate — Run Strategist + Hybrid Critic Loop per placement and save PostTargets."""
    post = db.get(Post, payload.post_id)
    if post is None:
        raise HTTPException(status_code=404, detail="Post not found.")
    if not post.content_brief:
        raise HTTPException(
            status_code=400,
            detail="Post has no content_brief yet. Run Video or Image ingestion first.",
        )

    unknown = [k for k in payload.target_placements if k not in PLATFORM_SPECS_REGISTRY]
    if unknown:
        raise HTTPException(
            status_code=400, detail=f"Unknown target placement(s): {', '.join(unknown)}"
        )

    instructions = (
        payload.user_instructions.strip()
        if payload.user_instructions and payload.user_instructions.strip()
        else (post.master_caption or None)
    )
    if instructions and instructions != post.master_caption:
        post.master_caption = instructions

    t0 = time.perf_counter()
    results_by_spec: Dict[str, Any] = {}

    for spec_key in payload.target_placements:
        spec = PLATFORM_SPECS_REGISTRY[spec_key]
        try:
            state = run_seo_strategy_for_placement(
                post_id=str(post.id),
                spec_key=spec_key,
                content_brief=post.content_brief,
                research_context=post.research_context,
                user_instructions=instructions,
                language=post.language or "auto",
            )
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(
                status_code=500,
                detail=f"SEO generation failed for '{spec.label}': {exc}",
            ) from exc

        draft_metadata = state.get("draft_metadata") or {}
        editor_fields = state.get("editor_fields") or {"title": "", "caption": "", "hashtags": ""}
        seo_score = int(state.get("seo_score", 0))

        # Upsert PostTarget row in Neon for this (post_id, spec_key)
        target_row = db.execute(
            select(PostTarget).where(
                PostTarget.post_id == post.id, PostTarget.spec_key == spec_key
            )
        ).scalar_one_or_none()

        if target_row is None:
            target_row = PostTarget(
                post_id=post.id,
                spec_key=spec_key,
                custom_caption=editor_fields.get("caption", ""),
                generated_metadata=draft_metadata,
                seo_score=seo_score,
                publish_status="ready",
            )
            db.add(target_row)
        else:
            target_row.custom_caption = editor_fields.get("caption", "")
            target_row.generated_metadata = draft_metadata
            target_row.seo_score = seo_score
            target_row.publish_status = "ready"

        llm_tel = state.get("llm_telemetry") or {}
        results_by_spec[spec_key] = {
            "spec_key": spec_key,
            "label": spec.label,
            "seo_score": seo_score,
            "passed": bool(state.get("passed", False)),
            "revision_count": int(state.get("revision_count", 0)),
            "deterministic_violations": state.get("deterministic_violations") or [],
            "critic_strengths": state.get("critic_strengths") or [],
            "critic_feedback": state.get("critic_feedback") or [],
            "generated_metadata": draft_metadata,
            "editor_fields": editor_fields,
            "telemetry": {
                "llm_provider": llm_tel.get("llm_provider", "none"),
                "llm_model": llm_tel.get("llm_model", "none"),
                "fallback_triggered": bool(llm_tel.get("fallback_triggered", False)),
                "timings_ms": state.get("timings_ms") or {},
            },
        }

    post.status = "seo_ready"
    db.commit()

    return {
        "post_id": str(post.id),
        "targets": results_by_spec,
        "total_ms": int((time.perf_counter() - t0) * 1000),
    }
