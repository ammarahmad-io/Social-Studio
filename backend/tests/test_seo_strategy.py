"""Stage 3 (Workflow 3B + 3A prompt fixes) automated pytest suite: 6 fast, mocked/CI-safe tests."""

from datetime import datetime, timezone
from typing import Any, List

import pytest

from app.graphs.research.web_research import (
    build_query_planner_system_prompt,
    build_synthesizer_system_prompt,
)
from app.graphs.strategy import (
    run_deterministic_checks,
    run_seo_strategy_for_placement,
)
from app.specs.outputs import (
    CriticVerdict,
    XPostSEOOutput,
    YouTubeShortsSEOOutput,
)


def _base_brief() -> dict:
    return {
        "core_thesis": "Anthropic launched Claude Desktop Install as app beta on November 24, 2026.",
        "niche_category": "AI & Developer Tools",
        "target_audience": "Developers & AI Builders",
        "tone": "Direct and energetic",
        "detected_hooks": ["You can now one-click build and install desktop apps with Claude."],
        "key_points": ["Native Mac & Windows desktop app install", "Plugs into connectors"],
        "chapters": [],
        "candidate_keywords": ["Claude desktop app", "Install as app", "AI app builder"],
    }


# --------------------------------------------------------------------------- #
# 1. Stage 3A Prompt Audit Fix: Today's UTC Date & Packaging-Only Rule
# --------------------------------------------------------------------------- #
def test_web_research_prompt_injects_today_utc_date_and_packaging_only() -> None:
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    planner_prompt = build_query_planner_system_prompt()
    synth_prompt = build_synthesizer_system_prompt()

    assert today in planner_prompt
    assert today in synth_prompt
    assert "NEVER rewrite" in synth_prompt or "downgrade newer dates" in synth_prompt
    assert "NEVER include filming" in synth_prompt
    assert "post-upload packaging" in synth_prompt.lower()


# --------------------------------------------------------------------------- #
# 2. Deterministic Checks: YouTube Title, UTF-8 Bytes, Tags, Hashtags & Chapters
# --------------------------------------------------------------------------- #
def test_deterministic_checks_catch_youtube_title_description_tags_and_chapters() -> None:
    bad_draft = {
        "title": "A" * 105,  # > 100 chars
        "description": "00:10 Intro\n00:05 Backwards Chapter\n" + ("é" * 2600),  # > 5000 UTF-8 bytes + bad chapters
        "tags": ["#BadHashTag", "x" * 510],  # > 500 chars & starts with #
        "hashtags": ["#Claude AI", "NoHash"],  # space inside hashtag & missing #
    }

    violations = run_deterministic_checks("youtube_long", bad_draft, content_brief={"duration_sec": 120})

    joined = " | ".join(violations)
    assert "title is 105 chars" in joined
    assert "UTF-8 bytes" in joined
    assert "max 500 chars" in joined
    assert "must not start with '#'" in joined
    assert "contains spaces" in joined
    assert "must start at 00:00" in joined
    assert "strictly ascending" in joined


# --------------------------------------------------------------------------- #
# 3. Deterministic Checks: TikTok UTF-16 Runes & X 280-Char Limit
# --------------------------------------------------------------------------- #
def test_deterministic_checks_catch_tiktok_utf16_runes_and_x_280_limit() -> None:
    # Each emoji is 2 UTF-16 code units; 1200 emojis = 2400 UTF-16 runes (> 2200) even though len() == 1200!
    tiktok_draft = {
        "caption": "🚀" * 1200,
        "hashtags": ["#AI"],
    }
    tt_violations = run_deterministic_checks("tiktok_video", tiktok_draft)
    assert any("UTF-16 runes" in v for v in tt_violations), tt_violations

    x_draft = {
        "caption": "X" * 285,
        "hashtags": ["#ClaudeAI"],
        "thread_follow_up": "Y" * 290,
    }
    x_violations = run_deterministic_checks("x_post", x_draft)
    assert any("X post is 285 chars" in v for v in x_violations)
    assert any("thread_follow_up is 290 chars" in v for v in x_violations)


# --------------------------------------------------------------------------- #
# 4. Strategy Graph Happy Path (Single Pass, 0 Revisions)
# --------------------------------------------------------------------------- #
def test_strategy_graph_happy_path_single_pass(monkeypatch: pytest.MonkeyPatch) -> None:
    def _mock_llm(schema: Any, messages: List[Any], **_kw: Any) -> Any:
        if schema is YouTubeShortsSEOOutput:
            return YouTubeShortsSEOOutput(
                title="Claude Desktop Now Builds & Installs Native Apps in 1 Click",
                description="Anthropic just launched Install as app in Claude Desktop (2026). Build native Mac/Windows apps with zero code signing.",
                tags=["Claude desktop app", "Anthropic Install as app", "AI app builder"],
                hashtags=["#ClaudeAI", "#Anthropic", "#Shorts"],
                pinned_comment="What desktop mini-app would you build first with Claude?",
                hook_rationale="Front-loads the exact official feature and 1-click value prop.",
            ), {
                "llm_provider": "agnes",
                "llm_model": "agnes-3.0-flash",
                "fallback_triggered": False,
                "fallback_reason": None,
                "latency_ms": 120,
            }
        return CriticVerdict(
            seo_score=93,
            passed=True,
            strengths=["Punchy 59-char mobile title", "Accurate official naming"],
            feedback=[],
        ), {
            "llm_provider": "agnes",
            "llm_model": "agnes-3.0-flash",
            "fallback_triggered": False,
            "fallback_reason": None,
            "latency_ms": 80,
        }

    monkeypatch.setattr("app.graphs.strategy.invoke_structured_with_telemetry", _mock_llm)

    final_state = run_seo_strategy_for_placement(
        post_id="post-seo-1",
        spec_key="youtube_shorts",
        content_brief=_base_brief(),
        research_context={"fresh_facts": ["Launched November 24, 2026"]},
        language="english",
    )

    assert final_state["passed"] is True
    assert final_state["revision_count"] == 0
    assert final_state["seo_score"] == 93
    assert final_state["deterministic_violations"] == []
    assert final_state["editor_fields"]["title"].startswith("Claude Desktop")
    assert "#ClaudeAI" in final_state["editor_fields"]["hashtags"]


# --------------------------------------------------------------------------- #
# 5. Strategy Graph Self-Corrects Intentional X Length Violation in 1 Revision
# --------------------------------------------------------------------------- #
def test_strategy_graph_self_corrects_intentional_length_violation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    strategist_calls = {"count": 0}

    def _mock_llm(schema: Any, messages: List[Any], **_kw: Any) -> Any:
        if schema is XPostSEOOutput:
            strategist_calls["count"] += 1
            if strategist_calls["count"] == 1:
                # Intentional 350-char violation on attempt 0
                return XPostSEOOutput(
                    caption="Anthropic Claude Desktop Install as app lets you build native apps! " * 6,
                    hashtags=["#ClaudeAI"],
                    thread_follow_up=None,
                    hook_rationale="Draft 0 (too long)",
                ), {
                    "llm_provider": "agnes",
                    "llm_model": "agnes-3.0-flash",
                    "fallback_triggered": False,
                    "fallback_reason": None,
                    "latency_ms": 100,
                }
            # Self-corrected <= 280 chars on revision 1
            return XPostSEOOutput(
                caption="Anthropic just rolled out 'Install as app' in Claude Desktop: 1-click native Mac/Windows apps, zero packaging or API keys. #ClaudeAI",
                hashtags=["#ClaudeAI", "#Anthropic"],
                thread_follow_up="What utility would you turn into a menu-bar app first?",
                hook_rationale="Crisp 134-char hook within X limits.",
            ), {
                "llm_provider": "agnes",
                "llm_model": "agnes-3.0-flash",
                "fallback_triggered": False,
                "fallback_reason": None,
                "latency_ms": 110,
            }

        # Even if Critic LLM optimistically tried to pass draft 0, deterministic checks override it!
        return CriticVerdict(
            seo_score=90,
            passed=True,
            strengths=["Clear product value"],
            feedback=[],
        ), {
            "llm_provider": "agnes",
            "llm_model": "agnes-3.0-flash",
            "fallback_triggered": False,
            "fallback_reason": None,
            "latency_ms": 75,
        }

    monkeypatch.setattr("app.graphs.strategy.invoke_structured_with_telemetry", _mock_llm)

    final_state = run_seo_strategy_for_placement(
        post_id="post-seo-x",
        spec_key="x_post",
        content_brief=_base_brief(),
        language="english",
    )

    assert strategist_calls["count"] == 2
    assert final_state["revision_count"] == 1
    assert final_state["passed"] is True
    assert final_state["deterministic_violations"] == []
    assert len(final_state["editor_fields"]["caption"]) <= 280


# --------------------------------------------------------------------------- #
# 6. Strategy Graph Caps Strictly at 2 Self-Correction Revisions (No Infinite Loop)
# --------------------------------------------------------------------------- #
def test_strategy_graph_caps_at_two_revisions(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.config.settings.SEO_MAX_REVISIONS", 2)
    strategist_calls = {"count": 0}

    def _mock_llm(schema: Any, messages: List[Any], **_kw: Any) -> Any:
        if schema is XPostSEOOutput:
            strategist_calls["count"] += 1
            return XPostSEOOutput(
                caption="Short valid draft that critic keeps rejecting for style.",
                hashtags=["#AI"],
                thread_follow_up=None,
                hook_rationale="Test draft",
            ), {
                "llm_provider": "agnes",
                "llm_model": "agnes-3.0-flash",
                "fallback_triggered": False,
                "fallback_reason": None,
                "latency_ms": 60,
            }
        return CriticVerdict(
            seo_score=60,
            passed=False,
            strengths=[],
            feedback=["Make the hook stronger."],
        ), {
            "llm_provider": "agnes",
            "llm_model": "agnes-3.0-flash",
            "fallback_triggered": False,
            "fallback_reason": None,
            "latency_ms": 50,
        }

    monkeypatch.setattr("app.graphs.strategy.invoke_structured_with_telemetry", _mock_llm)

    final_state = run_seo_strategy_for_placement(
        post_id="post-seo-cap",
        spec_key="x_post",
        content_brief=_base_brief(),
        language="english",
    )

    # 1 initial pass + 2 revisions = 3 strategist calls max, stopping cleanly at revision_count == 2
    assert strategist_calls["count"] == 3
    assert final_state["revision_count"] == 2
    assert final_state["passed"] is False


# --------------------------------------------------------------------------- #
# 7. Strategist & Critic Enforce Content vs. Packaging Boundary & Playbook Fields
# --------------------------------------------------------------------------- #
def test_strategist_enforces_content_vs_packaging_boundary_and_consumes_playbook(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured_messages: dict[str, list[str]] = {}

    def _mock_llm(schema: Any, messages: List[Any], **_kw: Any) -> Any:
        captured_messages[schema.__name__] = [str(m.content) for m in messages]
        if schema is YouTubeShortsSEOOutput:
            return YouTubeShortsSEOOutput(
                title="Build Native Apps in 1 Click With Claude Desktop",
                description="One-click native Mac & Windows desktop apps inside Claude Desktop.",
                tags=["Claude desktop app", "Install as app"],
                hashtags=["#ClaudeAI", "#Shorts"],
                pinned_comment="What desktop app would you build first?",
                hook_rationale="Follows title_formulas while keeping facts 100% grounded in ContentBrief.",
            ), {
                "llm_provider": "agnes",
                "llm_model": "agnes-3.0-flash",
                "fallback_triggered": False,
                "fallback_reason": None,
                "latency_ms": 90,
            }
        return CriticVerdict(
            seo_score=94,
            passed=True,
            strengths=["Strictly grounded in ContentBrief", "Followed 2-hashtag playbook rule"],
            feedback=[],
        ), {
            "llm_provider": "agnes",
            "llm_model": "agnes-3.0-flash",
            "fallback_triggered": False,
            "fallback_reason": None,
            "latency_ms": 70,
        }

    monkeypatch.setattr("app.graphs.strategy.invoke_structured_with_telemetry", _mock_llm)

    playbook = {
        "playbook_mode": "seo_packaging",
        "title_formulas": ["Build [Outcome] in 1 Click With [Tool]"],
        "description_structure": ["Lead with 1-line summary above the mobile fold."],
        "hashtag_and_tag_strategy": ["Use 2-3 focused hashtags max (#Shorts + 1-2 topic tags)."],
        "hook_and_cta_patterns": ["Pin a single-question CTA comment."],
        "things_to_avoid": ["Do not stuff 10+ hashtags or invent unverified pricing."],
        "competitor_structural_takeaways": [],
    }

    final_state = run_seo_strategy_for_placement(
        post_id="post-seo-boundary",
        spec_key="youtube_shorts",
        content_brief=_base_brief(),
        research_context=playbook,
        language="english",
    )

    assert final_state["passed"] is True
    strat_sys, strat_user = captured_messages["YouTubeShortsSEOOutput"]
    critic_sys, critic_user = captured_messages["CriticVerdict"]

    # Boundary instructions present in both Strategist and Critic system prompts
    assert "STRICT CONTENT vs. PACKAGING BOUNDARY" in strat_sys
    assert "100% from `ContentBrief` and `user_instructions`" in strat_sys
    assert "SEO & Packaging Playbook" in strat_sys
    assert "NEVER copy internal `ContentBrief` metadata labels" in strat_sys
    assert "Match hashtag intent strictly to the actual format" in strat_sys
    assert "STRICT CONTENT vs. PACKAGING BOUNDARY" in critic_sys
    assert "things_to_avoid" in critic_sys
    assert "robotic metadata leakage" in critic_sys

    # Playbook fields injected into Strategist and Critic user prompts
    for field_name in (
        "title_formulas",
        "description_structure",
        "hashtag_and_tag_strategy",
        "things_to_avoid",
    ):
        assert field_name in strat_user
        assert field_name in critic_user
    assert "Build [Outcome] in 1 Click With [Tool]" in strat_user
    assert "Do not stuff 10+ hashtags" in strat_user
