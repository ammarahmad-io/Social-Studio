"""Stage 3 (Workflow 3B): Platform-Specific Pydantic SEO Output Schemas."""

import json
import math
import re
from typing import Any, Dict, List, Optional, Type, get_args, get_origin
from pydantic import BaseModel, ConfigDict, Field, model_validator

_POINTS_TEXT_RE = re.compile(r"^\s*(\d+)\s*(?:/\s*\d+)?\s*(?:[:\-–—.]\s*(.*))?$", re.DOTALL)
_CHAPTER_LINE_RE = re.compile(
    r"(?m)^\s*((?:\d{1,2}:)?\d{1,2}:\d{2})\s*[-–—|]?\s*(.+?)\s*$"
)


def _json_from_text(text: str) -> Any:
    """Parse JSON text, allowing stray closing brackets after it ('{...}}'). None if it isn't valid."""
    try:
        parsed, end = json.JSONDecoder().raw_decode(text)
    except ValueError:
        return None
    return None if text[end:].strip(" \n\r\t]}") else parsed


def _is_model_field(annotation: Any) -> bool:
    return any(isinstance(t, type) and issubclass(t, BaseModel) for t in (annotation, *get_args(annotation)))


class AIOutput(BaseModel):
    """Base for models the AI fills in. Some models send list fields as JSON text
    ('["a", "b"]') or a single string, and nested objects as JSON text; accept those instead of
    failing validation, which would otherwise switch to the slow fallback model."""

    @model_validator(mode="before")
    @classmethod
    def _structures_from_text(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        data = dict(data)
        for name, field in cls.model_fields.items():
            value = data.get(name)
            if not isinstance(value, str):
                continue
            text = value.strip()
            if get_origin(field.annotation) not in (list, List):
                if text.startswith("{") and _is_model_field(field.annotation):
                    data[name] = _json_from_text(text) or value
                continue
            if text.startswith("["):
                parsed = _json_from_text(text)
                if isinstance(parsed, list):
                    data[name] = parsed
                    continue
            data[name] = [text] if text else []
        return data


class YouTubeLongSEOOutput(AIOutput):
    title: str = Field(..., description="YouTube video title (<= 100 chars) that sounds like a person, not a template")
    description: str = Field(
        ...,
        description="YouTube description (<= 5000 UTF-8 bytes) with strong 2-line hook, takeaways, and chronological 00:00 chapters",
    )
    tags: List[str] = Field(
        default_factory=list,
        description="YouTube keyword tags (total comma-joined character length <= 500 chars, NO # prefixes)",
    )
    hashtags: List[str] = Field(
        default_factory=list,
        description="3-5 space-free hashtags starting with '#' (e.g. '#ClaudeAI')",
    )
    pinned_comment: str = Field(..., description="Engaging pinned comment CTA to spark discussion")
    thumbnail_text_ideas: List[str] = Field(
        default_factory=list,
        description="2-3 short (2-4 word) bold thumbnail text overlay options",
    )
    hook_rationale: str = Field(..., description="Brief explanation of why this title/hook wins clicks")


class YouTubeShortsSEOOutput(AIOutput):
    title: str = Field(..., description="YouTube Shorts title (<= 100 chars, ideally <= 60) that sounds like a person, not a template")
    description: str = Field(
        ...,
        description="YouTube Shorts description (<= 5000 UTF-8 bytes) with searchable first-line summary, key points, and CTA",
    )
    tags: List[str] = Field(
        default_factory=list,
        description="YouTube keyword tags (total comma-joined character length <= 500 chars, NO # prefixes)",
    )
    hashtags: List[str] = Field(
        default_factory=list,
        description="3-5 space-free hashtags starting with '#' including #Shorts",
    )
    pinned_comment: str = Field(..., description="Short engagement question for the pinned comment")
    hook_rationale: str = Field(..., description="Why this Shorts packaging maximizes swipe-retention & search discovery")


class InstagramSEOOutput(AIOutput):
    caption: str = Field(
        ...,
        description="Instagram caption (<= 2200 chars) with scroll-stopping first line, readable spacing, and save/share CTA",
    )
    hashtags: List[str] = Field(
        default_factory=list,
        description="3-8 space-free niche hashtags starting with '#'",
    )
    cover_text_idea: str = Field(..., description="Short 3-5 word Reels/carousel cover text hook")
    pinned_comment: str = Field(..., description="Conversational pinned comment prompt")
    alt_text: Optional[str] = Field(default=None, description="Accessible alt-text summary for Instagram Feed posts")
    hook_rationale: str = Field(..., description="Why this first-line hook and CTA fit Instagram discovery")


class TikTokSEOOutput(AIOutput):
    caption: str = Field(
        ...,
        description="TikTok caption (<= 2200 UTF-16 runes) with search-friendly opening hook and comment trigger",
    )
    hashtags: List[str] = Field(
        default_factory=list,
        description="3-6 space-free TikTok hashtags starting with '#'",
    )
    cover_text_idea: str = Field(..., description="3-5 word TikTok cover banner text")
    pinned_comment: str = Field(..., description="Pinned comment prompt to boost comment velocity")
    hook_rationale: str = Field(..., description="Why this caption boosts TikTok search & comments")


class LinkedInSEOOutput(AIOutput):
    caption: str = Field(
        ...,
        description="LinkedIn post body (<= 3000 chars) with a crisp 2-3 line hook before '...see more', structured insights, and discussion CTA",
    )
    hashtags: List[str] = Field(
        default_factory=list,
        description="3-5 professional space-free hashtags starting with '#'",
    )
    first_comment: str = Field(..., description="Value-add first comment (link placeholder or follow-up question)")
    alt_texts: List[str] = Field(
        default_factory=list,
        description="Ordered accessibility alt-text list if this is a multi-image carousel",
    )
    hook_rationale: str = Field(..., description="Why this hook wins clicks on '...see more' in the LinkedIn feed")


class FacebookSEOOutput(AIOutput):
    caption: str = Field(
        ...,
        description="Facebook post/Reel caption with engaging opening line, clear value, and share/comment prompt",
    )
    hashtags: List[str] = Field(
        default_factory=list,
        description="3-5 space-free hashtags starting with '#'",
    )
    first_comment: str = Field(..., description="First comment engagement prompt")
    hook_rationale: str = Field(..., description="Why this copy works for Facebook engagement")


class XPostSEOOutput(AIOutput):
    caption: str = Field(
        ...,
        description="Main X (Twitter) post (STRICTLY <= 280 characters total including any inline hashtags)",
    )
    hashtags: List[str] = Field(
        default_factory=list,
        description="1-3 optional space-free hashtags starting with '#' (keep main caption <= 280 chars)",
    )
    thread_follow_up: Optional[str] = Field(
        default=None,
        description="Optional reply tweet (<= 280 chars) adding extra context or CTA link",
    )
    hook_rationale: str = Field(..., description="Why this tight framing drives bookmarks and reposts on X")


def require_in_ai_schema(*fields: str):
    """Mark fields as required in the JSON schema the AI sees, while Python keeps its defaults.

    The AI often skips optional fields (the critic left out score_breakdown ~2/3 of the
    time), but a hard Python requirement would trigger the slow fallback model instead.
    """

    def _extra(schema: Dict[str, Any]) -> None:
        required = schema.setdefault("required", [])
        required.extend(f for f in fields if f not in required)
        for name in fields:  # drop the "or null" option so the AI can't send nothing
            prop = schema.get("properties", {}).get(name, {})
            options = [o for o in prop.get("anyOf", []) if o.get("type") != "null"]
            if len(options) == 1:
                prop.pop("anyOf")
                prop.pop("default", None)
                prop.update(options[0])

    return _extra


BREAKDOWN_KEYS = ("hook_and_title", "discoverability", "formatting", "factual_accuracy")


class ScoreBreakdown(BaseModel):
    """Points per rubric category. No ge/le constraints on purpose: we clamp in code
    so one out-of-range number from the LLM never fails the whole critic call.

    A category the AI left out stays None (missing), never 0: counting it as 0 turned
    a good draft into "42/100 · Hook & title 0/30"."""

    model_config = ConfigDict(json_schema_extra=require_in_ai_schema(*BREAKDOWN_KEYS))

    def is_complete(self) -> bool:
        return all(getattr(self, key) is not None for key in BREAKDOWN_KEYS)

    hook_and_title: Optional[int] = Field(None, description="0-30: would a real person want to click this title / opening line")
    hook_and_title_note: str = Field("", description="One short sentence explaining these points")
    discoverability: Optional[int] = Field(None, description="0-25: keyword integration from ContentBrief & hashtag/tag strategy")
    discoverability_note: str = Field("", description="One short sentence explaining these points")
    formatting: Optional[int] = Field(None, description="0-25: platform-native formatting, description structure, avoids things_to_avoid")
    formatting_note: str = Field("", description="One short sentence explaining these points")
    factual_accuracy: Optional[int] = Field(None, description="0-20: every claim grounded in ContentBrief / user_instructions")
    factual_accuracy_note: str = Field("", description="One short sentence explaining these points")

    @model_validator(mode="before")
    @classmethod
    def _points_from_text(cls, data: Any) -> Any:
        """Accept '24/30: reason' or '18' where a number is expected; a reason after ':' fills the note."""
        if not isinstance(data, dict):
            return data
        data = dict(data)
        for value in [data.get(key) for key in BREAKDOWN_KEYS]:
            if isinstance(value, dict):  # points sent one level too deep: {"formatting": {"formatting": 23, …}}
                data.update(value)
        for key in BREAKDOWN_KEYS:
            value = data.get(key)
            if isinstance(value, str):
                match = _POINTS_TEXT_RE.match(value)
                data[key] = int(match.group(1)) if match else None  # no number = missing, never 0
                reason = (match.group(2) or "").strip() if match else ""
                if reason and not data.get(f"{key}_note"):
                    data[f"{key}_note"] = reason
        return data


# Max points per category; must match the critic rubric and frontend/src/lib/scoreRubric.ts.
SCORE_RUBRIC_MAX: Dict[str, int] = {
    "hook_and_title": 30,
    "discoverability": 25,
    "formatting": 25,
    "factual_accuracy": 20,
}

# Every category must reach 90% of its max before the creator sees the draft.
CATEGORY_PASS_PERCENT = 90
CATEGORY_MIN_POINTS: Dict[str, int] = {
    key: math.ceil(max_points * CATEGORY_PASS_PERCENT / 100) for key, max_points in SCORE_RUBRIC_MAX.items()
}


class CriticVerdict(AIOutput):
    model_config = ConfigDict(json_schema_extra=require_in_ai_schema("score_breakdown"))

    @model_validator(mode="before")
    @classmethod
    def _total_from_categories(cls, data: Any) -> Any:
        """The AI sometimes leaves out the total; it's just the sum of the categories."""
        if isinstance(data, dict) and data.get("seo_score") is None and isinstance(data.get("score_breakdown"), dict):
            points = ScoreBreakdown.model_validate(data["score_breakdown"])
            if points.is_complete():
                return {**data, "seo_score": max(0, min(100, sum(getattr(points, key) for key in BREAKDOWN_KEYS)))}
        return data

    score_breakdown: Optional[ScoreBreakdown] = Field(
        default=None,
        description="Points per rubric category; seo_score should equal their sum",
    )
    seo_score: int = Field(..., ge=0, le=100, description="Overall packaging & SEO quality score from 0 to 100")
    follows_creator_direction: Optional[bool] = Field(
        default=None,
        description="Only when creator instructions are given: True if the draft follows their focus/angle/title request",
    )
    creator_direction_feedback: str = Field(
        default="",
        description="If follows_creator_direction is False: one sentence on what the creator asked for and what to change",
    )
    passed: bool = Field(..., description="True if ready for creator approval; False if it needs revision")
    strengths: List[str] = Field(default_factory=list, description="2-3 concise strengths of the draft")
    feedback: List[str] = Field(
        default_factory=list,
        description="Concrete, actionable revision instructions if passed is False (empty if passed)",
    )


SPEC_TO_OUTPUT_SCHEMA: Dict[str, Type[BaseModel]] = {
    "youtube_long": YouTubeLongSEOOutput,
    "youtube_shorts": YouTubeShortsSEOOutput,
    "instagram_feed": InstagramSEOOutput,
    "instagram_reels": InstagramSEOOutput,
    "tiktok_video": TikTokSEOOutput,
    "linkedin_post": LinkedInSEOOutput,
    "facebook_post": FacebookSEOOutput,
    "facebook_reels": FacebookSEOOutput,
    "x_post": XPostSEOOutput,
}


def get_output_schema_for_spec(spec_key: str) -> Type[BaseModel]:
    return SPEC_TO_OUTPUT_SCHEMA.get(spec_key, InstagramSEOOutput)


def _clean_hashtags(raw: Any) -> List[str]:
    if isinstance(raw, str):
        items = raw.replace(",", " ").split()
    elif isinstance(raw, list):
        items = raw
    else:
        items = []
    cleaned: List[str] = []
    seen = set()
    for tag in items:
        t = str(tag).strip().replace(" ", "")
        if not t:
            continue
        formatted = t if t.startswith("#") else f"#{t}"
        key = formatted.lower()
        if key not in seen:
            seen.add(key)
            cleaned.append(formatted)
    return cleaned


def _clean_youtube_tags(raw: Any) -> List[str]:
    if isinstance(raw, str):
        items = [part.strip() for part in raw.split(",")]
    elif isinstance(raw, list):
        items = raw
    else:
        items = []
    cleaned: List[str] = []
    seen = set()
    for tag in items:
        t = str(tag).strip().lstrip("#").strip()
        if not t:
            continue
        key = t.lower()
        if key not in seen:
            seen.add(key)
            cleaned.append(t)
    return cleaned


def _extract_chapters(
    metadata: Dict[str, Any],
    caption: str,
    content_brief: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, str]]:
    raw_chapters = metadata.get("chapters")
    if isinstance(raw_chapters, list) and raw_chapters:
        out: List[Dict[str, str]] = []
        for ch in raw_chapters:
            if isinstance(ch, dict) and ch.get("timestamp"):
                out.append(
                    {
                        "timestamp": str(ch.get("timestamp", "")).strip(),
                        "title": str(ch.get("title", "")).strip(),
                    }
                )
        if out:
            return out

    # Parse chronological timestamp lines embedded in caption/description
    parsed: List[Dict[str, str]] = []
    for match in _CHAPTER_LINE_RE.finditer(caption or ""):
        ts, title = match.group(1).strip(), match.group(2).strip()
        if ts and title:
            parsed.append({"timestamp": ts, "title": title})
    # No fallback to the video analysis' rough chapter beats: if the writer left chapters out
    # (e.g. they'd break YouTube's 3+ chapters / 10s rule), the editor must not invent them.
    return parsed


def normalize_to_editor_fields(
    spec_key: str,
    metadata: Dict[str, Any],
    content_brief: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Map any platform's structured SEO output into clean split editor fields."""
    meta = metadata if isinstance(metadata, dict) else {}
    title = str(meta.get("title") or "").strip()
    caption = str(meta.get("description") or meta.get("caption") or "").strip()
    hashtags = _clean_hashtags(meta.get("hashtags"))

    is_youtube = spec_key in ("youtube_long", "youtube_shorts")
    youtube_tags = (
        _clean_youtube_tags(
            meta.get("youtube_tags") if "youtube_tags" in meta else meta.get("tags")
        )
        if is_youtube
        else []
    )

    pinned_comment = str(
        meta.get("pinned_comment") or meta.get("first_comment") or ""
    ).strip()

    thumb_ideas = meta.get("thumbnail_text_ideas")
    first_thumb_idea = (
        str(thumb_ideas[0]).strip()
        if isinstance(thumb_ideas, list) and thumb_ideas
        else ""
    )
    thumbnail_text = str(
        meta.get("thumbnail_text")
        or meta.get("cover_text_idea")
        or first_thumb_idea
        or ""
    ).strip()

    chapters = _extract_chapters(meta, caption, content_brief=content_brief) if is_youtube else []

    raw_alts = meta.get("alt_texts")
    if isinstance(raw_alts, list) and raw_alts:
        alt_texts = [str(a).strip() for a in raw_alts]
    elif meta.get("alt_text"):
        alt_texts = [str(meta["alt_text"]).strip()]
    elif isinstance(content_brief, dict) and isinstance(content_brief.get("alt_texts"), list):
        alt_texts = [str(a).strip() for a in content_brief["alt_texts"]]
    else:
        alt_texts = []

    return {
        "title": title,
        "caption": caption,
        "hashtags": hashtags,
        "youtube_tags": youtube_tags,
        "pinned_comment": pinned_comment,
        "thumbnail_text": thumbnail_text,
        "chapters": chapters,
        "alt_texts": alt_texts,
    }
