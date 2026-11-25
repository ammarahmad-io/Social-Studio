"""Shared Pydantic schemas and LangGraph TypedDict state for Stage 2 Video Ingestion."""

from typing import Any, Dict, List, Literal, Optional, TypedDict
from pydantic import BaseModel, Field


class ChapterBeat(BaseModel):
    timestamp: str = Field(..., description="Timestamp formatted as MM:SS or HH:MM:SS (starting at 00:00)")
    start_sec: float = Field(..., ge=0.0, description="Start time in seconds")
    title: str = Field(..., description="Short, punchy chapter or beat title")
    summary: str = Field(..., description="1-sentence summary of what happens in this beat")


class ContentBrief(BaseModel):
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
    transcript_text: str = Field(..., description="Cleaned, readable transcript of the video")
    candidate_keywords: List[str] = Field(
        default_factory=list,
        description="5-10 search/topic keywords extracted from the speech or visual content (no # prefixes)",
    )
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


class VideoGateOutput(BaseModel):
    verdict: Literal["good", "bad_transcript", "no_speech"] = Field(
        ...,
        description="Quality gate verdict: 'good' if understandable, 'bad_transcript' if garbled, 'no_speech' if silent/music-only",
    )
    reason: str = Field(..., description="Brief explanation of why this verdict was chosen")
    content_brief: Optional[ContentBrief] = Field(
        default=None,
        description="Populated with the full ContentBrief when verdict == 'good'",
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
class SlideAnalysis(BaseModel):
    slide_index: int = Field(..., ge=1, description="1-based slide index in the carousel")
    visual_summary: str = Field(..., description="Concise summary of the visual scene/layout")
    ocr_text: str = Field(default="", description="Exact readable on-screen text in this slide")
    alt_text: str = Field(..., description="Accessible alt-text description for this slide")
    hook_or_takeaway: str = Field(..., description="Main headline, hook, or takeaway of this slide")


class BatchSlideOutput(BaseModel):
    slides: List[SlideAnalysis] = Field(default_factory=list)


class ImageGateOutput(BaseModel):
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
# Stage 3 — Workflow 3A: Web Research Schemas & State
# --------------------------------------------------------------------------- #
class PlannedQueries(BaseModel):
    topic_query: str = Field(
        ...,
        description="Concise 4-8 word keyword search query for fresh facts, official naming, and current context",
    )
    platform_angle_query: str = Field(
        ...,
        description="Concise 4-8 word keyword query for high-performing titles, hooks, or post structures on selected platforms",
    )
    instruction_query: Optional[str] = Field(
        default=None,
        description="Optional concise 4-8 word keyword query only when user_instructions adds a distinct angle, product, or audience",
    )
    rationale: str = Field(..., description="Brief explanation of why these search queries were chosen")


class ResearchSource(BaseModel):
    title: str
    url: str
    snippet: str = ""
    provider: str = "wigolo"


class ResearchContext(BaseModel):
    fresh_facts: List[str] = Field(
        default_factory=list,
        description="Up-to-date facts, exact official product names, or developments found online",
    )
    winning_angles_and_hooks: List[str] = Field(
        default_factory=list,
        description="Proven title patterns, curiosity hooks, and framing angles observed in search results",
    )
    trending_keywords: List[str] = Field(
        default_factory=list,
        description="Clean multi-word SEO keywords/phrases (NO # prefixes)",
    )
    platform_best_practices: List[str] = Field(
        default_factory=list,
        description="Post-upload packaging, copywriting, metadata, and discoverability tactics only (no filming/editing advice)",
    )
    competitor_takeaways: List[str] = Field(
        default_factory=list,
        description="Insights extracted from any pasted Competitor / Reference URLs",
    )
    sources: List[ResearchSource] = Field(default_factory=list)


class WebResearchState(TypedDict, total=False):
    # Inputs
    post_id: str
    content_brief: Dict[str, Any]
    user_instructions: Optional[str]
    competitor_refs: List[str]
    target_placements: List[str]
    language: str
    search_cfg: Any  # SearchSetting instance passed at runtime

    # Working fields
    planned_queries: List[str]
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
