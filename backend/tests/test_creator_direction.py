"""The creator's notes (focus, angle, exact title) take priority over the video's default emphasis."""

from typing import Any, Dict, List

import pytest

from app.graphs.ingestion import video as video_mod
from app.graphs.strategy import run_deterministic_checks, run_seo_strategy_for_placement
from app.services.creator_direction import extract_requested_title
from app.specs.outputs import CriticVerdict, YouTubeShortsSEOOutput

_TEL: Dict[str, Any] = {"llm_provider": "t", "llm_model": "t", "fallback_triggered": False, "fallback_reason": None, "latency_ms": 1}


# --- Exact title requests -------------------------------------------------------- #
@pytest.mark.parametrize(
    "notes, title",
    [
        ('Title: "Claude Builds Apps Now"', "Claude Builds Apps Now"),
        ("title should be 'Claude Builds Apps Now' please", "Claude Builds Apps Now"),
        ("Focus on pricing. I want the title “Is Claude Worth It?”", "Is Claude Worth It?"),
        ('Use this title - "My 30 Day Test"', "My 30 Day Test"),
        ("Title: \"Here's Why Claude Wins\"", "Here's Why Claude Wins"),
    ],
)
def test_extracts_an_exact_title_in_quotes(notes: str, title: str) -> None:
    assert extract_requested_title(notes) == title


@pytest.mark.parametrize(
    "notes",
    [
        "",
        "Focus on the pricing part",
        "make the title punchier",
        'Mention "TECH20" in the description',
        "Keep the title short, mention 'TECH20' in the description",
    ],
)
def test_no_exact_title_without_a_quoted_title(notes: str) -> None:
    assert extract_requested_title(notes) is None


def test_hard_rule_requires_the_requested_title() -> None:
    draft = {"title": "Something Else Entirely", "description": "desc", "tags": [], "hashtags": ["#AI"]}

    v = run_deterministic_checks("youtube_shorts", draft, {}, user_instructions='Title: "Claude Builds Apps Now"')

    assert any("Claude Builds Apps Now" in x for x in v)


def test_requested_title_passes_ignoring_case_and_spacing() -> None:
    draft = {"title": "claude builds  apps now", "description": "desc", "tags": [], "hashtags": ["#AI"]}

    assert run_deterministic_checks("youtube_shorts", draft, {}, user_instructions='Title: "Claude Builds Apps Now"') == []


def test_requested_title_over_the_platform_limit_is_not_forced() -> None:
    long_title = "A" * 120
    draft = {"title": "A" * 90, "description": "desc", "tags": [], "hashtags": ["#AI"]}

    assert run_deterministic_checks("youtube_shorts", draft, {}, user_instructions=f'Title: "{long_title}"') == []


# --- Writer + critic ------------------------------------------------------------- #
def _run(monkeypatch: pytest.MonkeyPatch, verdict: CriticVerdict, notes: str, seen: Dict[str, Any]) -> dict:
    def _mock_llm(schema: Any, messages: List[Any], **_kw: Any) -> Any:
        if schema is YouTubeShortsSEOOutput:
            seen["writer_system"] = messages[0].content
            seen["writer_user"] = messages[1].content
            return (
                YouTubeShortsSEOOutput(
                    title="Claude Builds Apps Now",
                    description="Claude now builds desktop apps.",
                    tags=["claude"],
                    hashtags=["#AI"],
                    pinned_comment="Thoughts?",
                    hook_rationale="x",
                ),
                _TEL,
            )
        seen["critic_system"] = messages[0].content
        seen["critic_user"] = messages[1].content
        return verdict, _TEL

    monkeypatch.setattr("app.graphs.strategy.invoke_structured_with_telemetry", _mock_llm)
    return run_seo_strategy_for_placement(
        post_id="p", spec_key="youtube_shorts", content_brief={"core_thesis": "x"}, user_instructions=notes, language="english"
    )


def test_writer_is_told_creator_direction_comes_first(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: Dict[str, Any] = {}
    _run(monkeypatch, CriticVerdict(seo_score=90, passed=True), 'My focus is the pricing. Title: "Claude Builds Apps Now"', seen)

    assert "CREATOR DIRECTION COMES FIRST" in seen["writer_system"]
    assert "My focus is the pricing." in seen["writer_user"]
    assert 'EXACT TITLE REQUESTED: "Claude Builds Apps Now"' in seen["writer_user"]
    assert "Never deduct points because a creator-requested" in seen["critic_system"]


def test_critic_failing_creator_direction_forces_a_rewrite(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: Dict[str, Any] = {}
    verdict = CriticVerdict(
        seo_score=92,
        passed=True,
        follows_creator_direction=False,
        creator_direction_feedback="Creator asked to focus on pricing; the draft focuses on features.",
    )

    out = _run(monkeypatch, verdict, "My focus is the pricing.", seen)

    assert out["passed"] is False
    assert out["seo_score"] <= 75
    assert out["critic_feedback"][0].startswith("Creator asked to focus on pricing")
    assert out["follows_creator_direction"] is False


def test_following_creator_direction_is_reported(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: Dict[str, Any] = {}
    out = _run(monkeypatch, CriticVerdict(seo_score=90, passed=True, follows_creator_direction=True), "Focus on pricing.", seen)

    assert out["passed"] is True
    assert out["follows_creator_direction"] is True


def test_without_notes_nothing_changes(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: Dict[str, Any] = {}
    out = _run(monkeypatch, CriticVerdict(seo_score=90, passed=True, follows_creator_direction=False), "", seen)

    assert out["passed"] is True and out["seo_score"] == 90
    assert out["follows_creator_direction"] is None
    assert "EXACT TITLE REQUESTED" not in seen["writer_user"]


# --- Video brief ----------------------------------------------------------------- #
def _brief_prompt(monkeypatch: pytest.MonkeyPatch, notes: str) -> str:
    seen: Dict[str, str] = {}

    def _mock_llm(schema: Any, messages: List[Any], **_kw: Any) -> Any:
        seen["user"] = messages[1].content
        return schema(verdict="no_speech", reason="x", content_brief=None), _TEL

    monkeypatch.setattr(video_mod, "invoke_structured_with_telemetry", _mock_llm)
    video_mod.analyze_transcript_node(
        {"raw_transcript": "Today I review Claude and its pricing plans in detail for creators.", "duration_sec": 40.0,
         "user_instructions": notes, "transcript_segments": []}
    )
    return seen["user"]


def test_video_brief_centres_on_the_creators_focus(monkeypatch: pytest.MonkeyPatch) -> None:
    prompt = _brief_prompt(monkeypatch, "My focus is the pricing.")

    assert "Creator's direction" in prompt
    assert "My focus is the pricing." in prompt


def test_video_brief_prompt_is_unchanged_without_notes(monkeypatch: pytest.MonkeyPatch) -> None:
    assert "Creator's direction" not in _brief_prompt(monkeypatch, "")
