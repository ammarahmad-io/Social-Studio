"""Stage 2 FastAPI endpoint for Video Ingestion (`POST /api/ingest/video`)."""

import math
import uuid
from typing import Any, Dict, List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db.models import MediaAsset, Post
from app.db.session import get_db
from app.graphs.ingestion.image_carousel import run_image_ingestion
from app.graphs.ingestion.video import run_video_ingestion
from app.services.storage import (
    StorageUnavailableError,
    get_active_storage_config,
    get_readable_source,
)
from app.services.transcriber import TranscriberError

router = APIRouter(prefix="/api/ingest", tags=["Ingestion"])


class VideoIngestRequest(BaseModel):
    asset_id: uuid.UUID
    post_id: Optional[uuid.UUID] = None
    language: Literal["english", "hinglish", "auto"] = "english"
    user_instructions: Optional[str] = None


class ImageIngestRequest(BaseModel):
    asset_ids: List[uuid.UUID] = Field(..., min_length=1)
    post_id: Optional[uuid.UUID] = None
    language: Literal["english", "hinglish", "auto"] = "auto"
    user_instructions: Optional[str] = None


def _compute_aspect_ratio(width: Optional[int], height: Optional[int]) -> Optional[str]:
    if not width or not height:
        return None
    divisor = math.gcd(width, height)
    w_ratio, h_ratio = width // divisor, height // divisor
    if w_ratio > 25 or h_ratio > 25:
        ratio = width / height
        if abs(ratio - 9 / 16) < 0.05:
            return "9:16"
        if abs(ratio - 16 / 9) < 0.05:
            return "16:9"
        if abs(ratio - 4 / 5) < 0.05:
            return "4:5"
        if abs(ratio - 1.0) < 0.05:
            return "1:1"
    return f"{w_ratio}:{h_ratio}"


def _infer_video_post_type(asset: MediaAsset) -> str:
    if isinstance(asset.preflight_report, dict):
        meta = asset.preflight_report.get("metadata")
        if isinstance(meta, dict) and meta.get("inferred_post_type") in ("short_video", "long_video"):
            return str(meta["inferred_post_type"])
    duration = asset.duration_sec or 0.0
    width = asset.width or 0
    height = asset.height or 0
    if duration <= 180.0 and (height >= width or duration <= 90.0):
        return "short_video"
    return "long_video"


@router.post("/video")
def ingest_video(
    payload: VideoIngestRequest, db: Session = Depends(get_db)
) -> Dict[str, Any]:
    """Run Stage 2 Video Ingestion on a confirmed video MediaAsset and save ContentBrief to Neon."""
    asset = db.get(MediaAsset, payload.asset_id)
    if asset is None:
        raise HTTPException(status_code=404, detail="Media asset not found.")
    if asset.upload_status != "confirmed":
        raise HTTPException(
            status_code=400,
            detail=f"Media asset upload_status is '{asset.upload_status}' (must be 'confirmed' before ingestion).",
        )
    if not asset.mime_type.startswith("video/"):
        raise HTTPException(
            status_code=400,
            detail=f"Media asset mime_type '{asset.mime_type}' is not a video/* file.",
        )

    inferred_post_type = _infer_video_post_type(asset)

    # Resolve or auto-create Post row so testing works immediately after upload
    post: Optional[Post] = None
    target_post_id = payload.post_id or asset.post_id
    if target_post_id is not None:
        post = db.get(Post, target_post_id)
        if post is None:
            raise HTTPException(status_code=404, detail="Post not found.")
        post.language = payload.language
        post.status = "ingesting"
    else:
        post = Post(
            title=asset.original_filename,
            master_caption="",
            post_type=inferred_post_type,
            status="ingesting",
            language=payload.language,
        )
        db.add(post)
        db.flush()

    if asset.post_id != post.id:
        asset.post_id = post.id
    db.commit()
    db.refresh(post)

    storage_cfg = get_active_storage_config(db)
    try:
        media_source = get_readable_source(asset, storage_cfg)
    except (StorageUnavailableError, ValueError) as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    aspect_ratio = _compute_aspect_ratio(asset.width, asset.height)

    try:
        result_state = run_video_ingestion(
            post_id=str(post.id),
            asset_id=str(asset.id),
            media_source=media_source,
            language=payload.language,
            duration_sec=asset.duration_sec,
            aspect_ratio=aspect_ratio,
            post_type=post.post_type or inferred_post_type,
        )
    except TranscriberError as exc:
        post.status = "failed"
        db.commit()
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        post.status = "failed"
        db.commit()
        raise HTTPException(
            status_code=500, detail=f"Video ingestion failed: {exc}"
        ) from exc

    verdict = result_state.get("verdict", "bad_transcript")
    content_brief = result_state.get("content_brief")

    if verdict == "good" and content_brief is not None:
        post.content_brief = content_brief
        post.status = "ingested"
    elif verdict == "no_speech":
        post.status = "needs_user_note"
    else:
        post.status = "failed"

    db.commit()

    llm_tel = result_state.get("llm_telemetry") or {}
    return {
        "post_id": str(post.id),
        "asset_id": str(asset.id),
        "verdict": verdict,
        "verdict_reason": result_state.get("verdict_reason", ""),
        "user_action_required": result_state.get("user_action_required"),
        "content_brief": content_brief,
        "telemetry": {
            "asr_model_used": result_state.get("asr_model_used", "none"),
            "retry_count": result_state.get("retry_count", 0),
            "audio_size_bytes": result_state.get("audio_size_bytes", 0),
            "chunk_count": result_state.get("chunk_count", 0),
            "llm_provider": llm_tel.get("llm_provider", "none"),
            "llm_model": llm_tel.get("llm_model", "none"),
            "fallback_triggered": llm_tel.get("fallback_triggered", False),
            "fallback_reason": llm_tel.get("fallback_reason"),
            "timings_ms": result_state.get("timings_ms", {}),
        },
    }


@router.post("/images")
def ingest_images(
    payload: ImageIngestRequest, db: Session = Depends(get_db)
) -> Dict[str, Any]:
    """Run Stage 2A Image/Carousel Ingestion on 1+ confirmed image MediaAssets."""
    ordered_assets: List[MediaAsset] = []
    for asset_id in payload.asset_ids:
        asset = db.get(MediaAsset, asset_id)
        if asset is None:
            raise HTTPException(status_code=404, detail=f"Media asset '{asset_id}' not found.")
        if asset.upload_status != "confirmed":
            raise HTTPException(
                status_code=400,
                detail=f"Media asset '{asset.original_filename}' has upload_status='{asset.upload_status}' (must be 'confirmed').",
            )
        if not asset.mime_type.startswith("image/"):
            raise HTTPException(
                status_code=400,
                detail=f"Media asset '{asset.original_filename}' has mime_type='{asset.mime_type}' (must be image/*).",
            )
        ordered_assets.append(asset)

    # Resolve or auto-create Post row
    post: Optional[Post] = None
    target_post_id = payload.post_id or next((a.post_id for a in ordered_assets if a.post_id), None)
    if target_post_id is not None:
        post = db.get(Post, target_post_id)
        if post is None:
            raise HTTPException(status_code=404, detail="Post not found.")
        post.language = payload.language
        post.post_type = "image_carousel"
        post.status = "ingesting"
        if payload.user_instructions is not None:
            post.master_caption = payload.user_instructions
    else:
        post = Post(
            title=ordered_assets[0].original_filename,
            master_caption=payload.user_instructions or "",
            post_type="image_carousel",
            status="ingesting",
            language=payload.language,
        )
        db.add(post)
        db.flush()

    # Preserve exact slide order & link every asset to post.id
    for idx, asset in enumerate(ordered_assets):
        asset.sort_order = idx
        asset.post_id = post.id
    db.commit()
    db.refresh(post)

    storage_cfg = get_active_storage_config(db)
    media_sources: List[Dict[str, Any]] = []
    try:
        for idx, asset in enumerate(ordered_assets):
            media_sources.append(
                {
                    "asset_id": str(asset.id),
                    "source": get_readable_source(asset, storage_cfg),
                    "filename": asset.original_filename,
                    "sort_order": idx,
                }
            )
    except (StorageUnavailableError, ValueError) as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    try:
        result_state = run_image_ingestion(
            post_id=str(post.id),
            asset_ids=[str(a.id) for a in ordered_assets],
            media_sources=media_sources,
            language=payload.language,
            user_instructions=payload.user_instructions,
            post_type="image_carousel",
        )
    except Exception as exc:  # noqa: BLE001
        post.status = "failed"
        db.commit()
        raise HTTPException(
            status_code=500, detail=f"Image ingestion failed: {exc}"
        ) from exc

    verdict = result_state.get("verdict", "unreadable")
    content_brief = result_state.get("content_brief")

    if verdict == "good" and content_brief is not None:
        post.content_brief = content_brief
        post.status = "ingested"
    else:
        post.status = "needs_user_note"
    db.commit()

    llm_tel = result_state.get("llm_telemetry") or {}
    return {
        "post_id": str(post.id),
        "asset_ids": [str(a.id) for a in ordered_assets],
        "verdict": verdict,
        "verdict_reason": result_state.get("verdict_reason", ""),
        "content_brief": content_brief,
        "telemetry": {
            "image_count": len(ordered_assets),
            "batch_count": result_state.get("batch_count", 0),
            "total_compressed_bytes": result_state.get("total_compressed_bytes", 0),
            "llm_provider": llm_tel.get("llm_provider", "none"),
            "llm_model": llm_tel.get("llm_model", "none"),
            "fallback_triggered": llm_tel.get("fallback_triggered", False),
            "fallback_reason": llm_tel.get("fallback_reason"),
            "timings_ms": result_state.get("timings_ms", {}),
        },
    }
