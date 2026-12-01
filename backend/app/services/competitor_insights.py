"""Saved competitor channels → packaging insights for the SEO writer.

Per channel (cached COMPETITOR_CACHE_HOURS):
  YouTube Data API (≈3 quota units) → stats + outlier scores → one AI analysis of what
  the channel's winners do differently (packaging only, never content).
Per run (no extra AI calls):
  pick the channel's top videos that are most relevant to *this* post's topic.
"""

import json
import logging
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select

from app.config import settings
from app.db.models import CompetitorChannel
from app.services import youtube_data as yt
from app.services.llm import invoke_structured_with_telemetry

logger = logging.getLogger(__name__)

TOP_VIDEOS_STORED = 25
WINNERS_FOR_ANALYSIS = 10
LOSERS_FOR_CONTRAST = 5
EXAMPLES_PER_RUN = 3
_WORD_RE = re.compile(r"[a-z0-9$]+")
_STOPWORDS = {
    "the", "and", "for", "with", "not", "but", "are", "was", "were", "this", "that", "these", "those", "what",
    "why", "how", "who", "when", "where", "which", "you", "your", "yours", "our", "their", "them", "they",
    "his", "her", "its", "just", "now", "new", "all", "any", "can", "will", "would", "could", "should", "about",
    "from", "into", "out", "over", "more", "most", "very", "really", "than", "then", "there", "here", "has",
    "have", "had", "get", "got", "lets", "let", "make", "makes", "made", "one", "two", "also", "only", "even",
    "start", "way", "thing", "things", "know", "need", "think", "see", "use", "using", "like", "every", "week",
}
# A word in more than this share of a channel's top titles describes the channel, not a topic.
_CHANNEL_COMMON_SHARE = 0.5


class ChannelInsights(BaseModel):
    summary: str = Field(..., description="One plain sentence: what this channel's best videos do differently")
    title_patterns: List[str] = Field(default_factory=list, description="2-4 reusable title structures with placeholders")
    hook_and_description_patterns: List[str] = Field(default_factory=list, description="1-3 opening-line / description layout habits")
    tag_and_hashtag_patterns: List[str] = Field(default_factory=list, description="0-2 tag/hashtag habits")
    format_notes: List[str] = Field(default_factory=list, description="0-2 notes on format (Shorts vs long, length)")

    @field_validator(
        "title_patterns", "hook_and_description_patterns", "tag_and_hashtag_patterns", "format_notes", mode="before"
    )
    @classmethod
    def _coerce_list(cls, value: Any) -> List[str]:
        """Some models send list fields as JSON text or a single string; accept both instead of failing over."""
        if value is None:
            return []
        if isinstance(value, str):
            text = value.strip()
            if text.startswith("["):
                try:
                    parsed = json.loads(text)
                    if isinstance(parsed, list):
                        return [str(v) for v in parsed]
                except ValueError:
                    pass
            return [text] if text else []
        return value


def _now() -> datetime:
    return datetime.now(timezone.utc)


def is_stale(channel: CompetitorChannel, now: Optional[datetime] = None) -> bool:
    if not channel.insights or not channel.analyzed_at:
        return True
    analyzed = channel.analyzed_at if channel.analyzed_at.tzinfo else channel.analyzed_at.replace(tzinfo=timezone.utc)
    return (now or _now()) - analyzed > timedelta(hours=settings.COMPETITOR_CACHE_HOURS)


# --------------------------------------------------------------------------- #
# AI analysis
# --------------------------------------------------------------------------- #
_SYSTEM_PROMPT = """You analyse a YouTube creator's channel for Social Studio, a tool that writes titles, descriptions and tags.

You get the channel's recent videos with their views and an outlier score (views ÷ the channel's own median views).
Find what the WINNERS (high outlier score) do differently from the weaker videos, in PACKAGING ONLY:
title structure and length, numbers, questions, personal framing, curiosity gaps, first description lines,
CTA placement, tag habits, Shorts vs long-form.

Rules:
- Packaging patterns only. Never summarise topics, opinions, products or facts from their videos.
- Never name the channel, the creator, their brand, website or products in a pattern. Describe tag habits
  generically (e.g. "a fixed ~10-tag channel-brand block + 2 topic tags"), never by listing their tags.
- Write title patterns as reusable templates with placeholders, e.g. "I Tried [Thing] For [N] Days".
- Base every pattern on the data given; be specific (lengths, counts), skip generic advice.
- Keep each item short (one line)."""


def _video_line(v: Dict[str, Any]) -> Dict[str, Any]:
    score = v.get("outlier_score")
    return {
        "title": v.get("title"),
        "performance": f"{score:.1f}x their median" if isinstance(score, (int, float)) else "too new to judge",
        "views": v.get("views"),
        "format": "Short" if v.get("is_short") else "long-form",
        "title_length": len(v.get("title") or ""),
        "first_description_line": (v.get("description") or "").strip().split("\n")[0][:200],
        "tags": list(v.get("tags") or [])[:12],
    }


def _analyse(channel: CompetitorChannel, stats: Dict[str, Any], scored: List[Dict[str, Any]]) -> Dict[str, Any]:
    judged = [v for v in scored if v.get("outlier_score") is not None]
    winners = judged[:WINNERS_FOR_ANALYSIS]
    losers = judged[-LOSERS_FOR_CONTRAST:] if len(judged) > WINNERS_FOR_ANALYSIS else []
    prompt = (
        f"Channel: {channel.title} ({channel.handle or channel.channel_id})\n"
        f"Median views: {stats.get('median_views')}; Shorts share: {stats.get('shorts_share')}; "
        f"uploads/week: {stats.get('uploads_per_week')}; videos sampled: {stats.get('videos_sampled')}\n\n"
        f"WINNERS (best outlier scores):\n{json.dumps([_video_line(v) for v in winners], ensure_ascii=False, indent=1)}\n\n"
        f"WEAKER VIDEOS (for contrast):\n{json.dumps([_video_line(v) for v in losers], ensure_ascii=False, indent=1)}"
    )
    insights, _tel = invoke_structured_with_telemetry(
        ChannelInsights, [SystemMessage(content=_SYSTEM_PROMPT), HumanMessage(content=prompt)]
    )
    return insights.model_dump()


def _slim(v: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "video_id": v["video_id"],
        "title": v.get("title") or "",
        "tags": list(v.get("tags") or [])[:15],
        "views": v.get("views") or 0,
        "outlier_score": v.get("outlier_score"),
        "is_short": bool(v.get("is_short")),
        "duration_sec": v.get("duration_sec") or 0,
        "published_at": v.get("published_at"),
        "thumbnail_url": v.get("thumbnail_url"),
    }


def refresh_channel(channel: CompetitorChannel, api_key: Optional[str], now: Optional[datetime] = None) -> None:
    """Re-fetch YouTube data and re-run the AI analysis. Never raises: errors land in analysis_error
    and the last good analysis is kept."""
    now = now or _now()
    try:
        info = yt.fetch_channel({"channel_id": channel.channel_id}, api_key)
        videos = yt.fetch_recent_videos(
            info["uploads_playlist_id"] or channel.uploads_playlist_id, api_key, settings.COMPETITOR_VIDEOS_SAMPLED
        )
        stats, scored = yt.compute_channel_stats(videos, now=now)
        insights = _analyse(channel, stats, scored) if scored else None
    except yt.YouTubeDataError as exc:
        channel.analysis_error = str(exc)
        return
    except Exception as exc:  # noqa: BLE001 — AI or network hiccup must not break the caller
        logger.warning("Competitor analysis failed for %s: %s", channel.title, exc)
        channel.analysis_error = f"Analysis failed ({type(exc).__name__}). Try refreshing later."
        return

    channel.handle = info.get("handle") or channel.handle
    channel.title = info.get("title") or channel.title
    channel.avatar_url = info.get("avatar_url")
    channel.subscriber_count = info.get("subscriber_count")
    channel.video_count = info.get("video_count")
    channel.uploads_playlist_id = info.get("uploads_playlist_id") or channel.uploads_playlist_id
    channel.stats = stats
    channel.top_videos = [_slim(v) for v in scored[:TOP_VIDEOS_STORED]]
    channel.insights = insights
    channel.analyzed_at = now
    channel.analysis_error = None if insights else "This channel has no public videos to learn from yet."


# --------------------------------------------------------------------------- #
# Per-run use
# --------------------------------------------------------------------------- #
def _words(text: str) -> set:
    return {w for w in _WORD_RE.findall(text.lower()) if w not in _STOPWORDS and len(w) > 2}


def select_relevant_examples(
    top_videos: List[Dict[str, Any]], keywords: List[str], limit: int = EXAMPLES_PER_RUN
) -> List[Dict[str, Any]]:
    """Top-performing videos closest to this post's topic (falls back to the best outliers)."""
    topic = set().union(*(_words(k) for k in keywords)) if keywords else set()
    video_words = [_words(" ".join([v.get("title") or "", *(v.get("tags") or [])])) for v in top_videos]
    if len(video_words) >= 4:
        # Ignore words that appear across most of the channel (e.g. "AI" on an AI channel).
        counts: Dict[str, int] = {}
        for words in video_words:
            for w in words:
                counts[w] = counts.get(w, 0) + 1
        topic = {w for w in topic if counts.get(w, 0) / len(video_words) <= _CHANNEL_COMMON_SHARE}
    ranked = []
    for v, words in zip(top_videos, video_words):
        overlap = len(topic & words)
        ranked.append((overlap, v.get("outlier_score") or 0, v))
    relevant = sorted((r for r in ranked if r[0] > 0), key=lambda r: (r[0], r[1]), reverse=True)
    if relevant:
        return [{**r[2], "topic_match": True} for r in relevant[:limit]]
    # Nothing on this topic: fall back to the channel's overall best performers.
    best = sorted(ranked, key=lambda r: r[1], reverse=True)
    return [{**r[2], "topic_match": False} for r in best[:limit]]


def build_run_insights(
    channels: List[CompetitorChannel],
    keywords: List[str],
    api_key: Optional[str],
    now: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Insights for this run: cached analysis (refreshed when stale) + topic-relevant examples."""
    now = now or _now()
    out: List[Dict[str, Any]] = []
    cached = refreshed = 0
    for channel in channels:
        if is_stale(channel, now) and api_key:
            refresh_channel(channel, api_key, now)
            refreshed += 1
        elif channel.insights:
            cached += 1
        if not channel.insights:
            continue
        out.append(
            {
                "channel_id": channel.channel_id,
                "title": channel.title,
                "handle": channel.handle,
                "median_views": (channel.stats or {}).get("median_views"),
                "insights": channel.insights,
                "examples": [
                    {"title": v["title"], "views": v.get("views"), "outlier_score": v.get("outlier_score"),
                     "video_id": v["video_id"], "topic_match": bool(v.get("topic_match"))}
                    for v in select_relevant_examples(channel.top_videos or [], keywords)
                ],
            }
        )
    return {"channels": out, "cached": cached, "refreshed": refreshed}


def load_run_channels(db: Any, channel_ids: Optional[List[str]]) -> List[CompetitorChannel]:
    """Channels for a run: the ones chosen in the composer (if given), else all enabled. Capped per run."""
    rows = [
        c
        for c in db.scalars(select(CompetitorChannel).order_by(CompetitorChannel.created_at))
        if c.enabled
    ]
    if channel_ids is not None:
        wanted = set(channel_ids)
        rows = [c for c in rows if str(c.id) in wanted]
    return rows[: settings.COMPETITOR_MAX_PER_RUN]


def playbook_lines(run: Dict[str, Any]) -> List[str]:
    """Flatten run insights into short, attributed lines for the writer's playbook."""
    lines: List[str] = []
    for ch in run.get("channels") or []:
        tag = ch.get("handle") or ch.get("title")
        ins = ch.get("insights") or {}
        if ins.get("summary"):
            lines.append(f"[{tag}] {ins['summary']}")
        for key in ("title_patterns", "hook_and_description_patterns", "tag_and_hashtag_patterns", "format_notes"):
            lines.extend(f"[{tag}] {item}" for item in ins.get(key) or [])
        for ex in ch.get("examples") or []:
            score = ex.get("outlier_score")
            perf = f"{score:.1f}x their median views" if isinstance(score, (int, float)) else "recent"
            topic = "" if ex.get("topic_match", True) else ", different topic"
            lines.append(f"[{tag}] Top performer ({perf}{topic}), structure only: \"{ex['title']}\"")
    return lines
