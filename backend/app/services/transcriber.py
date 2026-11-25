"""FFmpeg 16 kHz mono MP3 audio extraction & Groq Whisper ASR transcription service."""

import logging
import subprocess
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

import groq
from groq import Groq

from app.config import settings

logger = logging.getLogger(__name__)

MAX_SINGLE_MP3_BYTES = 24 * 1024 * 1024  # 24 MB (safely below Groq's 25 MB limit)
SEGMENT_DURATION_SEC = 1200  # 20 minutes per chunk when splitting > 24 MB audio
FFMPEG_TIMEOUT_SEC = 300
HINGLISH_PROMPT_HINT = (
    "Transcribe Hinglish / Urdu-English speech clearly with natural punctuation."
)


class TranscriberError(Exception):
    """Raised when FFmpeg audio extraction or Groq Whisper transcription fails."""


class _IntervalRateGuard:
    """Thread-safe minimum-interval rate limiter for Groq Whisper requests."""

    def __init__(self, rpm: int) -> None:
        self.rpm = max(1, rpm)
        self._lock = threading.Lock()
        self._last_call_ts = 0.0

    def wait_turn(self) -> None:
        min_interval = 60.0 / max(1, settings.GROQ_WHISPER_RPM_LIMIT or self.rpm)
        with self._lock:
            now = time.monotonic()
            elapsed = now - self._last_call_ts
            if self._last_call_ts > 0 and elapsed < min_interval:
                time.sleep(min_interval - elapsed)
            self._last_call_ts = time.monotonic()


_WHISPER_RATE_GUARD = _IntervalRateGuard(settings.GROQ_WHISPER_RPM_LIMIT)


def _has_audio_stream(source: str) -> bool:
    """Check via ffprobe if the input video contains at least one audio stream."""
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-select_streams",
        "a",
        "-show_entries",
        "stream=index",
        "-of",
        "csv=p=0",
        source,
    ]
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, check=True, timeout=60)
        return bool((res.stdout or "").strip())
    except subprocess.CalledProcessError as exc:
        raise TranscriberError(
            f"ffprobe failed to inspect audio streams: {(exc.stderr or '').strip()[:240]}"
        ) from exc
    except subprocess.TimeoutExpired as exc:
        raise TranscriberError("ffprobe timed out while checking audio streams.") from exc


def extract_audio_tracks(source: str, work_dir: Path) -> List[Dict[str, Any]]:
    """Extract 16 kHz mono 48 kbps MP3 from local path or R2 HTTPS URL; chunk if > 24 MB.

    Returns [] cleanly if the video has no audio track.
    """
    work_dir.mkdir(parents=True, exist_ok=True)
    if not _has_audio_stream(source):
        logger.info("No audio stream found in %s; returning empty audio chunk list.", source)
        return []

    mp3_path = work_dir / "audio_full.mp3"
    extract_cmd = [
        "ffmpeg",
        "-y",
        "-v",
        "error",
        "-i",
        source,
        "-vn",
        "-ac",
        "1",
        "-ar",
        "16000",
        "-b:a",
        "48k",
        str(mp3_path),
    ]
    try:
        subprocess.run(
            extract_cmd,
            capture_output=True,
            text=True,
            check=True,
            timeout=FFMPEG_TIMEOUT_SEC,
        )
    except subprocess.CalledProcessError as exc:
        stderr = (exc.stderr or "").strip()
        if "Output file does not contain any stream" in stderr or "matches no streams" in stderr:
            return []
        raise TranscriberError(f"FFmpeg audio extraction failed: {stderr[:300]}") from exc
    except subprocess.TimeoutExpired as exc:
        raise TranscriberError("FFmpeg audio extraction timed out.") from exc

    if not mp3_path.exists() or mp3_path.stat().st_size == 0:
        return []

    size_bytes = mp3_path.stat().st_size
    if size_bytes <= MAX_SINGLE_MP3_BYTES:
        return [{"path": mp3_path, "offset_sec": 0.0, "size_bytes": size_bytes}]

    # Split > 24 MB audio into 20-minute (1200s) chunks
    chunk_pattern = work_dir / "audio_chunk_%03d.mp3"
    split_cmd = [
        "ffmpeg",
        "-y",
        "-v",
        "error",
        "-i",
        str(mp3_path),
        "-f",
        "segment",
        "-segment_time",
        str(SEGMENT_DURATION_SEC),
        "-c",
        "copy",
        str(chunk_pattern),
    ]
    try:
        subprocess.run(
            split_cmd,
            capture_output=True,
            text=True,
            check=True,
            timeout=FFMPEG_TIMEOUT_SEC,
        )
    except subprocess.CalledProcessError as exc:
        raise TranscriberError(
            f"FFmpeg audio segmentation failed: {(exc.stderr or '').strip()[:300]}"
        ) from exc
    finally:
        mp3_path.unlink(missing_ok=True)

    chunk_files = sorted(work_dir.glob("audio_chunk_*.mp3"))
    return [
        {
            "path": chunk_path,
            "offset_sec": float(idx * SEGMENT_DURATION_SEC),
            "size_bytes": chunk_path.stat().st_size,
        }
        for idx, chunk_path in enumerate(chunk_files)
        if chunk_path.stat().st_size > 0
    ]


def select_whisper_model(language: str, model_override: Optional[str] = None) -> str:
    if model_override:
        return model_override
    if language == "hinglish":
        return settings.GROQ_WHISPER_ACCURATE_MODEL
    return settings.GROQ_WHISPER_PRIMARY_MODEL


def _extract_segments(response: Any, offset_sec: float) -> List[Dict[str, Any]]:
    raw_segments = getattr(response, "segments", None)
    if raw_segments is None and isinstance(response, dict):
        raw_segments = response.get("segments", [])
    raw_segments = raw_segments or []

    normalized: List[Dict[str, Any]] = []
    for seg in raw_segments:
        if isinstance(seg, dict):
            start = float(seg.get("start", 0.0)) + offset_sec
            end = float(seg.get("end", start)) + offset_sec
            text = str(seg.get("text", "")).strip()
        else:
            start = float(getattr(seg, "start", 0.0)) + offset_sec
            end = float(getattr(seg, "end", start)) + offset_sec
            text = str(getattr(seg, "text", "")).strip()
        if text:
            normalized.append({"start": round(start, 2), "end": round(end, 2), "text": text})
    return normalized


def _call_groq_with_retry(
    client: Any,
    chunk_path: Path,
    model_name: str,
    language: str,
    max_attempts: int = 3,
    pace_guard: bool = True,
) -> Any:
    kwargs: Dict[str, Any] = {
        "model": model_name,
        "response_format": "verbose_json",
        "timestamp_granularities": ["segment"],
    }
    if language == "hinglish":
        kwargs["prompt"] = HINGLISH_PROMPT_HINT
    elif language == "english":
        kwargs["language"] = "en"

    for attempt in range(1, max_attempts + 1):
        if pace_guard:
            _WHISPER_RATE_GUARD.wait_turn()
        try:
            with chunk_path.open("rb") as audio_file:
                return client.audio.transcriptions.create(file=audio_file, **kwargs)
        except groq.RateLimitError as err:
            if attempt >= max_attempts:
                raise
            retry_after_raw = None
            if getattr(err, "response", None) is not None and getattr(err.response, "headers", None):
                retry_after_raw = err.response.headers.get("retry-after")
            if retry_after_raw is not None:
                try:
                    wait_sec = float(retry_after_raw) + 0.5
                except ValueError:
                    wait_sec = float(2**attempt)
            else:
                wait_sec = float(2**attempt)
            logger.warning(
                "Groq Whisper 429 rate limit on attempt %d/%d; sleeping %.2fs before retry.",
                attempt,
                max_attempts,
                wait_sec,
            )
            time.sleep(wait_sec)


def transcribe_chunks_groq(
    chunks: List[Dict[str, Any]],
    language: str = "english",
    model_override: Optional[str] = None,
    client: Optional[Any] = None,
) -> Dict[str, Any]:
    """Transcribe extracted MP3 chunk(s) with Groq Whisper and merge timestamped segments."""
    if not chunks:
        return {
            "model_used": "none",
            "full_text": "",
            "segments": [],
            "detected_language": language,
            "audio_size_bytes": 0,
            "chunk_count": 0,
            "latency_ms": 0,
        }

    owns_client = client is None
    if client is None:
        if not settings.GROQ_API_KEY:
            raise TranscriberError("GROQ_API_KEY is not configured in backend/.env.")
        client = Groq(api_key=settings.GROQ_API_KEY, max_retries=0)

    model_name = select_whisper_model(language, model_override)
    start_ts = time.perf_counter()

    all_segments: List[Dict[str, Any]] = []
    text_parts: List[str] = []
    detected_language: Optional[str] = None
    total_bytes = 0

    for idx, chunk in enumerate(chunks):
        chunk_path = Path(chunk["path"])
        offset_sec = float(chunk.get("offset_sec", 0.0))
        total_bytes += int(chunk.get("size_bytes") or (chunk_path.stat().st_size if chunk_path.exists() else 0))

        response = _call_groq_with_retry(
            client=client,
            chunk_path=chunk_path,
            model_name=model_name,
            language=language,
            pace_guard=(owns_client and idx > 0),
        )

        chunk_text = getattr(response, "text", None)
        if chunk_text is None and isinstance(response, dict):
            chunk_text = response.get("text", "")
        chunk_text = str(chunk_text or "").strip()
        if chunk_text:
            text_parts.append(chunk_text)

        if detected_language is None:
            detected_language = getattr(response, "language", None) or (
                response.get("language") if isinstance(response, dict) else None
            )

        all_segments.extend(_extract_segments(response, offset_sec))

    latency_ms = int((time.perf_counter() - start_ts) * 1000)
    full_text = " ".join(text_parts).strip()
    if not full_text and all_segments:
        full_text = " ".join(seg["text"] for seg in all_segments).strip()

    return {
        "model_used": model_name,
        "full_text": full_text,
        "segments": all_segments,
        "detected_language": detected_language or language,
        "audio_size_bytes": total_bytes,
        "chunk_count": len(chunks),
        "latency_ms": latency_ms,
    }
