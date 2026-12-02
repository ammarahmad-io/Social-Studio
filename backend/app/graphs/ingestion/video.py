"""Stage 2 (Workflow 2B): LangGraph Video Ingestion Subgraph.

Pipeline:
  extract_audio_node -> transcribe_audio_node -> analyze_transcript_node
      |-- (verdict == "bad_transcript" & retry_count < 1 & model != whisper-large-v3)
      |       -> prepare_retry_node -> transcribe_audio_node
      +-- (otherwise) -> END
"""

import logging
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional

from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.graph import END, START, StateGraph

from app.config import settings
from app.graphs.state import VideoGateOutput, VideoIngestionState
from app.services.llm import invoke_structured_with_telemetry
from app.services.transcriber import extract_audio_tracks, transcribe_chunks_groq

logger = logging.getLogger(__name__)

NO_SPEECH_USER_PROMPT = (
    "This video appears to be silent or music-only. Add a 1-line description of what "
    "happens so SEO generation can proceed."
)

SYSTEM_PROMPT = """You are the Video Ingestion & Quality Gate agent for Social Studio.
You receive a timestamped audio transcript from a creator's video along with metadata (duration, language, post_type).

Evaluate the transcript and return a structured VideoGateOutput:
1. verdict = "good":
   - Choose this whenever the video's topic, message, and main points are understandable.
   - Hinglish / Urdu-English transcripts may mix Roman Hindi/Urdu and English or contain minor phonetic quirks — as long as the creator's message is clear, mark verdict="good" and populate the complete `content_brief`.
   - Silently correct obvious speech-to-text homophones when the surrounding context makes the brand, tool, or technical term unmistakable (e.g., "cloud desktop app" -> "Claude desktop app").
   - In `content_brief`:
     * `core_thesis`: 2-3 clear sentences summarizing what the video is about.
     * `detected_hooks`: opening spoken hook(s) and key retention hooks.
     * `key_points`: 3-7 concrete takeaways.
     * `chapters`: for videos >= 60 seconds, include chronological chapter beats starting at "00:00" (`start_sec=0.0`) and staying strictly within `duration_sec`. For short clips (< 60s), `chapters` may be empty or contain 2-3 beats.
     * `transcript_text`: cleaned, readable version of the transcript.
     * `candidate_keywords`: 5-10 high-intent search/topic keywords.
2. verdict = "bad_transcript":
   - Choose this ONLY if the transcript is severely garbled, unintelligible gibberish, or obviously mistranscribed speech that requires re-transcription with a heavier ASR model.
   - Leave `content_brief = null`.
3. verdict = "no_speech":
   - Choose this if the transcript only contains music lyrics, repeated Whisper hallucinations on background music (e.g., "Thank you for watching", "Subtitles by...", "[Music]"), or no meaningful spoken content.
   - Leave `content_brief = null`.
"""


def _format_mmss(seconds: float) -> str:
    total = max(0, int(seconds))
    hrs, rem = divmod(total, 3600)
    mins, secs = divmod(rem, 60)
    return f"{hrs:02d}:{mins:02d}:{secs:02d}" if hrs else f"{mins:02d}:{secs:02d}"


def _format_timestamped_transcript(
    segments: List[Dict[str, Any]], raw_transcript: str
) -> str:
    if segments:
        lines = [
            f"[{_format_mmss(float(seg.get('start', 0.0)))}] {seg.get('text', '').strip()}"
            for seg in segments
            if str(seg.get("text", "")).strip()
        ]
        if lines:
            return "\n".join(lines)
    return raw_transcript.strip()


def extract_audio_node(state: VideoIngestionState) -> Dict[str, Any]:
    """Node 1: Strip 16 kHz mono MP3 audio (and segment if > 24 MB) via FFmpeg."""
    t0 = time.perf_counter()
    work_dir = Path(state["work_dir"])
    chunks = extract_audio_tracks(state["media_source"], work_dir)
    elapsed_ms = int((time.perf_counter() - t0) * 1000)

    timings = dict(state.get("timings_ms") or {})
    timings["extract_audio_ms"] = elapsed_ms
    total_bytes = sum(int(c.get("size_bytes", 0)) for c in chunks)

    if not chunks:
        return {
            "audio_chunks": [],
            "raw_transcript": "",
            "transcript_segments": [],
            "audio_size_bytes": 0,
            "chunk_count": 0,
            "timings_ms": timings,
        }

    return {
        "audio_chunks": chunks,
        "audio_size_bytes": total_bytes,
        "chunk_count": len(chunks),
        "timings_ms": timings,
    }


def transcribe_audio_node(state: VideoIngestionState) -> Dict[str, Any]:
    """Node 2: Transcribe extracted MP3 chunks via Groq Whisper."""
    chunks = state.get("audio_chunks") or []
    timings = dict(state.get("timings_ms") or {})
    if not chunks:
        timings["transcribe_ms"] = 0
        return {
            "raw_transcript": "",
            "transcript_segments": [],
            "asr_model_used": "none",
            "timings_ms": timings,
        }

    res = transcribe_chunks_groq(
        chunks=chunks,
        language=state.get("language", "english"),
        model_override=state.get("asr_model_override"),
    )
    timings["transcribe_ms"] = timings.get("transcribe_ms", 0) + int(res.get("latency_ms", 0))
    return {
        "raw_transcript": res["full_text"],
        "transcript_segments": res["segments"],
        "asr_model_used": res["model_used"],
        "audio_size_bytes": res["audio_size_bytes"],
        "chunk_count": res["chunk_count"],
        "timings_ms": timings,
    }


def analyze_transcript_node(state: VideoIngestionState) -> Dict[str, Any]:
    """Node 3: Fast deterministic pre-check + Agnes/Groq LLM Quality Gate & ContentBrief."""
    raw_transcript = (state.get("raw_transcript") or "").strip()
    duration_sec = state.get("duration_sec")
    aspect_ratio = state.get("aspect_ratio")
    word_count = len(raw_transcript.split()) if raw_transcript else 0
    timings = dict(state.get("timings_ms") or {})

    # Deterministic 0-token pre-check for silent / music-only clips
    if word_count == 0 or (word_count < 5 and (duration_sec is None or duration_sec >= 8.0)):
        timings["analyze_ms"] = 0
        return {
            "verdict": "no_speech",
            "verdict_reason": "No meaningful speech detected in audio track.",
            "content_brief": None,
            "user_action_required": NO_SPEECH_USER_PROMPT,
            "llm_telemetry": {
                "llm_provider": "none",
                "llm_model": "deterministic_precheck",
                "fallback_triggered": False,
                "fallback_reason": None,
                "latency_ms": 0,
            },
            "timings_ms": timings,
        }

    formatted_transcript = _format_timestamped_transcript(
        state.get("transcript_segments") or [], raw_transcript
    )
    notes = (state.get("user_instructions") or "").strip()
    direction_block = (
        "Creator's direction (from their notes):\n"
        f"{notes}\n"
        "If this states a focus, angle or audience, center `core_thesis`, `detected_hooks`, the ORDER of "
        "`key_points` and `candidate_keywords` on that focus, using only what the video actually says. "
        "Never invent content the video doesn't contain.\n\n"
        if notes
        else ""
    )
    user_prompt = (
        f"Video Metadata:\n"
        f"- post_type: {state.get('post_type', 'short_video')}\n"
        f"- language_preference: {state.get('language', 'english')}\n"
        f"- duration_sec: {duration_sec}\n"
        f"- aspect_ratio: {aspect_ratio}\n"
        f"- asr_model_used: {state.get('asr_model_used', 'unknown')}\n\n"
        f"{direction_block}"
        f"Timestamped Transcript:\n{formatted_transcript}"
    )

    gate_output, telemetry = invoke_structured_with_telemetry(
        VideoGateOutput,
        [SystemMessage(content=SYSTEM_PROMPT), HumanMessage(content=user_prompt)],
    )
    timings["analyze_ms"] = timings.get("analyze_ms", 0) + int(telemetry.get("latency_ms", 0))

    brief_dict: Optional[Dict[str, Any]] = None
    if gate_output.verdict == "good" and gate_output.content_brief is not None:
        brief = gate_output.content_brief
        if brief.duration_sec is None:
            brief.duration_sec = duration_sec
        if brief.aspect_ratio is None:
            brief.aspect_ratio = aspect_ratio
        if not brief.transcript_text:
            brief.transcript_text = raw_transcript
        brief_dict = brief.model_dump()

    user_action = NO_SPEECH_USER_PROMPT if gate_output.verdict == "no_speech" else None
    return {
        "verdict": gate_output.verdict,
        "verdict_reason": gate_output.reason,
        "content_brief": brief_dict,
        "user_action_required": user_action,
        "llm_telemetry": telemetry,
        "timings_ms": timings,
    }


def prepare_retry_node(state: VideoIngestionState) -> Dict[str, Any]:
    """Increment retry_count and switch ASR model to whisper-large-v3 for a single retry."""
    next_retry = int(state.get("retry_count", 0)) + 1
    logger.info(
        "Transcript flagged as bad_transcript; retrying once with %s (retry #%d).",
        settings.GROQ_WHISPER_ACCURATE_MODEL,
        next_retry,
    )
    return {
        "retry_count": next_retry,
        "asr_model_override": settings.GROQ_WHISPER_ACCURATE_MODEL,
    }


def route_after_analysis(
    state: VideoIngestionState,
) -> Literal["prepare_retry_node", "__end__"]:
    """Retry at most once with whisper-large-v3 if the initial turbo transcript was garbled."""
    verdict = state.get("verdict")
    retry_count = int(state.get("retry_count", 0))
    asr_model_used = state.get("asr_model_used")

    if (
        verdict == "bad_transcript"
        and retry_count < 1
        and asr_model_used != settings.GROQ_WHISPER_ACCURATE_MODEL
    ):
        return "prepare_retry_node"
    return "__end__"


def build_video_ingestion_subgraph():
    """Compile the 3-node video ingestion subgraph with checkpointer=None."""
    builder = StateGraph(VideoIngestionState)
    builder.add_node("extract_audio_node", extract_audio_node)
    builder.add_node("transcribe_audio_node", transcribe_audio_node)
    builder.add_node("analyze_transcript_node", analyze_transcript_node)
    builder.add_node("prepare_retry_node", prepare_retry_node)

    builder.add_edge(START, "extract_audio_node")
    builder.add_edge("extract_audio_node", "transcribe_audio_node")
    builder.add_edge("transcribe_audio_node", "analyze_transcript_node")
    builder.add_conditional_edges(
        "analyze_transcript_node",
        route_after_analysis,
        {
            "prepare_retry_node": "prepare_retry_node",
            "__end__": END,
        },
    )
    builder.add_edge("prepare_retry_node", "transcribe_audio_node")

    return builder.compile(checkpointer=None)


video_ingestion_graph = build_video_ingestion_subgraph()


def run_video_ingestion(
    *,
    post_id: str,
    asset_id: str,
    media_source: str,
    language: str = "english",
    duration_sec: Optional[float] = None,
    aspect_ratio: Optional[str] = None,
    post_type: str = "short_video",
    user_instructions: Optional[str] = None,
) -> Dict[str, Any]:
    """Execute the video ingestion subgraph inside an auto-cleaned temporary directory."""
    t0 = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix="social_studio_video_") as tmp_dir:
        initial_state: VideoIngestionState = {
            "post_id": post_id,
            "asset_id": asset_id,
            "media_source": media_source,
            "language": language,
            "duration_sec": duration_sec,
            "aspect_ratio": aspect_ratio,
            "post_type": post_type,
            "user_instructions": (user_instructions or "").strip() or None,
            "work_dir": tmp_dir,
            "retry_count": 0,
            "asr_model_override": None,
            "timings_ms": {},
        }
        final_state = video_ingestion_graph.invoke(initial_state)

    timings = dict(final_state.get("timings_ms") or {})
    timings["total_ms"] = int((time.perf_counter() - t0) * 1000)
    final_state["timings_ms"] = timings
    return dict(final_state)
