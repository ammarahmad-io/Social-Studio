"""The critic must judge facts against what the video actually says, and get exact measurements
from code instead of counting characters itself."""

from typing import Any, Dict, List

import pytest

from app.graphs import strategy as st
from app.specs.outputs import CriticVerdict, YouTubeLongSEOOutput

_TEL: Dict[str, Any] = {"llm_provider": "agnes", "llm_model": "t", "fallback_triggered": False, "fallback_reason": None, "latency_ms": 1}

BRIEF = {
    "core_thesis": "A walkthrough of REA, an MCP connector for reverse engineering.",
    "key_points": ["REA plugs AI agents into Ghidra"],
    "transcript_text": "REA is free and open source. The agent reads JavaScript bundles and data contracts. "
    "I rebuilt the whole YouTube clone in about 10 minutes.",
    "duration_sec": 858,
}
TITLE = "I Didn't Code This YouTube Clone — Claude Rebuilt It in 10 Minutes (REA Tutorial)"  # 81 chars


def _critic_prompt(monkeypatch: pytest.MonkeyPatch, draft: Dict[str, Any]) -> str:
    seen: Dict[str, str] = {}

    def _mock(schema: Any, messages: List[Any], **_kw: Any) -> Any:
        seen["prompt"] = messages[1].content
        return CriticVerdict(seo_score=85, passed=True), _TEL

    monkeypatch.setattr("app.graphs.strategy.invoke_structured_with_telemetry", _mock)
    st.critic_node({"spec_key": "youtube_long", "draft_metadata": draft, "content_brief": BRIEF,
                    "research_context": {}, "language": "english", "timings_ms": {}, "llm_telemetry": {}})
    return seen["prompt"]


def test_critic_sees_the_transcript_as_ground_truth(monkeypatch: pytest.MonkeyPatch) -> None:
    prompt = _critic_prompt(monkeypatch, {"title": TITLE, "description": "x", "hashtags": [], "tags": []})

    assert "data contracts" in prompt
    assert "about 10 minutes" in prompt


def test_critic_gets_exact_measurements_from_code(monkeypatch: pytest.MonkeyPatch) -> None:
    draft = {"title": TITLE, "description": f"{TITLE}\n\nMore text here.", "hashtags": ["#A", "#B"], "tags": []}

    prompt = _critic_prompt(monkeypatch, draft)

    assert "title_length: 81 characters" in prompt
    assert "fits_mobile_cutoff_60: no" in prompt
    assert "first_description_line_repeats_title: yes" in prompt
    assert "hashtag_count: 2" in prompt


def test_long_transcripts_are_trimmed_for_the_critic(monkeypatch: pytest.MonkeyPatch) -> None:
    long_brief_transcript = "word " * 40_000  # a three-hour video
    BRIEF_LONG = {**BRIEF, "transcript_text": long_brief_transcript}
    seen: Dict[str, str] = {}

    def _mock(schema: Any, messages: List[Any], **_kw: Any) -> Any:
        seen["prompt"] = messages[1].content
        return CriticVerdict(seo_score=85, passed=True), _TEL

    monkeypatch.setattr("app.graphs.strategy.invoke_structured_with_telemetry", _mock)
    st.critic_node({"spec_key": "youtube_long", "draft_metadata": {"title": "t", "description": "d"}, "content_brief": BRIEF_LONG,
                    "research_context": {}, "language": "english", "timings_ms": {}, "llm_telemetry": {}})

    assert len(seen["prompt"]) < 75_000


def test_writer_is_told_not_to_repeat_the_title_and_to_keep_it_short() -> None:
    from app.specs.registry import PLATFORM_SPECS_REGISTRY

    prompt = st._build_strategist_system_prompt(PLATFORM_SPECS_REGISTRY["youtube_long"])

    assert "Do not start the description by repeating the title" in prompt
    assert "60 characters or fewer" in prompt
