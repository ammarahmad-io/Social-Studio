"""Saved competitor channels flow into the research playbook and the writer's prompt."""

import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List
from unittest.mock import MagicMock

import pytest
from langgraph.checkpoint.memory import InMemorySaver

from app.graphs import parent as parent_mod
from app.graphs.strategy import _extract_packaging_playbook
from tests.test_master_pipeline import _InMemoryStore, _initial_state, _install_mock_stage2_stage3

CHANNEL_INSIGHT = {
    "channel_id": "UCabc",
    "title": "Tech Creator",
    "handle": "@techcreator",
    "median_views": 100_000,
    "insights": {
        "summary": "Winners lead with a personal challenge.",
        "title_patterns": ["I Tried [Thing] For [N] Days"],
        "hook_and_description_patterns": [],
        "tag_and_hashtag_patterns": [],
        "format_notes": [],
    },
    "examples": [{"title": "I Tried The $20 Phone", "views": 2_000_000, "outlier_score": 12.0, "video_id": "v1"}],
}


def _run_until_approval(monkeypatch: pytest.MonkeyPatch, channel_ids: Any = None) -> Dict[str, Any]:
    store = _InMemoryStore()
    post, asset = store.seed_video_post()
    _install_mock_stage2_stage3(monkeypatch, store)
    cache_writes: List[Dict[str, Any]] = []
    monkeypatch.setattr(
        parent_mod,
        "upsert_cached_playbook",
        lambda db, **kw: cache_writes.append(kw["playbook_data"]) or MagicMock(expires_at=datetime.now(timezone.utc)),
    )
    seen: Dict[str, Any] = {}

    def _load(db: Any, ids: Any) -> List[str]:
        seen["ids"] = ids
        return ["channel-row"]

    def _build(channels: Any, keywords: List[str], api_key: Any) -> Dict[str, Any]:
        seen["keywords"] = keywords
        return {"channels": [CHANNEL_INSIGHT], "cached": 1, "refreshed": 0}

    monkeypatch.setattr(parent_mod, "load_run_channels", _load)
    monkeypatch.setattr(parent_mod, "build_run_insights", _build)

    graph = parent_mod.build_parent_graph(checkpointer=InMemorySaver())
    config = {"configurable": {"thread_id": f"cc-{uuid.uuid4().hex[:6]}"}}
    state = _initial_state(post, asset, config["configurable"]["thread_id"])
    state["competitor_channel_ids"] = channel_ids
    graph.invoke(state, config=config)
    return {"values": graph.get_state(config).values, "cache_writes": cache_writes, "seen": seen, "post": post}


def test_channel_insights_reach_the_research_context(monkeypatch: pytest.MonkeyPatch) -> None:
    out = _run_until_approval(monkeypatch)

    rc = out["values"]["research_context"]
    assert rc["competitor_channels"] == [CHANNEL_INSIGHT]
    assert out["post"].research_context["competitor_channels"] == [CHANNEL_INSIGHT]
    assert out["seen"]["ids"] is None  # no composer choice → all enabled channels


def test_channel_insights_never_enter_the_shared_playbook_cache(monkeypatch: pytest.MonkeyPatch) -> None:
    out = _run_until_approval(monkeypatch)

    assert out["cache_writes"], "the general playbook should still be cached"
    assert all("competitor_channels" not in w for w in out["cache_writes"])


def test_composer_choice_is_passed_through(monkeypatch: pytest.MonkeyPatch) -> None:
    out = _run_until_approval(monkeypatch, channel_ids=["id-1"])

    assert out["seen"]["ids"] == ["id-1"]


def test_a_broken_competitor_step_never_breaks_the_pipeline(monkeypatch: pytest.MonkeyPatch) -> None:
    store = _InMemoryStore()
    post, asset = store.seed_video_post()
    _install_mock_stage2_stage3(monkeypatch, store)
    monkeypatch.setattr(parent_mod, "load_run_channels", lambda db, ids: (_ for _ in ()).throw(RuntimeError("db down")))
    graph = parent_mod.build_parent_graph(checkpointer=InMemorySaver())
    config = {"configurable": {"thread_id": f"cc-{uuid.uuid4().hex[:6]}"}}

    graph.invoke(_initial_state(post, asset, config["configurable"]["thread_id"]), config=config)

    assert graph.get_state(config).next == ("human_approval",)


def test_writer_playbook_includes_attributed_channel_patterns() -> None:
    playbook = _extract_packaging_playbook({"title_formulas": ["x"], "competitor_channels": [CHANNEL_INSIGHT]})

    lines = playbook["competitor_channel_patterns"]
    assert "[@techcreator] I Tried [Thing] For [N] Days" in lines
    assert any("I Tried The $20 Phone" in line for line in lines)
