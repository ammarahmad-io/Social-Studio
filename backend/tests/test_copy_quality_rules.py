"""Hard rules that stop the AI writer from shipping copy that's wrong or silently broken."""

from typing import Any, List

import pytest

from app.graphs.strategy import run_deterministic_checks, run_seo_strategy_for_placement
from app.specs.outputs import CriticVerdict, YouTubeShortsSEOOutput


def _yt_long(description: str) -> dict:
    return {"title": "Generative AI Explained", "description": description, "tags": [], "hashtags": ["#AI"]}


# --- YouTube chapter rules (YouTube ignores chapters that break them) -------------------- #
def test_chapters_need_at_least_three_entries():
    v = run_deterministic_checks("youtube_long", _yt_long("Intro\n00:00 Start\n00:30 End"), {"duration_sec": 120})
    assert any("at least 3 chapters" in x for x in v)


def test_each_chapter_must_be_at_least_ten_seconds():
    desc = "00:00 What is it\n00:09 What it makes\n00:15 Prompts\n00:41 How it works"
    v = run_deterministic_checks("youtube_long", _yt_long(desc), {"duration_sec": 122})
    assert any("at least 10 seconds" in x for x in v)


def test_valid_chapters_pass():
    desc = "00:00 Intro\n00:15 Prompts\n00:41 How it works\n01:24 Responsible use"
    assert run_deterministic_checks("youtube_long", _yt_long(desc), {"duration_sec": 122}) == []


# --- Invented links ------------------------------------------------------------------- #
def test_links_not_given_by_the_creator_are_flagged():
    desc = "Watch next: https://youtube.com/watch?v=AI-Prompting-Fundamentals"
    v = run_deterministic_checks("youtube_long", _yt_long(desc), {"duration_sec": 122}, user_instructions="")
    assert any("youtube.com/watch?v=AI-Prompting-Fundamentals" in x for x in v)


def test_links_from_the_creator_notes_are_allowed():
    desc = "Use code TECH20 at https://shop.example.com/deal"
    v = run_deterministic_checks(
        "youtube_long", _yt_long(desc), {"duration_sec": 122}, user_instructions="Link https://shop.example.com/deal"
    )
    assert v == []


def test_placeholder_links_are_flagged():
    v = run_deterministic_checks("youtube_long", _yt_long("Grab it here: [link]"), {"duration_sec": 122})
    assert any("placeholder" in x.lower() for x in v)


# --- Prompts ------------------------------------------------------------------------- #
def test_critic_is_told_the_video_length(monkeypatch: pytest.MonkeyPatch):
    seen: dict = {}

    def _mock_llm(schema: Any, messages: List[Any], **_kw: Any) -> Any:
        tel = {"llm_provider": "t", "llm_model": "t", "fallback_triggered": False, "fallback_reason": None, "latency_ms": 1}
        if schema is YouTubeShortsSEOOutput:
            seen["writer_system"] = messages[0].content
            return (
                YouTubeShortsSEOOutput(
                    title="Generative AI in 2 Minutes",
                    description="Generative AI explained in 2 minutes.",
                    tags=["ai"],
                    hashtags=["#AI"],
                    pinned_comment="Questions?",
                    hook_rationale="x",
                ),
                tel,
            )
        seen["critic_user"] = messages[1].content
        return CriticVerdict(seo_score=90, passed=True, strengths=[], feedback=[]), tel

    monkeypatch.setattr("app.graphs.strategy.invoke_structured_with_telemetry", _mock_llm)
    run_seo_strategy_for_placement(
        post_id="p",
        spec_key="youtube_shorts",
        content_brief={"core_thesis": "x", "duration_sec": 122.08},
        language="english",
    )

    assert "2:02" in seen["critic_user"]
    assert "NEVER invent URLs" in seen["writer_system"]
