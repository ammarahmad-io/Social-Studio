"""Regenerate: the writer and critic see the version the creator gave feedback on; the critic
judges the copy as it will be published (hashtags appended); the loop tries harder."""

from typing import Any, Dict, List

import pytest

from app.config import settings
from app.graphs import strategy as st
from app.graphs.strategy import run_deterministic_checks, run_seo_strategy_for_placement
from app.specs.outputs import CriticVerdict, YouTubeShortsSEOOutput

_TEL: Dict[str, Any] = {"llm_provider": "agnes", "llm_model": "t", "fallback_triggered": False, "fallback_reason": None, "latency_ms": 1}
PREVIOUS = {"title": "Claude Now Lets You One-Click Install Your Own Apps", "description": "Old description."}


def _run(monkeypatch: pytest.MonkeyPatch, *, title: str, score: int = 90, **kwargs: Any) -> Dict[str, Any]:
    seen: Dict[str, Any] = {"writer_user": [], "critic_user": [], "writer_calls": 0}

    def _mock(schema: Any, messages: List[Any], **_kw: Any) -> Any:
        if schema is YouTubeShortsSEOOutput:
            seen["writer_calls"] += 1
            seen["writer_user"].append(messages[1].content)
            return (
                YouTubeShortsSEOOutput(title=title, description="Claude builds apps.", tags=["claude"],
                                       hashtags=["#Claude", "#AI"], pinned_comment="p", hook_rationale="h"),
                _TEL,
            )
        seen["critic_user"].append(messages[1].content)
        return CriticVerdict(seo_score=score, passed=score >= 80), _TEL

    monkeypatch.setattr("app.graphs.strategy.invoke_structured_with_telemetry", _mock)
    out = run_seo_strategy_for_placement(
        post_id="p", spec_key="youtube_shorts", content_brief={"core_thesis": "x"}, language="english", **kwargs
    )
    out["_seen"] = seen
    return out


def test_regenerate_shows_the_previous_version_to_writer_and_critic(monkeypatch: pytest.MonkeyPatch) -> None:
    out = _run(
        monkeypatch,
        title="Claude Apps Are Here",
        previous_version=PREVIOUS,
        regeneration_feedback="I don't like the title, give me a new one",
    )

    assert PREVIOUS["title"] in out["_seen"]["writer_user"][0]
    assert "I don't like the title" in out["_seen"]["writer_user"][0]
    assert PREVIOUS["title"] in out["_seen"]["critic_user"][0]


def test_fresh_runs_have_no_previous_version_section(monkeypatch: pytest.MonkeyPatch) -> None:
    out = _run(monkeypatch, title="Claude Apps Are Here")

    assert "PREVIOUS VERSION" not in out["_seen"]["writer_user"][0]


def test_asking_for_a_new_title_and_getting_the_same_one_is_a_hard_failure() -> None:
    draft = {"title": PREVIOUS["title"], "description": "d", "tags": [], "hashtags": ["#AI"]}

    v = run_deterministic_checks(
        "youtube_shorts", draft, {}, previous_version=PREVIOUS, regeneration_feedback="give me a different title"
    )

    assert any("asked for a new title" in x for x in v)


def test_same_title_is_fine_when_feedback_was_not_about_the_title() -> None:
    draft = {"title": PREVIOUS["title"], "description": "d", "tags": [], "hashtags": ["#AI"]}

    v = run_deterministic_checks(
        "youtube_shorts", draft, {}, previous_version=PREVIOUS, regeneration_feedback="make the description shorter"
    )

    assert v == []


def test_critic_judges_the_description_as_published_with_hashtags(monkeypatch: pytest.MonkeyPatch) -> None:
    out = _run(monkeypatch, title="Claude Apps Are Here")

    critic_prompt = out["_seen"]["critic_user"][0]
    assert "description_as_published" in critic_prompt
    assert "Claude builds apps.\\n\\n#Claude #AI" in critic_prompt


def test_the_loop_tries_up_to_the_configured_number_of_rewrites(monkeypatch: pytest.MonkeyPatch) -> None:
    out = _run(monkeypatch, title="Claude Apps Are Here", score=60)

    assert settings.SEO_MAX_REVISIONS == 4
    assert out["_seen"]["writer_calls"] == settings.SEO_MAX_REVISIONS + 1
    assert out["passed"] is False


def test_stops_as_soon_as_a_draft_passes(monkeypatch: pytest.MonkeyPatch) -> None:
    out = _run(monkeypatch, title="Claude Apps Are Here", score=90)

    assert out["_seen"]["writer_calls"] == 1
    assert st.PASS_SCORE == 80
