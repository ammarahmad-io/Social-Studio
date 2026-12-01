"""YouTube Data API v3 (read-only, API key) for saved competitor channels.

Quota per channel refresh is tiny: channels.list (1) + playlistItems.list (1) +
videos.list (1) = ~3 units of the free 10,000/day.
"""

import re
import statistics
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlsplit

import httpx

API_BASE = "https://www.googleapis.com/youtube/v3"
TIMEOUT_SEC = 20.0
SHORTS_MAX_SEC = 180  # YouTube Shorts can be up to 3 minutes
MIN_AGE_HOURS_FOR_OUTLIER = 72  # brand-new videos are still gathering views

_HANDLE_RE = re.compile(r"^@?([A-Za-z0-9._-]{3,30})$")
_CHANNEL_ID_RE = re.compile(r"^UC[A-Za-z0-9_-]{22}$")
_DURATION_RE = re.compile(r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?")


class YouTubeDataError(Exception):
    """A creator-friendly error from reading YouTube data."""


# --------------------------------------------------------------------------- #
# Parsing
# --------------------------------------------------------------------------- #
def parse_channel_input(raw: str) -> Dict[str, str]:
    """Turn '@handle', a bare handle, or a channel URL into a lookup reference."""
    text = (raw or "").strip()
    if not text:
        raise YouTubeDataError("Paste a YouTube channel link or @handle.")

    if "/" in text or "youtube" in text.lower():
        url = text if "://" in text else f"https://{text}"
        parts = urlsplit(url)
        host = parts.netloc.lower()
        if not (host == "youtube.com" or host.endswith(".youtube.com")):
            raise YouTubeDataError("That isn't a YouTube link. Paste a channel link like youtube.com/@name.")
        segments = [s for s in parts.path.split("/") if s]
        if segments and segments[0].startswith("@"):
            return {"handle": segments[0]}
        if len(segments) >= 2 and segments[0] == "channel" and _CHANNEL_ID_RE.match(segments[1]):
            return {"channel_id": segments[1]}
        if len(segments) >= 2 and segments[0] == "user":
            return {"username": segments[1]}
        if len(segments) >= 2 and segments[0] == "c":
            return {"handle": f"@{segments[1]}"}  # legacy custom URLs usually match the handle
        raise YouTubeDataError(
            "That looks like a video or page link, not a channel. Paste the channel link (youtube.com/@name)."
        )

    if _CHANNEL_ID_RE.match(text):
        return {"channel_id": text}
    match = _HANDLE_RE.match(text)
    if match:
        return {"handle": f"@{match.group(1)}"}
    raise YouTubeDataError("Paste a YouTube channel link or @handle.")


def parse_iso_duration(value: str) -> int:
    match = _DURATION_RE.fullmatch(value or "")
    if not value or not match:
        return 0
    days, hours, minutes, seconds = (int(g) if g else 0 for g in match.groups())
    return days * 86400 + hours * 3600 + minutes * 60 + seconds


# --------------------------------------------------------------------------- #
# HTTP
# --------------------------------------------------------------------------- #
def _get(endpoint: str, params: Dict[str, Any], api_key: Optional[str]) -> Dict[str, Any]:
    if not api_key:
        raise YouTubeDataError("Add YOUTUBE_API_KEY to backend/.env to use competitor channels.")
    try:
        resp = httpx.get(f"{API_BASE}/{endpoint}", params={**params, "key": api_key}, timeout=TIMEOUT_SEC)
    except httpx.HTTPError as exc:
        raise YouTubeDataError(f"Couldn't reach YouTube ({type(exc).__name__}). Try again.") from exc

    payload = resp.json() if resp.status_code != 204 else {}
    if resp.status_code != 200:
        error = (payload or {}).get("error") or {}
        reasons = {e.get("reason") for e in error.get("errors") or []}
        if "quotaExceeded" in reasons or "dailyLimitExceeded" in reasons:
            raise YouTubeDataError("The daily YouTube API quota is used up. It resets at midnight Pacific time.")
        if "keyInvalid" in reasons or resp.status_code == 400 and "API key" in str(error.get("message")):
            raise YouTubeDataError("The YouTube API key is invalid. Check YOUTUBE_API_KEY in backend/.env.")
        if "accessNotConfigured" in reasons:
            raise YouTubeDataError("Enable 'YouTube Data API v3' for your Google Cloud project.")
        raise YouTubeDataError(f"YouTube API error ({resp.status_code}): {str(error.get('message') or '')[:200]}")
    return payload


def _best_thumbnail(thumbnails: Dict[str, Any]) -> Optional[str]:
    for size in ("medium", "high", "default"):
        url = (thumbnails or {}).get(size, {}).get("url")
        if url:
            return url
    return None


def fetch_channel(ref: Dict[str, str], api_key: Optional[str]) -> Dict[str, Any]:
    params: Dict[str, Any] = {"part": "snippet,statistics,contentDetails"}
    if "channel_id" in ref:
        params["id"] = ref["channel_id"]
    elif "username" in ref:
        params["forUsername"] = ref["username"]
    else:
        params["forHandle"] = ref["handle"]

    items = _get("channels", params, api_key).get("items") or []
    if not items:
        label = ref.get("handle") or ref.get("username") or ref.get("channel_id")
        raise YouTubeDataError(f"We couldn't find a YouTube channel for {label}.")

    item = items[0]
    snippet = item.get("snippet") or {}
    stats = item.get("statistics") or {}
    handle = snippet.get("customUrl") or ref.get("handle") or ""
    if handle and not handle.startswith("@"):
        handle = f"@{handle}"
    return {
        "channel_id": item["id"],
        "handle": handle or None,
        "title": snippet.get("title") or handle or item["id"],
        "avatar_url": _best_thumbnail(snippet.get("thumbnails") or {}),
        "subscriber_count": int(stats["subscriberCount"]) if stats.get("subscriberCount") else None,
        "video_count": int(stats["videoCount"]) if stats.get("videoCount") else None,
        "uploads_playlist_id": (item.get("contentDetails") or {}).get("relatedPlaylists", {}).get("uploads"),
    }


def fetch_recent_videos(uploads_playlist_id: str, api_key: Optional[str], max_results: int = 50) -> List[Dict[str, Any]]:
    """The channel's latest uploads with view/like counts, duration and tags."""
    listing = _get(
        "playlistItems",
        {"part": "contentDetails", "playlistId": uploads_playlist_id, "maxResults": min(max_results, 50)},
        api_key,
    )
    ids = [i["contentDetails"]["videoId"] for i in listing.get("items") or [] if i.get("contentDetails")]
    if not ids:
        return []

    details = _get("videos", {"part": "snippet,statistics,contentDetails", "id": ",".join(ids)}, api_key)
    videos: List[Dict[str, Any]] = []
    for item in details.get("items") or []:
        snippet = item.get("snippet") or {}
        stats = item.get("statistics") or {}
        videos.append(
            {
                "video_id": item["id"],
                "title": snippet.get("title") or "",
                "description": (snippet.get("description") or "")[:1500],
                "tags": list(snippet.get("tags") or [])[:25],
                "views": int(stats.get("viewCount") or 0),
                "likes": int(stats.get("likeCount") or 0),
                "comments": int(stats.get("commentCount") or 0),
                "duration_sec": parse_iso_duration((item.get("contentDetails") or {}).get("duration") or ""),
                "published_at": snippet.get("publishedAt"),
                "thumbnail_url": _best_thumbnail(snippet.get("thumbnails") or {}),
            }
        )
    return videos


# --------------------------------------------------------------------------- #
# Stats
# --------------------------------------------------------------------------- #
def _parse_time(value: Any) -> Optional[datetime]:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def compute_channel_stats(
    videos: List[Dict[str, Any]], now: Optional[datetime] = None
) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    """Median views, format mix, cadence, and each video's outlier score vs the channel's own median.

    Returns (stats, videos sorted by outlier score, best first). Videos younger than
    72h get outlier_score=None: they're still gathering views.
    """
    now = now or datetime.now(timezone.utc)
    scored = [dict(v) for v in videos]
    mature = [
        v for v in scored
        if (_parse_time(v.get("published_at")) or now) <= now
        and (now - (_parse_time(v.get("published_at")) or now)).total_seconds() >= MIN_AGE_HOURS_FOR_OUTLIER * 3600
    ]
    median_views = statistics.median([v["views"] for v in mature]) if mature else 0
    mature_ids = {v["video_id"] for v in mature}

    for v in scored:
        v["is_short"] = 0 < int(v.get("duration_sec") or 0) <= SHORTS_MAX_SEC
        v["outlier_score"] = (
            round(v["views"] / median_views, 4) if median_views and v["video_id"] in mature_ids else None
        )
    scored.sort(key=lambda v: (v["outlier_score"] is not None, v["outlier_score"] or 0, v["views"]), reverse=True)

    times = sorted(t for t in (_parse_time(v.get("published_at")) for v in scored) if t)
    span_weeks = max((times[-1] - times[0]).total_seconds() / (7 * 86400), 1.0) if len(times) > 1 else 1.0
    stats = {
        "videos_sampled": len(scored),
        "median_views": int(median_views),
        "shorts_share": round(sum(1 for v in scored if v["is_short"]) / len(scored), 3) if scored else 0.0,
        "uploads_per_week": round(len(scored) / span_weeks, 2) if scored else 0.0,
    }
    return stats, scored
