"""Stage 3 (Workflow 3A) automated pytest suite: fast, mocked/CI-safe tests."""

import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List
from unittest.mock import MagicMock

import httpx
import pytest

from app.api.research import WebResearchRequest, execute_web_research
from app.api.search import (
    SearchSettingsUpdate,
    read_search_settings,
    update_search_settings,
)
from app.db.models import Post, SEOPlaybookCache, SearchSetting
from app.graphs.research.web_research import (
    build_query_planner_system_prompt,
    build_synthesizer_system_prompt,
    run_web_research,
)
from app.graphs.state import PlannedQueries, ResearchContext, ResearchSource
from app.services import playbook_cache as pc
from app.services import search_provider as sp
from app.services.storage import decrypt_secret, encrypt_secret


class _FakeDB:
    """Minimal in-memory DB stub for testing Search Settings encryption without Neon."""

    def __init__(self, row: SearchSetting) -> None:
        self.row = row
        self.committed = False

    def commit(self) -> None:
        self.committed = True

    def refresh(self, _obj: Any) -> None:
        pass


# --------------------------------------------------------------------------- #
# 1. Tavily API Key Encrypted at Rest & Never Exposed in GET/PUT Responses
# --------------------------------------------------------------------------- #
def test_tavily_key_encrypted_and_never_exposed(monkeypatch: pytest.MonkeyPatch) -> None:
    cfg_row = SearchSetting(
        preferred_provider="wigolo",
        auto_fallback=True,
        wigolo_base_url="http://127.0.0.1:3333",
        tavily_api_key_encrypted=None,
        tavily_key_hint=None,
    )
    fake_db = _FakeDB(cfg_row)
    monkeypatch.setattr("app.api.search.get_active_search_config", lambda db: cfg_row)

    raw_secret = "tvly-dev-supersecret998877669a4c"
    put_resp = update_search_settings(
        SearchSettingsUpdate(
            preferred_provider="tavily",
            auto_fallback=True,
            wigolo_base_url="http://127.0.0.1:3333",
            tavily_api_key=raw_secret,
        ),
        db=fake_db,  # type: ignore[arg-type]
    )

    assert fake_db.committed is True
    assert cfg_row.tavily_api_key_encrypted is not None
    assert cfg_row.tavily_api_key_encrypted != raw_secret
    assert raw_secret not in cfg_row.tavily_api_key_encrypted
    assert decrypt_secret(cfg_row.tavily_api_key_encrypted) == raw_secret

    get_resp = read_search_settings(db=fake_db)  # type: ignore[arg-type]
    assert put_resp.has_tavily_key is True
    assert get_resp.has_tavily_key is True
    assert get_resp.tavily_key_hint == "tvly-••••9a4c"
    assert raw_secret not in get_resp.model_dump_json()


# --------------------------------------------------------------------------- #
# 2. Wigolo Search & Fetch Happy Path
# --------------------------------------------------------------------------- #
def test_wigolo_search_and_fetch_happy_path(monkeypatch: pytest.MonkeyPatch) -> None:
    class _MockHttpxClient:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

        def __enter__(self) -> "_MockHttpxClient":
            return self

        def __exit__(self, *args: Any) -> None:
            pass

        def post(self, url: str, json: Dict[str, Any]) -> httpx.Response:
            req = httpx.Request("POST", url)
            if url.endswith("/v1/search"):
                return httpx.Response(
                    200,
                    json={
                        "results": [
                            {
                                "title": "Claude Desktop Install as App Beta",
                                "url": "https://docs.anthropic.com/claude-app",
                                "snippet": "Anthropic rolled out one-click install for Claude apps.",
                                "score": 0.94,
                            }
                        ]
                    },
                    request=req,
                )
            if url.endswith("/v1/fetch"):
                return httpx.Response(
                    200,
                    json={
                        "title": "Competitor Video Breakdown",
                        "content": "Hook in first 2 seconds showing live one-click app install.",
                    },
                    request=req,
                )
            raise AssertionError(f"Unexpected URL: {url}")

    monkeypatch.setattr(sp.httpx, "Client", _MockHttpxClient)

    hits = sp.wigolo_search("http://127.0.0.1:3333", ["claude desktop install app"], max_results=5)
    refs = sp.wigolo_fetch_urls("http://127.0.0.1:3333", ["https://example.com/competitor"])

    assert len(hits) == 1
    assert hits[0]["title"] == "Claude Desktop Install as App Beta"
    assert hits[0]["provider"] == "wigolo"
    assert len(refs) == 1
    assert refs[0]["ok"] is True
    assert "one-click app install" in refs[0]["content_excerpt"]


# --------------------------------------------------------------------------- #
# 3. Tavily Search & Extract Happy Path
# --------------------------------------------------------------------------- #
def test_tavily_search_and_extract_happy_path(monkeypatch: pytest.MonkeyPatch) -> None:
    class _FakeTavilyClient:
        def __init__(self, api_key: str) -> None:
            self.api_key = api_key

        def search(self, query: str, max_results: int = 5, search_depth: str = "basic") -> Dict[str, Any]:
            return {
                "results": [
                    {
                        "title": "YouTube Shorts Hook Formula 2026",
                        "url": "https://creators.example.com/shorts-hooks",
                        "content": "Front-load visual proof within 1.5 seconds.",
                        "score": 0.91,
                    }
                ]
            }

        def extract(self, urls: List[str]) -> Dict[str, Any]:
            return {
                "results": [
                    {
                        "url": urls[0],
                        "title": "Viral Competitor Post",
                        "raw_content": "Detailed breakdown of top AI tool launches.",
                    }
                ],
                "failed_results": [],
            }

    monkeypatch.setattr(sp, "TavilyClient", _FakeTavilyClient)

    hits = sp.tavily_search("tvly-test-key", ["youtube shorts ai hooks"], max_results=5)
    refs = sp.tavily_extract_urls("tvly-test-key", ["https://example.com/viral-post"])

    assert len(hits) == 1
    assert hits[0]["provider"] == "tavily"
    assert hits[0]["url"] == "https://creators.example.com/shorts-hooks"
    assert len(refs) == 1
    assert refs[0]["ok"] is True
    assert "AI tool launches" in refs[0]["content_excerpt"]


# --------------------------------------------------------------------------- #
# 4. Wigolo Down -> Automatic Failover to Tavily Cloud
# --------------------------------------------------------------------------- #
def test_wigolo_down_auto_fallback_to_tavily(monkeypatch: pytest.MonkeyPatch) -> None:
    def _raise_connect_error(*args: Any, **kwargs: Any) -> Any:
        raise httpx.ConnectError("Connection refused at http://127.0.0.1:3333")

    monkeypatch.setattr(sp, "wigolo_search", _raise_connect_error)
    monkeypatch.setattr(
        sp,
        "tavily_search",
        lambda key, queries, max_results=5: [
            {
                "title": "Fallback Result from Tavily",
                "url": "https://tavily.example.com/result",
                "snippet": "Fresh data retrieved via Tavily fallback.",
                "score": 0.88,
                "query": queries[0],
                "provider": "tavily",
            }
        ],
    )
    monkeypatch.setattr(sp, "tavily_extract_urls", lambda key, urls: [])

    cfg = SearchSetting(
        preferred_provider="wigolo",
        auto_fallback=True,
        wigolo_base_url="http://127.0.0.1:3333",
        tavily_api_key_encrypted=encrypt_secret("tvly-real-fallback-key-1234"),
        tavily_key_hint="tvly-••••1234",
    )

    out = sp.execute_research_calls(cfg, ["claude desktop app"], reference_urls=[])

    assert out["provider_used"] == "tavily"
    assert out["fallback_triggered"] is True
    assert "Tavily" in (out["fallback_reason"] or "")
    assert len(out["hits"]) == 1
    assert out["hits"][0]["provider"] == "tavily"


# --------------------------------------------------------------------------- #
# 5. Both Providers Unavailable -> Graceful Degradation (No Crash)
# --------------------------------------------------------------------------- #
def test_both_providers_unavailable_degrades_gracefully(monkeypatch: pytest.MonkeyPatch) -> None:
    def _raise_connect_error(*args: Any, **kwargs: Any) -> Any:
        raise httpx.ConnectError("Connection refused")

    monkeypatch.setattr(sp, "wigolo_search", _raise_connect_error)
    monkeypatch.setattr(sp.settings, "TAVILY_API_KEY", None)

    cfg = SearchSetting(
        preferred_provider="wigolo",
        auto_fallback=True,
        wigolo_base_url="http://127.0.0.1:3333",
        tavily_api_key_encrypted=None,
        tavily_key_hint=None,
    )

    out = sp.execute_research_calls(cfg, ["ai video workflow"], reference_urls=[])

    assert out["provider_used"] == "none"
    assert out["fallback_triggered"] is True
    assert out["hits"] == []
    assert out["fetched_refs"] == []
    assert "Wigolo unreachable" in (out["fallback_reason"] or "")


# --------------------------------------------------------------------------- #
# 6. Web Research Graph End-to-End (Active Wigolo + 'Off' 0-Token Short-Circuit)
# --------------------------------------------------------------------------- #
def test_web_research_graph_end_to_end(monkeypatch: pytest.MonkeyPatch) -> None:
    brief = {
        "core_thesis": "Anthropic launched one-click Claude desktop app installation for creators.",
        "niche_category": "AI & Developer Tools",
        "target_audience": "AI Builders",
        "tone": "Direct and energetic",
        "candidate_keywords": ["claude desktop", "ai app builder"],
        "key_points": ["Install web apps directly from Claude desktop"],
    }

    # --- Case A: Active Wigolo Search ---
    llm_calls: List[str] = []

    def _mock_llm(schema: Any, messages: List[Any], **_kw: Any) -> Any:
        llm_calls.append(schema.__name__)
        if schema is PlannedQueries:
            return PlannedQueries(
                platform_seo_query="YouTube Shorts title description hashtags SEO 2026",
                packaging_templates_query="AI tech tools high CTR YouTube title formulas",
                instruction_approach_query=None,
                rationale="Target current Shorts packaging and high-CTR AI niche title formulas.",
            ), {
                "llm_provider": "agnes",
                "llm_model": "agnes-3.0-flash",
                "fallback_triggered": False,
                "fallback_reason": None,
                "latency_ms": 95,
            }
        return ResearchContext(
            playbook_mode="seo_packaging",
            title_formulas=["[Tool] Now Does [Result] in [Timeframe]"],
            description_structure=["Place primary keyword + outcome in line 1 before the fold."],
            hashtag_and_tag_strategy=["Use 2-3 focused hashtags at the bottom (#Shorts + 2 niche tags)."],
            hook_and_cta_patterns=["Pin a single-question comment asking viewers what they would build."],
            things_to_avoid=["Avoid stuffing 15+ hashtags or clickbait claims not shown in the video."],
            competitor_structural_takeaways=["Should be cleared when no competitor URLs were fetched."],
            sources=[
                ResearchSource(
                    title="YouTube Shorts SEO Packaging Guide 2026",
                    url="https://creators.example.com/shorts-seo-2026",
                    snippet="Keep Shorts titles under 55 chars and use 2-3 relevant hashtags.",
                    provider="wigolo",
                )
            ],
        ), {
            "llm_provider": "agnes",
            "llm_model": "agnes-3.0-flash",
            "fallback_triggered": False,
            "fallback_reason": None,
            "latency_ms": 140,
        }

    monkeypatch.setattr(
        "app.graphs.research.web_research.invoke_structured_with_telemetry",
        _mock_llm,
    )
    monkeypatch.setattr(
        "app.graphs.research.web_research.execute_research_calls",
        lambda cfg, queries, refs: {
            "provider_used": "wigolo",
            "fallback_triggered": False,
            "fallback_reason": None,
            "hits": [
                {
                    "title": "YouTube Shorts SEO Packaging Guide 2026",
                    "url": "https://creators.example.com/shorts-seo-2026",
                    "snippet": "Keep Shorts titles under 55 chars and use 2-3 relevant hashtags.",
                    "score": 0.95,
                    "query": queries[0],
                    "provider": "wigolo",
                }
            ],
            "fetched_refs": [],
        },
    )

    active_cfg = SearchSetting(preferred_provider="wigolo", auto_fallback=True)
    res_active = run_web_research(
        post_id="post-res-1",
        content_brief=brief,
        search_cfg=active_cfg,
        target_placements=["youtube_shorts"],
        language="english",
        post_type="short_video",
    )

    assert llm_calls == ["PlannedQueries", "ResearchContext"]
    assert res_active["search_provider_used"] == "wigolo"
    assert len(res_active["planned_queries"]) == 2
    ctx = res_active["research_context"]
    assert ctx["playbook_mode"] == "seo_packaging"
    assert len(ctx["title_formulas"]) == 1
    assert len(ctx["hashtag_and_tag_strategy"]) == 1
    assert len(ctx["things_to_avoid"]) == 1
    # Guard ensures competitor_structural_takeaways stays empty when no URLs were fetched
    assert ctx["competitor_structural_takeaways"] == []

    # --- Case B: Search 'off' skips ALL LLM calls (0 tokens) ---
    llm_spy = MagicMock()
    monkeypatch.setattr(
        "app.graphs.research.web_research.invoke_structured_with_telemetry",
        llm_spy,
    )
    off_cfg = SearchSetting(preferred_provider="off", auto_fallback=True)
    res_off = run_web_research(
        post_id="post-res-off",
        content_brief=brief,
        search_cfg=off_cfg,
        target_placements=["youtube_shorts"],
    )

    assert llm_spy.call_count == 0
    assert res_off["search_provider_used"] == "off"
    assert res_off["research_context"]["title_formulas"] == []


# --------------------------------------------------------------------------- #
# 7. Query Planner Prompt Prohibits Topic Fact-Searching & Targets Current-Year SEO
# --------------------------------------------------------------------------- #
def test_query_planner_prohibits_topic_fact_search_and_targets_seo_packaging() -> None:
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    current_year = today[:4]
    planner_prompt = build_query_planner_system_prompt()
    synth_prompt = build_synthesizer_system_prompt()

    assert today in planner_prompt
    assert current_year in planner_prompt
    assert "NEVER search for news, release dates" in planner_prompt
    assert "titles, descriptions, captions" in planner_prompt
    assert "platform_seo_query" in planner_prompt
    assert "packaging_templates_query" in planner_prompt

    assert today in synth_prompt
    assert "NEVER include filming" in synth_prompt
    assert "NEVER include external subject-matter facts" in synth_prompt


# --------------------------------------------------------------------------- #
# 8. 7-Day Playbook Cache Hit Returns 0 Web Calls & 0 LLM Tokens
# --------------------------------------------------------------------------- #
def test_playbook_cache_hit_returns_zero_search_and_zero_llm_calls(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Verify deterministic cache key normalization regardless of placement order or niche casing
    key_a = pc.build_playbook_cache_key(
        "short_video", ["youtube_shorts", "instagram_reels"], "AI & Developer Tools"
    )
    key_b = pc.build_playbook_cache_key(
        "SHORT_VIDEO", ["instagram_reels", "youtube_shorts", "youtube_shorts"], "  ai   developer tools "
    )
    assert key_a == key_b

    post_id = uuid.uuid4()
    post_row = Post(
        id=post_id,
        post_type="short_video",
        language="english",
        content_brief={"niche_category": "AI & Developer Tools", "core_thesis": "Demo video."},
    )
    expires_at = datetime.now(timezone.utc) + timedelta(days=7)
    cached_playbook = ResearchContext(
        playbook_mode="seo_packaging",
        title_formulas=["How to [Outcome] Without [Friction]"],
        description_structure=["Front-load main keyword in first 125 chars."],
        hashtag_and_tag_strategy=["2-3 niche hashtags at end of description."],
        hook_and_cta_patterns=["Ask a binary question in the pinned comment."],
        things_to_avoid=["Avoid >5 hashtags on YouTube Shorts."],
        competitor_structural_takeaways=[],
        sources=[
            ResearchSource(
                title="Shorts SEO 2026",
                url="https://example.com/shorts-seo",
                snippet="Use 2-3 focused hashtags.",
                provider="wigolo",
            )
        ],
    ).model_dump()

    cached_row = SEOPlaybookCache(
        cache_key=key_a,
        post_type="short_video",
        target_placements=["instagram_reels", "youtube_shorts"],
        niche_category="AI & Developer Tools",
        planned_queries={
            "platform_seo_query": "YouTube Shorts Instagram Reels SEO 2026",
            "packaging_templates_query": "AI tools high CTR short title formulas",
            "queries": [
                "YouTube Shorts Instagram Reels SEO 2026",
                "AI tools high CTR short title formulas",
            ],
        },
        playbook_data=cached_playbook,
        search_provider_used="wigolo",
        expires_at=expires_at,
    )

    class _MockSession:
        def __init__(self) -> None:
            self.committed = False

        def get(self, model: Any, pk: Any) -> Any:
            return post_row if pk == post_id else None

        def commit(self) -> None:
            self.committed = True

    fake_db = _MockSession()
    search_cfg = SearchSetting(preferred_provider="wigolo", auto_fallback=True)
    run_research_spy = MagicMock(side_effect=AssertionError("Should NOT call live web research on cache hit"))

    monkeypatch.setattr("app.api.research.get_active_search_config", lambda db: search_cfg)
    monkeypatch.setattr("app.api.research.get_cached_playbook", lambda db, key: cached_row if key == key_a else None)
    monkeypatch.setattr("app.api.research.run_web_research", run_research_spy)

    resp = execute_web_research(
        WebResearchRequest(
            post_id=post_id,
            target_placements=["youtube_shorts", "instagram_reels"],
            competitor_refs=[],
            force_refresh=False,
        ),
        db=fake_db,  # type: ignore[arg-type]
    )

    assert run_research_spy.call_count == 0
    assert fake_db.committed is True
    assert post_row.research_context == cached_playbook
    assert resp["research_context"]["title_formulas"] == ["How to [Outcome] Without [Friction]"]
    assert len(resp["planned_queries"]) == 2
    tel = resp["telemetry"]
    assert tel["cache_hit"] is True
    assert tel["cache_expires_at"] == expires_at.isoformat()
    assert tel["search_provider_used"] == "cache"
    assert tel["original_provider"] == "wigolo"
    assert tel["queries_run"] == 0
    assert tel["sources_found"] == 1
    assert tel["urls_fetched"] == 0
    assert tel["llm_provider"] == "cache"
    assert tel["llm_model"] == "cached_playbook"


# --------------------------------------------------------------------------- #
# 9. Cache Bypass: force_refresh=True & Non-Empty competitor_refs Invoke Live Research
# --------------------------------------------------------------------------- #
def test_playbook_cache_bypass_on_force_refresh_and_competitor_refs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    post_id = uuid.uuid4()
    post_row = Post(
        id=post_id,
        post_type="short_video",
        language="english",
        content_brief={"niche_category": "SaaS Marketing", "core_thesis": "Landing page teardown."},
    )

    class _MockSession:
        def get(self, model: Any, pk: Any) -> Any:
            return post_row if pk == post_id else None

        def commit(self) -> None:
            pass

    fake_db = _MockSession()
    search_cfg = SearchSetting(preferred_provider="wigolo", auto_fallback=True)
    get_cache_spy = MagicMock(side_effect=AssertionError("Cache lookup should be skipped when bypassed"))

    live_ctx = ResearchContext(
        playbook_mode="seo_packaging",
        title_formulas=["[Mistake] Costing You [Metric]"],
        description_structure=["3-line above-the-fold summary + CTA."],
        hashtag_and_tag_strategy=["2 topic hashtags max."],
        hook_and_cta_patterns=["Lead with contrarian statement."],
        things_to_avoid=["Avoid generic #fyp tags."],
        competitor_structural_takeaways=["Competitor opens with 5-word numbered hook."],
        sources=[],
    ).model_dump()

    live_research_spy = MagicMock(
        return_value={
            "research_context": live_ctx,
            "planned_queries": ["LinkedIn post structure SEO 2026"],
            "planned_queries_obj": {
                "platform_seo_query": "LinkedIn post structure SEO 2026",
                "packaging_templates_query": "SaaS marketing LinkedIn hook formulas",
                "instruction_approach_query": None,
                "rationale": "Live refresh.",
            },
            "search_provider_used": "wigolo",
            "fallback_triggered": False,
            "fallback_reason": None,
            "raw_hits": [],
            "fetched_refs": [],
            "llm_telemetry": {"llm_provider": "agnes", "llm_model": "agnes-3.0-flash"},
            "timings_ms": {"total_ms": 320},
        }
    )
    expires_at = datetime.now(timezone.utc) + timedelta(days=7)
    upsert_spy = MagicMock(return_value=SEOPlaybookCache(expires_at=expires_at))

    monkeypatch.setattr("app.api.research.get_active_search_config", lambda db: search_cfg)
    monkeypatch.setattr("app.api.research.get_cached_playbook", get_cache_spy)
    monkeypatch.setattr("app.api.research.run_web_research", live_research_spy)
    monkeypatch.setattr("app.api.research.upsert_cached_playbook", upsert_spy)

    # Case A: force_refresh=True bypasses cache read AND refreshes cache entry
    resp_force = execute_web_research(
        WebResearchRequest(
            post_id=post_id,
            target_placements=["linkedin_post"],
            competitor_refs=[],
            force_refresh=True,
        ),
        db=fake_db,  # type: ignore[arg-type]
    )
    assert get_cache_spy.call_count == 0
    assert live_research_spy.call_count == 1
    assert upsert_spy.call_count == 1
    assert resp_force["telemetry"]["cache_hit"] is False
    assert resp_force["telemetry"]["cache_expires_at"] == expires_at.isoformat()

    # Case B: non-empty competitor_refs bypasses cache read AND does NOT overwrite shared cache
    resp_refs = execute_web_research(
        WebResearchRequest(
            post_id=post_id,
            target_placements=["linkedin_post"],
            competitor_refs=["https://example.com/top-post"],
            force_refresh=False,
        ),
        db=fake_db,  # type: ignore[arg-type]
    )
    assert get_cache_spy.call_count == 0
    assert live_research_spy.call_count == 2
    assert upsert_spy.call_count == 1  # unchanged! custom ref run is not cached globally
    assert resp_refs["telemetry"]["cache_hit"] is False
    assert resp_refs["telemetry"]["cache_expires_at"] is None
