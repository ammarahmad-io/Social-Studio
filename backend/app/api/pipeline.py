"""Stage 4 FastAPI endpoints: Unified Pipeline Launch, Live SSE Stream, State Recovery, & HITL Resume."""

import asyncio
import json
import logging
import threading
import uuid
from typing import Any, AsyncGenerator, Dict, List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse
from langgraph.types import Command
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session, defer, selectinload

from app.db.models import MediaAsset, Post, PostTarget
from app.db.session import get_db
from app.graphs.checkpointer import checkpointer_manager
from app.graphs.state import MasterPipelineState
from app.services.preflight import split_placements_by_media_fit
from app.services.storage import delete_stored_object, get_active_storage_config
from app.specs.outputs import CATEGORY_PASS_PERCENT, normalize_to_editor_fields
from app.specs.registry import PLATFORM_SPECS_REGISTRY

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/pipeline", tags=["Pipeline"])

# Short-lived launch cache for POST /start -> GET /stream handoff.
# Even if FastAPI restarts between /start and /stream, state is reconstructed from Neon.
_PENDING_RUNS: Dict[str, MasterPipelineState] = {}
_RUNNING: set[str] = set()  # posts whose pipeline is running in this server right now


class PipelineStartRequest(BaseModel):
    asset_ids: List[uuid.UUID] = Field(..., min_length=1)
    post_id: Optional[uuid.UUID] = None
    post_type: Literal["short_video", "long_video", "image_carousel"] = "short_video"
    target_placements: List[str] = Field(..., min_length=1)
    language: Literal["auto", "english", "hinglish"] = "auto"
    user_instructions: Optional[str] = None
    competitor_refs: List[str] = Field(default_factory=list)
    # Saved competitor channels to learn from (None = all enabled, [] = none).
    competitor_channel_ids: Optional[List[str]] = None
    force_refresh_playbook: bool = False
    skip_ingestion: bool = False


class PipelineResumeRequest(BaseModel):
    action: Literal["approve", "regenerate"]
    edited_targets: Optional[Dict[str, Dict[str, Any]]] = None
    feedback: Optional[str] = None
    # Placements to leave out of this post when approving (they won't be published).
    skipped_targets: List[str] = Field(default_factory=list)


def _sse_frame(event_name: str, data: Dict[str, Any]) -> str:
    payload = json.dumps(data, ensure_ascii=False, default=str)
    return f"event: {event_name}\ndata: {payload}\n\n"


def _extract_interrupt_info(snapshot: Any) -> tuple[bool, Optional[Dict[str, Any]]]:
    """Inspect a LangGraph StateSnapshot to determine if paused at an interrupt()."""
    if snapshot is None:
        return False, None

    next_nodes = tuple(getattr(snapshot, "next", ()) or ())
    tasks = getattr(snapshot, "tasks", ()) or ()
    for task in tasks:
        interrupts = getattr(task, "interrupts", ()) or ()
        if interrupts:
            val = getattr(interrupts[0], "value", interrupts[0])
            payload = val if isinstance(val, dict) else {"value": val}
            return True, payload

    if "human_approval" in next_nodes:
        values = getattr(snapshot, "values", None) or {}
        fallback_payload = {
            "post_id": values.get("post_id"),
            "thread_id": values.get("thread_id"),
            "post_type": values.get("post_type"),
            "regeneration_count": int(values.get("regeneration_count", 0)),
            "targets": values.get("generated_targets") or {},
            "content_brief": values.get("content_brief"),
            "research_context": values.get("research_context"),
        }
        return True, fallback_payload

    return False, None


def _serialize_targets_for_post(
    post: Post,
    snapshot_targets: Optional[Dict[str, Dict[str, Any]]] = None,
) -> Dict[str, Dict[str, Any]]:
    """Combine durable Neon PostTarget rows with rich LangGraph target state (scores/critic)."""
    snap_map = snapshot_targets if isinstance(snapshot_targets, dict) else {}
    out: Dict[str, Dict[str, Any]] = {}

    for row in post.targets or []:
        spec = PLATFORM_SPECS_REGISTRY.get(row.spec_key)
        meta = dict(row.generated_metadata or {})
        snap_item = dict(snap_map.get(row.spec_key) or {})
        editor_fields = normalize_to_editor_fields(
            row.spec_key, meta, content_brief=post.content_brief
        )
        if row.custom_caption and not editor_fields.get("caption"):
            editor_fields["caption"] = row.custom_caption
        elif row.custom_caption and row.publish_status == "approved":
            editor_fields["caption"] = row.custom_caption

        out[row.spec_key] = {
            "spec_key": row.spec_key,
            "label": spec.label if spec else snap_item.get("label", row.spec_key),
            "seo_score": int(row.seo_score) if row.seo_score is not None else int(snap_item.get("seo_score", 0)),
            "score_breakdown": snap_item.get("score_breakdown"),
            "follows_creator_direction": snap_item.get("follows_creator_direction"),
            "passed": bool(snap_item.get("passed", (row.seo_score or 0) >= CATEGORY_PASS_PERCENT)),
            "revision_count": int(snap_item.get("revision_count", 0)),
            "publish_status": row.publish_status,
            "external_post_id": row.external_post_id,
            "published_url": row.published_url,
            "error_message": row.error_message,
            "published_at": row.published_at.isoformat() if row.published_at else None,
            "deterministic_violations": list(snap_item.get("deterministic_violations") or []),
            "critic_strengths": list(snap_item.get("critic_strengths") or []),
            "critic_feedback": list(snap_item.get("critic_feedback") or []),
            "generated_metadata": meta,
            "editor_fields": editor_fields,
            "telemetry": dict(snap_item.get("telemetry") or {}),
        }

    # Include any snapshot-only targets not yet mirrored
    for spec_key, snap_item in snap_map.items():
        if spec_key not in out and isinstance(snap_item, dict):
            out[spec_key] = dict(snap_item)

    return out


def _get_parent_graph_or_503() -> Any:
    try:
        return checkpointer_manager.get_parent_graph()
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


# --------------------------------------------------------------------------- #
# 1. GET /api/pipeline/posts — Recent Jobs List (for reload/session recovery)
# --------------------------------------------------------------------------- #
@router.get("/posts")
def list_recent_pipeline_posts(db: Session = Depends(get_db)) -> Dict[str, Any]:
    """Return the latest 15 Post rows ordered by updated_at DESC."""
    # selectinload: 2 round-trips instead of 1 + N lazy loads (each ~250ms to Neon).
    # defer: skip heavy JSONB (transcripts, playbooks) the list never shows; content_brief
    # still lazy-loads for the rare post that has no title anywhere.
    rows = (
        db.execute(
            select(Post)
            .options(
                selectinload(Post.targets),
                defer(Post.content_brief),
                defer(Post.research_context),
                defer(Post.master_caption),
                defer(Post.competitor_refs),
            )
            .order_by(Post.updated_at.desc())
            .limit(15)
        )
        .scalars()
        .all()
    )
    items: List[Dict[str, Any]] = []
    for post in rows:
        preview_title = ""
        for t in post.targets or []:
            meta = t.generated_metadata or {}
            if isinstance(meta, dict) and meta.get("title"):
                preview_title = str(meta["title"])
                break
        if not preview_title:
            preview_title = post.title or ""
        if not preview_title and isinstance(post.content_brief, dict):
            thesis = str(post.content_brief.get("core_thesis") or "").strip()
            preview_title = thesis[:90] + ("…" if len(thesis) > 90 else "")
        if not preview_title:
            preview_title = f"{post.post_type} ({str(post.id)[:8]})"

        items.append(
            {
                "id": str(post.id),
                "thread_id": post.thread_id,
                "post_type": post.post_type,
                "status": post.status,
                "language": post.language,
                "created_at": post.created_at.isoformat() if post.created_at else None,
                "updated_at": post.updated_at.isoformat() if post.updated_at else None,
                "target_count": len(post.targets or []),
                "preview_title": preview_title,
            }
        )
    return {"posts": items}


# --------------------------------------------------------------------------- #
# 2. POST /api/pipeline/start — Validate, Create/Reuse Post & Assign thread_id
# --------------------------------------------------------------------------- #
@router.post("/start")
def start_pipeline(
    payload: PipelineStartRequest, db: Session = Depends(get_db)
) -> Dict[str, Any]:
    """Create/reuse a Post, assign a durable LangGraph thread_id, and queue the run."""
    unknown = [k for k in payload.target_placements if k not in PLATFORM_SPECS_REGISTRY]
    if unknown:
        raise HTTPException(
            status_code=400, detail=f"Unknown target placement(s): {', '.join(unknown)}"
        )

    incompatible = [
        k
        for k in payload.target_placements
        if payload.post_type not in PLATFORM_SPECS_REGISTRY[k].supported_post_types
    ]
    if incompatible:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Placement(s) {', '.join(incompatible)} do not support post_type '{payload.post_type}'."
            ),
        )

    ordered_assets: List[MediaAsset] = []
    for asset_id in payload.asset_ids:
        asset = db.get(MediaAsset, asset_id)
        if asset is None:
            raise HTTPException(status_code=404, detail=f"Media asset '{asset_id}' not found.")
        if asset.upload_status != "confirmed":
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Media asset '{asset.original_filename}' has upload_status='{asset.upload_status}' "
                    "(must be 'confirmed')."
                ),
            )
        ordered_assets.append(asset)

    # Only write copy for platforms the media can actually be posted to (format, size,
    # resolution, duration, file count). The rest are reported back as skipped.
    requested_placements = list(dict.fromkeys(payload.target_placements))
    target_placements, skipped_placements = split_placements_by_media_fit(
        ordered_assets, requested_placements
    )
    if not target_placements:
        reasons = "; ".join(
            f"{s['label']}: {' '.join(s['issues'])}" for s in skipped_placements
        )
        raise HTTPException(
            status_code=400,
            detail=f"Your media can't be posted to any selected platform. {reasons}",
        )

    clean_refs = [u.strip() for u in payload.competitor_refs if u and u.strip()]
    instructions = (payload.user_instructions or "").strip()

    post: Optional[Post] = None
    if payload.post_id is not None:
        post = db.get(Post, payload.post_id)
        if post is None:
            raise HTTPException(status_code=404, detail="Post not found.")
    else:
        post = Post(
            title=ordered_assets[0].original_filename,
            master_caption=instructions,
            post_type=payload.post_type,
            status="queued",
            language=payload.language,
            competitor_refs=clean_refs,
        )
        db.add(post)
        db.flush()

    post.post_type = payload.post_type
    post.language = payload.language
    post.master_caption = instructions
    post.competitor_refs = clean_refs
    post.status = "queued"
    post.thread_id = f"post-{post.id}-{uuid.uuid4().hex[:8]}"

    # Link assets in exact requested sort_order
    for idx, asset in enumerate(ordered_assets):
        asset.sort_order = idx
        asset.post_id = post.id

    # Ensure placeholder PostTarget rows exist so target_placements survive restarts
    existing_keys = {t.spec_key for t in (post.targets or [])}
    for spec_key in target_placements:
        if spec_key not in existing_keys:
            db.add(
                PostTarget(
                    post_id=post.id,
                    spec_key=spec_key,
                    custom_caption="",
                    publish_status="pending",
                )
            )

    db.commit()
    db.refresh(post)

    initial_state: MasterPipelineState = {
        "post_id": str(post.id),
        "thread_id": post.thread_id,
        "asset_ids": [str(a.id) for a in ordered_assets],
        "post_type": payload.post_type,
        "target_placements": list(target_placements),
        "language": payload.language,
        "user_instructions": instructions,
        "competitor_refs": clean_refs,
        "competitor_channel_ids": payload.competitor_channel_ids,
        "force_refresh_playbook": bool(payload.force_refresh_playbook),
        "skip_ingestion": bool(payload.skip_ingestion),
        "pipeline_halted": False,
        "regeneration_count": 0,
        "regeneration_feedback": None,
        "approval_decision": None,
        "final_status": "queued",
    }
    _PENDING_RUNS[str(post.id)] = initial_state

    return {
        "post_id": str(post.id),
        "thread_id": post.thread_id,
        "status": "queued",
        "target_placements": list(target_placements),
        "skipped_placements": skipped_placements,
    }


# --------------------------------------------------------------------------- #
# 3. GET /api/pipeline/{post_id}/stream — Live Server-Sent Events (SSE)
# --------------------------------------------------------------------------- #
@router.get("/{post_id}/stream")
async def stream_pipeline(
    post_id: uuid.UUID, db: Session = Depends(get_db)
) -> StreamingResponse:
    """Stream live progress, node updates, and HITL interrupt payloads over SSE."""
    post = db.get(Post, post_id)
    if post is None:
        raise HTTPException(status_code=404, detail="Post not found.")
    if not post.thread_id:
        raise HTTPException(
            status_code=400, detail="Post has no LangGraph thread_id. Call POST /api/pipeline/start first."
        )

    parent_graph = _get_parent_graph_or_503()
    post_id_str = str(post.id)
    thread_id = post.thread_id

    config = {"configurable": {"thread_id": thread_id}}
    initial_state = _PENDING_RUNS.pop(post_id_str, None)
    # A step failed (or the server restarted mid-run): finished steps are saved, so continue from there.
    continuing = initial_state is None and bool(parent_graph.get_state(config).next)
    if initial_state is None and not continuing:
        # Reconstruct cleanly from Neon if the server restarted between /start and /stream
        initial_state = {
            "post_id": post_id_str,
            "thread_id": thread_id,
            "asset_ids": [str(a.id) for a in (post.media_assets or [])],
            "post_type": post.post_type or "short_video",
            "target_placements": [t.spec_key for t in (post.targets or [])],
            "language": post.language or "auto",
            "user_instructions": post.master_caption or "",
            "competitor_refs": list(post.competitor_refs or []),
            "force_refresh_playbook": False,
            "skip_ingestion": False,
            "pipeline_halted": False,
            "regeneration_count": 0,
            "regeneration_feedback": None,
            "approval_decision": None,
            "final_status": "queued",
        }

    async def event_generator() -> AsyncGenerator[str, None]:
        if post_id_str in _RUNNING:
            message = "This job is still running. Open it from Recent Jobs in a minute."
            yield _sse_frame("error", {"post_id": post_id_str, "thread_id": thread_id, "message": message})
            return
        _RUNNING.add(post_id_str)
        loop = asyncio.get_running_loop()
        queue: asyncio.Queue[Optional[str]] = asyncio.Queue()

        def _push(frame: Optional[str]) -> None:
            loop.call_soon_threadsafe(queue.put_nowait, frame)

        def _worker() -> None:
            sent_interrupt = False
            try:
                for mode, chunk in parent_graph.stream(
                    initial_state,  # None = continue from the last saved step
                    config=config,
                    stream_mode=["custom", "updates"],
                ):
                    if mode == "custom" and isinstance(chunk, dict):
                        event_name = str(chunk.get("event") or "progress")
                        _push(_sse_frame(event_name, chunk))
                    elif mode == "updates" and isinstance(chunk, dict):
                        if "__interrupt__" in chunk:
                            raw_intr = chunk["__interrupt__"]
                            first_intr = raw_intr[0] if isinstance(raw_intr, (list, tuple)) and raw_intr else raw_intr
                            val = getattr(first_intr, "value", first_intr)
                            payload = val if isinstance(val, dict) else {"value": val}
                            sent_interrupt = True
                            _push(
                                _sse_frame(
                                    "interrupt",
                                    {
                                        "post_id": post_id_str,
                                        "thread_id": thread_id,
                                        "interrupt_payload": payload,
                                    },
                                )
                            )
                            continue

                        for node_name, node_data in chunk.items():
                            if not isinstance(node_data, dict):
                                continue
                            summary: Dict[str, Any] = {
                                "post_id": post_id_str,
                                "thread_id": thread_id,
                                "node": node_name,
                            }
                            if node_name == "ingest_node":
                                summary["verdict"] = node_data.get("ingestion_verdict")
                                summary["pipeline_halted"] = bool(node_data.get("pipeline_halted", False))
                                summary["user_action_required"] = node_data.get("user_action_required")
                                summary["content_brief"] = node_data.get("content_brief")
                                summary["telemetry"] = node_data.get("ingestion_telemetry") or {}
                            elif node_name == "research_node":
                                summary["research_context"] = node_data.get("research_context")
                                summary["planned_queries"] = node_data.get("planned_queries")
                                summary["telemetry"] = node_data.get("research_telemetry") or {}
                            elif node_name == "strategy_node":
                                summary["targets"] = node_data.get("generated_targets") or {}
                                summary["telemetry"] = node_data.get("strategy_telemetry") or {}
                            elif node_name == "finalize_approved_node":
                                summary["final_status"] = node_data.get("final_status", "approved")
                                summary["targets"] = node_data.get("generated_targets") or {}
                            _push(_sse_frame("node_update", summary))

                # Inspect durable checkpoint state at stream completion
                snapshot = parent_graph.get_state(config)
                is_interrupted, intr_payload = _extract_interrupt_info(snapshot)
                if is_interrupted:
                    if not sent_interrupt:
                        _push(
                            _sse_frame(
                                "interrupt",
                                {
                                    "post_id": post_id_str,
                                    "thread_id": thread_id,
                                    "interrupt_payload": intr_payload or {},
                                },
                            )
                        )
                else:
                    vals = getattr(snapshot, "values", None) or {}
                    _push(
                        _sse_frame(
                            "complete",
                            {
                                "post_id": post_id_str,
                                "thread_id": thread_id,
                                "final_status": vals.get("final_status") or "completed",
                                "pipeline_halted": bool(vals.get("pipeline_halted", False)),
                                "ingestion_verdict": vals.get("ingestion_verdict"),
                                "user_action_required": vals.get("user_action_required"),
                                "targets": vals.get("generated_targets") or {},
                            },
                        )
                    )
            except Exception as exc:  # noqa: BLE001
                logger.exception("Pipeline stream failed for post %s: %s", post_id_str, exc)
                _push(
                    _sse_frame(
                        "error",
                        {
                            "post_id": post_id_str,
                            "thread_id": thread_id,
                            "message": str(exc),
                        },
                    )
                )
            finally:
                _RUNNING.discard(post_id_str)
                _push(None)

        thread = threading.Thread(target=_worker, daemon=True)
        thread.start()

        while True:
            frame = await queue.get()
            if frame is None:
                break
            yield frame

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


# --------------------------------------------------------------------------- #
# 4. GET /api/pipeline/{post_id}/state — Durable State Recovery
# --------------------------------------------------------------------------- #
@router.get("/{post_id}/state")
def get_pipeline_state(
    post_id: uuid.UUID, db: Session = Depends(get_db)
) -> Dict[str, Any]:
    """Read durable Neon Post/PostTargets + LangGraph PostgresSaver checkpoint state."""
    post = db.get(Post, post_id)
    if post is None:
        raise HTTPException(status_code=404, detail="Post not found.")

    is_interrupted = False
    interrupt_payload: Optional[Dict[str, Any]] = None
    next_nodes: List[str] = []
    snapshot_targets: Dict[str, Dict[str, Any]] = {}
    regeneration_count = 0
    user_action_required: Optional[str] = None
    research_telemetry: Dict[str, Any] = {}

    if post.thread_id and checkpointer_manager.is_initialized:
        parent_graph = checkpointer_manager.get_parent_graph()
        config = {"configurable": {"thread_id": post.thread_id}}
        snapshot = parent_graph.get_state(config)
        if snapshot is not None:
            next_nodes = list(getattr(snapshot, "next", ()) or ())
            is_interrupted, interrupt_payload = _extract_interrupt_info(snapshot)
            vals = getattr(snapshot, "values", None) or {}
            snapshot_targets = dict(vals.get("generated_targets") or {})
            regeneration_count = int(vals.get("regeneration_count", 0))
            user_action_required = vals.get("user_action_required")
            research_telemetry = dict(vals.get("research_telemetry") or {})

    targets = _serialize_targets_for_post(post, snapshot_targets=snapshot_targets)

    # Query ordered MediaAssets linked to this post for Stage 5 live previews
    ordered_assets = (
        db.execute(
            select(MediaAsset)
            .where(MediaAsset.post_id == post.id)
            .order_by(MediaAsset.sort_order.asc(), MediaAsset.created_at.asc())
        )
        .scalars()
        .all()
    )
    if not ordered_assets and post.media_assets:
        ordered_assets = sorted(
            list(post.media_assets),
            key=lambda a: (int(a.sort_order or 0), str(a.created_at or "")),
        )

    media_assets = [
        {
            "id": str(asset.id),
            "filename": asset.original_filename,
            "mime_type": asset.mime_type,
            "width": asset.width,
            "height": asset.height,
            "duration_sec": asset.duration_sec,
            "sort_order": asset.sort_order,
            "storage_provider": asset.storage_provider,
            "preview_url": f"/api/uploads/media/{asset.id}",
        }
        for asset in ordered_assets
    ]

    return {
        "post_id": str(post.id),
        "thread_id": post.thread_id,
        "post_type": post.post_type,
        "language": post.language,
        "status": post.status,
        "user_instructions": post.master_caption or "",
        "competitor_refs": list(post.competitor_refs or []),
        "is_interrupted": is_interrupted,
        "interrupt_payload": interrupt_payload,
        "next_nodes": next_nodes,
        "regeneration_count": regeneration_count,
        "user_action_required": user_action_required,
        "can_continue": bool(next_nodes) and not is_interrupted and str(post.id) not in _RUNNING,
        "content_brief": post.content_brief,
        "research_context": post.research_context,
        "research_telemetry": research_telemetry,
        "targets": targets,
        "selected_placements": list(targets.keys()),
        "media_assets": media_assets,
    }


# --------------------------------------------------------------------------- #
# 5. POST /api/pipeline/{post_id}/resume — HITL Approve or Regenerate
# --------------------------------------------------------------------------- #
@router.post("/{post_id}/resume")
async def resume_pipeline(
    post_id: uuid.UUID,
    payload: PipelineResumeRequest,
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Resume a paused human_approval interrupt with Command(resume=...)."""
    post = db.get(Post, post_id)
    if post is None:
        raise HTTPException(status_code=404, detail="Post not found.")
    if not post.thread_id:
        raise HTTPException(
            status_code=409, detail="Post has no active LangGraph checkpoint thread."
        )

    parent_graph = _get_parent_graph_or_503()
    config = {"configurable": {"thread_id": post.thread_id}}
    before_snapshot = parent_graph.get_state(config)
    currently_paused, _ = _extract_interrupt_info(before_snapshot)
    # A failed Regenerate leaves the job stuck at the writing step: go back to the approval pause.
    regenerate_failed = "strategy_node" in before_snapshot.next and bool(before_snapshot.values.get("generated_targets"))
    if not currently_paused and not regenerate_failed:
        raise HTTPException(
            status_code=409,
            detail=f"Post '{post.id}' is not currently paused at human_approval (status='{post.status}').",
        )

    resume_payload: Dict[str, Any] = {
        "action": payload.action,
        "edited_targets": payload.edited_targets or {},
        "feedback": (payload.feedback or "").strip(),
        "skipped_targets": list(payload.skipped_targets or []) if payload.action == "approve" else [],
    }

    try:
        if regenerate_failed:
            parent_graph.update_state(config, {"regeneration_feedback": None}, as_node="strategy_node")
            await run_in_threadpool(parent_graph.invoke, None, config)
        await run_in_threadpool(
            parent_graph.invoke,
            Command(resume=resume_payload),
            config,
        )
    except Exception as exc:  # noqa: BLE001
        logger.exception("Pipeline resume failed for post %s: %s", post.id, exc)
        raise HTTPException(status_code=500, detail=f"Pipeline resume failed: {exc}") from exc

    # Refresh Post & PostTargets from Neon and read new checkpoint snapshot
    db.expire_all()
    post = db.get(Post, post_id)
    assert post is not None
    after_snapshot = parent_graph.get_state(config)
    is_interrupted, interrupt_payload = _extract_interrupt_info(after_snapshot)
    vals = getattr(after_snapshot, "values", None) or {}
    targets = _serialize_targets_for_post(
        post, snapshot_targets=dict(vals.get("generated_targets") or {})
    )

    return {
        "post_id": str(post.id),
        "thread_id": post.thread_id,
        "status": post.status,
        "is_interrupted": is_interrupted,
        "regeneration_count": int(vals.get("regeneration_count", 0)),
        "interrupt_payload": interrupt_payload,
        "targets": targets,
    }


# --------------------------------------------------------------------------- #
# 6. DELETE /api/pipeline/{post_id}/media — Free Stored Video/Images for a Post
# --------------------------------------------------------------------------- #
@router.delete("/{post_id}/media")
def delete_post_media_files(
    post_id: uuid.UUID, db: Session = Depends(get_db)
) -> Dict[str, Any]:
    """Delete stored binary media files (tmp_uploads / R2) linked to a post while keeping SEO copy."""
    post = db.get(Post, post_id)
    if post is None:
        raise HTTPException(status_code=404, detail="Post not found.")

    assets = (
        db.execute(select(MediaAsset).where(MediaAsset.post_id == post.id))
        .scalars()
        .all()
    )
    if not assets and post.media_assets:
        assets = list(post.media_assets)

    storage_cfg = get_active_storage_config(db)
    deleted_assets = 0
    freed_bytes = 0
    for asset in assets:
        freed_bytes += int(asset.file_size_bytes or 0)
        delete_stored_object(asset, storage_cfg)
        db.delete(asset)
        deleted_assets += 1

    db.commit()
    return {
        "ok": True,
        "post_id": str(post.id),
        "deleted_assets": deleted_assets,
        "freed_bytes": freed_bytes,
    }


# --------------------------------------------------------------------------- #
# 7. DELETE /api/pipeline/{post_id} — Delete a Job Entirely
# --------------------------------------------------------------------------- #
@router.delete("/{post_id}")
def delete_pipeline_post(post_id: uuid.UUID, db: Session = Depends(get_db)) -> Dict[str, Any]:
    """Delete a job: its stored media files, media rows, post + targets (cascade) and LangGraph thread."""
    post = db.get(Post, post_id)
    if post is None:
        raise HTTPException(status_code=404, detail="Post not found.")

    assets = (
        db.execute(select(MediaAsset).where(MediaAsset.post_id == post.id))
        .scalars()
        .all()
    )
    storage_cfg = get_active_storage_config(db)
    freed_bytes = 0
    for asset in assets:
        freed_bytes += int(asset.file_size_bytes or 0)
        delete_stored_object(asset, storage_cfg)
        db.delete(asset)

    thread_id = post.thread_id
    db.delete(post)
    db.commit()

    # Best-effort: drop the durable checkpoint thread so nothing can resume a deleted job.
    if thread_id and checkpointer_manager.is_initialized:
        try:
            checkpointer_manager.get_checkpointer().delete_thread(thread_id)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Could not delete checkpoint thread %s: %s", thread_id, exc)
    _PENDING_RUNS.pop(str(post_id), None)

    return {
        "ok": True,
        "post_id": str(post_id),
        "deleted_assets": len(assets),
        "freed_bytes": freed_bytes,
    }
