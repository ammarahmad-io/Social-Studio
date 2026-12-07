"""Stage 3 (Workflow 3B): Spec-Driven SEO Strategist + Hybrid Critic Loop.

Code for Rules, LLMs for Judgment:
  strategist_node -> critic_node
      |-- (not passed and revision_count < 2) -> prepare_revision_node -> strategist_node
      +-- (otherwise) -> END
"""

import json
import logging
import re
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Literal, Optional, Tuple, TypedDict

from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.graph import END, START, StateGraph

from app.config import settings
from app.services.llm import invoke_structured_with_telemetry
from app.services.competitor_insights import playbook_lines
from app.services.creator_direction import extract_requested_title, normalize_title
from app.services.title_writer import write_title
from app.specs.outputs import (
    CATEGORY_MIN_POINTS,
    CATEGORY_PASS_PERCENT,
    SCORE_RUBRIC_MAX,
    CriticVerdict,
    get_output_schema_for_spec,
    normalize_to_editor_fields,
)
from app.specs.registry import PLATFORM_SPECS_REGISTRY, PlatformPlacementSpec

logger = logging.getLogger(__name__)

_TIMESTAMP_LINE_RE = re.compile(r"(?m)^\s*(?:(\d{1,2}):)?(\d{1,2}):(\d{2})\b")
_TITLE_WORD_RE = re.compile(r"\btitles?\b")
_KEEP_TITLE_RE = re.compile(r"\b(keep|same|don'?t change|do not change|leave)\b[^.]{0,25}\btitle")
_URL_RE = re.compile(r"https?://[^\s<>\"']+", re.IGNORECASE)
_PLACEHOLDER_RE = re.compile(r"\[(?:link|url|insert[^\]]*|your [^\]]*)\]", re.IGNORECASE)
CREATOR_DIRECTION_SCORE_CAP = 75  # below the pass mark, so ignoring the creator triggers a rewrite
PASS_SCORE = CATEGORY_PASS_PERCENT  # used on the total only when the AI gave no per-category points
CRITIC_GRADES = 2  # each draft is graded twice…
CRITIC_DISAGREEMENT_POINTS = 8  # …and a third time if the two grades differ by more than this, or on which categories pass
CRITIC_INCOMPLETE_RETRIES = 2  # re-ask when the AI leaves categories out of its breakdown
CRITIC_TRANSCRIPT_CHARS = 60000  # about an hour of speech; cut shorter, real details looked invented
YT_MIN_CHAPTERS = 3
YT_MIN_CHAPTER_SEC = 10


class SEOStrategyState(TypedDict, total=False):
    # Inputs
    post_id: str
    spec_key: str
    content_brief: Dict[str, Any]
    research_context: Optional[Dict[str, Any]]
    user_instructions: Optional[str]
    language: str

    # Working / loop state
    revision_count: int
    draft_metadata: Dict[str, Any]
    deterministic_violations: List[str]
    critic_feedback: List[str]
    critic_strengths: List[str]

    # Outputs & telemetry
    seo_score: int
    score_breakdown: Optional[Dict[str, Dict[str, Any]]]
    follows_creator_direction: Optional[bool]
    passed: bool
    best_attempt: Optional[Dict[str, Any]]  # best draft of the rewrite loop (returned at the end)
    rewrite_categories: List[str]  # only these weak categories get rewritten; empty = rewrite everything
    tried_hooks: List[str]  # titles / opening lines already tried, so a rewrite doesn't repeat them
    recent_titles: List[str]  # the creator's latest titles on other posts, so this one isn't built the same way
    content_style: Optional[str]  # "creative" or "practical" (decided by the title step)
    previous_version: Optional[Dict[str, Any]]  # Regenerate: the draft the creator gave feedback on
    regeneration_feedback: Optional[str]
    editor_fields: Dict[str, Any]
    llm_telemetry: Dict[str, Any]
    timings_ms: Dict[str, int]


def _today_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def _parse_timestamp_sec(hrs: Optional[str], mins: str, secs: str) -> int:
    return (int(hrs) * 3600 if hrs else 0) + int(mins) * 60 + int(secs)


def _utf16_rune_len(text: str) -> int:
    """Count UTF-16 code units (used by TikTok's 2,200-rune caption limit)."""
    return len(text.encode("utf-16-le")) // 2


# --------------------------------------------------------------------------- #
# Deterministic Python Rule Validator (Code for Rules)
# --------------------------------------------------------------------------- #
def run_deterministic_checks(
    spec_key: str,
    draft: Dict[str, Any],
    content_brief: Optional[Dict[str, Any]] = None,
    user_instructions: Optional[str] = None,
    previous_version: Optional[Dict[str, Any]] = None,
    regeneration_feedback: Optional[str] = None,
) -> List[str]:
    """Validate hard platform limits deterministically in pure Python before LLM scoring."""
    spec: Optional[PlatformPlacementSpec] = PLATFORM_SPECS_REGISTRY.get(spec_key)
    if spec is None:
        return [f"Unknown platform spec '{spec_key}'."]

    violations: List[str] = []
    title = str(draft.get("title") or "").strip()
    body = str(draft.get("description") or draft.get("caption") or "").strip()
    hashtags = [str(h) for h in (draft.get("hashtags") or [])]
    tags = [str(t) for t in (draft.get("tags") or [])]

    if not body:
        violations.append(f"{spec.label} description/caption cannot be empty.")

    # 1. Title check (YouTube Long-form & Shorts)
    if spec.max_title_length is not None:
        if not title:
            violations.append(f"{spec.label} requires a non-empty title.")
        elif len(title) > spec.max_title_length:
            violations.append(
                f"{spec.label} title is {len(title)} chars (max {spec.max_title_length} chars)."
            )

    # 2. Body length check (platform-exact units)
    if spec.platform == "youtube":
        byte_len = len(body.encode("utf-8"))
        if byte_len > spec.max_caption_length:
            violations.append(
                f"{spec.label} description is {byte_len} UTF-8 bytes (max {spec.max_caption_length} bytes)."
            )
    elif spec.platform == "tiktok":
        rune_len = _utf16_rune_len(body)
        if rune_len > spec.max_caption_length:
            violations.append(
                f"{spec.label} caption is {rune_len} UTF-16 runes (max {spec.max_caption_length} runes)."
            )
    elif spec.platform == "x":
        if len(body) > spec.max_caption_length:
            violations.append(
                f"X post is {len(body)} chars (max {spec.max_caption_length} chars)."
            )
        follow_up = draft.get("thread_follow_up")
        if follow_up and len(str(follow_up).strip()) > spec.max_caption_length:
            violations.append(
                f"X thread_follow_up is {len(str(follow_up).strip())} chars (max {spec.max_caption_length} chars)."
            )
    else:
        if len(body) > spec.max_caption_length:
            violations.append(
                f"{spec.label} caption is {len(body)} chars (max {spec.max_caption_length} chars)."
            )

    # 3. YouTube Tags total length <= 500 chars
    if spec.platform == "youtube" and tags:
        tags_total = sum(len(t) for t in tags) + max(0, len(tags) - 1)
        if tags_total > 500:
            violations.append(
                f"YouTube tags total {tags_total} chars (max 500 chars combined)."
            )
        bad_tags = [t for t in tags if t.strip().startswith("#")]
        if bad_tags:
            violations.append(
                f"YouTube keyword tags must not start with '#': {bad_tags[:3]}."
            )

    # 4. Hashtag count & space-free formatting
    if len(hashtags) > spec.max_hashtags:
        violations.append(
            f"{spec.label} has {len(hashtags)} hashtags (max {spec.max_hashtags})."
        )
    for tag in hashtags:
        stripped = tag.strip()
        if not stripped.startswith("#"):
            violations.append(f"Hashtag '{stripped}' must start with '#'.")
        if " " in stripped:
            violations.append(f"Hashtag '{stripped}' contains spaces (hashtags must be space-free).")

    # 5. Ascending 00:00 chapter timestamps on YouTube Long-form when timestamps are present
    if spec_key == "youtube_long":
        matches = _TIMESTAMP_LINE_RE.findall(body)
        if matches:
            seconds = [_parse_timestamp_sec(h or None, m, s) for h, m, s in matches]
            if seconds[0] != 0:
                violations.append("YouTube chapters must start at 00:00.")
            if any(seconds[i] <= seconds[i - 1] for i in range(1, len(seconds))):
                violations.append("YouTube chapter timestamps must be in strictly ascending order.")
            # YouTube silently ignores chapters unless there are >= 3, each >= 10s long.
            if len(seconds) < YT_MIN_CHAPTERS:
                violations.append(
                    f"YouTube needs at least {YT_MIN_CHAPTERS} chapters (found {len(seconds)}); "
                    "add more or remove the chapter list."
                )
            elif any(0 < seconds[i] - seconds[i - 1] < YT_MIN_CHAPTER_SEC for i in range(1, len(seconds))):
                violations.append(
                    f"Each YouTube chapter must be at least {YT_MIN_CHAPTER_SEC} seconds long; "
                    "merge the short ones or remove the chapter list."
                )
            duration_sec = (content_brief or {}).get("duration_sec")
            if isinstance(duration_sec, (int, float)) and duration_sec > 0:
                if seconds[-1] > duration_sec + 5:
                    violations.append(
                        f"Final chapter timestamp ({seconds[-1]}s) exceeds video duration ({duration_sec}s)."
                    )

    # 6. No invented links: every URL must come from the creator's notes (or the media itself).
    allowed_text = " ".join(
        [
            user_instructions or "",
            str((content_brief or {}).get("transcript_text") or ""),
            str((content_brief or {}).get("ocr_text") or ""),
        ]
    ).lower()
    copy_text = "\n".join([title, body, str(draft.get("pinned_comment") or "")])
    for url in dict.fromkeys(_URL_RE.findall(copy_text)):
        clean = url.rstrip(".,;:!?)]}'\"")
        if clean.lower() not in allowed_text:
            violations.append(
                f"Link '{clean}' isn't in your notes or video. Remove invented links "
                "(add real ones in Notes for the AI)."
            )
    if _PLACEHOLDER_RE.search(copy_text):
        violations.append("Copy contains a placeholder like [link]; remove it or add the real link in your notes.")

    # 7. The creator asked for an exact title (in quotes): use it verbatim when it fits the platform.
    requested_title = extract_requested_title(user_instructions)
    if (
        requested_title
        and spec.max_title_length is not None
        and len(requested_title) <= spec.max_title_length
        and normalize_title(title) != normalize_title(requested_title)
    ):
        violations.append(f'Use the exact title the creator asked for: "{requested_title}".')

    # 8. Regenerate: the creator asked for a new title but got the same one back.
    previous_title = str((previous_version or {}).get("title") or "").strip()
    feedback = (regeneration_feedback or "").lower()
    if (
        previous_title
        and _TITLE_WORD_RE.search(feedback)
        and not _KEEP_TITLE_RE.search(feedback)
        and not requested_title
        and normalize_title(title) == normalize_title(previous_title)
    ):
        violations.append(f'The creator asked for a new title; it must differ from "{previous_title}".')

    return violations


def _format_duration(duration_sec: Any) -> Optional[str]:
    if not isinstance(duration_sec, (int, float)) or duration_sec <= 0:
        return None
    total = int(round(duration_sec))
    hours, rem = divmod(total, 3600)
    minutes, seconds = divmod(rem, 60)
    return f"{hours}:{minutes:02d}:{seconds:02d}" if hours else f"{minutes}:{seconds:02d}"


# --------------------------------------------------------------------------- #
# Prompts & Playbook Extraction
# --------------------------------------------------------------------------- #
def _extract_packaging_playbook(research_context: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Read Stage 3A SEO & Packaging Playbook fields safely (backward-compatible with legacy JSON)."""
    rc = research_context if isinstance(research_context, dict) else {}
    return {
        "playbook_mode": rc.get("playbook_mode", "seo_packaging"),
        "title_formulas": list(rc.get("title_formulas") or rc.get("winning_angles_and_hooks") or []),
        "description_structure": list(
            rc.get("description_structure") or rc.get("platform_best_practices") or []
        ),
        "hashtag_and_tag_strategy": list(rc.get("hashtag_and_tag_strategy") or []),
        "hook_and_cta_patterns": list(rc.get("hook_and_cta_patterns") or []),
        "things_to_avoid": list(rc.get("things_to_avoid") or []),
        "competitor_structural_takeaways": list(
            rc.get("competitor_structural_takeaways") or rc.get("competitor_takeaways") or []
        ),
        # Patterns from the creator's saved competitor channels (real view data), attributed per channel.
        "competitor_channel_patterns": playbook_lines({"channels": rc.get("competitor_channels") or []}),
    }


def _build_strategist_system_prompt(spec: PlatformPlacementSpec) -> str:
    today = _today_utc()
    return f"""You are the Spec-Driven Social Media SEO Strategist for Social Studio.
Today's date is {today} (UTC). CRITICAL DATE RULE: Never downgrade dates from the brief or playbook back to earlier years like 2025 or 2024. If referencing the current year, use {today[:4]}.

Target Placement Rules (STRICT HARD LIMITS from registry.py):
- Platform: {spec.platform} ({spec.label})
- Max Title Length: {spec.max_title_length if spec.max_title_length else 'N/A'}
- Max Caption / Description Length: {spec.max_caption_length} {'UTF-8 bytes' if spec.platform == 'youtube' else 'UTF-16 runes' if spec.platform == 'tiktok' else 'characters'}
- Max Hashtags: {spec.max_hashtags} (all hashtags MUST start with '#' and have ZERO spaces, e.g. #ClaudeAI)
- YouTube Keyword Tags (if applicable): total combined length <= 500 chars, NO '#' prefix.

CREATOR DIRECTION COMES FIRST (when `user_instructions` are provided):
- If the creator states a focus, angle, audience, tone, keywords, CTA or title idea, that direction OVERRIDES the ContentBrief's default emphasis and the playbook. Center the title, opening line and description on THEIR focus.
- An EXACT TITLE REQUESTED must be used word for word (only shorten it if it exceeds the platform's title limit).
- The playbook and competitor patterns only fill in what the creator did not specify.
- Facts still come only from the ContentBrief and the creator's notes: if their focus is barely covered in the video, lead with it using what IS said, never invent details.

STRICT CONTENT vs. PACKAGING BOUNDARY (NON-NEGOTIABLE):
- WHAT YOU SAY (Facts, claims, product names, features, numbers, stories): Must come 100% from `ContentBrief` and `user_instructions`. NEVER invent or import external facts, benchmarks, prices, or features that are not in the media or user instructions.
- HOW YOU PACKAGE IT (description formatting, hashtag count/style, CTA format): Follow the Stage 3A SEO & Packaging Playbook (`ResearchContext` fields: `description_structure`, `hashtag_and_tag_strategy`, `hook_and_cta_patterns`, `competitor_structural_takeaways`, `competitor_channel_patterns`) and strictly avoid everything listed in `things_to_avoid`.
- `competitor_channel_patterns` come from the creator's saved competitor channels and are backed by real view data: prefer them when they fit this post. Their example titles show STRUCTURE only: never copy their words, topics, claims or numbers.

Packaging & Copywriting Rules:
- Focus 100% on post-upload copy, titles, descriptions, hooks, discoverability, and CTA packaging.
- `transcript_text` is automatic speech recognition and can misspell names (e.g. "cloud" for "Claude"). Spell names as `core_thesis` and `key_points` do.
- Write like a real human creator talking to their viewers: plain words, specific details from the video, natural sentences. No hype, no report headings, no stock phrases ("dive into", "in today's world", "here's what", "game-changer", "whether you're… or…", "isn't just X, it's Y").
- `title_formulas` are background only. Never fill in a template for a title or opening line.
- NEVER copy internal `ContentBrief` metadata labels (such as `target_audience`, `niche_category`, or `tone`) verbatim into the title, description, or caption (e.g., never write "This breakdown is for AI tool users, developers, and tech-savvy pros...").
- Match hashtag intent strictly to the actual format of the media (e.g., only use `#AITutorial`, `#Tutorial`, or `#HowTo` when the media actually walks through a step-by-step tutorial, never on a short feature announcement or hot take).
- Honor the creator's `user_instructions` (promo codes, links, tone, mentions) if provided.
- If a TITLE or OPENING LINE is already chosen in the request, use it word for word and make everything else fit it. Otherwise write a title a person would say out loud, true and specific to this video, 60 characters or fewer (phones cut titles off there), unless the creator asked for an exact title.
- When the playbook gives a length target (e.g. "~300 characters before truncation") or a hashtag count, stay within it. Cut words, don't add them.
- Do not start the description by repeating the title. The first line must add something new (the payoff or a key detail) while including the main keyword.
- Put hashtags in the `hashtags` field only: they are appended to the end of the description/caption automatically when posting, so don't repeat them inside the text.
- Match the requested language (`english`, `hinglish` natural Roman Hindi-English mix, or `auto` matching the brief).
- NEVER invent URLs, video titles, playlists, "next video" links, or placeholders like [link]. Only use links that appear in `user_instructions`. If there are none, write no links at all (point to the pinned comment or channel instead).
- For `youtube_long`, include chronological `00:00` chapters inside the description ONLY when `ContentBrief` has chapters AND you can give at least 3 chapters that are each at least 10 seconds long (YouTube ignores chapters otherwise). Merge very short chapters; for short videos with too few real sections, omit chapters entirely.
- For `x_post`, keep the main `caption` strictly <= 280 characters total.
"""


def _build_critic_system_prompt(spec: PlatformPlacementSpec) -> str:
    today = _today_utc()
    return f"""You are the Social Media SEO Critic for Social Studio.
Today's date is {today} (UTC).

STRICT CONTENT vs. PACKAGING BOUNDARY (ENFORCE STRICTLY):
- WHAT IS SAID (Facts, claims, product names, features, numbers, stories): Must come 100% from `ContentBrief` and `user_instructions`. Penalize heavily any claim, feature, metric, or promise not supported by `ContentBrief` or `user_instructions`.
- HOW IT IS PACKAGED (description formatting, hashtag count/style, CTA format): Must follow the Stage 3A SEO & Packaging Playbook (`description_structure`, `hashtag_and_tag_strategy`, `hook_and_cta_patterns`) and avoid everything in `things_to_avoid`. Penalize any violation of the packaging guidelines (e.g., hashtag stuffing when the playbook recommends 1-3 focused hashtags, buried hooks, or clickbait mismatches).

Score the generated {spec.label} SEO draft on a 0-100 rubric:
- Hook & title: would a real person want to click it (30 pts)
- Search discoverability, keyword integration from ContentBrief, & hashtag/tag strategy adherence (25 pts)
- Platform-native formatting, description structure, & avoidance of `things_to_avoid` (25 pts)
- Strict factual grounding in ContentBrief + user_instructions (zero invented claims) (20 pts)

SCORING ANCHORS (use them so the same draft always gets the same points):
- hook_and_title (judge the title; on platforms without a title, the caption's opening line): 27-30 = true, specific to THIS video, sounds like something a person would say, and gives a clear reason to click; 18-26 = could sit on any video about the topic, reads like a template or a report heading ("X: 5 Moves", "The X Economy, Mapped", "Here's What…"), or has awkward wording, broken grammar or jargon a newcomer wouldn't get ("Start Niche Down"); 0-17 = vague, confusing, or promises something the video doesn't have. Never deduct because a title doesn't follow a formula.
- CONTENT STYLE: for "creative" content the title does not need the search keyword (the description and tags carry it), so never deduct for that in any category. For "practical" content the viewer must be able to tell from the title what the video teaches.
- discoverability: 23-25 = main keyword within the first ~200 characters of the description or caption (and, for practical content, in the title), hashtags/tags relevant and within the playbook's count; 14-22 = keywords present but only further down, or tags partly generic; 0-13 = keywords missing or tag stuffing.
- formatting: 23-25 = native structure (hook line, scannable sections, CTA placement per playbook), nothing from `things_to_avoid`; 14-22 = minor structure issues; 0-13 = wall of text or breaks `things_to_avoid`.
- factual_accuracy: 18-20 = every claim traceable to the ContentBrief, transcript or creator notes; 13-17 = one vague or slightly overstated phrase; 0-12 = any invented claim, number or promise.
Score each category independently against these anchors; do not round up for overall impression.
Below the top band you MUST name one specific, fixable problem in that category's note (quote the words and say what to change). If you can't name one, the category belongs in the top band.
Only real problems count: something that would cost clicks or reach, or mislead a viewer. Paraphrasing that keeps the video's meaning is accurate, and being a few characters over a suggested (not platform) length is not a problem.

Fill `score_breakdown` with the points you gave each category (`hook_and_title` 0-30, `discoverability` 0-25, `formatting` 0-25, `factual_accuracy` 0-20) plus one short, plain-English sentence per category (`*_note`) saying why. `seo_score` MUST equal the sum of the four category points.

GROUND TRUTH: a claim is supported if it appears in the ContentBrief fields OR the transcript / on-screen text. Only penalise claims found in none of them. Use the MEASURED BY CODE numbers for lengths and counts; never estimate them yourself.

LINKS: the writer may only use links from the Creator Instructions. Never deduct points for missing links, related videos, playlists or social handles, even if the playbook recommends them.

JUDGE THE COPY AS PUBLISHED: hashtags in the `hashtags` field are appended to the end of the description/caption automatically when posting (see `description_as_published` / `caption_as_published`). Never deduct points or ask to "add hashtags to the description" for that reason.

CREATOR DIRECTION (only when Creator Instructions are given):
- Set `follows_creator_direction`: True if the draft centers on the creator's stated focus/angle/audience and uses any exact title they requested; False if it ignores or dilutes it (then explain in `creator_direction_feedback`). Leave it null when there are no instructions.
- The creator's direction outranks the playbook. Never deduct points because a creator-requested title, angle or tone differs from the playbook formulas.

Rules:
- If `deterministic_violations` is non-empty, you MUST set `passed = False` and include clear instructions to fix every violation.
- If the draft invents unsupported claims not present in `ContentBrief`/`user_instructions` OR violates key Stage 3A playbook rules (such as `things_to_avoid` or hashtag strategy), deduct points and give concrete fix instructions.
- Penalize robotic metadata leakage (echoing `ContentBrief.target_audience` or `niche_category` verbatim in captions) and mismatched format hashtags (e.g., `#Tutorial` on a quick announcement/hot take).
- If there are ZERO deterministic violations and every category is in its top band, set `passed = True`.
- Never give filming or video-editing advice — evaluate copy, metadata, and packaging ONLY.
"""


# --------------------------------------------------------------------------- #
# LangGraph Nodes
# --------------------------------------------------------------------------- #
def strategist_node(state: SEOStrategyState) -> Dict[str, Any]:
    """Generate or revise platform-tailored SEO copy using the placement's Pydantic schema."""
    spec_key = state["spec_key"]
    spec = PLATFORM_SPECS_REGISTRY[spec_key]
    output_schema = get_output_schema_for_spec(spec_key)
    timings = dict(state.get("timings_ms") or {})
    prev_tel = dict(state.get("llm_telemetry") or {})

    revision_count = int(state.get("revision_count", 0))
    prior_violations = state.get("deterministic_violations") or []
    prior_feedback = state.get("critic_feedback") or []

    rewrite_categories = state.get("rewrite_categories") or []
    previous_draft = state.get("draft_metadata") or {}
    revision_section = ""
    if revision_count > 0 and rewrite_categories:
        revision_section = _targeted_revision_section(state, rewrite_categories, previous_draft)
    elif revision_count > 0:
        revision_section = (
            f"\n\n--- REVISION #{revision_count} REQUIRED ---\n"
            f"Previous Draft:\n{json.dumps(state.get('draft_metadata') or {}, ensure_ascii=False, indent=2)}\n"
            f"Hard Limit Violations to Fix:\n{json.dumps(prior_violations, ensure_ascii=False)}\n"
            f"Critic Feedback to Address:\n{json.dumps(prior_feedback, ensure_ascii=False)}\n"
            "Fix EVERY hard limit violation and address the critic feedback strictly."
        )

    previous = state.get("previous_version")
    if previous:
        revision_section = (
            "\n\n--- PREVIOUS VERSION (the creator asked for changes to this) ---\n"
            f"{json.dumps(previous, ensure_ascii=False, indent=2)}\n"
            f"Creator's feedback: {state.get('regeneration_feedback') or '(see Creator Direction)'}\n"
            "Apply their feedback to this version. If they asked for a new or different title, write a clearly "
            "different title, not a reworded copy of the old one."
        ) + revision_section

    playbook = _extract_packaging_playbook(state.get("research_context"))
    notes = (state.get("user_instructions") or "").strip()
    requested_title = extract_requested_title(notes)
    direction_section = (
        f"CREATOR DIRECTION (follow this first; it overrides the default emphasis and the playbook):\n{notes}\n"
        + (f'EXACT TITLE REQUESTED: "{requested_title}" (use it word for word)\n' if requested_title else "")
        + "\n"
        if notes
        else "Creator Instructions: None (use the ContentBrief's main point and the playbook).\n\n"
    )
    chosen = _choose_title(state, spec)
    hook_section = ""
    if chosen:
        timings["title_ms"] = timings.get("title_ms", 0) + chosen["latency_ms"]
        what = "TITLE" if spec.max_title_length is not None else "OPENING LINE of the caption"
        hook_section = f'{what}, already chosen (use it word for word): "{chosen["title"]}"\n\n'
    user_prompt = (
        f"Language: {state.get('language', 'auto')}\n"
        f"{direction_section}"
        f"{hook_section}"
        f"ContentBrief (ONLY source of subject facts, claims, features, numbers, and stories):\n"
        f"{json.dumps(state.get('content_brief') or {}, ensure_ascii=False, indent=2)}\n\n"
        f"Stage 3A SEO & Packaging Playbook (HOW to package — title formulas, structure, hashtags, hooks, things to avoid):\n"
        f"{json.dumps(playbook, ensure_ascii=False, indent=2)}"
        f"{revision_section}"
    )

    draft_obj, tel = invoke_structured_with_telemetry(
        output_schema,
        [
            SystemMessage(content=_build_strategist_system_prompt(spec)),
            HumanMessage(content=user_prompt),
        ],
    )
    draft_dict = draft_obj.model_dump()
    draft_dict["hashtags"] = _tidy_hashtags(draft_dict.get("hashtags") or [])
    if revision_count > 0 and rewrite_categories:
        draft_dict = _keep_good_parts(previous_draft, draft_dict, rewrite_categories)
    if chosen and spec.max_title_length is not None:
        draft_dict["title"] = chosen["title"]
    timings["strategist_ms"] = timings.get("strategist_ms", 0) + int(tel.get("latency_ms", 0))

    combined_fallback = bool(prev_tel.get("fallback_triggered") or tel.get("fallback_triggered"))
    merged_tel = {
        "llm_provider": "groq_fallback" if combined_fallback else tel.get("llm_provider", "agnes"),
        "llm_model": tel.get("llm_model", settings.AGNES_MODEL),
        "fallback_triggered": combined_fallback,
        "fallback_reason": prev_tel.get("fallback_reason") or tel.get("fallback_reason"),
        "latency_ms": int(prev_tel.get("latency_ms", 0)) + int(tel.get("latency_ms", 0)),
    }

    return {
        "draft_metadata": draft_dict,
        "editor_fields": normalize_to_editor_fields(
            spec_key, draft_dict, content_brief=state.get("content_brief")
        ),
        "llm_telemetry": merged_tel,
        "timings_ms": timings,
        "content_style": chosen["content_style"] if chosen else state.get("content_style"),
    }


def _choose_title(state: SEOStrategyState, spec: PlatformPlacementSpec) -> Optional[Dict[str, Any]]:
    """A human title (or caption opening line) for the first draft and whenever the last one was the problem."""
    notes = (state.get("user_instructions") or "").strip()
    if extract_requested_title(notes):
        return None
    problem = ""
    if int(state.get("revision_count", 0)) > 0:
        rewrite = state.get("rewrite_categories") or []
        if "hook_and_title" in rewrite:
            problem = ((state.get("score_breakdown") or {}).get("hook_and_title") or {}).get("note", "")
        elif state.get("follows_creator_direction") is False:
            problem = (state.get("critic_feedback") or [""])[0]
        else:
            problem = " ".join(v for v in state.get("deterministic_violations") or [] if "title" in v.lower())
            if not problem:
                # The title was fine: a full rewrite keeps it, a targeted one leaves it alone anyway.
                style = state.get("content_style")  # only set when the title came from the title step
                title = hook_text(state.get("draft_metadata") or {})
                return {"title": title, "content_style": style, "latency_ms": 0} if style and title and not rewrite else None
    previous = state.get("previous_version")
    return write_title(
        content_brief=state.get("content_brief") or {},
        has_title=spec.max_title_length is not None,
        language=state.get("language", "auto"),
        notes=notes,
        recent_titles=state.get("recent_titles") or [],
        tried=state.get("tried_hooks") or [],
        problem=problem,
        previous_title=hook_text(previous) if previous and not problem else "",
        feedback=state.get("regeneration_feedback") or "",
    )


def critic_node(state: SEOStrategyState) -> Dict[str, Any]:
    """Hybrid Critic: Deterministic Python checks FIRST, then LLM rubric scoring."""
    spec_key = state["spec_key"]
    spec = PLATFORM_SPECS_REGISTRY[spec_key]
    draft_dict = state.get("draft_metadata") or {}
    timings = dict(state.get("timings_ms") or {})
    prev_tel = dict(state.get("llm_telemetry") or {})

    # 1. Deterministic Python Checks (always authoritative)
    violations = run_deterministic_checks(
        spec_key,
        draft_dict,
        content_brief=state.get("content_brief"),
        user_instructions=state.get("user_instructions"),
        previous_version=state.get("previous_version"),
        regeneration_feedback=state.get("regeneration_feedback"),
    )

    # 2. LLM Rubric Scoring
    brief = state.get("content_brief") or {}
    playbook = _extract_packaging_playbook(state.get("research_context"))
    critic_prompt = (
        f"Placement: {spec.label} ({spec_key})\n"
        f"Language: {state.get('language', 'auto')}\n"
        f"Creator Instructions: {state.get('user_instructions') or 'None'}\n"
        f"Content style: {state.get('content_style') or 'judge it yourself (creative or practical)'}\n"
        f"Deterministic Hard-Limit Violations ({len(violations)}): {json.dumps(violations, ensure_ascii=False)}\n\n"
        f"{_previous_version_note(state)}"
        f"Draft SEO Package:\n{json.dumps(_as_published(draft_dict), ensure_ascii=False, indent=2)}\n\n"
        f"{_measured_facts(spec, draft_dict)}"
        f"ContentBrief Facts (Ground Truth — check for unsupported claims):\n"
        f"- video_length: {_format_duration(brief.get('duration_sec')) or 'unknown'} "
        f"(a verified fact: mentioning this runtime, e.g. '2-minute', is NOT an unsupported claim)\n"
        f"- core_thesis: {brief.get('core_thesis', '')}\n"
        f"- key_points: {json.dumps(brief.get('key_points', []), ensure_ascii=False)}\n"
        f"- detected_hooks: {json.dumps(brief.get('detected_hooks', []), ensure_ascii=False)}\n"
        f"- candidate_keywords: {json.dumps(brief.get('candidate_keywords', []), ensure_ascii=False)}\n"
        f"{_spoken_ground_truth(brief)}\n"
        f"Stage 3A SEO & Packaging Playbook (check packaging & things_to_avoid adherence):\n"
        f"{json.dumps(playbook, ensure_ascii=False, indent=2)}"
    )

    messages = [
        SystemMessage(content=_build_critic_system_prompt(spec)),
        HumanMessage(content=critic_prompt),
    ]

    def _grade() -> Tuple[CriticVerdict, Dict[str, Any]]:
        return invoke_structured_with_telemetry(
            CriticVerdict, messages, temperature=0.0  # grading should be as repeatable as possible
        )

    verdict, seo_score, score_breakdown, tel = _consensus_grade(_grade)
    score_breakdown = _keep_earned_points(score_breakdown, draft_dict, state.get("best_attempt"))
    if score_breakdown:
        seo_score = sum(item["points"] for item in score_breakdown.values())
    timings["critic_ms"] = timings.get("critic_ms", 0) + int(tel.get("latency_ms", 0))

    # The points decide the pass mark (the AI's own passed flag is often inconsistent with them).
    weak = _weak_categories(score_breakdown, spec, state.get("user_instructions"))
    passed = not weak if score_breakdown else seo_score >= PASS_SCORE
    if violations:
        passed = False
        seo_score = min(seo_score, 65)

    # The creator's own direction is a gate too: ignoring it forces a rewrite.
    has_notes = bool((state.get("user_instructions") or "").strip())
    follows_direction = verdict.follows_creator_direction if has_notes else None
    direction_feedback: List[str] = []
    if follows_direction is False:
        passed = False
        seo_score = min(seo_score, CREATOR_DIRECTION_SCORE_CAP)
        direction_feedback = [
            verdict.creator_direction_feedback.strip()
            or "Rewrite to follow the creator's stated focus and title request."
        ]

    feedback = direction_feedback + list(violations) + [
        f for f in verdict.feedback if f not in violations and f not in direction_feedback
    ]

    combined_fallback = bool(prev_tel.get("fallback_triggered") or tel.get("fallback_triggered"))
    merged_tel = {
        "llm_provider": "groq_fallback" if combined_fallback else tel.get("llm_provider", "agnes"),
        "llm_model": tel.get("llm_model", settings.AGNES_MODEL),
        "fallback_triggered": combined_fallback,
        "fallback_reason": prev_tel.get("fallback_reason") or tel.get("fallback_reason"),
        "latency_ms": int(prev_tel.get("latency_ms", 0)) + int(tel.get("latency_ms", 0)),
    }

    result = {
        # A broken hard rule or ignored creator direction can be anywhere, so everything is rewritten.
        "rewrite_categories": [] if violations or follows_direction is False else weak,
        "deterministic_violations": violations,
        "seo_score": seo_score,
        "score_breakdown": score_breakdown,
        "follows_creator_direction": follows_direction,
        "passed": passed,
        "critic_strengths": verdict.strengths,
        "critic_feedback": feedback,
    }

    # Remember the best attempt so far: a later rewrite can be worse than an earlier one.
    best = state.get("best_attempt")
    candidate = {
        **result,
        "draft_metadata": draft_dict,
        "editor_fields": state.get("editor_fields"),
        "attempt": int(state.get("revision_count", 0)),
    }
    if best is None or _attempt_rank(candidate) >= _attempt_rank(best):  # ties go to the newer draft
        best = candidate

    return {
        **result,
        "best_attempt": best,
        "tried_hooks": [*(state.get("tried_hooks") or []), hook_text(draft_dict)],
        "llm_telemetry": merged_tel,
        "timings_ms": timings,
    }


def _weak_categories(
    breakdown: Optional[Dict[str, Dict[str, Any]]], spec: PlatformPlacementSpec, notes: Optional[str]
) -> List[str]:
    """Categories below 90% of their max. A title the creator dictated is theirs, so it can't be 'weak'."""
    dictated_title = spec.max_title_length is not None and extract_requested_title(notes or "")
    return [
        key
        for key, item in (breakdown or {}).items()
        if item["points"] < CATEGORY_MIN_POINTS[key] and not (key == "hook_and_title" and dictated_title)
    ]


# Which parts of the draft each category may rewrite. The caption/description ("body") is handled separately.
_CATEGORY_FIELDS: Dict[str, set] = {
    "hook_and_title": {"title", "thumbnail_text_ideas", "cover_text_idea", "hook_rationale"},
    "discoverability": {"body", "hashtags", "tags"},
    "formatting": {"body", "hashtags", "pinned_comment", "first_comment", "thread_follow_up"},
    "factual_accuracy": {"title", "body", "pinned_comment", "first_comment", "thread_follow_up", "thumbnail_text_ideas", "cover_text_idea"},
}


def _tidy_hashtags(hashtags: List[str]) -> List[str]:
    """Fix format slips in code ("Learning", "#a #b" in one entry) instead of spending a rewrite on them."""
    tags = [part for tag in hashtags for part in str(tag).split("#")]
    cleaned = ["#" + re.sub(r"[\s,]+", "", tag) for tag in tags if tag.strip(" ,")]
    return list({tag.lower(): tag for tag in reversed(cleaned)}.values())[::-1]


def _keep_earned_points(
    breakdown: Optional[Dict[str, Dict[str, Any]]], draft: Dict[str, Any], best: Optional[Dict[str, Any]]
) -> Optional[Dict[str, Dict[str, Any]]]:
    """A category that passed keeps its points while the text it grades is unchanged: grades of the
    same text swing by several points, which failed approved titles and caused needless rewrites."""
    earned = (best or {}).get("score_breakdown")
    if not breakdown or not earned:
        return breakdown
    old = best["draft_metadata"]

    def _text(d: Dict[str, Any], category: str) -> Any:
        if category == "hook_and_title":
            return hook_text(d)
        fields = _CATEGORY_FIELDS[category] | ({"title"} if category == "discoverability" else set())
        return [d.get(_body_key(d) if f == "body" else f) for f in sorted(fields)]

    return {
        key: earned[key]
        if earned[key]["points"] >= CATEGORY_MIN_POINTS[key] and _text(old, key) == _text(draft, key)
        else item
        for key, item in breakdown.items()
    }


def _body_key(draft: Dict[str, Any]) -> str:
    return "description" if "description" in draft else "caption"


def hook_text(draft: Dict[str, Any]) -> str:
    """The title, or the caption's opening line on platforms without titles."""
    return str(draft.get("title") or str(draft.get(_body_key(draft)) or "").split("\n")[0]).strip()


def _keep_good_parts(old: Dict[str, Any], new: Dict[str, Any], categories: List[str]) -> Dict[str, Any]:
    """Take only the weak categories' fields from the rewrite; everything else stays word for word."""
    allowed = set().union(*(_CATEGORY_FIELDS[c] for c in categories))
    body_key = _body_key(old)
    merged = {
        key: (new.get(key) or value) if ("body" if key == body_key else key) in allowed else value
        for key, value in old.items()
    }
    if "title" not in old:  # a caption's opening line is its title: judged and rewritten on its own
        rewrite_hook = {"hook_and_title", "factual_accuracy"} & set(categories)
        hook = str((new if rewrite_hook else old)[body_key]).split("\n")[0]
        merged[body_key] = hook + "".join(str(merged[body_key]).partition("\n")[1:])
    return merged


def _targeted_revision_section(state: SEOStrategyState, categories: List[str], draft: Dict[str, Any]) -> str:
    breakdown = state.get("score_breakdown") or {}
    problems = "\n".join(
        f"- {key}: {breakdown[key]['points']}/{SCORE_RUBRIC_MAX[key]} (needs {CATEGORY_MIN_POINTS[key]}). {breakdown[key]['note']}"
        for key in categories
    )
    fields = sorted(set().union(*(_CATEGORY_FIELDS[c] for c in categories)))
    names = [_body_key(draft) if f == "body" else f for f in fields if f == "body" or f in draft]
    if "hook_and_title" in categories and "title" not in draft and "body" not in fields:
        names.append(f"the opening line of {_body_key(draft)}")
    tried = (
        "Titles/opening lines already tried and scored too low (write a clearly different one):\n"
        + "\n".join(f"- {hook}" for hook in state.get("tried_hooks") or [])
        + "\n"
        if "hook_and_title" in categories
        else ""
    )
    return (
        f"\n\n--- REVISION #{state.get('revision_count')}: FIX ONLY THE WEAK PARTS ---\n"
        f"Previous Draft:\n{json.dumps(draft, ensure_ascii=False, indent=2)}\n"
        f"{_measured_facts(PLATFORM_SPECS_REGISTRY[state['spec_key']], draft)}"
        f"Scored too low:\n{problems}\n{tried}"
        f"Rewrite ONLY: {', '.join(names)}. Everything else is already approved: copy it unchanged. "
        "Inside those fields, change only what the problems above describe and keep the wording that already works."
    )


def _as_published(draft: Dict[str, Any]) -> Dict[str, Any]:
    """The draft plus its text as it will be posted: hashtags from the `hashtags` field are
    appended to the description/caption automatically (same as the publisher), so the critic
    must not penalise them for being "missing" from the description."""
    body_key = "description" if "description" in draft else "caption"
    body = str(draft.get(body_key) or "").strip()
    missing = []
    for tag in draft.get("hashtags") or []:
        tok = str(tag).strip().replace(" ", "")
        if tok:
            tok = tok if tok.startswith("#") else f"#{tok}"
            if tok.lower() not in body.lower():
                missing.append(tok)
    published = f"{body}\n\n{' '.join(missing)}" if body and missing else (body or " ".join(missing))
    return {**draft, f"{body_key}_as_published": published}


def _spoken_ground_truth(brief: Dict[str, Any]) -> str:
    """What the media actually says. The writer sees the full brief including the transcript, so
    the critic must too, or real details get flagged as "invented" (e.g. 'data contracts')."""
    lines = []
    transcript = str(brief.get("transcript_text") or "").strip()
    ocr = str(brief.get("ocr_text") or "").strip()
    if transcript:
        cut = transcript[:CRITIC_TRANSCRIPT_CHARS]
        more = " […]" if len(transcript) > CRITIC_TRANSCRIPT_CHARS else ""
        lines.append(f"- transcript (what the video actually says; claims found here are NOT invented; names may be misheard, so the brief's spelling is right): {cut}{more}")
    if ocr:
        lines.append(f"- on-screen text: {ocr[:2000]}")
    return ("\n".join(lines) + "\n") if lines else ""


def _measured_facts(spec: PlatformPlacementSpec, draft: Dict[str, Any]) -> str:
    """Exact numbers computed in code, so the critic doesn't guess lengths (it said 87 for an 81-char title)."""
    title = str(draft.get("title") or "").strip()
    body = str(draft.get("description") or draft.get("caption") or "").strip()
    first_line = body.split("\n")[0].strip() if body else ""
    facts = []
    if spec.max_title_length is not None:
        facts.append(f"- title_length: {len(title)} characters (platform max {spec.max_title_length})")
        facts.append(f"- fits_mobile_cutoff_60: {'yes' if len(title) <= 60 else 'no'}")
        facts.append(
            "- first_description_line_repeats_title: "
            + ("yes" if title and normalize_title(first_line) == normalize_title(title) else "no")
        )
    facts.append(f"- description_length: {len(body)} characters, {len(body.split())} words")
    facts.append(f"- hashtag_count: {len(draft.get('hashtags') or [])} (platform max {spec.max_hashtags})")
    return "MEASURED BY CODE (exact; use these, never estimate lengths yourself):\n" + "\n".join(facts) + "\n\n"


def _previous_version_note(state: SEOStrategyState) -> str:
    previous = state.get("previous_version")
    if not previous:
        return ""
    return (
        "PREVIOUS VERSION the creator gave feedback on (check the new draft actually applies it):\n"
        f"- title: {previous.get('title') or '(none)'}\n"
        f"- description start: {str(previous.get('description') or previous.get('caption') or '')[:300]}\n"
        f"- creator feedback: {state.get('regeneration_feedback') or '(see Creator Instructions)'}\n\n"
    )


def _attempt_rank(attempt: Dict[str, Any]) -> Tuple[int, int, int]:
    """Passing beats failing, then higher score, then fewer hard-rule violations."""
    return (
        1 if attempt.get("passed") else 0,
        int(attempt.get("seo_score") or 0),
        -len(attempt.get("deterministic_violations") or []),
    )


def _verdict_points(verdict: CriticVerdict) -> Tuple[int, Optional[Dict[str, Dict[str, Any]]]]:
    """Total score and per-category breakdown (clamped to each max; total = their sum).

    If the AI left any category out, the breakdown is unusable: fall back to the AI's own
    total and show no breakdown, instead of counting the missing categories as 0.
    """
    sb = verdict.score_breakdown
    if sb is None or not sb.is_complete():
        return int(verdict.seo_score), None
    raw = sb.model_dump()
    breakdown = {
        key: {
            "points": max(0, min(int(raw[key]), max_points)),
            "note": str(raw.get(f"{key}_note") or "").strip(),
        }
        for key, max_points in SCORE_RUBRIC_MAX.items()
    }
    return sum(item["points"] for item in breakdown.values()), breakdown


def _consensus_grade(
    grade: Any,
) -> Tuple[CriticVerdict, int, Optional[Dict[str, Dict[str, Any]]], Dict[str, Any]]:
    """Grade twice; if the two disagree by more than CRITIC_DISAGREEMENT_POINTS or on which
    categories pass, grade a third time. Each category keeps its own middle grade (the lower of two).

    The critic model's scores swing ±10 on the same draft, so a single grade decided
    pass/fail and rewrites partly by luck. A grade with categories missing is asked again
    (up to CRITIC_INCOMPLETE_RETRIES times) so it never turns into fake zeros.
    """
    grades = []
    calls = {"latency": 0, "fallback": False, "reason": None, "tel": {}}

    def _one() -> Tuple[CriticVerdict, int, Optional[Dict[str, Dict[str, Any]]]]:
        result = None
        for _ in range(1 + CRITIC_INCOMPLETE_RETRIES):
            verdict, tel = grade()
            calls["latency"] += int(tel.get("latency_ms", 0))
            calls["fallback"] = calls["fallback"] or bool(tel.get("fallback_triggered"))
            calls["reason"] = calls["reason"] or tel.get("fallback_reason")
            calls["tel"] = tel
            result = (verdict, *_verdict_points(verdict))
            if result[2] is not None:  # complete breakdown
                break
        return result

    for _ in range(CRITIC_GRADES):
        grades.append(_one())
    if abs(grades[0][1] - grades[1][1]) > CRITIC_DISAGREEMENT_POINTS or _failing(grades[0][2]) != _failing(grades[1][2]):
        grades.append(_one())
    latency, fallback, fallback_reason, last_tel = calls["latency"], calls["fallback"], calls["reason"], calls["tel"]

    grades.sort(key=lambda g: g[1])
    chosen = grades[len(grades) // 2] if len(grades) % 2 else grades[0]
    merged_tel = {
        **last_tel,
        "latency_ms": latency,
        "fallback_triggered": fallback,
        "fallback_reason": fallback_reason,
        "critic_grades": [g[1] for g in grades],
    }
    complete = [g[2] for g in grades if g[2]]
    if not complete:
        return chosen[0], chosen[1], None, merged_tel
    # Middle grade per category (the lower of two), so one unlucky grade can't fail a good category.
    breakdown = {
        key: sorted((b[key] for b in complete), key=lambda item: item["points"])[(len(complete) - 1) // 2]
        for key in SCORE_RUBRIC_MAX
    }
    for key, item in breakdown.items():
        if not item["note"]:  # the writer needs a reason to fix a low score
            others = sorted((b[key] for b in complete if b[key]["note"]), key=lambda o: abs(o["points"] - item["points"]))
            breakdown[key] = {**item, "note": others[0]["note"] if others else ""}
    return chosen[0], sum(item["points"] for item in breakdown.values()), breakdown, merged_tel


def _failing(breakdown: Optional[Dict[str, Dict[str, Any]]]) -> List[str]:
    return [key for key, item in (breakdown or {}).items() if item["points"] < CATEGORY_MIN_POINTS[key]]


_ATTEMPT_KEYS = (
    "draft_metadata",
    "editor_fields",
    "seo_score",
    "score_breakdown",
    "rewrite_categories",
    "follows_creator_direction",
    "passed",
    "critic_strengths",
    "critic_feedback",
    "deterministic_violations",
)


def finalize_best_node(state: SEOStrategyState) -> Dict[str, Any]:
    """Return the best attempt of the loop, not necessarily the last one."""
    best = state.get("best_attempt")
    if not best or best.get("attempt") == int(state.get("revision_count", 0)):
        return {}
    logger.info(
        "Using attempt #%s for %s (score %s) instead of the last attempt (score %s).",
        best.get("attempt"),
        state.get("spec_key"),
        best.get("seo_score"),
        state.get("seo_score"),
    )
    # Quick Stats shows which version this is ("First draft" / "Improved over N revisions").
    return {"revision_count": int(best.get("attempt") or 0), **{key: best[key] for key in _ATTEMPT_KEYS}}


def prepare_revision_node(state: SEOStrategyState) -> Dict[str, Any]:
    next_rev = int(state.get("revision_count", 0)) + 1
    logger.info(
        "SEO draft for %s did not pass critic (score=%s, violations=%d); starting revision #%d.",
        state.get("spec_key"),
        state.get("seo_score"),
        len(state.get("deterministic_violations") or []),
        next_rev,
    )
    # Improve the best version so far, not a rewrite that turned out worse.
    best = state.get("best_attempt") or {}
    return {"revision_count": next_rev, **{key: best[key] for key in _ATTEMPT_KEYS if key in best}}


def route_after_critic(
    state: SEOStrategyState,
) -> Literal["prepare_revision_node", "finalize_best_node"]:
    if not state.get("passed", False) and int(state.get("revision_count", 0)) < settings.SEO_MAX_REVISIONS:
        return "prepare_revision_node"
    return "finalize_best_node"


def build_seo_strategy_subgraph():
    """Compile the Spec-Driven SEO Strategist + Hybrid Critic Loop with checkpointer=None."""
    builder = StateGraph(SEOStrategyState)
    builder.add_node("strategist_node", strategist_node)
    builder.add_node("critic_node", critic_node)
    builder.add_node("prepare_revision_node", prepare_revision_node)
    builder.add_node("finalize_best_node", finalize_best_node)

    builder.add_edge(START, "strategist_node")
    builder.add_edge("strategist_node", "critic_node")
    builder.add_conditional_edges(
        "critic_node",
        route_after_critic,
        {
            "prepare_revision_node": "prepare_revision_node",
            "finalize_best_node": "finalize_best_node",
        },
    )
    builder.add_edge("prepare_revision_node", "strategist_node")
    builder.add_edge("finalize_best_node", END)

    return builder.compile(checkpointer=None)


seo_strategy_graph = build_seo_strategy_subgraph()


def run_seo_strategy_for_placement(
    *,
    post_id: str,
    spec_key: str,
    content_brief: Dict[str, Any],
    research_context: Optional[Dict[str, Any]] = None,
    user_instructions: Optional[str] = None,
    language: str = "auto",
    previous_version: Optional[Dict[str, Any]] = None,
    regeneration_feedback: Optional[str] = None,
    recent_titles: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Run Strategist + Hybrid Critic Loop for a single platform placement.

    On Regenerate, `previous_version` is the draft the creator gave `regeneration_feedback` on,
    so the writer knows what to change and the critic can check it changed.
    """
    t0 = time.perf_counter()
    initial_state: SEOStrategyState = {
        "post_id": post_id,
        "spec_key": spec_key,
        "content_brief": content_brief,
        "research_context": research_context or {},
        "user_instructions": user_instructions,
        "language": language,
        "previous_version": previous_version or None,
        "regeneration_feedback": (regeneration_feedback or "").strip() or None,
        "recent_titles": recent_titles or [],
        "revision_count": 0,
        "timings_ms": {},
    }
    final_state = seo_strategy_graph.invoke(initial_state)

    timings = dict(final_state.get("timings_ms") or {})
    timings["total_ms"] = int((time.perf_counter() - t0) * 1000)
    final_state["timings_ms"] = timings
    return dict(final_state)
