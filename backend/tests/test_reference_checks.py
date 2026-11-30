"""Per-link status for competitor reference URLs (read / failed / skipped)."""

from typing import Any, Dict, List

from app.graphs.research import web_research as wr
from app.graphs.research.web_research import build_reference_checks


def _ok(url: str, title: str = "Top post", text: str = "Some page text") -> Dict[str, Any]:
    return {"url": url, "title": title, "content_excerpt": text, "ok": True, "error": None}


def _bad(url: str, error: str = "403 Forbidden") -> Dict[str, Any]:
    return {"url": url, "title": url, "content_excerpt": "", "ok": False, "error": error}


def test_marks_each_link_read_or_failed():
    refs = ["https://a.com/1", "https://b.com/2"]
    fetched = [_ok("https://a.com/1", title="A post"), _bad("https://b.com/2")]

    checks = build_reference_checks(refs, fetched, "tavily", max_refs=3)

    assert [c["status"] for c in checks] == ["read", "failed"]
    assert checks[0]["title"] == "A post"
    assert checks[0]["url"] == "https://a.com/1"
    assert "403" in checks[1]["reason"]


def test_links_over_the_limit_are_skipped():
    refs = [f"https://x.com/{i}" for i in range(5)]
    fetched = [_ok(u) for u in refs[:3]]

    checks = build_reference_checks(refs, fetched, "wigolo", max_refs=3)

    assert [c["status"] for c in checks] == ["read", "read", "read", "skipped", "skipped"]
    assert "first 3" in checks[3]["reason"]


def test_search_off_skips_every_link():
    checks = build_reference_checks(["https://a.com"], [], "off", max_refs=3)

    assert checks[0]["status"] == "skipped"
    assert "Web Search is off" in checks[0]["reason"]


def test_provider_unavailable_marks_links_failed():
    checks = build_reference_checks(["https://a.com"], [], "none", max_refs=3)

    assert checks[0]["status"] == "failed"
    assert "search" in checks[0]["reason"].lower()


def test_ok_but_empty_page_counts_as_failed():
    checks = build_reference_checks(
        ["https://ig.com/p/1"], [_ok("https://ig.com/p/1", text="")], "tavily", max_refs=3
    )

    assert checks[0]["status"] == "failed"
    assert "no readable text" in checks[0]["reason"].lower()


def test_matches_urls_that_differ_only_by_trailing_slash_or_host_case():
    checks = build_reference_checks(
        ["https://WWW.Example.com/video/"], [_ok("https://www.example.com/video")], "tavily", max_refs=3
    )

    assert checks[0]["status"] == "read"
    # The creator's original link is what we report back.
    assert checks[0]["url"] == "https://WWW.Example.com/video/"


def test_link_missing_from_provider_response_is_failed():
    checks = build_reference_checks(["https://a.com"], [], "tavily", max_refs=3)

    assert checks[0]["status"] == "failed"


def test_run_web_research_attaches_reference_checks(monkeypatch):
    class _FakeGraph:
        def invoke(self, state: Dict[str, Any]) -> Dict[str, Any]:
            return {
                **state,
                "research_context": {"title_formulas": ["x"], "competitor_structural_takeaways": []},
                "fetched_refs": [_bad("https://a.com", error="timeout")],
                "search_provider_used": "wigolo",
                "timings_ms": {},
            }

    monkeypatch.setattr(wr, "web_research_graph", _FakeGraph())

    out = wr.run_web_research(
        post_id="p1",
        content_brief={},
        search_cfg={"preferred_provider": "wigolo"},
        competitor_refs=["https://a.com"],
    )

    checks: List[Dict[str, Any]] = out["research_context"]["reference_checks"]
    assert checks == [
        {"url": "https://a.com", "status": "failed", "title": None, "reason": "Couldn't open the page (timeout)"}
    ]


def test_run_web_research_without_refs_adds_no_checks(monkeypatch):
    class _FakeGraph:
        def invoke(self, state: Dict[str, Any]) -> Dict[str, Any]:
            return {**state, "research_context": {"title_formulas": []}, "search_provider_used": "wigolo"}

    monkeypatch.setattr(wr, "web_research_graph", _FakeGraph())

    out = wr.run_web_research(post_id="p1", content_brief={}, search_cfg={"preferred_provider": "wigolo"})

    assert "reference_checks" not in out["research_context"]
