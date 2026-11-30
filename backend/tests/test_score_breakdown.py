"""The critic explains its score per rubric category (hook, discoverability, formatting, accuracy)."""

from typing import Any, Dict, List

import pytest

from app.graphs.strategy import run_seo_strategy_for_placement
from app.specs.outputs import CriticVerdict, ScoreBreakdown, YouTubeShortsSEOOutput

_TEL: Dict[str, Any] = {
    "llm_provider": "agnes",
    "llm_model": "test",
    "fallback_triggered": False,
    "fallback_reason": None,
    "latency_ms": 1,
}


def _brief() -> dict:
    return {
        "core_thesis": "Claude can now build and install desktop apps.",
        "niche_category": "AI",
        "target_audience": "Developers",
        "tone": "Direct",
        "detected_hooks": [],
        "key_points": [],
        "chapters": [],
        "candidate_keywords": ["Claude"],
    }


def _run(monkeypatch: pytest.MonkeyPatch, verdict: CriticVerdict, title: str = "Claude Builds Apps") -> dict:
    def _mock_llm(schema: Any, messages: List[Any]) -> Any:
        if schema is YouTubeShortsSEOOutput:
            return (
                YouTubeShortsSEOOutput(
                    title=title,
                    description="Claude now builds and installs desktop apps.",
                    tags=["Claude"],
                    hashtags=["#Claude", "#Shorts"],
                    pinned_comment="Which app would you build?",
                    hook_rationale="Leads with the feature.",
                ),
                _TEL,
            )
        return verdict, _TEL

    monkeypatch.setattr("app.graphs.strategy.invoke_structured_with_telemetry", _mock_llm)
    return run_seo_strategy_for_placement(
        post_id="p1", spec_key="youtube_shorts", content_brief=_brief(), language="english"
    )


def _breakdown(**overrides: Any) -> ScoreBreakdown:
    values: Dict[str, Any] = {
        "hook_and_title": 27,
        "hook_and_title_note": "Strong keyword-first title.",
        "discoverability": 21,
        "discoverability_note": "Good keywords, could add one more.",
        "formatting": 22,
        "formatting_note": "Clean Shorts layout.",
        "factual_accuracy": 18,
        "factual_accuracy_note": "All claims come from the video.",
    }
    values.update(overrides)
    return ScoreBreakdown(**values)


def test_score_is_the_sum_of_the_breakdown(monkeypatch: pytest.MonkeyPatch) -> None:
    verdict = CriticVerdict(seo_score=90, passed=True, strengths=["ok"], feedback=[], score_breakdown=_breakdown())

    out = _run(monkeypatch, verdict)

    assert out["seo_score"] == 27 + 21 + 22 + 18
    assert out["score_breakdown"]["hook_and_title"] == {"points": 27, "note": "Strong keyword-first title."}
    assert out["score_breakdown"]["factual_accuracy"]["points"] == 18


def test_breakdown_points_are_clamped_to_each_category_max(monkeypatch: pytest.MonkeyPatch) -> None:
    verdict = CriticVerdict(
        seo_score=100,
        passed=True,
        strengths=[],
        feedback=[],
        score_breakdown=_breakdown(hook_and_title=45, discoverability=-3, formatting=25, factual_accuracy=20),
    )

    out = _run(monkeypatch, verdict)

    assert out["score_breakdown"]["hook_and_title"]["points"] == 30
    assert out["score_breakdown"]["discoverability"]["points"] == 0
    assert out["seo_score"] == 30 + 0 + 25 + 20


def test_platform_violations_still_cap_the_score(monkeypatch: pytest.MonkeyPatch) -> None:
    verdict = CriticVerdict(seo_score=95, passed=True, strengths=[], feedback=[], score_breakdown=_breakdown())

    out = _run(monkeypatch, verdict, title="X" * 150)  # Shorts title limit is 100

    assert out["passed"] is False
    assert out["seo_score"] <= 65
    assert out["score_breakdown"] is not None


def test_missing_breakdown_keeps_the_overall_score(monkeypatch: pytest.MonkeyPatch) -> None:
    verdict = CriticVerdict(seo_score=84, passed=True, strengths=[], feedback=[])

    out = _run(monkeypatch, verdict)

    assert out["seo_score"] == 84
    assert out["score_breakdown"] is None
