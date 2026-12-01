"""Saved competitor channels: 24h-cached AI analysis + per-run topic-relevant examples."""

import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List

import pytest

from app.db.models import CompetitorChannel
from app.services import competitor_insights as ci
from app.services.youtube_data import YouTubeDataError

NOW = datetime(2026, 12, 1, 12, tzinfo=timezone.utc)


def _channel(**overrides: Any) -> CompetitorChannel:
    values: Dict[str, Any] = dict(
        id=uuid.uuid4(),
        platform="youtube",
        channel_id="UC" + "x" * 22,
        handle="@techcreator",
        title="Tech Creator",
        uploads_playlist_id="UUxyz",
        enabled=True,
        stats=None,
        top_videos=None,
        insights=None,
        analyzed_at=None,
        analysis_error=None,
    )
    values.update(overrides)
    return CompetitorChannel(**values)


def _video(vid: str, title: str, views: int, outlier: float, tags: List[str] | None = None) -> Dict[str, Any]:
    return {
        "video_id": vid,
        "title": title,
        "tags": tags or [],
        "views": views,
        "outlier_score": outlier,
        "is_short": False,
        "duration_sec": 600,
        "published_at": "2026-11-01T00:00:00+00:00",
    }


# --- Cache freshness ------------------------------------------------------------ #
def test_never_analyzed_channel_is_stale():
    assert ci.is_stale(_channel(), now=NOW) is True


def test_recent_analysis_is_fresh_and_old_one_is_stale():
    assert ci.is_stale(_channel(analyzed_at=NOW - timedelta(hours=3), insights={"summary": "x"}), now=NOW) is False
    assert ci.is_stale(_channel(analyzed_at=NOW - timedelta(hours=25), insights={"summary": "x"}), now=NOW) is True


# --- Topic relevance ------------------------------------------------------------- #
def test_relevant_examples_prefer_videos_on_the_same_topic():
    top = [
        _video("1", "My Desk Setup Tour 2026", 900_000, 9.0),
        _video("2", "I Tested Every Budget Earbuds Under $50", 400_000, 4.0, tags=["earbuds", "budget"]),
        _video("3", "The Truth About Wireless Earbuds", 300_000, 3.0),
        _video("4", "Vlog: Tokyo", 800_000, 8.0),
    ]

    picks = ci.select_relevant_examples(top, keywords=["budget earbuds", "wireless audio"], limit=2)

    assert [p["video_id"] for p in picks] == ["2", "3"]


def test_relevant_examples_fall_back_to_top_outliers_when_nothing_matches():
    top = [_video("1", "Desk Setup", 900_000, 9.0), _video("2", "Tokyo Vlog", 800_000, 8.0)]

    picks = ci.select_relevant_examples(top, keywords=["sourdough bread"], limit=1)

    assert [p["video_id"] for p in picks] == ["1"]


# --- Refreshing a channel -------------------------------------------------------- #
def _fake_youtube(monkeypatch: pytest.MonkeyPatch, videos: List[Dict[str, Any]]) -> None:
    monkeypatch.setattr(
        ci.yt,
        "fetch_channel",
        lambda ref, api_key: {
            "channel_id": "UC" + "x" * 22,
            "handle": "@techcreator",
            "title": "Tech Creator",
            "avatar_url": "https://img/a.jpg",
            "subscriber_count": 250_000,
            "video_count": 300,
            "uploads_playlist_id": "UUxyz",
        },
    )
    monkeypatch.setattr(ci.yt, "fetch_recent_videos", lambda playlist, api_key, max_results=50: videos)


def _raw(vid: str, title: str, views: int, days_ago: int) -> Dict[str, Any]:
    return {
        "video_id": vid,
        "title": title,
        "description": "Desc " + title,
        "tags": ["tech"],
        "views": views,
        "likes": 10,
        "comments": 2,
        "duration_sec": 600,
        "published_at": (NOW - timedelta(days=days_ago)).isoformat(),
        "thumbnail_url": None,
    }


def test_refresh_channel_stores_stats_outliers_and_ai_insights(monkeypatch: pytest.MonkeyPatch):
    videos = [_raw(str(i), f"Video {i}", 10_000 * (i + 1), days_ago=10 + i) for i in range(12)]
    videos.append(_raw("hit", "I Tried The $20 Phone For 30 Days", 2_000_000, days_ago=40))
    _fake_youtube(monkeypatch, videos)
    seen: Dict[str, Any] = {}

    def _llm(schema: Any, messages: List[Any]) -> Any:
        seen["prompt"] = messages[1].content
        return (
            ci.ChannelInsights(
                summary="Winners lead with a personal challenge and a number.",
                title_patterns=["'I Tried X For N Days' challenge framing"],
                hook_and_description_patterns=["First line restates the challenge"],
                tag_and_hashtag_patterns=["8-12 specific tags"],
                format_notes=["Long-form 10-15 min"],
            ),
            {"llm_provider": "test", "llm_model": "test", "fallback_triggered": False, "latency_ms": 5},
        )

    monkeypatch.setattr(ci, "invoke_structured_with_telemetry", _llm)
    row = _channel(stats=None)

    ci.refresh_channel(row, api_key="k", now=NOW)

    assert row.analyzed_at == NOW
    assert row.analysis_error is None
    assert row.subscriber_count == 250_000
    assert row.stats["videos_sampled"] == 13
    assert row.top_videos[0]["video_id"] == "hit"
    assert row.top_videos[0]["outlier_score"] > 10
    assert row.insights["title_patterns"] == ["'I Tried X For N Days' challenge framing"]
    # The AI sees the winners, with how much they beat the channel's normal
    assert "I Tried The $20 Phone For 30 Days" in seen["prompt"]
    assert "x their median" in seen["prompt"]


def test_refresh_channel_records_errors_without_raising(monkeypatch: pytest.MonkeyPatch):
    def _boom(ref: Any, api_key: Any) -> Any:
        raise YouTubeDataError("The daily YouTube API quota is used up.")

    monkeypatch.setattr(ci.yt, "fetch_channel", _boom)
    row = _channel(insights={"summary": "old"}, analyzed_at=NOW - timedelta(days=2))

    ci.refresh_channel(row, api_key="k", now=NOW)

    assert "quota" in row.analysis_error
    assert row.insights == {"summary": "old"}  # keeps the last good analysis


# --- Per-run insights ----------------------------------------------------------- #
def test_run_insights_use_cache_refresh_stale_and_skip_disabled(monkeypatch: pytest.MonkeyPatch):
    refreshed: List[str] = []

    def _refresh(row: CompetitorChannel, api_key: str, now: datetime) -> None:
        refreshed.append(row.title)
        row.insights = {"summary": "fresh", "title_patterns": ["p"]}
        row.top_videos = [_video("v", "Earbuds review", 1000, 2.0)]
        row.stats = {"median_views": 500}
        row.analyzed_at = now

    monkeypatch.setattr(ci, "refresh_channel", _refresh)
    fresh = _channel(
        title="Fresh",
        handle="@fresh",
        analyzed_at=NOW - timedelta(hours=1),
        insights={"summary": "cached", "title_patterns": ["Numbers first"]},
        top_videos=[_video("a", "Budget earbuds tested", 50_000, 5.0)],
        stats={"median_views": 10_000},
    )
    stale = _channel(title="Stale", handle="@stale", channel_id="UC" + "y" * 22)

    result = ci.build_run_insights([fresh, stale], keywords=["earbuds"], api_key="k", now=NOW)

    assert refreshed == ["Stale"]
    assert [c["title"] for c in result["channels"]] == ["Fresh", "Stale"]
    assert result["channels"][0]["insights"]["summary"] == "cached"
    assert result["channels"][0]["examples"][0]["title"] == "Budget earbuds tested"
    assert result["cached"] == 1 and result["refreshed"] == 1


def test_run_insights_without_api_key_use_cache_only(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(ci, "refresh_channel", lambda *a, **k: pytest.fail("must not call YouTube without a key"))
    stale_with_old_data = _channel(
        analyzed_at=NOW - timedelta(days=3), insights={"summary": "old but usable"}, top_videos=[], stats={}
    )
    never = _channel(channel_id="UC" + "z" * 22)

    result = ci.build_run_insights([stale_with_old_data, never], keywords=[], api_key=None, now=NOW)

    assert [c["insights"]["summary"] for c in result["channels"]] == ["old but usable"]


def test_playbook_lines_are_attributed_to_the_channel():
    run = {
        "channels": [
            {
                "title": "Tech Creator",
                "handle": "@techcreator",
                "insights": {
                    "summary": "Winners lead with a challenge.",
                    "title_patterns": ["'I Tried X' framing"],
                    "hook_and_description_patterns": [],
                    "tag_and_hashtag_patterns": ["10 tags"],
                    "format_notes": [],
                },
                "examples": [{"title": "I Tried The $20 Phone", "outlier_score": 12.3, "views": 2_000_000}],
            }
        ]
    }

    lines = ci.playbook_lines(run)

    assert "[@techcreator] 'I Tried X' framing" in lines
    assert any("I Tried The $20 Phone" in line and "12.3x" in line for line in lines)


def test_insights_accept_lists_the_ai_sent_as_json_text():
    """Some models return list fields as a JSON string; accept it instead of failing over."""
    parsed = ci.ChannelInsights.model_validate(
        {
            "summary": "s",
            "title_patterns": '["A: [N] Things", "B"]',
            "hook_and_description_patterns": "Single pattern as plain text",
            "tag_and_hashtag_patterns": [],
            "format_notes": None,
        }
    )

    assert parsed.title_patterns == ["A: [N] Things", "B"]
    assert parsed.hook_and_description_patterns == ["Single pattern as plain text"]
    assert parsed.format_notes == []


def test_words_common_to_the_whole_channel_do_not_count_as_topic_matches():
    """On an AI channel 'AI' is in nearly every title, so it says nothing about topic."""
    top = [
        _video("1", "ANOTHER Flying Car? (Not Tesla / Not AI)", 2_300_000, 88.8),
        _video("2", "AI News: 24 Things You Need To Know", 176_000, 6.8),
        _video("3", "Claude Can Now Build Desktop Apps", 120_000, 4.6),
        _video("4", "AI Agents Are Getting Scary Good", 150_000, 5.8),
        _video("5", "The Best AI Video Tools Right Now", 140_000, 5.4),
    ]

    picks = ci.select_relevant_examples(top, keywords=["Claude AI", "AI desktop apps"], limit=3)

    assert [p["video_id"] for p in picks] == ["3"]


def test_everyday_words_from_the_video_summary_do_not_count_as_topic_matches():
    top = [
        _video("1", "ANOTHER Flying Car? (Not Tesla / Not AI)", 2_300_000, 88.8),
        _video("2", "Claude Can Now Build Desktop Apps", 120_000, 4.6),
        _video("3", "This Is Not What You Think", 90_000, 3.0),
    ]
    summary = "Claude now lets you build apps that are not packaged, and this is just the start."

    picks = ci.select_relevant_examples(top, keywords=[summary, "Claude desktop apps"], limit=3)

    assert [p["video_id"] for p in picks] == ["2"]


def test_words_found_in_most_of_the_channels_titles_are_ignored():
    top = [_video(str(i), f"Robots Weekly {i}: Topic {i}", 1000, 2.0) for i in range(5)]
    top.append(_video("x", "Robots Weekly: Claude Desktop Apps", 1000, 1.5))

    picks = ci.select_relevant_examples(top, keywords=["robots weekly claude"], limit=3)

    assert [p["video_id"] for p in picks] == ["x"]
