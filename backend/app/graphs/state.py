"""Shared Pydantic schemas and LangGraph TypedDict state for Stage 2 Video Ingestion."""

from typing import Any, Dict, List, Literal, Optional, TypedDict
from app.specs.outputs import AIOutput
from pydantic import BaseModel, Field


class ChapterBeat(BaseModel):
    timestamp: str = Field(..., description="Timestamp formatted as MM:SS or HH:MM:SS (starting at 00:00)")
    start_sec: float = Field(..., ge=0.0, description="Start time in seconds")
    title: str = Field(..., description="Short, punchy chapter or beat title")
    summary: str = Field(..., description="1-sentence summary of what happens in this beat")


# What the AI writes about a video. The transcript, duration and aspect ratio are added in code:
# making the AI copy a long transcript back cut off or broke its answer and stopped the pipeline.
class VideoBrief(AIOutput):
    core_thesis: str = Field(..., description="2-3 sentences explaining what the video is about")
    niche_category: str = Field(..., description="Primary content niche (e.g. Tech Review, Travel Vlog, SaaS)")
    target_audience: str = Field(..., description="Who this video is aimed at")
    tone: str = Field(..., description="Delivery tone (e.g. Energetic, Educational, Casual Hinglish)")
    detected_hooks: List[str] = Field(
        default_factory=list,
        description="Opening spoken hook(s) and key retention hooks from the video",
    )
    key_points: List[str] = Field(
        default_factory=list,
        description="3-7 concrete takeaways or talking points covered in the video",
    )
    chapters: List[ChapterBeat] = Field(
        default_factory=list,
        description="Chronological chapters starting at 00:00 for videos >= 60s (can be empty for short clips)",
    )
    candidate_keywords: List[str] = Field(
        default_factory=list,
        description="5-10 search/topic keywords extracted from the speech or visual content (no # prefixes)",
    )


class ContentBrief(VideoBrief):
    transcript_text: str = Field(..., description="Cleaned, readable transcript of the video")
    duration_sec: Optional[float] = None
    aspect_ratio: Optional[str] = None
    # Workflow 2A (Image & Carousel) optional fields
    ocr_text: Optional[str] = Field(
        default=None,
        description="Combined visible on-screen text read from images/slides",
    )
    visual_highlights: List[str] = Field(
        default_factory=list,
        description="Notable visual elements, subjects, colors, and layout cues",
    )
    alt_texts: List[str] = Field(
        default_factory=list,
        description="Ordered accessibility alt-text strings, one per slide/image",
    )


class VideoGateOutput(AIOutput):
    verdict: Literal["good", "bad_transcript", "no_speech"] = Field(
        ...,
        description="Quality gate verdict: 'good' if understandable, 'bad_transcript' if garbled, 'no_speech' if silent/music-only",
    )
    reason: str = Field(..., description="Brief explanation of why this verdict was chosen")
    content_brief: Optional[VideoBrief] = Field(
        default=None,
        description="Populated with the full brief when verdict == 'good'",
    )


class VideoIngestionState(TypedDict, total=False):
    # Inputs
    post_id: str
    asset_id: str
    media_source: str
    language: str
    duration_sec: Optional[float]
    aspect_ratio: Optional[str]
    post_type: str
    user_instructions: Optional[str]  # creator's focus/angle: steers the brief's emphasis

    # Working fields
    work_dir: str
    audio_chunks: List[Dict[str, Any]]
    transcript_segments: List[Dict[str, Any]]
    raw_transcript: str
    asr_model_override: Optional[str]
    retry_count: int
    asr_model_used: str
    audio_size_bytes: int
    chunk_count: int

    # Outputs & telemetry
    verdict: Literal["good", "bad_transcript", "no_speech"]
    verdict_reason: str
    content_brief: Optional[Dict[str, Any]]
    llm_telemetry: Dict[str, Any]
    timings_ms: Dict[str, int]
    user_action_required: Optional[str]


# --------------------------------------------------------------------------- #
# Workflow 2A: Image & Carousel Ingestion Schemas & State
# --------------------------------------------------------------------------- #
class SlideAnalysis(AIOutput):
    slide_index: int = Field(..., ge=1, description="1-based slide index in the carousel")
    visual_summary: str = Field(..., description="Concise summary of the visual scene/layout")
    ocr_text: str = Field(default="", description="Exact readable on-screen text in this slide")
    alt_text: str = Field(..., description="Accessible alt-text description for this slide")
    hook_or_takeaway: str = Field(..., description="Main headline, hook, or takeaway of this slide")


class BatchSlideOutput(AIOutput):
    slides: List[SlideAnalysis] = Field(default_factory=list)


class ImageGateOutput(AIOutput):
    verdict: Literal["good", "unreadable"] = Field(
        ...,
        description="'good' if images are readable/understandable; 'unreadable' only if blank/corrupted/unintelligible",
    )
    reason: str = Field(..., description="Brief explanation of the verdict")
    content_brief: Optional[ContentBrief] = Field(
        default=None,
        description="Populated with the full ContentBrief when verdict == 'good'",
    )


class ImageIngestionState(TypedDict, total=False):
    # Inputs
    post_id: str
    asset_ids: List[str]
    media_sources: List[Dict[str, Any]]  # ordered [{asset_id, source, filename, sort_order}]
    language: str
    user_instructions: Optional[str]
    post_type: str

    # Working fields
    prepared_images: List[Dict[str, Any]]
    batch_analyses: List[Dict[str, Any]]
    batch_count: int
    total_compressed_bytes: int

    # Outputs & telemetry
    verdict: Literal["good", "unreadable"]
    verdict_reason: str
    content_brief: Optional[Dict[str, Any]]
    llm_telemetry: Dict[str, Any]
    timings_ms: Dict[str, int]


# --------------------------------------------------------------------------- #
# Stage 3 — Workflow 3A: SEO & Packaging Playbook Research Schemas & State
# --------------------------------------------------------------------------- #
class PlannedQueries(AIOutput):
    platform_seo_query: str = Field(
        ...,
        description="Concise 4-8 word query for current-year title, description, caption, and hashtag best practices for the selected placement(s)",
    )
    packaging_templates_query: str = Field(
        ...,
        description="Concise 4-8 word query for high-CTR title formulas, opening hooks, and caption structures for the content's niche_category and post_type",
    )
    instruction_approach_query: Optional[str] = Field(
        default=None,
        description="Optional 4-8 word query ONLY when user_instructions specifies a distinct copywriting angle, CTA style, language style, or audience packaging goal (NEVER for topic facts)",
    )
    rationale: str = Field(..., description="Brief explanation of why these packaging research queries were chosen")


class ResearchSource(BaseModel):
    title: str
    url: str
    snippet: str = ""
    provider: str = "wigolo"


class ResearchContext(AIOutput):
    playbook_mode: str = Field(
        default="seo_packaging",
        description="Playbook mode identifier ('seo_packaging')",
    )
    title_formulas: List[str] = Field(
        default_factory=list,
        description="Concrete, reusable title/headline templates suited to the target placements and niche",
    )
    description_structure: List[str] = Field(
        default_factory=list,
        description="How to structure descriptions/captions: first-line hook placement, keyword integration, spacing/chapters, and CTA placement",
    )
    hashtag_and_tag_strategy: List[str] = Field(
        default_factory=list,
        description="Current-year optimal hashtag counts, topic vs. niche hashtag mix, placement, and tag usage per target platform",
    )
    hook_and_cta_patterns: List[str] = Field(
        default_factory=list,
        description="Above-the-fold opening lines, curiosity framing, and comment/pinned-comment CTA approaches",
    )
    things_to_avoid: List[str] = Field(
        default_factory=list,
        description="Outdated folklore, over-tagging, clickbait mismatches, truncation mistakes, or spam triggers",
    )
    competitor_structural_takeaways: List[str] = Field(
        default_factory=list,
        description="Structural/packaging patterns only from any pasted Competitor / Reference URLs (empty if no URLs were pasted)",
    )
    sources: List[ResearchSource] = Field(default_factory=list)


class WebResearchState(TypedDict, total=False):
    # Inputs
    post_id: str
    post_type: str
    content_brief: Dict[str, Any]
    user_instructions: Optional[str]
    competitor_refs: List[str]
    target_placements: List[str]
    language: str
    search_cfg: Dict[str, Any]  # Plain JSON/msgpack-safe SearchSetting snapshot

    # Working fields
    planned_queries: List[str]
    planned_queries_obj: Dict[str, Any]
    query_plan_rationale: str
    raw_hits: List[Dict[str, Any]]
    fetched_refs: List[Dict[str, Any]]

    # Outputs & telemetry
    research_context: Dict[str, Any]
    search_provider_used: str
    fallback_triggered: bool
    fallback_reason: Optional[str]
    llm_telemetry: Dict[str, Any]
    timings_ms: Dict[str, int]


# --------------------------------------------------------------------------- #
# Stage 4: Unified Master Pipeline State (100% JSON / Strict-Msgpack Safe)
# --------------------------------------------------------------------------- #
class MasterPipelineState(TypedDict, total=False):
    # Inputs (strictly primitives / dicts / lists — no UUID, Path, or ORM instances)
    post_id: str
    thread_id: str
    asset_ids: List[str]
    post_type: str
    target_placements: List[str]
    language: str
    user_instructions: str
    competitor_refs: List[str]
    # Saved competitor channels for this run: None = all enabled, [] = none.
    competitor_channel_ids: Optional[List[str]]
    force_refresh_playbook: bool
    skip_ingestion: bool

    # Pipeline outputs
    ingestion_verdict: str
    ingestion_reason: Optional[str]
    user_action_required: Optional[str]
    content_brief: Optional[Dict[str, Any]]
    ingestion_telemetry: Dict[str, Any]
    planned_queries: Optional[Dict[str, Any]]
    research_context: Optional[Dict[str, Any]]
    research_telemetry: Dict[str, Any]
    generated_targets: Dict[str, Dict[str, Any]]
    strategy_telemetry: Dict[str, Any]

    # HITL & control fields
    pipeline_halted: bool
    regeneration_count: int
    regeneration_feedback: Optional[str]
    approval_decision: Optional[Dict[str, Any]]
    final_status: str
