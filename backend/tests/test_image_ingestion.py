"""Stage 2 (Workflow 2A) automated pytest suite: 5 fast, mocked/CI-safe tests."""

import base64
import io
from pathlib import Path
from typing import Any, List
from unittest.mock import MagicMock

import httpx
import openai
import pytest
from langchain_core.runnables import RunnableLambda
from PIL import Image

from app.config import settings
from app.graphs.ingestion.image_carousel import run_image_ingestion
from app.graphs.state import (
    BatchSlideOutput,
    ContentBrief,
    ImageGateOutput,
    SlideAnalysis,
)
from app.services import llm as llm_service
from app.services.vision_prep import prepare_image_for_vision


def _create_synthetic_image(
    path: Path, size: tuple[int, int] = (800, 1000), mode: str = "RGB", color: Any = (40, 120, 220)
) -> Path:
    img = Image.new(mode, size, color)
    img.save(path)
    return path


def _sample_image_brief(slide_count: int = 2) -> ContentBrief:
    return ContentBrief(
        core_thesis="A crisp carousel showing how creators automate multi-platform SEO with Social Studio.",
        niche_category="Creator Tools & AI",
        target_audience="YouTube & Instagram Creators",
        tone="Direct and visual",
        detected_hooks=["Stop spending 2 hours writing captions for every platform"],
        key_points=[
            "Upload once and validate against every platform rule",
            "Auto-extract OCR and visual highlights across slides",
            "Generate SEO-optimized copy tailored per placement",
        ],
        chapters=[],
        transcript_text="Slide 1: Stop spending 2 hours writing captions. Slide 2: Automate with Social Studio.",
        candidate_keywords=["social studio", "carousel seo", "creator workflow", "ai captions", "instagram carousel"],
        ocr_text="Slide 1: Stop spending 2 hours writing captions\nSlide 2: Automate with Social Studio",
        visual_highlights=["Dark navy slide background", "Bold white sans-serif typography"],
        alt_texts=[f"Slide {i} graphic explaining step {i}" for i in range(1, slide_count + 1)],
    )


def _make_openai_429() -> openai.RateLimitError:
    request = httpx.Request("POST", "https://apihub.agnes-ai.com/v1/chat/completions")
    response = httpx.Response(status_code=429, request=request)
    return openai.RateLimitError(
        message="Agnes Vision 429 rate limit exceeded",
        response=response,
        body={"error": {"message": "Rate limit exceeded"}},
    )


# --------------------------------------------------------------------------- #
# 1. Vision Prep Resizes Large RGBA PNG to <= 1280px RGB JPEG Base64 URI
# --------------------------------------------------------------------------- #
def test_vision_prep_resizes_large_rgba_png(tmp_path: Path) -> None:
    png_path = _create_synthetic_image(
        tmp_path / "large_rgba.png", size=(2400, 1600), mode="RGBA", color=(255, 100, 50, 128)
    )

    prepared = prepare_image_for_vision(str(png_path), max_dim=1280, quality=82)

    assert prepared["data_uri"].startswith("data:image/jpeg;base64,")
    assert max(prepared["width"], prepared["height"]) <= 1280
    assert prepared["width"] == 1280
    assert prepared["height"] == 853
    assert prepared["compressed_bytes"] > 0

    b64_payload = prepared["data_uri"].split(",", 1)[1]
    decoded = Image.open(io.BytesIO(base64.b64decode(b64_payload)))
    assert decoded.format == "JPEG"
    assert decoded.mode == "RGB"


# --------------------------------------------------------------------------- #
# 2. Direct Single Vision Call for 1-3 Images (0 Text Synthesis Calls)
# --------------------------------------------------------------------------- #
def test_image_graph_direct_single_call_for_three_or_fewer_images(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    img1 = _create_synthetic_image(tmp_path / "slide1.jpg")
    img2 = _create_synthetic_image(tmp_path / "slide2.jpg")

    vision_spy = MagicMock(
        return_value=(
            ImageGateOutput(
                verdict="good",
                reason="Both slides are sharp and readable.",
                content_brief=_sample_image_brief(slide_count=2),
            ),
            {
                "llm_provider": "agnes",
                "llm_model": settings.AGNES_VISION_MODEL,
                "fallback_triggered": False,
                "fallback_reason": None,
                "latency_ms": 180,
            },
        )
    )
    text_synth_spy = MagicMock()

    monkeypatch.setattr(
        "app.graphs.ingestion.image_carousel.invoke_vision_structured_with_telemetry",
        vision_spy,
    )
    monkeypatch.setattr(
        "app.graphs.ingestion.image_carousel.invoke_structured_with_telemetry",
        text_synth_spy,
    )

    final_state = run_image_ingestion(
        post_id="post-img-1",
        asset_ids=["a1", "a2"],
        media_sources=[
            {"asset_id": "a1", "source": str(img1), "filename": "slide1.jpg", "sort_order": 0},
            {"asset_id": "a2", "source": str(img2), "filename": "slide2.jpg", "sort_order": 1},
        ],
        language="english",
    )

    assert vision_spy.call_count == 1
    assert text_synth_spy.call_count == 0
    assert final_state["batch_count"] == 1
    assert final_state["verdict"] == "good"
    assert final_state["content_brief"] is not None
    assert len(final_state["content_brief"]["alt_texts"]) == 2
    assert final_state["content_brief"]["ocr_text"]


# --------------------------------------------------------------------------- #
# 3. Batched Vision (3 + 2) + 1 Text Synthesis Call for 5-Slide Carousel
# --------------------------------------------------------------------------- #
def test_image_graph_batches_five_slide_carousel(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sources = []
    for i in range(1, 6):
        p = _create_synthetic_image(tmp_path / f"slide_{i}.jpg")
        sources.append(
            {"asset_id": f"a{i}", "source": str(p), "filename": f"slide_{i}.jpg", "sort_order": i - 1}
        )

    batch_sizes_seen: List[int] = []

    def _mock_vision(schema: Any, messages: List[Any]) -> Any:
        human_content = messages[1].content
        image_parts = [part for part in human_content if isinstance(part, dict) and part.get("type") == "image_url"]
        batch_sizes_seen.append(len(image_parts))

        start_idx = sum(batch_sizes_seen[:-1]) + 1
        slides = [
            SlideAnalysis(
                slide_index=start_idx + offset,
                visual_summary=f"Visual summary for slide {start_idx + offset}",
                ocr_text=f"Headline {start_idx + offset}",
                alt_text=f"Alt text for slide {start_idx + offset}",
                hook_or_takeaway=f"Takeaway {start_idx + offset}",
            )
            for offset in range(len(image_parts))
        ]
        return BatchSlideOutput(slides=slides), {
            "llm_provider": "agnes",
            "llm_model": settings.AGNES_VISION_MODEL,
            "fallback_triggered": False,
            "fallback_reason": None,
            "latency_ms": 110,
        }

    synth_spy = MagicMock(
        return_value=(
            ImageGateOutput(
                verdict="good",
                reason="Unified 5-slide carousel narrative synthesized.",
                content_brief=_sample_image_brief(slide_count=5),
            ),
            {
                "llm_provider": "agnes",
                "llm_model": settings.AGNES_MODEL,
                "fallback_triggered": False,
                "fallback_reason": None,
                "latency_ms": 130,
            },
        )
    )

    monkeypatch.setattr(
        "app.graphs.ingestion.image_carousel.invoke_vision_structured_with_telemetry",
        _mock_vision,
    )
    monkeypatch.setattr(
        "app.graphs.ingestion.image_carousel.invoke_structured_with_telemetry",
        synth_spy,
    )

    final_state = run_image_ingestion(
        post_id="post-img-5",
        asset_ids=[f"a{i}" for i in range(1, 6)],
        media_sources=sources,
        language="auto",
    )

    assert batch_sizes_seen == [3, 2]
    assert final_state["batch_count"] == 2
    assert synth_spy.call_count == 1
    assert final_state["verdict"] == "good"
    assert final_state["content_brief"] is not None
    assert len(final_state["content_brief"]["alt_texts"]) == 5


# --------------------------------------------------------------------------- #
# 4. Vision LLM Failover to Groq (qwen/qwen3.8-27b) on HTTP 429
# --------------------------------------------------------------------------- #
def test_vision_llm_fallback_to_groq_on_429() -> None:
    expected = ImageGateOutput(
        verdict="good",
        reason="Analyzed via Groq Vision fallback.",
        content_brief=_sample_image_brief(slide_count=1),
    )

    def _failing_agnes_vision(_messages: Any) -> ImageGateOutput:
        raise _make_openai_429()

    def _succeeding_groq_vision(_messages: Any) -> ImageGateOutput:
        return expected

    output, telemetry = llm_service.invoke_vision_structured_with_telemetry(
        ImageGateOutput,
        messages=[{"role": "user", "content": "image payload"}],
        primary_override=RunnableLambda(_failing_agnes_vision),
        fallback_override=RunnableLambda(_succeeding_groq_vision),
    )

    assert output.verdict == "good"
    assert telemetry["fallback_triggered"] is True
    assert telemetry["llm_provider"] == "groq_fallback"
    assert telemetry["llm_model"] == settings.GROQ_FALLBACK_VISION_MODEL
    assert "RateLimitError" in (telemetry["fallback_reason"] or "")


# --------------------------------------------------------------------------- #
# 5. Unreadable Verdict Exits Cleanly with content_brief=None
# --------------------------------------------------------------------------- #
def test_image_graph_unreadable_verdict(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    blank = _create_synthetic_image(tmp_path / "blank.jpg", color=(0, 0, 0))

    monkeypatch.setattr(
        "app.graphs.ingestion.image_carousel.invoke_vision_structured_with_telemetry",
        lambda schema, messages: (
            ImageGateOutput(
                verdict="unreadable",
                reason="Image is completely black with no visible subject or text.",
                content_brief=None,
            ),
            {
                "llm_provider": "agnes",
                "llm_model": settings.AGNES_VISION_MODEL,
                "fallback_triggered": False,
                "fallback_reason": None,
                "latency_ms": 90,
            },
        ),
    )

    final_state = run_image_ingestion(
        post_id="post-img-blank",
        asset_ids=["a-blank"],
        media_sources=[
            {"asset_id": "a-blank", "source": str(blank), "filename": "blank.jpg", "sort_order": 0}
        ],
        language="english",
    )

    assert final_state["verdict"] == "unreadable"
    assert final_state["content_brief"] is None


# --------------------------------------------------------------------------- #
# 6. Preflight Auto-Upscales Small Image (365x547 -> >=400x400) for LinkedIn
# --------------------------------------------------------------------------- #
def test_preflight_auto_optimizes_small_image_for_linkedin(tmp_path: Path) -> None:
    from app.db.models import StorageSetting
    from app.services import storage as st
    from app.services.preflight import run_preflight

    key = "uploads/test-small-linkedin.jpg"
    local_file = st.get_local_path(key)
    _create_synthetic_image(local_file, size=(365, 547), mode="RGB", color=(30, 80, 160))

    cfg = StorageSetting(preferred_provider="local", auto_fallback_to_local=True)
    try:
        report = run_preflight(
            source=str(local_file),
            mime_type="image/jpeg",
            file_size_bytes=local_file.stat().st_size,
            target_specs=["linkedin_post"],
            storage_cfg=cfg,
            storage_provider="local",
            object_key=key,
        )
        assert report["converted"] is not None
        assert report["metadata"]["width"] >= 400
        assert report["metadata"]["height"] >= 400
        assert report["placements"]["linkedin_post"]["passed"] is True
    finally:
        local_file.unlink(missing_ok=True)

