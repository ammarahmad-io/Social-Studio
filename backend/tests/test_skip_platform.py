"""Approving while skipping a platform (e.g. one the media doesn't fit)."""

import uuid

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from app.graphs import parent as parent_mod
from tests.test_master_pipeline import (
    _InMemoryStore,
    _initial_state,
    _install_mock_stage2_stage3,
)


def _paused_graph(monkeypatch: pytest.MonkeyPatch):
    store = _InMemoryStore()
    post, asset = store.seed_video_post()
    _install_mock_stage2_stage3(monkeypatch, store)
    graph = parent_mod.build_parent_graph(checkpointer=InMemorySaver())
    config = {"configurable": {"thread_id": f"skip-{uuid.uuid4().hex[:6]}"}}
    state = _initial_state(post, asset, config["configurable"]["thread_id"])
    state["target_placements"] = ["youtube_shorts", "instagram_reels"]
    graph.invoke(state, config=config)
    assert graph.get_state(config).next == ("human_approval",)
    return store, post, graph, config


def test_skipped_platform_is_marked_and_left_out(monkeypatch: pytest.MonkeyPatch) -> None:
    store, post, graph, config = _paused_graph(monkeypatch)

    graph.invoke(
        Command(resume={"action": "approve", "edited_targets": {}, "skipped_targets": ["instagram_reels"]}),
        config=config,
    )

    rows = {t.spec_key: t for t in store.targets if t.post_id == post.id}
    assert post.status == "approved"
    assert rows["youtube_shorts"].publish_status == "approved"
    assert rows["instagram_reels"].publish_status == "skipped"
    assert list(graph.get_state(config).values["generated_targets"].keys()) == ["youtube_shorts"]


def test_approving_without_skips_still_approves_everything(monkeypatch: pytest.MonkeyPatch) -> None:
    store, post, graph, config = _paused_graph(monkeypatch)

    graph.invoke(Command(resume={"action": "approve", "edited_targets": {}}), config=config)

    statuses = sorted(t.publish_status for t in store.targets if t.post_id == post.id)
    assert statuses == ["approved", "approved"]


def test_skipping_every_platform_is_ignored(monkeypatch: pytest.MonkeyPatch) -> None:
    """Never end up with an 'approved' post that has nothing to publish."""
    store, post, graph, config = _paused_graph(monkeypatch)

    graph.invoke(
        Command(
            resume={
                "action": "approve",
                "edited_targets": {},
                "skipped_targets": ["youtube_shorts", "instagram_reels"],
            }
        ),
        config=config,
    )

    statuses = sorted(t.publish_status for t in store.targets if t.post_id == post.id)
    assert statuses == ["approved", "approved"]
