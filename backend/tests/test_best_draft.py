"""The rewrite loop keeps the BEST draft, and grading is steadier (2 grades, a 3rd on disagreement)."""

from typing import Any, Dict, List

import pytest

from app.config import settings
from app.graphs.strategy import run_seo_strategy_for_placement
from app.specs.outputs import CriticVerdict, ScoreBreakdown, YouTubeShortsSEOOutput

_TEL: Dict[str, Any] = {"llm_provider": "agnes", "llm_model": "t", "fallback_triggered": False, "fallback_reason": None, "latency_ms": 1}


def _verdict(total: int) -> CriticVerdict:
    """A grade whose four category points add up to `total`."""
    hook = min(30, total // 4 + 5)
    acc = min(20, total // 5)
    disc = min(25, (total - hook - acc) // 2)
    fmt = total - hook - acc - disc
    return CriticVerdict(
        seo_score=total,
        passed=total >= 80,
        score_breakdown=ScoreBreakdown(hook_and_title=hook, discoverability=disc, formatting=fmt, factual_accuracy=acc),
        strengths=[f"graded {total}"],
        feedback=[] if total >= 80 else [f"improve from {total}"],
    )


def _run(monkeypatch: pytest.MonkeyPatch, grades: List[Any]) -> Dict[str, Any]:
    """Writer produces 'Draft 1', 'Draft 2', ...; the critic returns `grades` in order."""
    calls = {"writer": 0, "critic": 0}
    queue = list(grades)

    def _mock(schema: Any, messages: List[Any], **_kw: Any) -> Any:
        if schema is YouTubeShortsSEOOutput:
            calls["writer"] += 1
            n = calls["writer"]
            return (
                YouTubeShortsSEOOutput(
                    title=f"Draft {n}", description=f"Description {n}", tags=["a"], hashtags=["#A"],
                    pinned_comment="p", hook_rationale="h",
                ),
                _TEL,
            )
        calls["critic"] += 1
        item = queue.pop(0)
        return (item if isinstance(item, CriticVerdict) else _verdict(item)), _TEL

    monkeypatch.setattr("app.graphs.strategy.invoke_structured_with_telemetry", _mock)
    monkeypatch.setattr(settings, "SEO_MAX_REVISIONS", 2)  # these cases are written for 3 drafts
    out = run_seo_strategy_for_placement(post_id="p", spec_key="youtube_shorts", content_brief={"core_thesis": "x"}, language="english")
    out["_calls"] = calls
    return out


def test_keeps_the_best_draft_not_the_last_one(monkeypatch: pytest.MonkeyPatch) -> None:
    # draft 1 → 70, draft 2 → 78 (best), draft 3 → 72; each graded twice (agreeing)
    out = _run(monkeypatch, [70, 70, 78, 78, 72, 72])

    assert out["editor_fields"]["title"] == "Draft 2"
    assert out["seo_score"] == 78
    assert out["critic_strengths"] == ["graded 78"]
    assert out["_calls"]["writer"] == 3
    assert out["revision_count"] == 1  # the chosen draft came from the 1st rewrite


def test_a_passing_draft_stops_the_loop(monkeypatch: pytest.MonkeyPatch) -> None:
    out = _run(monkeypatch, [95, 93])

    assert out["passed"] is True
    assert out["editor_fields"]["title"] == "Draft 1"
    assert out["_calls"] == {"writer": 1, "critic": 2}


def test_disagreeing_grades_get_a_third_opinion_and_use_the_middle(monkeypatch: pytest.MonkeyPatch) -> None:
    out = _run(monkeypatch, [70, 97, 94])

    assert out["_calls"]["critic"] == 3
    assert out["seo_score"] == 94
    assert out["passed"] is True
    assert sum(v["points"] for v in out["score_breakdown"].values()) == 94


def test_agreeing_grades_use_the_lower_one(monkeypatch: pytest.MonkeyPatch) -> None:
    out = _run(monkeypatch, [95, 92])

    assert out["_calls"]["critic"] == 2
    assert out["seo_score"] == 92  # conservative: don't pass on the kinder grade


def test_pass_mark_comes_from_the_score_not_the_ai_flag(monkeypatch: pytest.MonkeyPatch) -> None:
    """The final score decides: 78 never 'passes' even if the AI said passed=True."""
    overly_kind = _verdict(78).model_copy(update={"passed": True})
    out = _run(monkeypatch, [overly_kind] * 6)

    assert out["passed"] is False


def _incomplete(total_hint: int) -> CriticVerdict:
    """The AI left two categories out (what produced 'Hook & title 0/30' and 'Formatting 0/25')."""
    return CriticVerdict(
        seo_score=total_hint,
        passed=True,
        score_breakdown=ScoreBreakdown.model_validate({"discoverability": 23, "factual_accuracy": 19}),
    )


def test_a_grade_with_missing_categories_is_asked_again_not_counted_as_zero(monkeypatch: pytest.MonkeyPatch) -> None:
    # 1st grade incomplete -> re-asked; then two complete agreeing grades
    out = _run(monkeypatch, [_incomplete(42), 95, 93])

    assert out["seo_score"] == 93
    assert out["passed"] is True
    assert all(v["points"] is not None for v in out["score_breakdown"].values())
    assert out["_calls"]["critic"] == 3


def test_if_the_ai_never_completes_the_breakdown_its_total_is_used_not_zeros(monkeypatch: pytest.MonkeyPatch) -> None:
    out = _run(monkeypatch, [_incomplete(92)] * 12)

    assert out["seo_score"] == 92  # not 42 from counting missing categories as 0
    assert out["score_breakdown"] is None


def test_text_points_without_a_number_count_as_missing() -> None:
    b = ScoreBreakdown.model_validate({"hook_and_title": "strong hook", "discoverability": 20, "formatting": 20, "factual_accuracy": 20})

    assert b.hook_and_title is None
