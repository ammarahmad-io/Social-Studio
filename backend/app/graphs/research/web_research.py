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
    return f"""You are a Web Research Query Planner for Social Studio.
Today's date is {today} (UTC). Never assume an earlier year like 2024 or 2025 when the creator's topic or search context is current.
Given a post's ContentBrief, target social placements, and optional creator instructions, generate 2 to 3 concise KEYWORD-STYLE search queries (strictly 4 to 8 words each — NEVER verbose natural-language questions).

Rules:
1. `topic_query`: 4–8 keywords to verify fresh facts, exact official product/feature naming, and current developments around the main topic.
2. `platform_angle_query`: 4–8 keywords to discover top-performing title patterns, curiosity hooks, or metadata framing angles for this topic on the chosen platforms (e.g., YouTube Shorts, LinkedIn, Instagram).
3. `instruction_query`: Optional 4–8 keywords ONLY if `user_instructions` introduces a distinct product, angle, event, or target audience not already covered by `topic_query`. Otherwise leave `null`.
4. Keep queries crisp, search-engine-friendly, and free of quotes or boolean clutter.
"""


def build_synthesizer_system_prompt() -> str:
    today = _today_utc_str()
    return f"""You are a Social Media SEO Research Synthesizer for Social Studio.
Today's date is {today} (UTC). CRITICAL DATE RULE: Trust and preserve exact dates from the provided search results (e.g., {today[:4]}). NEVER rewrite, "correct", or downgrade newer dates from search results back to earlier years such as 2025 or 2024.

You receive:
- The creator's ContentBrief and optional creator instructions
- Selected target platforms
- Raw web search hits (titles, URLs, snippets)
- Any fetched Competitor / Reference URL excerpts

Distill these inputs into a crisp, high-signal `ResearchContext`:
- `fresh_facts`: Concrete up-to-date facts, exact official product/brand names, pricing, launch dates (preserving exact year from sources), or recent developments verified in the search results.
- `winning_angles_and_hooks`: Proven title patterns, curiosity hooks, and content framing angles observed in top-ranking results (using current year {today[:4]} if referencing a year).
- `trending_keywords`: 6–12 clean multi-word SEO search keywords/phrases (NEVER include `#` prefixes, and never append outdated years like 2025).
- `platform_best_practices`: STRICTLY post-upload packaging, copywriting, metadata, and discoverability tactics ONLY — such as title phrasing, first-line description hooks, keyword placement, hashtag count, pinned comment CTAs, and cover/thumbnail text. NEVER include filming, camera, pacing, video length, cuts, voiceover, or video editing advice (the media is already edited and uploaded).
- `competitor_takeaways`: Concrete packaging/messaging insights extracted from any pasted Competitor / Reference URLs (leave empty if none were fetched).
- `sources`: Top relevant verified sources from the provided search hits / fetched references.

Stay grounded strictly in the provided search results and brief — never hallucinate URLs or facts.
"""


def _empty_research_context() -> Dict[str, Any]:
    return ResearchContext().model_dump()


def _placement_labels(spec_keys: List[str]) -> List[str]:
    labels: List[str] = []
    for key in spec_keys:
        spec = PLATFORM_SPECS_REGISTRY.get(key)
        labels.append(spec.label if spec else key)
    return labels


def _normalize_keywords(keywords: List[str]) -> List[str]:
    return [kw.lstrip("#").strip() for kw in keywords if kw and kw.lstrip("#").strip()]


def plan_queries_node(state: WebResearchState) -> Dict[str, Any]:
    """Node 1: Plan 2-3 concise keyword queries (or short-circuit at 0 tokens when search is off)."""
    search_cfg: Optional[SearchSetting] = state.get("search_cfg")
    timings = dict(state.get("timings_ms") or {})

    if search_cfg is not None and search_cfg.preferred_provider == "off":
        timings["plan_queries_ms"] = 0
        return {
            "planned_queries": [],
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

    prompt = (
        f"Content Brief:\n"
        f"- core_thesis: {brief.get('core_thesis', '')}\n"
        f"- niche_category: {brief.get('niche_category', '')}\n"
        f"- target_audience: {brief.get('target_audience', '')}\n"
        f"- candidate_keywords: {brief.get('candidate_keywords', [])}\n"
        f"- target_placements: {placements or ['General Social Media']}\n"
        f"- language: {state.get('language', 'auto')}\n"
        f"- user_instructions: {user_instructions or 'None'}\n"
    )

    plan, tel = invoke_structured_with_telemetry(
        PlannedQueries,
        [SystemMessage(content=build_query_planner_system_prompt()), HumanMessage(content=prompt)],
    )
    timings["plan_queries_ms"] = int(tel.get("latency_ms", 0))

    queries = [plan.topic_query.strip(), plan.platform_angle_query.strip()]
    if plan.instruction_query and plan.instruction_query.strip():
        queries.append(plan.instruction_query.strip())
    queries = [q for q in queries if q][: settings.RESEARCH_MAX_QUERIES]

    return {
        "planned_queries": queries,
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
    search_cfg: SearchSetting = state["search_cfg"]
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
        f"Content Brief Summary:\n"
        f"- core_thesis: {brief.get('core_thesis', '')}\n"
        f"- niche_category: {brief.get('niche_category', '')}\n"
        f"- key_points: {brief.get('key_points', [])}\n"
        f"- target_placements: {placements}\n"
        f"- language: {state.get('language', 'auto')}\n"
        f"- user_instructions: {state.get('user_instructions') or 'None'}\n\n"
        f"Web Search Hits ({len(compact_hits)} results via {provider_used}):\n"
        f"{json.dumps(compact_hits, ensure_ascii=False, indent=2)}\n\n"
        f"Fetched Competitor / Reference URLs ({len(compact_refs)} pages):\n"
        f"{json.dumps(compact_refs, ensure_ascii=False, indent=2)}"
    )

    research_ctx, synth_tel = invoke_structured_with_telemetry(
        ResearchContext,
        [SystemMessage(content=build_synthesizer_system_prompt()), HumanMessage(content=prompt)],
    )
    timings["synthesize_ms"] = int(synth_tel.get("latency_ms", 0))

    # Clean hashtags from trending_keywords and ensure verified sources list is populated
    research_ctx.trending_keywords = _normalize_keywords(research_ctx.trending_keywords)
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
) -> Dict[str, Any]:
    """Execute the 3-node Web Research subgraph and return context, planned queries, and telemetry."""
    t0 = time.perf_counter()
    initial_state: WebResearchState = {
        "post_id": post_id,
        "content_brief": content_brief,
        "search_cfg": search_cfg,
        "target_placements": target_placements or [],
        "user_instructions": user_instructions,
        "competitor_refs": competitor_refs or [],
        "language": language,
        "timings_ms": {},
    }
    final_state = web_research_graph.invoke(initial_state)

    timings = dict(final_state.get("timings_ms") or {})
    timings["total_ms"] = int((time.perf_counter() - t0) * 1000)
    final_state["timings_ms"] = timings
    return dict(final_state)
