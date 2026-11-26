"""7-day Neon cache service for Stage 3A Platform SEO & Packaging Playbooks."""

import hashlib
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import SEOPlaybookCache

_NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")

# Priority-ordered canonical niche buckets (word-boundary matched so e.g. 'daily' never hits 'ai').
# 'ai_tech' is evaluated before 'developer_tools' so hybrid AI/DevTool posts share one cache bucket.
_NICHE_BUCKET_RULES: List[Tuple[str, Tuple[str, ...]]] = [
    (
        "ai_tech",
        (
            "ai",
            "artificial intelligence",
            "llm",
            "llms",
            "claude",
            "gpt",
            "chatgpt",
            "openai",
            "anthropic",
            "gemini",
            "saas",
            "tech",
            "technology",
            "automation",
            "machine learning",
            "robotics",
            "hardware",
        ),
    ),
    (
        "developer_tools",
        (
            "developer",
            "developers",
            "coding",
            "programming",
            "software engineering",
            "devops",
            "github",
            "api",
            "apis",
            "framework",
            "web dev",
            "backend",
            "frontend",
            "python",
            "typescript",
            "javascript",
        ),
    ),
    (
        "business_finance",
        (
            "business",
            "startup",
            "startups",
            "finance",
            "investing",
            "investment",
            "crypto",
            "marketing",
            "ecommerce",
            "e-commerce",
            "entrepreneurship",
            "productivity",
            "sales",
        ),
    ),
    (
        "education",
        (
            "education",
            "educational",
            "tutorial",
            "course",
            "study",
            "science",
            "history",
            "explainer",
            "career",
        ),
    ),
    (
        "lifestyle",
        (
            "travel",
            "fitness",
            "health",
            "food",
            "vlog",
            "fashion",
            "beauty",
            "self-improvement",
            "self improvement",
            "daily",
            "wellness",
        ),
    ),
    (
        "entertainment",
        (
            "gaming",
            "comedy",
            "film",
            "music",
            "pop culture",
            "sports",
            "meme",
            "storytelling",
            "entertainment",
        ),
    ),
]

_COMPILED_BUCKET_PATTERNS: List[Tuple[str, re.Pattern[str]]] = [
    (
        bucket,
        re.compile(
            r"(?<![a-z0-9])(?:" + "|".join(re.escape(kw) for kw in keywords) + r")(?![a-z0-9])",
            re.IGNORECASE,
        ),
    )
    for bucket, keywords in _NICHE_BUCKET_RULES
]


def _slugify(value: str, fallback: str = "general") -> str:
    cleaned = _NON_ALNUM_RE.sub("-", (value or "").strip().lower()).strip("-")
    return cleaned or fallback


def normalize_niche_bucket(niche_category: Optional[str]) -> str:
    """Bucket free-text LLM niche_category strings into 7 canonical cache categories."""
    text = (niche_category or "").strip()
    if not text:
        return "general"
    for bucket, pattern in _COMPILED_BUCKET_PATTERNS:
        if pattern.search(text):
            return bucket
    return "general"


def build_playbook_cache_key(
    post_type: str,
    target_placements: List[str],
    niche_category: str,
) -> str:
    """Build a deterministic, canonical cache key from post_type, placements, and niche bucket."""
    norm_post_type = _slugify(post_type or "short_video", fallback="short-video").replace("-", "_")
    norm_placements = sorted(
        {
            _slugify(p, fallback="").replace("-", "_")
            for p in (target_placements or [])
            if p and p.strip()
        }
    )
    placements_part = ",".join(p for p in norm_placements if p) or "general"
    niche_bucket = normalize_niche_bucket(niche_category)

    raw_key = f"playbook:v1:{norm_post_type}:{placements_part}:{niche_bucket}"
    if len(raw_key) <= 255:
        return raw_key

    digest = hashlib.sha256(raw_key.encode("utf-8")).hexdigest()[:16]
    return f"{raw_key[:238]}:{digest}"


def extract_query_list(planned_queries: Optional[Dict[str, Any]]) -> List[str]:
    """Extract ordered query strings from a persisted planned_queries JSONB payload."""
    if not isinstance(planned_queries, dict):
        return []
    raw_list = planned_queries.get("queries")
    if isinstance(raw_list, list):
        return [str(q).strip() for q in raw_list if q and str(q).strip()]
    queries: List[str] = []
    for key in ("platform_seo_query", "packaging_templates_query", "instruction_approach_query"):
        val = planned_queries.get(key)
        if isinstance(val, str) and val.strip():
            queries.append(val.strip())
    return queries


def get_cached_playbook(db: Session, cache_key: str) -> Optional[SEOPlaybookCache]:
    """Return a non-expired SEOPlaybookCache row matching cache_key, or None."""
    now_utc = datetime.now(timezone.utc)
    return db.execute(
        select(SEOPlaybookCache).where(
            SEOPlaybookCache.cache_key == cache_key,
            SEOPlaybookCache.expires_at > now_utc,
        )
    ).scalar_one_or_none()


def upsert_cached_playbook(
    db: Session,
    *,
    cache_key: str,
    post_type: str,
    target_placements: List[str],
    niche_category: str,
    planned_queries: Dict[str, Any],
    playbook_data: Dict[str, Any],
    search_provider_used: str,
    ttl_days: int = 7,
) -> SEOPlaybookCache:
    """Insert or refresh a cached SEO playbook entry with a UTC expiry."""
    now_utc = datetime.now(timezone.utc)
    expires_at = now_utc + timedelta(days=max(1, int(ttl_days)))
    norm_placements = sorted({p.strip() for p in (target_placements or []) if p and p.strip()})
    safe_post_type = (post_type or "short_video").strip()[:32]
    safe_niche = normalize_niche_bucket(niche_category)[:128]
    safe_provider = (search_provider_used or "wigolo").strip()[:32]

    row = db.execute(
        select(SEOPlaybookCache).where(SEOPlaybookCache.cache_key == cache_key)
    ).scalar_one_or_none()

    if row is None:
        row = SEOPlaybookCache(
            cache_key=cache_key,
            post_type=safe_post_type,
            target_placements=norm_placements,
            niche_category=safe_niche,
            planned_queries=planned_queries,
            playbook_data=playbook_data,
            search_provider_used=safe_provider,
            created_at=now_utc,
            expires_at=expires_at,
        )
        db.add(row)
    else:
        row.post_type = safe_post_type
        row.target_placements = norm_placements
        row.niche_category = safe_niche
        row.planned_queries = planned_queries
        row.playbook_data = playbook_data
        row.search_provider_used = safe_provider
        row.created_at = now_utc
        row.expires_at = expires_at

    db.commit()
    db.refresh(row)
    return row
