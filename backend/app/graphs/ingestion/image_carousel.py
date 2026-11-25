"""Stage 2 (Workflow 2A): LangGraph Image & Carousel Ingestion Subgraph.

Pipeline:
  prepare_images_node
      |-- (1..3 images) -> analyze_direct_node -> END
      +-- (4+ images)   -> extract_batches_node -> synthesize_carousel_node -> END
"""

import json
import logging
import time
from typing import Any, Dict, List, Literal, Optional

from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.graph import END, START, StateGraph

from app.config import settings
from app.graphs.state import (
    BatchSlideOutput,
    ImageGateOutput,
    ImageIngestionState,
)
from app.services.llm import (
    invoke_structured_with_telemetry,
    invoke_vision_structured_with_telemetry,
)
from app.services.vision_prep import prepare_image_for_vision

logger = logging.getLogger(__name__)

DIRECT_VISION_SYSTEM_PROMPT = """You are the Image & Carousel Ingestion agent for Social Studio.
You receive 1 to 3 ordered social media images/slides along with language preference and optional creator instructions.

Analyze the image(s) and return a structured ImageGateOutput:
1. verdict = "good":
   - Choose this whenever the image(s) are visible and understandable.
   - Extract all readable on-screen text (OCR) accurately — handling English, Hinglish, or Urdu-English text cleanly.
   - Populate `content_brief`:
     * `core_thesis`: 2-3 clear sentences explaining the main message/story of the image or mini-carousel.
     * `detected_hooks`: Main visual hook (Slide 1 headline or primary focal subject) and attention drivers.
     * `key_points`: 3-7 concrete takeaways or value points shown across the image(s).
     * `chapters`: leave empty (`[]`) for images/carousels.
     * `ocr_text`: combined visible on-screen text read from the image(s).
     * `transcript_text`: set to the extracted OCR and visual narrative summary so downstream SEO has full text context.
     * `visual_highlights`: notable visual elements, subjects, colors, typography, or layout cues.
     * `alt_texts`: ordered accessibility alt-text descriptions, strictly ONE per image in slide order.
     * `candidate_keywords`: 5-10 clean SEO keywords/phrases (NO `#` prefixes).
2. verdict = "unreadable":
   - Choose this ONLY if ALL images are completely blank, corrupted, or unintelligible.
   - Leave `content_brief = null`.
"""

BATCH_VISION_SYSTEM_PROMPT = """You are extracting slide-by-slide visual & OCR details for a multi-slide social media carousel.
You will receive a batch of up to 3 slides with their exact 1-based slide numbers.
Return a BatchSlideOutput with one SlideAnalysis per slide in the exact slide_index order provided:
- `slide_index`: exact 1-based slide number from the prompt.
- `visual_summary`: concise description of the scene, graphics, colors, and layout.
- `ocr_text`: exact readable on-screen text (English / Hinglish / Urdu-English).
- `alt_text`: clear accessibility alt-text for this slide.
- `hook_or_takeaway`: the headline, hook, or main takeaway of this slide.
"""

CAROUSEL_SYNTHESIS_SYSTEM_PROMPT = """You are the Carousel Synthesis agent for Social Studio.
You receive ordered JSON SlideAnalysis records extracted from a multi-slide carousel (4+ slides), plus language preference and optional creator instructions.

Synthesize the full narrative arc from Slide 1 (hook) through the middle value slides to the final CTA slide, and return a structured ImageGateOutput:
1. verdict = "good":
   - Populate `content_brief` with:
     * `core_thesis`: 2-3 sentences capturing the overall carousel story arc and value proposition.
     * `detected_hooks`: Slide 1 headline/hook and key retention hooks.
     * `key_points`: 3-7 concrete takeaways across the slides.
     * `chapters`: leave empty (`[]`).
     * `ocr_text`: combined ordered on-screen text across all slides.
     * `transcript_text`: cohesive narrative summary + OCR text across all slides.
     * `visual_highlights`: visual style, branding, colors, and layout cues.
     * `alt_texts`: ordered list of accessibility alt-text strings (1 per slide, preserving slide order).
     * `candidate_keywords`: 5-10 clean SEO keywords (NO `#` prefixes).
2. verdict = "unreadable":
   - Choose this ONLY if all slides were blank/corrupted/unintelligible. Leave `content_brief = null`.
"""


def _build_vision_human_message(
    text_prompt: str, images: List[Dict[str, Any]]
) -> HumanMessage:
    content: List[Dict[str, Any]] = [{"type": "text", "text": text_prompt}]
    for img in images:
        content.append(
            {
                "type": "image_url",
                "image_url": {"url": img["data_uri"]},
            }
        )
    return HumanMessage(content=content)


def _normalize_keywords(keywords: List[str]) -> List[str]:
    return [kw.lstrip("#").strip() for kw in keywords if kw and kw.lstrip("#").strip()]


def prepare_images_node(state: ImageIngestionState) -> Dict[str, Any]:
    """Node 1: Order by sort_order, resize/normalize via Pillow, and encode to base64 data URIs."""
    t0 = time.perf_counter()
    ordered_sources = sorted(
        state.get("media_sources") or [],
        key=lambda item: int(item.get("sort_order", 0)),
    )

    prepared: List[Dict[str, Any]] = []
    total_bytes = 0
    for idx, item in enumerate(ordered_sources, start=1):
        img_info = prepare_image_for_vision(
            item["source"],
            max_dim=settings.VISION_MAX_IMAGE_DIM,
            quality=settings.VISION_JPEG_QUALITY,
        )
        total_bytes += int(img_info["compressed_bytes"])
        prepared.append(
            {
                "slide_index": idx,
                "asset_id": item.get("asset_id"),
                "filename": item.get("filename", f"slide_{idx}.jpg"),
                **img_info,
            }
        )

    timings = dict(state.get("timings_ms") or {})
    timings["prepare_images_ms"] = int((time.perf_counter() - t0) * 1000)

    return {
        "prepared_images": prepared,
        "total_compressed_bytes": total_bytes,
        "timings_ms": timings,
    }


def route_by_image_count(
    state: ImageIngestionState,
) -> Literal["analyze_direct_node", "extract_batches_node"]:
    """Route 1-3 images to single-call direct vision; 4+ images to 3-slide batching + synthesis."""
    prepared = state.get("prepared_images") or []
    if len(prepared) <= settings.VISION_MAX_IMAGES_PER_BATCH:
        return "analyze_direct_node"
    return "extract_batches_node"


def analyze_direct_node(state: ImageIngestionState) -> Dict[str, Any]:
    """Path A (1-3 images): Single multimodal Vision call returning ImageGateOutput."""
    prepared = state.get("prepared_images") or []
    timings = dict(state.get("timings_ms") or {})

    if not prepared:
        return {
            "verdict": "unreadable",
            "verdict_reason": "No images were provided for ingestion.",
            "content_brief": None,
            "batch_count": 0,
            "llm_telemetry": {
                "llm_provider": "none",
                "llm_model": "none",
                "fallback_triggered": False,
                "fallback_reason": None,
                "latency_ms": 0,
            },
            "timings_ms": timings,
        }

    slide_list = ", ".join(
        f"Slide {img['slide_index']} ({img['filename']}, {img['width']}x{img['height']})"
        for img in prepared
    )
    instructions_line = (
        f"- creator_instructions: {state['user_instructions']}\n"
        if state.get("user_instructions")
        else ""
    )
    user_prompt = (
        f"Analyze the following {len(prepared)} ordered image(s):\n"
        f"- slides: {slide_list}\n"
        f"- language_preference: {state.get('language', 'auto')}\n"
        f"- post_type: {state.get('post_type', 'image_carousel')}\n"
        f"{instructions_line}"
        "Provide one alt_text per slide in order, clean SEO keywords without '#', and accurate OCR."
    )

    messages = [
        SystemMessage(content=DIRECT_VISION_SYSTEM_PROMPT),
        _build_vision_human_message(user_prompt, prepared),
    ]
    gate_output, telemetry = invoke_vision_structured_with_telemetry(
        ImageGateOutput, messages
    )
    timings["vision_ms"] = int(telemetry.get("latency_ms", 0))

    brief_dict: Optional[Dict[str, Any]] = None
    if gate_output.verdict == "good" and gate_output.content_brief is not None:
        brief = gate_output.content_brief
        brief.chapters = []
        brief.candidate_keywords = _normalize_keywords(brief.candidate_keywords)
        if not brief.transcript_text and brief.ocr_text:
            brief.transcript_text = brief.ocr_text
        brief_dict = brief.model_dump()

    return {
        "verdict": gate_output.verdict,
        "verdict_reason": gate_output.reason,
        "content_brief": brief_dict,
        "batch_count": 1,
        "llm_telemetry": telemetry,
        "timings_ms": timings,
    }


def extract_batches_node(state: ImageIngestionState) -> Dict[str, Any]:
    """Path B Step 1 (4+ images): Extract SlideAnalysis in chunks of VISION_MAX_IMAGES_PER_BATCH."""
    prepared = state.get("prepared_images") or []
    batch_size = max(1, settings.VISION_MAX_IMAGES_PER_BATCH)
    timings = dict(state.get("timings_ms") or {})

    all_slides: List[Dict[str, Any]] = []
    batch_count = 0
    total_vision_ms = 0
    last_telemetry: Dict[str, Any] = {
        "llm_provider": "agnes",
        "llm_model": settings.AGNES_VISION_MODEL,
        "fallback_triggered": False,
        "fallback_reason": None,
        "latency_ms": 0,
    }

    for start_idx in range(0, len(prepared), batch_size):
        batch = prepared[start_idx : start_idx + batch_size]
        batch_count += 1
        slide_nums = [img["slide_index"] for img in batch]
        slide_desc = ", ".join(
            f"Slide {img['slide_index']} ({img['filename']})" for img in batch
        )
        prompt = (
            f"Carousel batch {batch_count}: extract SlideAnalysis for slides {slide_nums} "
            f"({slide_desc}) out of {len(prepared)} total slides.\n"
            f"Language preference: {state.get('language', 'auto')}."
        )
        messages = [
            SystemMessage(content=BATCH_VISION_SYSTEM_PROMPT),
            _build_vision_human_message(prompt, batch),
        ]
        batch_out, tel = invoke_vision_structured_with_telemetry(BatchSlideOutput, messages)
        total_vision_ms += int(tel.get("latency_ms", 0))
        if tel.get("fallback_triggered") or not last_telemetry.get("fallback_triggered"):
            last_telemetry = tel

        for slide in batch_out.slides:
            all_slides.append(slide.model_dump())

    all_slides.sort(key=lambda s: int(s.get("slide_index", 0)))
    timings["vision_batches_ms"] = total_vision_ms
    last_telemetry["latency_ms"] = total_vision_ms

    return {
        "batch_analyses": all_slides,
        "batch_count": batch_count,
        "llm_telemetry": last_telemetry,
        "timings_ms": timings,
    }


def synthesize_carousel_node(state: ImageIngestionState) -> Dict[str, Any]:
    """Path B Step 2: Text-only synthesis of ordered SlideAnalysis records into one ContentBrief."""
    analyses = state.get("batch_analyses") or []
    timings = dict(state.get("timings_ms") or {})
    prev_tel = dict(state.get("llm_telemetry") or {})

    instructions_block = (
        f"\nCreator Instructions:\n{state['user_instructions']}\n"
        if state.get("user_instructions")
        else ""
    )
    user_prompt = (
        f"Carousel Metadata:\n"
        f"- total_slides: {len(state.get('prepared_images') or analyses)}\n"
        f"- language_preference: {state.get('language', 'auto')}\n"
        f"- post_type: {state.get('post_type', 'image_carousel')}\n"
        f"{instructions_block}\n"
        f"Ordered Slide Analyses (JSON):\n{json.dumps(analyses, ensure_ascii=False, indent=2)}"
    )

    messages = [
        SystemMessage(content=CAROUSEL_SYNTHESIS_SYSTEM_PROMPT),
        HumanMessage(content=user_prompt),
    ]
    gate_output, synth_tel = invoke_structured_with_telemetry(ImageGateOutput, messages)
    timings["synthesis_ms"] = int(synth_tel.get("latency_ms", 0))

    brief_dict: Optional[Dict[str, Any]] = None
    if gate_output.verdict == "good" and gate_output.content_brief is not None:
        brief = gate_output.content_brief
        brief.chapters = []
        brief.candidate_keywords = _normalize_keywords(brief.candidate_keywords)
        if not brief.alt_texts and analyses:
            brief.alt_texts = [s.get("alt_text", "") for s in analyses if s.get("alt_text")]
        if not brief.ocr_text and analyses:
            brief.ocr_text = "\n".join(
                f"[Slide {s.get('slide_index')}] {s.get('ocr_text', '').strip()}"
                for s in analyses
                if str(s.get("ocr_text", "")).strip()
            )
        if not brief.transcript_text and brief.ocr_text:
            brief.transcript_text = brief.ocr_text
        brief_dict = brief.model_dump()

    combined_fallback = bool(
        prev_tel.get("fallback_triggered") or synth_tel.get("fallback_triggered")
    )
    combined_tel = {
        "llm_provider": "groq_fallback" if combined_fallback else synth_tel.get("llm_provider", "agnes"),
        "llm_model": prev_tel.get("llm_model") if prev_tel.get("fallback_triggered") else synth_tel.get("llm_model", settings.AGNES_MODEL),
        "fallback_triggered": combined_fallback,
        "fallback_reason": prev_tel.get("fallback_reason") or synth_tel.get("fallback_reason"),
        "latency_ms": int(prev_tel.get("latency_ms", 0)) + int(synth_tel.get("latency_ms", 0)),
    }

    return {
        "verdict": gate_output.verdict,
        "verdict_reason": gate_output.reason,
        "content_brief": brief_dict,
        "llm_telemetry": combined_tel,
        "timings_ms": timings,
    }


def build_image_carousel_subgraph():
    """Compile the Image & Carousel ingestion subgraph with checkpointer=None."""
    builder = StateGraph(ImageIngestionState)
    builder.add_node("prepare_images_node", prepare_images_node)
    builder.add_node("analyze_direct_node", analyze_direct_node)
    builder.add_node("extract_batches_node", extract_batches_node)
    builder.add_node("synthesize_carousel_node", synthesize_carousel_node)

    builder.add_edge(START, "prepare_images_node")
    builder.add_conditional_edges(
        "prepare_images_node",
        route_by_image_count,
        {
            "analyze_direct_node": "analyze_direct_node",
            "extract_batches_node": "extract_batches_node",
        },
    )
    builder.add_edge("analyze_direct_node", END)
    builder.add_edge("extract_batches_node", "synthesize_carousel_node")
    builder.add_edge("synthesize_carousel_node", END)

    return builder.compile(checkpointer=None)


image_carousel_graph = build_image_carousel_subgraph()


def run_image_ingestion(
    *,
    post_id: str,
    asset_ids: List[str],
    media_sources: List[Dict[str, Any]],
    language: str = "auto",
    user_instructions: Optional[str] = None,
    post_type: str = "image_carousel",
) -> Dict[str, Any]:
    """Execute the image/carousel ingestion subgraph and return verdict, brief, and telemetry."""
    t0 = time.perf_counter()
    initial_state: ImageIngestionState = {
        "post_id": post_id,
        "asset_ids": asset_ids,
        "media_sources": media_sources,
        "language": language,
        "user_instructions": user_instructions,
        "post_type": post_type,
        "timings_ms": {},
    }
    final_state = image_carousel_graph.invoke(initial_state)

    timings = dict(final_state.get("timings_ms") or {})
    timings["total_ms"] = int((time.perf_counter() - t0) * 1000)
    final_state["timings_ms"] = timings
    return dict(final_state)
