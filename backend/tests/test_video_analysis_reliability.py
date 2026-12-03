"""The "Analyze media" step failed on most runs of an 8-minute video: the AI had to copy the whole transcript
into its answer, which broke or cut off the answer, and a badly formatted answer was never asked for again."""

import json
from typing import Any, Dict, List

import groq
import httpx
import pytest
from langchain_core.runnables import RunnableLambda
from langchain_core.utils.function_calling import convert_to_openai_tool

from app.graphs.ingestion import video
from app.graphs.state import ImageGateOutput, VideoGateOutput
from app.services import llm

BRIEF: Dict[str, Any] = {
    "core_thesis": "Five study techniques that work.",
    "niche_category": "Education",
    "target_audience": "Students",
    "tone": "Friendly",
    "key_points": ["Active recall beats re-reading"],
}
GOOD = {"verdict": "good", "reason": "Clear.", "content_brief": BRIEF}
MESSAGES = [{"role": "user", "content": "transcript"}]


def _analyze(monkeypatch: pytest.MonkeyPatch, answer: Dict[str, Any], transcript: str) -> Dict[str, Any]:
    monkeypatch.setattr(
        video, "invoke_structured_with_telemetry", lambda schema, messages: (schema.model_validate(answer), {"latency_ms": 1})
    )
    return video.analyze_transcript_node(
        {"raw_transcript": transcript, "transcript_segments": [], "duration_sec": 516.0, "aspect_ratio": "16:9", "timings_ms": {}}
    )["content_brief"]


def _tool_use_failed() -> groq.BadRequestError:
    response = httpx.Response(400, request=httpx.Request("POST", "https://api.groq.com"))
    return groq.BadRequestError("Error code: 400 - {'error': {'code': 'tool_use_failed'}}", response=response, body=None)


def test_video_ai_is_not_asked_to_copy_the_transcript() -> None:
    assert "transcript_text" not in json.dumps(convert_to_openai_tool(VideoGateOutput))
    assert "transcript_text" not in video.SYSTEM_PROMPT
    # Images have no transcript of their own, so that AI still writes the text summary.
    assert "transcript_text" in json.dumps(convert_to_openai_tool(ImageGateOutput))


def test_brief_still_carries_the_full_transcript(monkeypatch: pytest.MonkeyPatch) -> None:
    transcript = "Close your notes and write down everything you remember. " * 50

    brief = _analyze(monkeypatch, GOOD, transcript)

    assert brief["transcript_text"] == transcript.strip()
    assert brief["duration_sec"] == 516.0
    assert brief["aspect_ratio"] == "16:9"


@pytest.mark.parametrize("extra", ["", "}", "}]"])
def test_summary_sent_as_text_is_accepted(extra: str) -> None:
    out = VideoGateOutput.model_validate({**GOOD, "content_brief": json.dumps(BRIEF) + extra})

    assert out.content_brief is not None
    assert out.content_brief.key_points == ["Active recall beats re-reading"]


def test_text_with_real_content_after_the_summary_is_rejected_not_silently_dropped() -> None:
    with pytest.raises(ValueError):
        VideoGateOutput.model_validate({**GOOD, "content_brief": json.dumps(BRIEF) + ', "chapters": []}'})


def test_badly_formatted_answer_is_asked_again_before_using_the_backup() -> None:
    answers: List[Any] = [{"verdict": "good"}, GOOD]

    out, tel = llm.invoke_structured_with_telemetry(
        VideoGateOutput, MESSAGES, primary_override=RunnableLambda(lambda _m: answers.pop(0)),
        fallback_override=RunnableLambda(lambda _m: pytest.fail("backup should not be needed")),
    )

    assert out.verdict == "good"
    assert tel["llm_provider"] == "agnes"


def test_backup_is_asked_again_when_its_answer_is_broken() -> None:
    calls: List[int] = []

    def _groq(_m: Any) -> Any:
        calls.append(1)
        if len(calls) == 1:
            raise _tool_use_failed()
        return GOOD

    out, tel = llm.invoke_structured_with_telemetry(
        VideoGateOutput, MESSAGES, primary_override=RunnableLambda(lambda _m: {"verdict": "good"}),
        fallback_override=RunnableLambda(_groq),
    )

    assert out.verdict == "good"
    assert tel["llm_provider"] == "groq_fallback"
    assert len(calls) == 2


def test_other_bad_requests_are_not_repeated() -> None:
    calls: List[int] = []

    def _groq(_m: Any) -> Any:
        calls.append(1)
        response = httpx.Response(400, request=httpx.Request("POST", "https://api.groq.com"))
        raise groq.BadRequestError("context too long", response=response, body=None)

    with pytest.raises(groq.BadRequestError):
        llm.invoke_structured_with_telemetry(
            VideoGateOutput, MESSAGES, primary_override=RunnableLambda(lambda _m: None), fallback_override=RunnableLambda(_groq)
        )

    assert len(calls) == 1
