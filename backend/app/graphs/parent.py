"""Stage 4: Unified Master LangGraph Parent Graph with Durable HITL interrupt().

Pipeline:
  START -> ingest_node
      |-- (verdict != "good") -> END (needs_user_note, 0 research/SEO tokens)
      +-- (good)              -> research_node -> strategy_node -> human_approval
                                      ^                               |
                                      |   (action == "regenerate")    |
                                      +-- prepare_regeneration_node <-+
                                                                      | (action == "approve")
                                                                      v
                                                            finalize_approved_node -> END
"""

import logging
import math
import time
import uuid
from typing import Any, Dict, List, Literal, Optional, Tuple

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.config import get_stream_writer
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt
from sqlalchemy import select
from sqlalchemy.orm import load_only, selectinload

from app.config import settings
from app.db.models import MediaAsset, Post, PostTarget
from app.db.session import SessionLocal
from app.graphs.ingestion.image_carousel import run_image_ingestion
from app.graphs.ingestion.video import run_video_ingestion
from app.graphs.research.web_research import run_web_research
from app.graphs.state import MasterPipelineState
from app.graphs.strategy import hook_text, run_seo_strategy_for_placement
from app.services.playbook_cache import (
    build_playbook_cache_key,
    get_cached_playbook,
    normalize_niche_bucket,
    upsert_cached_playbook,
)
from app.services.competitor_insights import build_run_insights, load_run_channels
from app.services.search_provider import get_active_search_config
from app.services.storage import get_active_storage_config, get_readable_source
from app.specs.outputs import normalize_to_editor_fields
from app.specs.registry import PLATFORM_SPECS_REGISTRY

logger = logging.getLogger(__name__)

# Alias for clean mocking / readability
run_seo_strategy = run_seo_strategy_for_placement


def _emit(
    step: str,
    status: str,
    message: str,
    detail: Optional[Dict[str, Any]] = None,
) -> None:
    """Emit a custom SSE progress event when streaming; safe no-op otherwise."""
    try:
        writer = get_stream_writer()
        if writer is not None:
            writer(
                {
                    "event": "progress",
                    "step": step,
                    "status": status,
                    "message": message,
                    "detail": detail or {},
                }
            )
    except Exception:  # noqa: BLE001
        pass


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


def _parse_hashtag_list(raw: Any) -> List[str]:
    if isinstance(raw, list):
        items = raw
    elif isinstance(raw, str):
        items = raw.replace(",", " ").split()
    else:
        items = []
    out: List[str] = []
    seen = set()
    for item in items:
        tok = str(item).strip().replace(" ", "")
        if not tok:
            continue
        formatted = tok if tok.startswith("#") else f"#{tok}"
        if formatted.lower() not in seen:
            seen.add(formatted.lower())
            out.append(formatted)
    return out


def _parse_youtube_tags_list(raw: Any) -> List[str]:
    if isinstance(raw, list):
        items = raw
    elif isinstance(raw, str):
        items = raw.split(",")
    else:
        items = []
    out: List[str] = []
    seen = set()
    for item in items:
        tok = str(item).strip().lstrip("#").strip()
        if not tok:
            continue
        if tok.lower() not in seen:
            seen.add(tok.lower())
            out.append(tok)
    return out


# --------------------------------------------------------------------------- #
# Node 1: Media Ingestion (Routes by post_type to Stage 2B Video or 2A Image)
# --------------------------------------------------------------------------- #
def ingest_node(state: MasterPipelineState) -> Dict[str, Any]:
    _emit("ingesting", "running", "Starting media ingestion...")
    post_uuid = uuid.UUID(state["post_id"])
    post_type = state.get("post_type") or "short_video"
    language = state.get("language") or "auto"
    user_instructions = (state.get("user_instructions") or "").strip() or None

    db = SessionLocal()
    try:
        post = db.get(Post, post_uuid)
        if post is None:
            raise RuntimeError(f"Post '{state['post_id']}' not found in Neon.")

        if state.get("skip_ingestion") and post.content_brief:
            brief = dict(post.content_brief)
            _emit(
                "ingesting",
                "skipped",
                "Reusing existing ContentBrief from Neon.",
                {"niche_category": brief.get("niche_category", "")},
            )
            return {
                "ingestion_verdict": "good",
                "ingestion_reason": "Reused existing ContentBrief.",
                "user_action_required": None,
                "content_brief": brief,
                "ingestion_telemetry": {"skipped": True},
                "pipeline_halted": False,
            }

        # Load ordered confirmed media assets
        asset_id_strs = list(state.get("asset_ids") or [])
        ordered_assets: List[MediaAsset] = []
        for aid in asset_id_strs:
            asset = db.get(MediaAsset, uuid.UUID(aid))
            if asset is not None:
                ordered_assets.append(asset)
        if not ordered_assets:
            ordered_assets = list(post.media_assets or [])
        if not ordered_assets:
            post.status = "needs_user_note"
            db.commit()
            msg = "No uploaded media assets found for this post."
            _emit("ingesting", "halted", msg, {"verdict": "missing_media"})
            return {
                "ingestion_verdict": "missing_media",
                "ingestion_reason": msg,
                "user_action_required": msg,
                "content_brief": None,
                "ingestion_telemetry": {},
                "pipeline_halted": True,
                "final_status": "needs_user_note",
            }

        storage_cfg = get_active_storage_config(db)
        post.status = "ingesting"
        db.commit()

        if post_type in ("short_video", "long_video"):
            primary = ordered_assets[0]
            media_source = get_readable_source(primary, storage_cfg)
            aspect_ratio = _compute_aspect_ratio(primary.width, primary.height)
            _emit(
                "ingesting",
                "running",
                f"Extracting audio & transcribing {primary.original_filename}...",
                {"asset_id": str(primary.id), "post_type": post_type},
            )
            res = run_video_ingestion(
                post_id=state["post_id"],
                asset_id=str(primary.id),
                media_source=media_source,
                language=language,
                duration_sec=primary.duration_sec,
                aspect_ratio=aspect_ratio,
                post_type=post_type,
                user_instructions=user_instructions,
            )
            verdict = str(res.get("verdict") or "bad_transcript")
            llm_tel = res.get("llm_telemetry") or {}
            telemetry = {
                "asr_model_used": res.get("asr_model_used", "none"),
                "retry_count": int(res.get("retry_count", 0)),
                "audio_size_bytes": int(res.get("audio_size_bytes", 0)),
                "chunk_count": int(res.get("chunk_count", 0)),
                "llm_provider": llm_tel.get("llm_provider", "none"),
                "llm_model": llm_tel.get("llm_model", "none"),
                "fallback_triggered": bool(llm_tel.get("fallback_triggered", False)),
                "timings_ms": dict(res.get("timings_ms") or {}),
            }
        else:
            media_sources: List[Dict[str, Any]] = []
            for idx, asset in enumerate(ordered_assets):
                media_sources.append(
                    {
                        "asset_id": str(asset.id),
                        "source": get_readable_source(asset, storage_cfg),
                        "filename": asset.original_filename,
                        "sort_order": idx,
                    }
                )
            _emit(
                "ingesting",
                "running",
                f"Analyzing {len(media_sources)} image(s) with Vision AI...",
                {"image_count": len(media_sources), "post_type": post_type},
            )
            res = run_image_ingestion(
                post_id=state["post_id"],
                asset_ids=[str(a.id) for a in ordered_assets],
                media_sources=media_sources,
                language=language,
                user_instructions=user_instructions,
                post_type=post_type,
            )
            verdict = str(res.get("verdict") or "unreadable")
            llm_tel = res.get("llm_telemetry") or {}
            telemetry = {
                "image_count": len(ordered_assets),
                "batch_count": int(res.get("batch_count", 0)),
                "total_compressed_bytes": int(res.get("total_compressed_bytes", 0)),
                "llm_provider": llm_tel.get("llm_provider", "none"),
                "llm_model": llm_tel.get("llm_model", "none"),
                "fallback_triggered": bool(llm_tel.get("fallback_triggered", False)),
                "timings_ms": dict(res.get("timings_ms") or {}),
            }

        content_brief = res.get("content_brief")
        verdict_reason = res.get("verdict_reason") or ""
        user_action_required = res.get("user_action_required")

        if verdict == "good" and isinstance(content_brief, dict):
            post.content_brief = content_brief
            post.status = "ingested"
            db.commit()
            _emit(
                "ingesting",
                "completed",
                f"Media ingested cleanly ({content_brief.get('niche_category', 'General')}).",
                {
                    "verdict": verdict,
                    "niche_category": content_brief.get("niche_category", ""),
                },
            )
            return {
                "ingestion_verdict": "good",
                "ingestion_reason": verdict_reason,
                "user_action_required": None,
                "content_brief": content_brief,
                "ingestion_telemetry": telemetry,
                "pipeline_halted": False,
            }

        # Non-good verdict -> halt before burning Stage 3A/3B tokens
        post.status = "needs_user_note"
        db.commit()
        halt_msg = user_action_required or verdict_reason or f"Ingestion halted ({verdict})."
        _emit("ingesting", "halted", halt_msg, {"verdict": verdict})
        return {
            "ingestion_verdict": verdict,
            "ingestion_reason": verdict_reason,
            "user_action_required": user_action_required or halt_msg,
            "content_brief": None,
            "ingestion_telemetry": telemetry,
            "pipeline_halted": True,
            "final_status": "needs_user_note",
        }
    finally:
        db.close()


def route_after_ingestion(
    state: MasterPipelineState,
) -> Literal["research_node", "__end__"]:
    if state.get("pipeline_halted") or state.get("ingestion_verdict") != "good":
        return "__end__"
    if not state.get("content_brief"):
        return "__end__"
    return "research_node"


# --------------------------------------------------------------------------- #
# Node 2: Stage 3A Platform SEO & Packaging Playbook (7-Day Neon Cache)
# --------------------------------------------------------------------------- #
def _competitor_channel_insights(
    db: Any, state: MasterPipelineState, content_brief: Dict[str, Any]
) -> Tuple[List[Dict[str, Any]], str]:
    """Insights from saved competitor channels for this run (24h-cached per channel).

    Kept out of the shared 7-day playbook cache: they're specific to this creator.
    Any failure here is logged and skipped; it must never break the pipeline.
    """
    try:
        channels = load_run_channels(db, state.get("competitor_channel_ids"))
        if not channels:
            return [], ""
        _emit("researching", "running", f"Studying {len(channels)} saved competitor channel(s)...")
        keywords = [
            *[str(k) for k in (content_brief.get("candidate_keywords") or [])],
            str(content_brief.get("niche_category") or ""),
            str(content_brief.get("core_thesis") or ""),
        ]
        run = build_run_insights(channels, [k for k in keywords if k], settings.YOUTUBE_API_KEY)
        db.commit()  # persist any refreshed (stale) channel analyses
        used = run.get("channels") or []
        note = (
            f" Learned from {len(used)} competitor channel(s) "
            f"({run.get('cached', 0)} cached, {run.get('refreshed', 0)} refreshed)."
            if used
            else ""
        )
        return used, note
    except Exception as exc:  # noqa: BLE001
        logger.warning("Skipping saved competitor channels: %s", exc)
        try:
            db.rollback()
        except Exception:  # noqa: BLE001
            pass
        return [], ""


def research_node(state: MasterPipelineState) -> Dict[str, Any]:
    _emit("researching", "running", "Checking 7-day SEO & Packaging Playbook cache...")
    post_uuid = uuid.UUID(state["post_id"])
    content_brief = state.get("content_brief") or {}
    target_placements = list(state.get("target_placements") or [])
    clean_refs = [u.strip() for u in (state.get("competitor_refs") or []) if u and u.strip()]
    post_type = state.get("post_type") or "short_video"
    niche_category = str(content_brief.get("niche_category") or "general")
    niche_bucket = normalize_niche_bucket(niche_category)
    force_refresh = bool(state.get("force_refresh_playbook", False))

    db = SessionLocal()
    try:
        post = db.get(Post, post_uuid)
        search_cfg = get_active_search_config(db)

        cache_key = build_playbook_cache_key(post_type, target_placements, niche_category)
        can_use_cache = (
            (not force_refresh)
            and (len(clean_refs) == 0)
            and (search_cfg.preferred_provider != "off")
        )

        if can_use_cache:
            cached = get_cached_playbook(db, cache_key)
            if cached is not None:
                playbook_data = dict(cached.playbook_data or {})
                planned_queries_dict = dict(cached.planned_queries or {})
                channel_insights, channel_note = _competitor_channel_insights(db, state, content_brief)
                if channel_insights:
                    playbook_data["competitor_channels"] = channel_insights
                if post is not None:
                    post.research_context = playbook_data
                    db.commit()

                sources = playbook_data.get("sources") or []
                research_tel = {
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
                }
                _emit(
                    "researching",
                    "completed",
                    f"7-day Playbook Cache hit [{niche_bucket}] (0 credits, source: {cached.search_provider_used}).{channel_note}",
                    {
                        "cache_hit": True,
                        "niche_bucket": niche_bucket,
                        "provider": "cache",
                        "sources_found": len(sources),
                    },
                )
                return {
                    "planned_queries": planned_queries_dict,
                    "research_context": playbook_data,
                    "research_telemetry": research_tel,
                }

        _emit(
            "researching",
            "running",
            f"Running live SEO Playbook search ({search_cfg.preferred_provider})...",
            {"provider": search_cfg.preferred_provider, "force_refresh": force_refresh},
        )
        res = run_web_research(
            post_id=state["post_id"],
            content_brief=content_brief,
            search_cfg=search_cfg,
            target_placements=target_placements,
            user_instructions=(state.get("user_instructions") or "").strip() or None,
            competitor_refs=clean_refs,
            language=state.get("language") or "auto",
            post_type=post_type,
        )

        research_context = dict(res.get("research_context") or {})
        provider_used = str(res.get("search_provider_used") or "none")
        planned_list = list(res.get("planned_queries") or [])
        planned_dict = dict(res.get("planned_queries_obj") or {})
        planned_dict["queries"] = planned_list

        cache_expires_at: Optional[str] = None
        if provider_used not in ("off", "none") and len(clean_refs) == 0:
            cached_row = upsert_cached_playbook(
                db,
                cache_key=cache_key,
                post_type=post_type,
                target_placements=target_placements,
                niche_category=niche_category,
                planned_queries=planned_dict,
                playbook_data=research_context,
                search_provider_used=provider_used,
                ttl_days=settings.PLAYBOOK_CACHE_TTL_DAYS,
            )
            cache_expires_at = cached_row.expires_at.isoformat()

        # Added after the shared cache write so creator-specific channels never leak into it.
        channel_insights, channel_note = _competitor_channel_insights(db, state, content_brief)
        if channel_insights:
            research_context = {**research_context, "competitor_channels": channel_insights}

        if post is not None:
            post.research_context = research_context
            db.commit()

        llm_tel = res.get("llm_telemetry") or {}
        fetched_refs = res.get("fetched_refs") or []
        sources = research_context.get("sources") or []
        research_tel = {
            "cache_hit": False,
            "cache_expires_at": cache_expires_at,
            "niche_bucket": niche_bucket,
            "search_provider_used": provider_used,
            "original_provider": provider_used,
            "fallback_triggered": bool(res.get("fallback_triggered", False)),
            "fallback_reason": res.get("fallback_reason"),
            "queries_run": len(planned_list),
            "sources_found": len(sources) or len(res.get("raw_hits") or []),
            "urls_fetched": sum(1 for r in fetched_refs if r.get("ok")),
            "llm_provider": llm_tel.get("llm_provider", "none"),
            "llm_model": llm_tel.get("llm_model", "none"),
            "timings_ms": dict(res.get("timings_ms") or {}),
        }
        ref_checks = research_context.get("reference_checks") or []
        refs_note = (
            f" Read {sum(1 for c in ref_checks if c.get('status') == 'read')} of {len(ref_checks)} competitor links."
            if ref_checks
            else ""
        )
        _emit(
            "researching",
            "completed",
            f"SEO Playbook ready via {provider_used} ({research_tel['sources_found']} sources).{refs_note}{channel_note}",
            {
                "cache_hit": False,
                "provider": provider_used,
                "sources_found": research_tel["sources_found"],
            },
        )
        return {
            "planned_queries": planned_dict,
            "research_context": research_context,
            "research_telemetry": research_tel,
        }
    finally:
        db.close()


# --------------------------------------------------------------------------- #
# Node 3: Stage 3B Spec-Driven SEO Strategist + Hybrid Critic Loop
# --------------------------------------------------------------------------- #
def _recent_titles(post_uuid: uuid.UUID, limit: int = 12) -> List[str]:
    """Titles (or caption opening lines) of the creator's other recent posts, so the next one isn't built the same way."""
    db = SessionLocal()
    try:
        query = select(Post).options(load_only(Post.id), selectinload(Post.targets)).order_by(Post.created_at.desc())
        posts = db.execute(query.limit(limit + 1)).scalars().all()
        titles = [hook_text(t.generated_metadata or {}) for p in posts if p.id != post_uuid for t in p.targets]
        return list(dict.fromkeys(t for t in titles if t))[:limit]
    except Exception as exc:  # noqa: BLE001 - only a writing aid; never worth failing the run
        logger.warning("Couldn't load recent titles: %s", exc)
        return []
    finally:
        db.close()


def strategy_node(state: MasterPipelineState) -> Dict[str, Any]:
    t0 = time.perf_counter()
    post_uuid = uuid.UUID(state["post_id"])
    target_placements = list(state.get("target_placements") or [])
    content_brief = state.get("content_brief") or {}
    research_context = state.get("research_context") or {}
    language = state.get("language") or "auto"

    base_instructions = (state.get("user_instructions") or "").strip()
    regen_feedback = (state.get("regeneration_feedback") or "").strip()
    # The drafts the creator is giving feedback on (from the previous strategy run).
    previous_targets: Dict[str, Dict[str, Any]] = dict(state.get("generated_targets") or {})
    effective_instructions = base_instructions
    if regen_feedback:
        effective_instructions = (
            f"{base_instructions}\n\nCREATOR REVISION FEEDBACK (MUST ADDRESS): {regen_feedback}".strip()
        )

    _emit(
        "generating_seo",
        "running",
        f"Drafting SEO packages for {len(target_placements)} placement(s)...",
        {
            "target_count": len(target_placements),
            "regeneration_count": int(state.get("regeneration_count", 0)),
        },
    )

    generated_targets: Dict[str, Dict[str, Any]] = {}
    total = len(target_placements)
    recent_titles = _recent_titles(post_uuid)

    for idx, spec_key in enumerate(target_placements, start=1):
        spec = PLATFORM_SPECS_REGISTRY.get(spec_key)
        if spec is None:
            continue
        _emit(
            "generating_seo",
            "running",
            f"Generating SEO for {spec.label} ({idx}/{total})...",
            {"spec_key": spec_key, "label": spec.label, "index": idx, "total": total},
        )
        res = run_seo_strategy(
            post_id=state["post_id"],
            spec_key=spec_key,
            content_brief=content_brief,
            research_context=research_context,
            user_instructions=effective_instructions or None,
            language=language,
            # Regenerate: give the writer/critic the exact version the creator gave feedback on.
            previous_version=(
                dict((previous_targets.get(spec_key) or {}).get("generated_metadata") or {}) or None
                if regen_feedback
                else None
            ),
            regeneration_feedback=regen_feedback or None,
            recent_titles=recent_titles,
        )
        draft_metadata = dict(res.get("draft_metadata") or {})
        editor_fields = dict(
            res.get("editor_fields")
            or normalize_to_editor_fields(spec_key, draft_metadata, content_brief=content_brief)
        )
        seo_score = int(res.get("seo_score", 0))
        llm_tel = res.get("llm_telemetry") or {}

        generated_targets[spec_key] = {
            "spec_key": spec_key,
            "label": spec.label,
            "seo_score": seo_score,
            "score_breakdown": res.get("score_breakdown"),
            "follows_creator_direction": res.get("follows_creator_direction"),
            "passed": bool(res.get("passed", False)),
            "revision_count": int(res.get("revision_count", 0)),
            "deterministic_violations": list(res.get("deterministic_violations") or []),
            "critic_strengths": list(res.get("critic_strengths") or []),
            "critic_feedback": list(res.get("critic_feedback") or []),
            "generated_metadata": draft_metadata,
            "editor_fields": editor_fields,
            "telemetry": {
                "llm_provider": llm_tel.get("llm_provider", "none"),
                "llm_model": llm_tel.get("llm_model", "none"),
                "fallback_triggered": bool(llm_tel.get("fallback_triggered", False)),
                "timings_ms": dict(res.get("timings_ms") or {}),
            },
        }

    # Persist all PostTargets and move Post to awaiting_approval
    db = SessionLocal()
    try:
        post = db.get(Post, post_uuid)
        for spec_key, target_data in generated_targets.items():
            target_row = db.execute(
                select(PostTarget).where(
                    PostTarget.post_id == post_uuid, PostTarget.spec_key == spec_key
                )
            ).scalar_one_or_none()

            custom_caption = str(target_data["editor_fields"].get("caption", ""))
            if target_row is None:
                target_row = PostTarget(
                    post_id=post_uuid,
                    spec_key=spec_key,
                    custom_caption=custom_caption,
                    generated_metadata=target_data["generated_metadata"],
                    seo_score=int(target_data["seo_score"]),
                    publish_status="ready",
                )
                db.add(target_row)
            else:
                target_row.custom_caption = custom_caption
                target_row.generated_metadata = target_data["generated_metadata"]
                target_row.seo_score = int(target_data["seo_score"])
                target_row.publish_status = "ready"

        if post is not None:
            post.status = "awaiting_approval"
        db.commit()
    finally:
        db.close()

    total_ms = int((time.perf_counter() - t0) * 1000)
    _emit(
        "generating_seo",
        "completed",
        f"SEO packages ready for {len(generated_targets)} placement(s). Pausing for approval.",
        {"target_count": len(generated_targets), "total_ms": total_ms},
    )
    return {
        "generated_targets": generated_targets,
        "strategy_telemetry": {
            "target_count": len(generated_targets),
            "total_ms": total_ms,
        },
        "final_status": "awaiting_approval",
    }


# --------------------------------------------------------------------------- #
# Node 4: Human-in-the-Loop Approval Gate (STRICT interrupt() CONTRACT)
#   - ZERO DB writes, ZERO LLM calls, ZERO network calls
#   - NO try/except wrapping interrupt()
# --------------------------------------------------------------------------- #
def human_approval_node(state: MasterPipelineState) -> Dict[str, Any]:
    review_payload = {
        "post_id": state["post_id"],
        "thread_id": state["thread_id"],
        "post_type": state.get("post_type", "short_video"),
        "regeneration_count": int(state.get("regeneration_count", 0)),
        "targets": state.get("generated_targets") or {},
        "content_brief": state.get("content_brief"),
        "research_context": state.get("research_context"),
    }
    decision = interrupt(review_payload)
    if not isinstance(decision, dict):
        decision = {"action": "approve"}
    return {"approval_decision": decision}


def route_after_approval(
    state: MasterPipelineState,
) -> Literal["prepare_regeneration_node", "finalize_approved_node"]:
    decision = state.get("approval_decision") or {}
    action = str(decision.get("action", "approve")).strip().lower()
    if action == "regenerate":
        return "prepare_regeneration_node"
    return "finalize_approved_node"


def prepare_regeneration_node(state: MasterPipelineState) -> Dict[str, Any]:
    decision = state.get("approval_decision") or {}
    next_count = int(state.get("regeneration_count", 0)) + 1
    feedback = str(decision.get("feedback") or "").strip()

    updates: Dict[str, Any] = {
        "regeneration_count": next_count,
        "regeneration_feedback": feedback,
        "approval_decision": None,
    }
    override_placements = decision.get("target_placements")
    if isinstance(override_placements, list) and override_placements:
        updates["target_placements"] = [str(k) for k in override_placements if str(k).strip()]

    _emit(
        "generating_seo",
        "running",
        f"Regenerating SEO copy (revision #{next_count}) with creator feedback...",
        {"regeneration_count": next_count, "feedback": feedback},
    )
    return updates


# --------------------------------------------------------------------------- #
# Node 5: Persist User-Edited Approved Copy to Neon
# --------------------------------------------------------------------------- #
def finalize_approved_node(state: MasterPipelineState) -> Dict[str, Any]:
    _emit("finalizing", "running", "Saving approved copy to Neon...")
    post_uuid = uuid.UUID(state["post_id"])
    decision = state.get("approval_decision") or {}
    edited_targets = decision.get("edited_targets") or {}
    generated_targets = {
        k: dict(v) for k, v in (state.get("generated_targets") or {}).items()
    }

    # Platforms the creator chose not to post to (e.g. the media doesn't fit Instagram).
    # Ignore a skip list that would leave nothing to publish.
    skipped = {str(k) for k in (decision.get("skipped_targets") or [])} & set(generated_targets)
    if skipped and skipped >= set(generated_targets):
        skipped = set()

    db = SessionLocal()
    try:
        post = db.get(Post, post_uuid)

        for spec_key in skipped:
            generated_targets.pop(spec_key, None)
            skipped_row = db.execute(
                select(PostTarget).where(
                    PostTarget.post_id == post_uuid, PostTarget.spec_key == spec_key
                )
            ).scalar_one_or_none()
            if skipped_row is not None:
                skipped_row.publish_status = "skipped"

        # Merge any edits from the approval editor into both generated_targets and PostTarget rows
        all_spec_keys = list(
            dict.fromkeys(
                list(generated_targets.keys())
                + [k for k in edited_targets.keys() if k not in skipped]
            )
        )
        for spec_key in all_spec_keys:
            spec = PLATFORM_SPECS_REGISTRY.get(spec_key)
            is_youtube = spec_key in ("youtube_long", "youtube_shorts") or (
                spec is not None and spec.platform == "youtube"
            )
            existing = dict(generated_targets.get(spec_key) or {})
            meta = dict(existing.get("generated_metadata") or {})
            editor_fields = normalize_to_editor_fields(
                spec_key, meta, content_brief=state.get("content_brief")
            )
            if isinstance(existing.get("editor_fields"), dict):
                for k, v in existing["editor_fields"].items():
                    if v is not None:
                        editor_fields[k] = v

            edits = edited_targets.get(spec_key)
            if isinstance(edits, dict):
                if "title" in edits and edits["title"] is not None:
                    title_val = str(edits["title"])
                    editor_fields["title"] = title_val
                    if spec and spec.max_title_length is not None:
                        meta["title"] = title_val

                caption_key = (
                    "caption"
                    if "caption" in edits
                    else ("description" if "description" in edits else None)
                )
                if caption_key is not None and edits[caption_key] is not None:
                    cap_val = str(edits[caption_key])
                    editor_fields["caption"] = cap_val
                    if is_youtube:
                        meta["description"] = cap_val
                    else:
                        meta["caption"] = cap_val

                if "hashtags" in edits and edits["hashtags"] is not None:
                    hashtag_list = _parse_hashtag_list(edits["hashtags"])
                    meta["hashtags"] = hashtag_list
                    editor_fields["hashtags"] = hashtag_list

                if "youtube_tags" in edits and edits["youtube_tags"] is not None:
                    yt_tags = _parse_youtube_tags_list(edits["youtube_tags"])
                    meta["youtube_tags"] = yt_tags
                    if is_youtube:
                        meta["tags"] = yt_tags
                    editor_fields["youtube_tags"] = yt_tags
                elif "tags" in edits and isinstance(edits["tags"], list):
                    yt_tags = _parse_youtube_tags_list(edits["tags"])
                    meta["tags"] = yt_tags
                    if is_youtube:
                        meta["youtube_tags"] = yt_tags
                        editor_fields["youtube_tags"] = yt_tags

                if "pinned_comment" in edits and edits["pinned_comment"] is not None:
                    pinned_val = str(edits["pinned_comment"])
                    meta["pinned_comment"] = pinned_val
                    if spec and spec.platform in ("linkedin", "facebook"):
                        meta["first_comment"] = pinned_val
                    editor_fields["pinned_comment"] = pinned_val

                if "thumbnail_text" in edits and edits["thumbnail_text"] is not None:
                    thumb_val = str(edits["thumbnail_text"])
                    meta["thumbnail_text"] = thumb_val
                    if spec and spec.platform in ("instagram", "tiktok"):
                        meta["cover_text_idea"] = thumb_val
                    editor_fields["thumbnail_text"] = thumb_val

                if "chapters" in edits and isinstance(edits["chapters"], list):
                    clean_chapters = [
                        {
                            "timestamp": str(ch.get("timestamp", "")).strip(),
                            "title": str(ch.get("title", "")).strip(),
                        }
                        for ch in edits["chapters"]
                        if isinstance(ch, dict) and str(ch.get("timestamp", "")).strip()
                    ]
                    meta["chapters"] = clean_chapters
                    editor_fields["chapters"] = clean_chapters

                if "alt_texts" in edits and isinstance(edits["alt_texts"], list):
                    clean_alts = [str(a).strip() for a in edits["alt_texts"]]
                    meta["alt_texts"] = clean_alts
                    editor_fields["alt_texts"] = clean_alts

            # Ensure YouTube targets always keep tags synced with youtube_tags
            if is_youtube and "youtube_tags" in meta and "tags" not in meta:
                meta["tags"] = list(meta["youtube_tags"])
            elif is_youtube and "tags" in meta and "youtube_tags" not in meta:
                meta["youtube_tags"] = list(meta["tags"])

            existing["spec_key"] = spec_key
            existing["label"] = spec.label if spec else existing.get("label", spec_key)
            existing["generated_metadata"] = meta
            existing["editor_fields"] = editor_fields
            generated_targets[spec_key] = existing

            target_row = db.execute(
                select(PostTarget).where(
                    PostTarget.post_id == post_uuid, PostTarget.spec_key == spec_key
                )
            ).scalar_one_or_none()
            if target_row is None:
                target_row = PostTarget(
                    post_id=post_uuid,
                    spec_key=spec_key,
                    custom_caption=str(editor_fields.get("caption", "")),
                    generated_metadata=meta,
                    seo_score=int(existing.get("seo_score", 0)) if existing.get("seo_score") is not None else None,
                    publish_status="approved",
                )
                db.add(target_row)
            else:
                # Preserve existing seo_score & critic_feedback on PostTarget
                target_row.custom_caption = str(editor_fields.get("caption", ""))
                target_row.generated_metadata = meta
                target_row.publish_status = "approved"

        if post is not None:
            post.status = "approved"
        db.commit()
    finally:
        db.close()

    _emit(
        "finalizing",
        "completed",
        "Approved copy saved to Neon. Ready for Stage 6 publishing.",
        {"status": "approved", "target_count": len(generated_targets)},
    )
    return {
        "generated_targets": generated_targets,
        "final_status": "approved",
    }


def build_parent_graph(checkpointer: Optional[BaseCheckpointSaver] = None):
    """Compile the Stage 4 Master Pipeline graph with the supplied durable checkpointer."""
    builder = StateGraph(MasterPipelineState)
    builder.add_node("ingest_node", ingest_node)
    builder.add_node("research_node", research_node)
    builder.add_node("strategy_node", strategy_node)
    builder.add_node("human_approval", human_approval_node)
    builder.add_node("prepare_regeneration_node", prepare_regeneration_node)
    builder.add_node("finalize_approved_node", finalize_approved_node)

    builder.add_edge(START, "ingest_node")
    builder.add_conditional_edges(
        "ingest_node",
        route_after_ingestion,
        {
            "research_node": "research_node",
            "__end__": END,
        },
    )
    builder.add_edge("research_node", "strategy_node")
    builder.add_edge("strategy_node", "human_approval")
    builder.add_conditional_edges(
        "human_approval",
        route_after_approval,
        {
            "prepare_regeneration_node": "prepare_regeneration_node",
            "finalize_approved_node": "finalize_approved_node",
        },
    )
    builder.add_edge("prepare_regeneration_node", "strategy_node")
    builder.add_edge("finalize_approved_node", END)

    return builder.compile(checkpointer=checkpointer)
