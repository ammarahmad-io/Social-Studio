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
    out = _run(monkeypatch, [88, 86])

    assert out["passed"] is True
    assert out["editor_fields"]["title"] == "Draft 1"
    assert out["_calls"] == {"writer": 1, "critic": 2}


def test_disagreeing_grades_get_a_third_opinion_and_use_the_middle(monkeypatch: pytest.MonkeyPatch) -> None:
    out = _run(monkeypatch, [70, 94, 84])

    assert out["_calls"]["critic"] == 3
    assert out["seo_score"] == 84
    assert out["passed"] is True
    assert sum(v["points"] for v in out["score_breakdown"].values()) == 84


def test_agreeing_grades_use_the_lower_one(monkeypatch: pytest.MonkeyPatch) -> None:
    out = _run(monkeypatch, [86, 82])

    assert out["_calls"]["critic"] == 2
    assert out["seo_score"] == 82  # conservative: don't pass on the kinder grade


def test_pass_mark_comes_from_the_score_not_the_ai_flag(monkeypatch: pytest.MonkeyPatch) -> None:
    """The final score decides: 78 never 'passes' even if the AI said passed=True."""
    overly_kind = _verdict(78).model_copy(update={"passed": True})
    out = _run(monkeypatch, [overly_kind] * 6)

    assert out["passed"] is False
