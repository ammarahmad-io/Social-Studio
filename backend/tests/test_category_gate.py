"""Every category must reach 90% before the creator sees the draft, and only the weak parts are rewritten."""

from typing import Any, Dict, List, Optional

import pytest

from app.config import settings
from app.graphs import strategy as st
from app.specs.outputs import CriticVerdict, InstagramSEOOutput, ScoreBreakdown, YouTubeShortsSEOOutput

_TEL: Dict[str, Any] = {"llm_provider": "agnes", "llm_model": "t", "fallback_triggered": False, "fallback_reason": None, "latency_ms": 1}
GOOD = (28, 24, 24, 20)


def _grade(hook: int, disc: int, fmt: int, acc: int, **extra: Any) -> CriticVerdict:
    return CriticVerdict(
        seo_score=hook + disc + fmt + acc,
        passed=True,
        score_breakdown=ScoreBreakdown(
            hook_and_title=hook, hook_and_title_note=f"hook note {hook}", discoverability=disc,
            formatting=fmt, factual_accuracy=acc,
        ),
        **extra,
    )


def _run(
    monkeypatch: pytest.MonkeyPatch, grades: List[Any], spec_key: str = "youtube_shorts", notes: Optional[str] = None,
    captions: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """The writer changes EVERY field each time ('Title 1', 'Title 2', …); `grades` are given in order."""
    seen: Dict[str, List[str]] = {"writer": [], "critic": []}
    queue = list(grades)

    def _mock(schema: Any, messages: List[Any], **_kw: Any) -> Any:
        if schema is CriticVerdict:
            seen["critic"].append(messages[1].content)
            item = queue.pop(0)
            return (item if isinstance(item, CriticVerdict) else _grade(*item)), _TEL
        seen["writer"].append(messages[1].content)
        n = len(seen["writer"])
        if schema is InstagramSEOOutput:
            return InstagramSEOOutput(
                caption=(captions or [])[n - 1], hashtags=[f"#Tag{n}"], cover_text_idea=f"Cover {n}", pinned_comment=f"Pin {n}", hook_rationale="h"
            ), _TEL
        return YouTubeShortsSEOOutput(
            title=f"Title {n}", description=f"Description {n}", tags=[f"tag{n}"], hashtags=[f"#Tag{n}"],
            pinned_comment=f"Pin {n}", hook_rationale="h",
        ), _TEL

    monkeypatch.setattr("app.graphs.strategy.invoke_structured_with_telemetry", _mock)
    out = st.run_seo_strategy_for_placement(
        post_id="p", spec_key=spec_key, content_brief={"core_thesis": "x"}, language="english", user_instructions=notes
    )
    out["_seen"] = seen
    return out


def test_a_high_total_does_not_hide_a_weak_title(monkeypatch: pytest.MonkeyPatch) -> None:
    out = _run(monkeypatch, [(26, 25, 25, 20)] * 2 + [GOOD] * 2)  # 96 in total, but the title is 26/30

    assert len(out["_seen"]["writer"]) == 2
    assert out["passed"] is True


def test_exactly_ninety_percent_in_every_category_passes_first_time(monkeypatch: pytest.MonkeyPatch) -> None:
    out = _run(monkeypatch, [(27, 23, 23, 18)] * 2)

    assert out["passed"] is True
    assert len(out["_seen"]["writer"]) == 1


def test_only_the_title_changes_when_only_the_title_is_weak(monkeypatch: pytest.MonkeyPatch) -> None:
    out = _run(monkeypatch, [(16, 24, 23, 20)] * 2 + [GOOD] * 2)

    draft = out["draft_metadata"]
    assert draft["title"] == "Title 2"
    assert (draft["description"], draft["tags"], draft["hashtags"], draft["pinned_comment"]) == (
        "Description 1", ["tag1"], ["#Tag1"], "Pin 1",
    )
    assert out["editor_fields"]["title"] == "Title 2"
    assert out["editor_fields"]["caption"] == "Description 1"
    assert "hook note 16" in out["_seen"]["writer"][1]


def test_title_stays_when_only_the_formatting_is_weak(monkeypatch: pytest.MonkeyPatch) -> None:
    out = _run(monkeypatch, [(28, 24, 15, 20)] * 2 + [GOOD] * 2)

    assert out["draft_metadata"]["title"] == "Title 1"
    assert out["draft_metadata"]["description"] == "Description 2"


def test_on_platforms_without_titles_only_the_opening_line_changes(monkeypatch: pytest.MonkeyPatch) -> None:
    out = _run(
        monkeypatch, [(16, 24, 24, 20)] * 2 + [GOOD] * 2, spec_key="instagram_reels",
        captions=["Old hook\n\nOld body\nOld CTA", "New hook\n\nNew body"],
    )

    assert out["draft_metadata"]["caption"] == "New hook\n\nOld body\nOld CTA"
    assert out["draft_metadata"]["hashtags"] == ["#Tag1"]


def test_a_broken_hard_rule_still_rewrites_everything(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(st, "run_deterministic_checks", lambda _k, d, **_kw: ["too long"] if d["title"] == "Title 1" else [])

    out = _run(monkeypatch, [GOOD] * 4)

    assert (out["draft_metadata"]["title"], out["draft_metadata"]["description"]) == ("Title 2", "Description 2")


def test_rewrites_start_from_the_best_version_and_know_what_was_tried(monkeypatch: pytest.MonkeyPatch) -> None:
    out = _run(monkeypatch, [(24, 24, 24, 20)] * 2 + [(10, 24, 24, 20)] * 2 + [GOOD] * 2)

    third = out["_seen"]["writer"][2]
    assert '"title": "Title 1"' in third  # the better one is improved, not the worse rewrite
    assert "Title 2" in third  # …and the failed idea isn't repeated
    assert out["draft_metadata"]["title"] == "Title 3"


def test_each_category_uses_its_own_middle_grade(monkeypatch: pytest.MonkeyPatch) -> None:
    # Each grade has one unlucky category; no category is weak in two of the three.
    out = _run(monkeypatch, [(28, 24, 17, 20), (28, 24, 24, 12), (20, 24, 24, 20)])

    assert out["passed"] is True
    assert {k: v["points"] for k, v in out["score_breakdown"].items()} == {
        "hook_and_title": 28, "discoverability": 24, "formatting": 24, "factual_accuracy": 20,
    }
    assert out["seo_score"] == 96


def test_a_third_grade_is_added_when_two_disagree_on_whether_a_category_passes(monkeypatch: pytest.MonkeyPatch) -> None:
    out = _run(monkeypatch, [(27, 24, 24, 20), (26, 24, 24, 20), (28, 24, 24, 20)])

    assert len(out["_seen"]["critic"]) == 3
    assert out["passed"] is True


def test_the_creators_exact_title_is_never_rewritten_for_a_higher_score(monkeypatch: pytest.MonkeyPatch) -> None:
    out = _run(monkeypatch, [_grade(16, 24, 24, 20, follows_creator_direction=True)] * 2, notes='Title: "Title 1"')

    assert out["passed"] is True
    assert len(out["_seen"]["writer"]) == 1


def test_it_stops_after_the_limit_and_says_it_did_not_pass(monkeypatch: pytest.MonkeyPatch) -> None:
    out = _run(monkeypatch, [(20, 24, 24, 20)] * 40)

    limit = settings.SEO_MAX_REVISIONS
    assert len(out["_seen"]["writer"]) == limit + 1
    assert out["passed"] is False


def test_an_unchanged_title_keeps_the_grade_it_earned(monkeypatch: pytest.MonkeyPatch) -> None:
    # Only the description is rewritten, so a moodier second look at the same title must not fail it.
    out = _run(monkeypatch, [(29, 24, 15, 20)] * 2 + [(25, 24, 24, 20)] * 2)

    assert out["passed"] is True
    assert out["score_breakdown"]["hook_and_title"]["points"] == 29
    assert out["seo_score"] == 97


def test_a_changed_title_is_graded_again(monkeypatch: pytest.MonkeyPatch) -> None:
    out = _run(monkeypatch, [(20, 24, 24, 20)] * 2 + [(28, 24, 24, 12)] * 2 + [GOOD] * 2)  # new title invents a claim

    assert len(out["_seen"]["writer"]) == 3


def test_a_low_score_without_a_reason_borrows_one_from_another_grade(monkeypatch: pytest.MonkeyPatch) -> None:
    silent = _grade(20, 24, 24, 20)
    silent.score_breakdown.hook_and_title_note = ""
    out = _run(monkeypatch, [silent, (21, 24, 24, 20)] + [GOOD] * 2)

    assert "hook note 21" in out["_seen"]["writer"][1]


def test_grader_does_not_ask_for_links_the_writer_may_not_invent() -> None:
    prompt = st._build_critic_system_prompt(st.PLATFORM_SPECS_REGISTRY["youtube_long"])

    assert "Never deduct points for missing links" in prompt


@pytest.mark.parametrize(
    ("written", "expected"),
    [
        (["Learning", "#AI"], ["#Learning", "#AI"]),
        (["#Math #Calculus #Study"], ["#Math", "#Calculus", "#Study"]),
        (["Claude AI", "#ai", "#AI"], ["#ClaudeAI", "#ai"]),
    ],
)
def test_hashtag_format_is_fixed_by_code_not_by_a_rewrite(written: List[str], expected: List[str]) -> None:
    assert st._tidy_hashtags(written) == expected


def test_the_draft_gets_tidy_hashtags(monkeypatch: pytest.MonkeyPatch) -> None:
    def _mock(schema: Any, _messages: List[Any], **_kw: Any) -> Any:
        if schema is CriticVerdict:
            return _grade(*GOOD), _TEL
        return YouTubeShortsSEOOutput(
            title="T", description="D", tags=[], hashtags=["Learning"], pinned_comment="p", hook_rationale="h"
        ), _TEL

    monkeypatch.setattr("app.graphs.strategy.invoke_structured_with_telemetry", _mock)
    out = st.run_seo_strategy_for_placement(post_id="p", spec_key="youtube_shorts", content_brief={"core_thesis": "x"})

    assert out["draft_metadata"]["hashtags"] == ["#Learning"]
    assert out["revision_count"] == 0


def test_writer_and_grader_use_the_same_measured_lengths(monkeypatch: pytest.MonkeyPatch) -> None:
    out = _run(monkeypatch, [(28, 24, 15, 20)] * 2 + [GOOD] * 2)

    measured = "description_length: 13 characters, 2 words"  # "Description 1"
    assert measured in out["_seen"]["critic"][0]
    assert measured in out["_seen"]["writer"][1]
    assert "60 characters or fewer" in st._build_strategist_system_prompt(st.PLATFORM_SPECS_REGISTRY["youtube_long"])
