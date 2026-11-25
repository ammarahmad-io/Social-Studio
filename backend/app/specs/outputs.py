"""Stage 3 (Workflow 3B): Platform-Specific Pydantic SEO Output Schemas."""

from typing import Any, Dict, List, Optional, Type
from pydantic import BaseModel, Field


class YouTubeLongSEOOutput(BaseModel):
    title: str = Field(..., description="High-CTR YouTube video title (<= 100 chars, front-loaded primary keyword)")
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


class YouTubeShortsSEOOutput(BaseModel):
    title: str = Field(..., description="Punchy mobile-friendly YouTube Shorts title (<= 100 chars, ideally <= 65 chars)")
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


class InstagramSEOOutput(BaseModel):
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


class TikTokSEOOutput(BaseModel):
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


class LinkedInSEOOutput(BaseModel):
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


class FacebookSEOOutput(BaseModel):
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


class XPostSEOOutput(BaseModel):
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


class CriticVerdict(BaseModel):
    seo_score: int = Field(..., ge=0, le=100, description="Overall packaging & SEO quality score from 0 to 100")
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


def normalize_to_editor_fields(spec_key: str, metadata: Dict[str, Any]) -> Dict[str, str]:
    """Map any platform's structured SEO output into the Studio editor's {title, caption, hashtags}."""
    title = str(metadata.get("title") or "").strip()
    caption = str(metadata.get("description") or metadata.get("caption") or "").strip()

    raw_hashtags = metadata.get("hashtags") or []
    cleaned_tags: List[str] = []
    for tag in raw_hashtags:
        t = str(tag).strip().replace(" ", "")
        if not t:
            continue
        cleaned_tags.append(t if t.startswith("#") else f"#{t}")

    return {
        "title": title,
        "caption": caption,
        "hashtags": " ".join(cleaned_tags),
    }
