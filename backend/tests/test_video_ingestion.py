"""Stage 2 (Workflow 2B) automated pytest suite: 6 fast, mocked/CI-safe tests."""

import subprocess
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Dict, List
from unittest.mock import MagicMock

import groq
import httpx
import openai
import pytest
from langchain_core.runnables import RunnableLambda

from app.config import settings
from app.graphs.ingestion.video import run_video_ingestion
from app.graphs.state import ChapterBeat, ContentBrief, VideoGateOutput
from app.services import llm as llm_service
from app.services import transcriber


def _sample_content_brief() -> ContentBrief:
    return ContentBrief(
        core_thesis="A complete walkthrough of how to build an AI video SEO pipeline with FastAPI and LangGraph.",
        niche_category="Software Engineering & AI",
        target_audience="Python & Full-Stack Developers",
        tone="Educational and direct",
        detected_hooks=["Stop wasting hours writing social captions manually!"],
        key_points=[
            "Extract lightweight 16 kHz mono MP3 audio with FFmpeg",
            "Route English vs Hinglish speech to the right Whisper model",
            "Use a 3-layer rate limit and fallback shield on structured LLM outputs",
        ],
        chapters=[
            ChapterBeat(
                timestamp="00:00",
                start_sec=0.0,
                title="Hook & Architecture Overview",
                summary="Introduces the two-axis media ingestion pipeline.",
            ),
            ChapterBeat(
                timestamp="00:45",
                start_sec=45.0,
                title="Live Preflight & Whisper Demo",
                summary="Walks through FFmpeg audio stripping and Groq Whisper.",
            ),
        ],
        transcript_text="Stop wasting hours writing social captions manually! Today we build a LangGraph SEO studio.",
        candidate_keywords=["langgraph", "fastapi", "video seo", "groq whisper", "ai workflow"],
    )


def _make_openai_429() -> openai.RateLimitError:
    request = httpx.Request("POST", "https://apihub.agnes-ai.com/v1/chat/completions")
    response = httpx.Response(status_code=429, request=request)
    return openai.RateLimitError(
        message="Rate limit exceeded (20 RPM)",
        response=response,
        body={"error": {"message": "Rate limit exceeded"}},
    )


def _make_groq_429(retry_after: str = "0.01") -> groq.RateLimitError:
    request = httpx.Request("POST", "https://api.groq.com/openai/v1/audio/transcriptions")
    response = httpx.Response(
        status_code=429,
        headers={"retry-after": retry_after},
        request=request,
    )
    return groq.RateLimitError(
        message="Groq Whisper rate limit reached",
        response=response,
        body={"error": {"message": "Rate limit reached"}},
    )


# --------------------------------------------------------------------------- #
# 1. LLM 429 Failover Test (Agnes -> Groq Fallback)
# --------------------------------------------------------------------------- #
def test_llm_fallback_on_429() -> None:
    expected = VideoGateOutput(
        verdict="good",
        reason="Clear spoken tutorial transcript.",
        content_brief=_sample_content_brief(),
    )

    def _failing_agnes(_messages: Any) -> VideoGateOutput:
        raise _make_openai_429()

    def _succeeding_groq(_messages: Any) -> VideoGateOutput:
        return expected

    output, telemetry = llm_service.invoke_structured_with_telemetry(
        VideoGateOutput,
        messages=[{"role": "user", "content": "test transcript"}],
        primary_override=RunnableLambda(_failing_agnes),
        fallback_override=RunnableLambda(_succeeding_groq),
    )

    assert output.verdict == "good"
    assert output.content_brief is not None
    assert telemetry["fallback_triggered"] is True
    assert telemetry["llm_provider"] == "groq_fallback"
    assert "RateLimitError" in (telemetry["fallback_reason"] or "")


# --------------------------------------------------------------------------- #
# 2. Groq Whisper HTTP 429 Retry-After Header Test
# --------------------------------------------------------------------------- #
def test_groq_whisper_retry_after_header(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    dummy_mp3 = tmp_path / "sample.mp3"
    dummy_mp3.write_bytes(b"ID3-fake-mp3-payload")

    sleep_calls: List[float] = []
    monkeypatch.setattr(transcriber.time, "sleep", lambda sec: sleep_calls.append(sec))

    attempts = {"count": 0}

    def _mock_create(**kwargs: Any) -> Any:
        attempts["count"] += 1
        if attempts["count"] == 1:
            raise _make_groq_429(retry_after="0.01")
        return SimpleNamespace(
            text="Hello creators welcome back to the channel where we test Groq Whisper retries.",
            language="en",
            segments=[
                {"start": 0.0, "end": 4.2, "text": "Hello creators welcome back to the channel"},
                {"start": 4.2, "end": 8.0, "text": "where we test Groq Whisper retries."},
            ],
        )

    fake_client = SimpleNamespace(
        audio=SimpleNamespace(transcriptions=SimpleNamespace(create=_mock_create))
    )

    result = transcriber.transcribe_chunks_groq(
        chunks=[{"path": dummy_mp3, "offset_sec": 0.0, "size_bytes": dummy_mp3.stat().st_size}],
        language="english",
        client=fake_client,
    )

    assert attempts["count"] == 2
    assert len(sleep_calls) == 1
    assert sleep_calls[0] == pytest.approx(0.51, rel=1e-2)
    assert "Groq Whisper retries" in result["full_text"]
    assert len(result["segments"]) == 2


# --------------------------------------------------------------------------- #
# 3. Video Ingestion Graph Happy Path Test
# --------------------------------------------------------------------------- #
def test_video_graph_happy_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fake_chunk = tmp_path / "audio_full.mp3"
    fake_chunk.write_bytes(b"fake-mp3")

    monkeypatch.setattr(
        "app.graphs.ingestion.video.extract_audio_tracks",
        lambda source, work_dir: [{"path": fake_chunk, "offset_sec": 0.0, "size_bytes": 12000}],
    )
    monkeypatch.setattr(
        "app.graphs.ingestion.video.transcribe_chunks_groq",
        lambda chunks, language, model_override=None: {
            "model_used": settings.GROQ_WHISPER_PRIMARY_MODEL,
            "full_text": "Stop wasting hours writing social captions manually! Today we build a LangGraph SEO studio.",
            "segments": [
                {
                    "start": 0.0,
                    "end": 6.5,
                    "text": "Stop wasting hours writing social captions manually! Today we build a LangGraph SEO studio.",
                }
            ],
            "detected_language": "en",
            "audio_size_bytes": 12000,
            "chunk_count": 1,
            "latency_ms": 120,
        },
    )
    monkeypatch.setattr(
        "app.graphs.ingestion.video.invoke_structured_with_telemetry",
        lambda schema, messages: (
            VideoGateOutput(
                verdict="good",
                reason="Clear English developer tutorial transcript.",
                content_brief=_sample_content_brief(),
            ),
            {
                "llm_provider": "agnes",
                "llm_model": settings.AGNES_MODEL,
                "fallback_triggered": False,
                "fallback_reason": None,
                "latency_ms": 210,
            },
        ),
    )

    final_state = run_video_ingestion(
        post_id="post-1",
        asset_id="asset-1",
        media_source="dummy.mp4",
        language="english",
        duration_sec=95.0,
        aspect_ratio="16:9",
        post_type="long_video",
    )

    assert final_state["verdict"] == "good"
    assert final_state["retry_count"] == 0
    assert final_state["asr_model_used"] == settings.GROQ_WHISPER_PRIMARY_MODEL
    assert final_state["content_brief"] is not None
    assert final_state["content_brief"]["chapters"][0]["timestamp"] == "00:00"
    assert final_state["content_brief"]["duration_sec"] == 95.0


# --------------------------------------------------------------------------- #
# 4. Bad Transcript Retries Exactly Once With Accurate Model
# --------------------------------------------------------------------------- #
def test_video_graph_bad_transcript_retries_once_with_accurate_model(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_chunk = tmp_path / "audio_full.mp3"
    fake_chunk.write_bytes(b"fake-mp3")

    monkeypatch.setattr(
        "app.graphs.ingestion.video.extract_audio_tracks",
        lambda source, work_dir: [{"path": fake_chunk, "offset_sec": 0.0, "size_bytes": 8000}],
    )

    models_called: List[str] = []

    def _mock_transcribe(chunks: Any, language: str, model_override: str | None = None) -> Dict[str, Any]:
        chosen = model_override or settings.GROQ_WHISPER_PRIMARY_MODEL
        models_called.append(chosen)
        return {
            "model_used": chosen,
            "full_text": "garbled words one two three four five six seven eight",
            "segments": [{"start": 0.0, "end": 5.0, "text": "garbled words one two three four five six seven eight"}],
            "detected_language": "en",
            "audio_size_bytes": 8000,
            "chunk_count": 1,
            "latency_ms": 95,
        }

    monkeypatch.setattr("app.graphs.ingestion.video.transcribe_chunks_groq", _mock_transcribe)

    monkeypatch.setattr(
        "app.graphs.ingestion.video.invoke_structured_with_telemetry",
        lambda schema, messages: (
            VideoGateOutput(
                verdict="bad_transcript",
                reason="Transcript remains unintelligible gibberish.",
                content_brief=None,
            ),
            {
                "llm_provider": "agnes",
                "llm_model": settings.AGNES_MODEL,
                "fallback_triggered": False,
                "fallback_reason": None,
                "latency_ms": 140,
            },
        ),
    )

    final_state = run_video_ingestion(
        post_id="post-2",
        asset_id="asset-2",
        media_source="dummy.mp4",
        language="english",
        duration_sec=40.0,
        aspect_ratio="9:16",
        post_type="short_video",
    )

    # First attempt uses turbo; single retry switches to whisper-large-v3 and terminates cleanly
    assert models_called == [
        settings.GROQ_WHISPER_PRIMARY_MODEL,
        settings.GROQ_WHISPER_ACCURATE_MODEL,
    ]
    assert final_state["retry_count"] == 1
    assert final_state["asr_model_used"] == settings.GROQ_WHISPER_ACCURATE_MODEL
    assert final_state["verdict"] == "bad_transcript"


# --------------------------------------------------------------------------- #
# 5. No-Speech Pre-Check Skips LLM Tokens Completely
# --------------------------------------------------------------------------- #
def test_video_graph_no_speech_skips_llm_tokens(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_chunk = tmp_path / "audio_full.mp3"
    fake_chunk.write_bytes(b"fake-mp3")

    monkeypatch.setattr(
        "app.graphs.ingestion.video.extract_audio_tracks",
        lambda source, work_dir: [{"path": fake_chunk, "offset_sec": 0.0, "size_bytes": 4000}],
    )
    monkeypatch.setattr(
        "app.graphs.ingestion.video.transcribe_chunks_groq",
        lambda chunks, language, model_override=None: {
            "model_used": settings.GROQ_WHISPER_PRIMARY_MODEL,
            "full_text": "Music playing",
            "segments": [{"start": 0.0, "end": 30.0, "text": "Music playing"}],
            "detected_language": "en",
            "audio_size_bytes": 4000,
            "chunk_count": 1,
            "latency_ms": 50,
        },
    )

    llm_spy = MagicMock()
    monkeypatch.setattr("app.graphs.ingestion.video.invoke_structured_with_telemetry", llm_spy)

    final_state = run_video_ingestion(
        post_id="post-3",
        asset_id="asset-3",
        media_source="silent_broll.mp4",
        language="english",
        duration_sec=30.0,
        aspect_ratio="9:16",
        post_type="short_video",
    )

    assert final_state["verdict"] == "no_speech"
    assert final_state["user_action_required"] is not None
    assert llm_spy.call_count == 0


# --------------------------------------------------------------------------- #
# 6. Real FFmpeg Synthetic Video -> 16 kHz Mono MP3 Extraction Test
# --------------------------------------------------------------------------- #
def test_ffmpeg_audio_extraction_real_synthetic_clip(tmp_path: Path) -> None:
    video_path = tmp_path / "synth_2s.mp4"
    gen_cmd = [
        "ffmpeg",
        "-y",
        "-v",
        "error",
        "-f",
        "lavfi",
        "-i",
        "testsrc=size=320x240:rate=15",
        "-f",
        "lavfi",
        "-i",
        "sine=frequency=440:sample_rate=44100",
        "-t",
        "2",
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        str(video_path),
    ]
    subprocess.run(gen_cmd, check=True, capture_output=True, timeout=60)
    assert video_path.exists()

    out_dir = tmp_path / "extracted"
    chunks = transcriber.extract_audio_tracks(str(video_path), out_dir)

    assert len(chunks) == 1
    mp3_file = Path(chunks[0]["path"])
    assert mp3_file.exists()
    assert chunks[0]["offset_sec"] == 0.0
    assert 0 < chunks[0]["size_bytes"] < 1024 * 1024  # well under 1 MB
