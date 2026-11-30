"""Stage 3 (Workflow 3A): 3-Node LangGraph Web Research Subgraph.

Pipeline:
  plan_queries_node
      |-- (search off) -> END (empty ResearchContext, 0 LLM tokens)
      +-- (active)     -> execute_search_node -> synthesize_research_node -> END
"""

import json
import logging
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Literal, Optional
from urllib.parse import urlsplit

from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.graph import END, START, StateGraph

from app.config import settings
from app.db.models import SearchSetting
from app.graphs.state import (
    PlannedQueries,
    ResearchContext,
    ResearchSource,
    WebResearchState,
)
from app.services.llm import invoke_structured_with_telemetry
from app.services.search_provider import execute_research_calls
from app.specs.registry import PLATFORM_SPECS_REGISTRY

logger = logging.getLogger(__name__)

def _today_utc_str() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def build_query_planner_system_prompt() -> str:
    today = _today_utc_str()
    current_year = today[:4]
    return f"""You are a Platform SEO & Packaging Playbook Query Planner for Social Studio.
Today's date is {today} (UTC). Current year is {current_year}. Never assume an earlier year like 2024 or 2025 when researching current platform SEO best practices.

STRICTLY FORBIDDEN:
- NEVER search for news, release dates, pricing, product specs, tutorials, or background facts about the video/image topic itself.
- The creator's transcript/OCR (`ContentBrief`) and `user_instructions` already provide 100% of the subject-matter facts.

Your ONLY job is to generate 2 to 3 concise KEYWORD-STYLE queries (strictly 4 to 8 words each — NEVER verbose natural-language questions) to research HOW TO WRITE high-performing titles, descriptions, captions, opening hooks, and hashtags for the selected `target_placements`, `post_type`, and `niche_category` in {current_year}:
1. `platform_seo_query`: 4–8 keywords for {current_year} title, description, caption, and hashtag SEO best practices on the chosen placement(s) (e.g., "YouTube Shorts title description hashtags SEO {current_year}").
2. `packaging_templates_query`: 4–8 keywords for high-CTR title formulas, opening hooks, and caption structures tailored to the content's `niche_category` and `post_type` (e.g., "AI tech tools high CTR YouTube title formulas").
3. `instruction_approach_query`: Optional 4–8 keywords ONLY when `user_instructions` explicitly asks for a distinct copywriting angle, CTA style, language style (e.g., Hinglish hooks, B2B lead-gen tone), or audience packaging goal — NEVER for topic facts. Otherwise leave `null`.
4. Keep queries crisp, search-engine-friendly, and free of quotes or boolean clutter.
"""


def build_synthesizer_system_prompt() -> str:
    today = _today_utc_str()
    current_year = today[:4]
    return f"""You are a Platform SEO & Packaging Playbook Synthesizer for Social Studio.
Today's date is {today} (UTC). CRITICAL DATE RULE: Preserve {current_year} guidance from the provided search results. NEVER rewrite or downgrade newer dates from search results back to earlier years such as 2025 or 2024.

You receive:
- The post's `post_type`, `niche_category`, `target_audience`, `target_placements`, `language`, and optional `user_instructions`
- Raw web search hits on platform copywriting, metadata, and SEO packaging
- Any fetched Competitor / Reference URL excerpts

Distill these inputs strictly into actionable post-upload packaging, copywriting, metadata, and SEO rules (`ResearchContext` with `playbook_mode = "seo_packaging"`):
- `title_formulas`: Concrete, reusable title/headline templates suited to the target placements and niche (using placeholders like [Result], [Tool], [Timeframe] — never hardcoding invented claims).
- `description_structure`: How to structure descriptions/captions (first-line hook placement, above-the-fold truncation safety, keyword integration, spacing/chapters, and CTA placement).
- `hashtag_and_tag_strategy`: {current_year} optimal hashtag counts, topic vs. niche hashtag mix, placement, and YouTube keyword tag usage per target platform.
- `hook_and_cta_patterns`: Above-the-fold opening lines, curiosity framing, and comment/pinned-comment CTA approaches.
- `things_to_avoid`: Outdated SEO folklore, over-tagging, clickbait mismatches, mobile truncation mistakes, or spam triggers.
- `competitor_structural_takeaways`: Analyze ONLY structural packaging patterns (title phrasing, opening line length, hashtag style, CTA placement) from pasted Competitor / Reference URLs. Leave empty if no URLs were fetched.
- `sources`: Top relevant verified sources from the provided search hits / fetched references.

STRICTLY FORBIDDEN (ZERO TOLERANCE):
1. NEVER include filming, camera, lighting, audio, pacing, video length, cuts, voiceover, or video-editing tips (the media is already edited and uploaded).
2. NEVER include external subject-matter facts, news, release dates, pricing, or product claims that are not in the creator's `ContentBrief` (to prevent hallucinated promises in Stage 3B).

Stay grounded strictly in the provided search results — never hallucinate URLs or unsupported claims.
"""


def _empty_research_context() -> Dict[str, Any]:
    return ResearchContext().model_dump()


def _placement_labels(spec_keys: List[str]) -> List[str]:
    labels: List[str] = []
    for key in spec_keys:
        spec = PLATFORM_SPECS_REGISTRY.get(key)
        labels.append(spec.label if spec else key)
    return labels


def _serialize_search_cfg(search_cfg: Any) -> Dict[str, Any]:
    """Convert SearchSetting ORM row to a plain msgpack-safe dict (keeping Tavily key encrypted)."""
    if isinstance(search_cfg, dict):
        return {
            "preferred_provider": str(search_cfg.get("preferred_provider") or "wigolo"),
            "auto_fallback": bool(search_cfg.get("auto_fallback", True)),
            "wigolo_base_url": str(search_cfg.get("wigolo_base_url") or settings.WIGOLO_BASE_URL),
            "tavily_api_key_encrypted": search_cfg.get("tavily_api_key_encrypted"),
            "tavily_key_hint": search_cfg.get("tavily_key_hint"),
        }
    return {
        "preferred_provider": str(getattr(search_cfg, "preferred_provider", "wigolo") or "wigolo"),
        "auto_fallback": bool(getattr(search_cfg, "auto_fallback", True)),
        "wigolo_base_url": str(
            getattr(search_cfg, "wigolo_base_url", settings.WIGOLO_BASE_URL)
            or settings.WIGOLO_BASE_URL
        ),
        "tavily_api_key_encrypted": getattr(search_cfg, "tavily_api_key_encrypted", None),
        "tavily_key_hint": getattr(search_cfg, "tavily_key_hint", None),
    }


def _to_search_setting(search_cfg: Any) -> SearchSetting:
    if isinstance(search_cfg, SearchSetting):
        return search_cfg
    data = _serialize_search_cfg(search_cfg)
    return SearchSetting(
        preferred_provider=data["preferred_provider"],
        auto_fallback=data["auto_fallback"],
        wigolo_base_url=data["wigolo_base_url"],
        tavily_api_key_encrypted=data["tavily_api_key_encrypted"],
        tavily_key_hint=data["tavily_key_hint"],
    )


def plan_queries_node(state: WebResearchState) -> Dict[str, Any]:
    """Node 1: Plan 2-3 concise SEO/packaging queries (or short-circuit at 0 tokens when search is off)."""
    search_cfg = state.get("search_cfg")
    preferred_provider = (
        search_cfg.get("preferred_provider")
        if isinstance(search_cfg, dict)
        else getattr(search_cfg, "preferred_provider", None)
    )
    timings = dict(state.get("timings_ms") or {})

    if preferred_provider == "off":
        timings["plan_queries_ms"] = 0
        return {
            "planned_queries": [],
            "planned_queries_obj": {},
            "query_plan_rationale": "Web search is turned off in Search Settings.",
            "raw_hits": [],
            "fetched_refs": [],
            "research_context": _empty_research_context(),
            "search_provider_used": "off",
            "fallback_triggered": False,
            "fallback_reason": None,
            "llm_telemetry": {
                "llm_provider": "none",
                "llm_model": "none",
                "fallback_triggered": False,
                "fallback_reason": None,
                "latency_ms": 0,
            },
            "timings_ms": timings,
        }

    brief = state.get("content_brief") or {}
    placements = _placement_labels(state.get("target_placements") or [])
    user_instructions = (state.get("user_instructions") or "").strip()
    post_type = state.get("post_type") or "short_video"

    prompt = (
        f"Packaging Research Context:\n"
        f"- post_type: {post_type}\n"
        f"- niche_category: {brief.get('niche_category', 'General')}\n"
        f"- target_audience: {brief.get('target_audience', 'General Audience')}\n"
        f"- tone: {brief.get('tone', 'Informative')}\n"
        f"- target_placements: {placements or ['General Social Media']}\n"
        f"- language: {state.get('language', 'auto')}\n"
        f"- user_instructions (copywriting/CTA/packaging angle ONLY): {user_instructions or 'None'}\n"
    )

    plan, tel = invoke_structured_with_telemetry(
        PlannedQueries,
        [SystemMessage(content=build_query_planner_system_prompt()), HumanMessage(content=prompt)],
    )
    timings["plan_queries_ms"] = int(tel.get("latency_ms", 0))

    queries = [plan.platform_seo_query.strip(), plan.packaging_templates_query.strip()]
    if plan.instruction_approach_query and plan.instruction_approach_query.strip():
        queries.append(plan.instruction_approach_query.strip())
    queries = [q for q in queries if q][: settings.RESEARCH_MAX_QUERIES]

    return {
        "planned_queries": queries,
        "planned_queries_obj": plan.model_dump(),
        "query_plan_rationale": plan.rationale,
        "llm_telemetry": tel,
        "timings_ms": timings,
    }


def route_after_planning(
    state: WebResearchState,
) -> Literal["execute_search_node", "__end__"]:
    if state.get("search_provider_used") == "off":
        return "__end__"
    return "execute_search_node"


def execute_search_node(state: WebResearchState) -> Dict[str, Any]:
    """Node 2: Dispatch queries + competitor URL fetches via Wigolo / Tavily with auto-fallback."""
    t0 = time.perf_counter()
    search_cfg = _to_search_setting(state["search_cfg"])
    queries = state.get("planned_queries") or []
    competitor_refs = state.get("competitor_refs") or []

    res = execute_research_calls(search_cfg, queries, competitor_refs)

    timings = dict(state.get("timings_ms") or {})
    timings["search_ms"] = int((time.perf_counter() - t0) * 1000)

    return {
        "raw_hits": res["hits"],
        "fetched_refs": res["fetched_refs"],
        "search_provider_used": res["provider_used"],
        "fallback_triggered": res["fallback_triggered"],
        "fallback_reason": res["fallback_reason"],
        "timings_ms": timings,
    }


def synthesize_research_node(state: WebResearchState) -> Dict[str, Any]:
    """Node 3: Distill search hits + fetched reference URLs into ResearchContext (0 tokens if empty)."""
    raw_hits = state.get("raw_hits") or []
    fetched_refs = state.get("fetched_refs") or []
    ok_refs = [r for r in fetched_refs if r.get("ok") and r.get("content_excerpt")]
    provider_used = state.get("search_provider_used", "none")
    timings = dict(state.get("timings_ms") or {})
    prev_tel = dict(state.get("llm_telemetry") or {})

    if provider_used in ("off", "none") or (not raw_hits and not ok_refs):
        timings["synthesize_ms"] = 0
        return {
            "research_context": _empty_research_context(),
            "llm_telemetry": prev_tel,
            "timings_ms": timings,
        }

    brief = state.get("content_brief") or {}
    placements = _placement_labels(state.get("target_placements") or [])

    compact_hits = [
        {
            "title": h.get("title", ""),
            "url": h.get("url", ""),
            "snippet": str(h.get("snippet", ""))[:500],
            "query": h.get("query", ""),
            "provider": h.get("provider", provider_used),
        }
        for h in raw_hits[:15]
    ]
    compact_refs = [
        {
            "url": r.get("url", ""),
            "title": r.get("title", ""),
            "content_excerpt": str(r.get("content_excerpt", ""))[:3000],
        }
        for r in ok_refs
    ]

    prompt = (
        f"Target Packaging Context:\n"
        f"- post_type: {state.get('post_type', 'short_video')}\n"
        f"- niche_category: {brief.get('niche_category', 'General')}\n"
        f"- target_audience: {brief.get('target_audience', 'General Audience')}\n"
        f"- tone: {brief.get('tone', 'Informative')}\n"
        f"- target_placements: {placements}\n"
        f"- language: {state.get('language', 'auto')}\n"
        f"- user_instructions: {state.get('user_instructions') or 'None'}\n\n"
        f"Web Search Hits ({len(compact_hits)} results via {provider_used}):\n"
        f"{json.dumps(compact_hits, ensure_ascii=False, indent=2)}\n\n"
        f"Fetched Competitor / Reference URLs ({len(compact_refs)} pages — analyze STRUCTURAL packaging ONLY):\n"
        f"{json.dumps(compact_refs, ensure_ascii=False, indent=2)}"
    )

    research_ctx, synth_tel = invoke_structured_with_telemetry(
        ResearchContext,
        [SystemMessage(content=build_synthesizer_system_prompt()), HumanMessage(content=prompt)],
    )
    timings["synthesize_ms"] = int(synth_tel.get("latency_ms", 0))

    # Enforce playbook mode, guard empty competitor refs, and ensure verified sources list is populated
    research_ctx.playbook_mode = "seo_packaging"
    if not ok_refs:
        research_ctx.competitor_structural_takeaways = []
    verified_urls = {h["url"] for h in compact_hits if h.get("url")} | {
        r["url"] for r in compact_refs if r.get("url")
    }
    filtered_sources = [s for s in research_ctx.sources if s.url in verified_urls]
    if not filtered_sources:
        filtered_sources = [
            ResearchSource(
                title=h["title"],
                url=h["url"],
                snippet=h["snippet"],
                provider=h.get("provider", provider_used),
            )
            for h in compact_hits[:8]
        ]
    research_ctx.sources = filtered_sources

    combined_fallback = bool(
        prev_tel.get("fallback_triggered") or synth_tel.get("fallback_triggered")
    )
    combined_tel = {
        "llm_provider": "groq_fallback" if combined_fallback else synth_tel.get("llm_provider", "agnes"),
        "llm_model": (
            prev_tel.get("llm_model")
            if prev_tel.get("fallback_triggered")
            else synth_tel.get("llm_model", settings.AGNES_MODEL)
        ),
        "fallback_triggered": combined_fallback,
        "fallback_reason": prev_tel.get("fallback_reason") or synth_tel.get("fallback_reason"),
        "latency_ms": int(prev_tel.get("latency_ms", 0)) + int(synth_tel.get("latency_ms", 0)),
    }

    return {
        "research_context": research_ctx.model_dump(),
        "llm_telemetry": combined_tel,
        "timings_ms": timings,
    }


def _normalize_ref_url(url: str) -> str:
    """Loose key for matching a pasted link to the provider's echo of it."""
    try:
        parts = urlsplit(url.strip())
        return f"{parts.scheme.lower()}://{parts.netloc.lower()}{parts.path.rstrip('/')}?{parts.query}"
    except ValueError:
        return url.strip().rstrip("/").lower()


def build_reference_checks(
    requested_refs: List[str],
    fetched_refs: List[Dict[str, Any]],
    provider_used: str,
    max_refs: int,
) -> List[Dict[str, Any]]:
    """Explain, per pasted competitor link, whether the AI actually read it.

    status: "read" (page text reached the AI), "failed" (tried, got nothing usable),
    "skipped" (never tried: over the link limit, or Web Search is off).
    """
    by_key = {_normalize_ref_url(str(r.get("url") or "")): r for r in fetched_refs}
    checks: List[Dict[str, Any]] = []

    for index, url in enumerate(requested_refs):
        check: Dict[str, Any] = {"url": url, "status": "failed", "title": None, "reason": None}

        if index >= max_refs:
            check.update(status="skipped", reason=f"Only the first {max_refs} links are used.")
        elif provider_used == "off":
            check.update(status="skipped", reason="Web Search is off, so links aren't read.")
        elif provider_used in ("none", "cache"):
            check["reason"] = "Web search wasn't available, so this link couldn't be read."
        else:
            fetched = by_key.get(_normalize_ref_url(url))
            if fetched is None:
                check["reason"] = "The search provider returned nothing for this link."
            elif not fetched.get("ok"):
                error = str(fetched.get("error") or "").strip()
                check["reason"] = f"Couldn't open the page ({error[:120]})" if error else "Couldn't open the page."
            elif not str(fetched.get("content_excerpt") or "").strip():
                check["reason"] = "The page had no readable text (common for Instagram/TikTok)."
            else:
                title = str(fetched.get("title") or "").strip()
                check.update(status="read", title=title if title and title != url else None)

        checks.append(check)
    return checks


def build_web_research_subgraph():
    """Compile the 3-node Web Research subgraph with checkpointer=None."""
    builder = StateGraph(WebResearchState)
    builder.add_node("plan_queries_node", plan_queries_node)
    builder.add_node("execute_search_node", execute_search_node)
    builder.add_node("synthesize_research_node", synthesize_research_node)

    builder.add_edge(START, "plan_queries_node")
    builder.add_conditional_edges(
        "plan_queries_node",
        route_after_planning,
        {
            "execute_search_node": "execute_search_node",
            "__end__": END,
        },
    )
    builder.add_edge("execute_search_node", "synthesize_research_node")
    builder.add_edge("synthesize_research_node", END)

    return builder.compile(checkpointer=None)


web_research_graph = build_web_research_subgraph()


def run_web_research(
    *,
    post_id: str,
    content_brief: Dict[str, Any],
    search_cfg: SearchSetting,
    target_placements: Optional[List[str]] = None,
    user_instructions: Optional[str] = None,
    competitor_refs: Optional[List[str]] = None,
    language: str = "auto",
    post_type: str = "short_video",
) -> Dict[str, Any]:
    """Execute the 3-node SEO & Packaging Playbook Research subgraph."""
    t0 = time.perf_counter()
    initial_state: WebResearchState = {
        "post_id": post_id,
        "post_type": post_type,
        "content_brief": content_brief,
        "search_cfg": _serialize_search_cfg(search_cfg),
        "target_placements": target_placements or [],
        "user_instructions": user_instructions,
        "competitor_refs": competitor_refs or [],
        "language": language,
        "timings_ms": {},
    }
    final_state = dict(web_research_graph.invoke(initial_state))

    clean_refs = [u.strip() for u in (competitor_refs or []) if u and u.strip()]
    if clean_refs:
        research_context = dict(final_state.get("research_context") or {})
        research_context["reference_checks"] = build_reference_checks(
            clean_refs,
            list(final_state.get("fetched_refs") or []),
            str(final_state.get("search_provider_used") or "none"),
            settings.RESEARCH_MAX_REFERENCE_URLS,
        )
        final_state["research_context"] = research_context

    timings = dict(final_state.get("timings_ms") or {})
    timings["total_ms"] = int((time.perf_counter() - t0) * 1000)
    final_state["timings_ms"] = timings
    return dict(final_state)
