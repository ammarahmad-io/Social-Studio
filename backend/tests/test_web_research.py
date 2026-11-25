"""Stage 3 (Workflow 3A) automated pytest suite: 6 fast, mocked/CI-safe tests."""

from types import SimpleNamespace
from typing import Any, Dict, List
from unittest.mock import MagicMock

import httpx
import pytest

from app.api.search import (
    SearchSettingsUpdate,
    read_search_settings,
    update_search_settings,
)
from app.db.models import SearchSetting
from app.graphs.research.web_research import run_web_research
from app.graphs.state import PlannedQueries, ResearchContext, ResearchSource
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
        "candidate_keywords": ["claude desktop", "ai app builder"],
        "key_points": ["Install web apps directly from Claude desktop"],
    }

    # --- Case A: Active Wigolo Search ---
    llm_calls: List[str] = []

    def _mock_llm(schema: Any, messages: List[Any]) -> Any:
        llm_calls.append(schema.__name__)
        if schema is PlannedQueries:
            return PlannedQueries(
                topic_query="Anthropic Claude desktop install app beta",
                platform_angle_query="YouTube Shorts AI tool demo hooks",
                instruction_query=None,
                rationale="Verify official naming and top Shorts hooks.",
            ), {
                "llm_provider": "agnes",
                "llm_model": "agnes-3.0-flash",
                "fallback_triggered": False,
                "fallback_reason": None,
                "latency_ms": 95,
            }
        return ResearchContext(
            fresh_facts=["Anthropic introduced Claude Desktop 'Install as app' beta in 2026."],
            winning_angles_and_hooks=["Show the 1-click install live in the first 3 seconds."],
            trending_keywords=["#Claude Desktop App", "AI app builder", "one click install"],
            platform_best_practices=["Keep YouTube Shorts title punchy under 60 chars."],
            competitor_takeaways=["Competitor opened directly with the installed app running."],
            sources=[
                ResearchSource(
                    title="Anthropic Release Notes",
                    url="https://docs.anthropic.com/release",
                    snippet="One-click app installs now in beta.",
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
                    "title": "Anthropic Release Notes",
                    "url": "https://docs.anthropic.com/release",
                    "snippet": "One-click app installs now in beta.",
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
    )

    assert llm_calls == ["PlannedQueries", "ResearchContext"]
    assert res_active["search_provider_used"] == "wigolo"
    assert len(res_active["planned_queries"]) == 2
    ctx = res_active["research_context"]
    assert len(ctx["fresh_facts"]) == 1
    # Ensure '#' was stripped from trending_keywords
    assert "Claude Desktop App" in ctx["trending_keywords"]
    assert all(not kw.startswith("#") for kw in ctx["trending_keywords"])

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
    assert res_off["research_context"]["fresh_facts"] == []
