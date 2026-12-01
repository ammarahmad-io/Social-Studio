"""YouTube Data API helpers for saved competitor channels (no network: HTTP is faked)."""

from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List

import pytest

from app.services import youtube_data as yt


# --- Parsing what the creator pastes ---------------------------------------------- #
@pytest.mark.parametrize(
    "raw, expected",
    [
        ("@mkbhd", {"handle": "@mkbhd"}),
        ("mkbhd", {"handle": "@mkbhd"}),
        ("https://www.youtube.com/@mkbhd", {"handle": "@mkbhd"}),
        ("youtube.com/@mkbhd/videos", {"handle": "@mkbhd"}),
        ("https://m.youtube.com/@Some.Creator-1?si=x", {"handle": "@Some.Creator-1"}),
        ("https://www.youtube.com/channel/UCBJycsmduvYEL83R_U4JriQ", {"channel_id": "UCBJycsmduvYEL83R_U4JriQ"}),
        ("https://www.youtube.com/user/marquesbrownlee", {"username": "marquesbrownlee"}),
        ("https://www.youtube.com/c/mkbhd", {"handle": "@mkbhd"}),
    ],
)
def test_parse_channel_input(raw: str, expected: Dict[str, str]) -> None:
    assert yt.parse_channel_input(raw) == expected


@pytest.mark.parametrize("raw", ["", "   ", "https://www.youtube.com/watch?v=abc123", "https://example.com/@x"])
def test_parse_channel_input_rejects_non_channels(raw: str) -> None:
    with pytest.raises(yt.YouTubeDataError):
        yt.parse_channel_input(raw)


# --- Durations ------------------------------------------------------------------- #
@pytest.mark.parametrize("iso, sec", [("PT45S", 45), ("PT1M5S", 65), ("PT1H2M3S", 3723), ("P0D", 0), ("", 0)])
def test_parse_iso_duration(iso: str, sec: int) -> None:
    assert yt.parse_iso_duration(iso) == sec


# --- Stats & outliers ------------------------------------------------------------ #
NOW = datetime(2026, 12, 1, tzinfo=timezone.utc)


def _vid(vid: str, views: int, days_ago: float, duration: int = 600, title: str = "t") -> Dict[str, Any]:
    return {
        "video_id": vid,
        "title": title,
        "description": "",
        "tags": [],
        "views": views,
        "likes": 0,
        "comments": 0,
        "duration_sec": duration,
        "published_at": (NOW - timedelta(days=days_ago)).isoformat(),
    }


def test_outlier_scores_use_the_channels_own_median_and_skip_brand_new_videos() -> None:
    videos = [
        _vid("a", 100_000, 10),
        _vid("b", 120_000, 20),
        _vid("c", 80_000, 30),
        _vid("d", 600_000, 40),  # 6x outlier
        _vid("e", 5_000, 1),  # too new to judge
    ]

    stats, scored = yt.compute_channel_stats(videos, now=NOW)

    assert stats["median_views"] == 110_000
    assert stats["videos_sampled"] == 5
    by_id = {v["video_id"]: v for v in scored}
    assert by_id["d"]["outlier_score"] == pytest.approx(600_000 / 110_000, rel=1e-3)
    assert by_id["e"]["outlier_score"] is None
    assert scored[0]["video_id"] == "d"  # sorted best first


def test_stats_describe_format_mix_and_cadence() -> None:
    videos = [_vid(str(i), 1000, days_ago=i * 7, duration=40 if i % 2 else 900) for i in range(1, 9)]

    stats, _ = yt.compute_channel_stats(videos, now=NOW)

    assert stats["shorts_share"] == pytest.approx(0.5)
    assert stats["uploads_per_week"] == pytest.approx(8 / 7, rel=0.05)


# --- API calls (faked) ----------------------------------------------------------- #
class _FakeResponse:
    def __init__(self, status: int, payload: Dict[str, Any]) -> None:
        self.status_code = status
        self._payload = payload

    def json(self) -> Dict[str, Any]:
        return self._payload


def test_fetch_channel_by_handle(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: List[Dict[str, Any]] = []

    def _get(url: str, params: Dict[str, Any], timeout: float) -> _FakeResponse:
        calls.append(params)
        return _FakeResponse(
            200,
            {
                "items": [
                    {
                        "id": "UC123",
                        "snippet": {
                            "title": "Creator",
                            "customUrl": "@creator",
                            "thumbnails": {"default": {"url": "https://img/a.jpg"}},
                        },
                        "statistics": {"subscriberCount": "1500", "videoCount": "42"},
                        "contentDetails": {"relatedPlaylists": {"uploads": "UU123"}},
                    }
                ]
            },
        )

    monkeypatch.setattr(yt.httpx, "get", _get)

    ch = yt.fetch_channel({"handle": "@creator"}, api_key="k")

    assert calls[0]["forHandle"] == "@creator"
    assert ch == {
        "channel_id": "UC123",
        "handle": "@creator",
        "title": "Creator",
        "avatar_url": "https://img/a.jpg",
        "subscriber_count": 1500,
        "video_count": 42,
        "uploads_playlist_id": "UU123",
    }


def test_fetch_channel_not_found(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(yt.httpx, "get", lambda url, params, timeout: _FakeResponse(200, {"items": []}))
    with pytest.raises(yt.YouTubeDataError, match="couldn't find"):
        yt.fetch_channel({"handle": "@nobody"}, api_key="k")


def test_api_errors_are_explained(monkeypatch: pytest.MonkeyPatch) -> None:
    payload = {"error": {"code": 403, "message": "quota", "errors": [{"reason": "quotaExceeded"}]}}
    monkeypatch.setattr(yt.httpx, "get", lambda url, params, timeout: _FakeResponse(403, payload))
    with pytest.raises(yt.YouTubeDataError, match="daily YouTube API quota"):
        yt.fetch_channel({"handle": "@x"}, api_key="k")


def test_missing_api_key_is_explained() -> None:
    with pytest.raises(yt.YouTubeDataError, match="YOUTUBE_API_KEY"):
        yt.fetch_channel({"handle": "@x"}, api_key=None)
