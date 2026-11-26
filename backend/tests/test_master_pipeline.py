"""Stage 4 automated pytest suite: 6 fast, mocked, CI-safe tests using InMemorySaver."""

import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.types import Command

from app.api import pipeline as pipeline_api
from app.db.models import MediaAsset, Post, PostTarget, SearchSetting, StorageSetting
from app.db.session import get_db
from app.graphs import parent as parent_mod
from app.graphs.checkpointer import checkpointer_manager
from app.main import app


class _InMemoryStore:
    """Shared lightweight in-memory backing store simulating Neon tables for unit tests."""

    def __init__(self) -> None:
        self.posts: Dict[uuid.UUID, Post] = {}
        self.assets: Dict[uuid.UUID, MediaAsset] = {}
        self.targets: List[PostTarget] = []

    def seed_video_post(self) -> tuple[Post, MediaAsset]:
        post_id = uuid.uuid4()
        asset_id = uuid.uuid4()
        now = datetime.now(timezone.utc)
        post = Post(
            id=post_id,
            title="demo.mp4",
            master_caption="Keep the hook energetic.",
            post_type="short_video",
            status="queued",
            language="english",
            competitor_refs=[],
            created_at=now,
            updated_at=now,
        )
        asset = MediaAsset(
            id=asset_id,
            object_key=f"uploads/{asset_id}.mp4",
            original_filename="demo.mp4",
            mime_type="video/mp4",
            file_size_bytes=123456,
            storage_provider="local",
            sort_order=0,
            width=1080,
            height=1920,
            duration_sec=45.0,
            upload_status="confirmed",
            post_id=post_id,
        )
        post.media_assets = [asset]
        post.targets = []
        self.posts[post_id] = post
        self.assets[asset_id] = asset
        return post, asset


class _FakeResult:
    def __init__(self, items: List[Any]) -> None:
        self._items = items

    def scalar_one_or_none(self) -> Any:
        return self._items[0] if self._items else None

    def scalars(self) -> "_FakeResult":
        return self

    def all(self) -> List[Any]:
        return list(self._items)


class _FakeSession:
    """Short-lived SQLAlchemy Session stand-in backed by _InMemoryStore."""

    def __init__(self, store: _InMemoryStore) -> None:
        self._store = store

    def get(self, model: Any, pk: Any) -> Any:
        uid = pk if isinstance(pk, uuid.UUID) else uuid.UUID(str(pk))
        if model is Post:
            post = self._store.posts.get(uid)
            if post is not None:
                post.targets = [t for t in self._store.targets if t.post_id == uid]
                post.media_assets = sorted(
                    [a for a in self._store.assets.values() if a.post_id == uid],
                    key=lambda a: a.sort_order,
                )
            return post
        if model is MediaAsset:
            return self._store.assets.get(uid)
        return None

    def add(self, obj: Any) -> None:
        now = datetime.now(timezone.utc)
        if getattr(obj, "id", None) is None:
            obj.id = uuid.uuid4()
        if isinstance(obj, Post):
            if getattr(obj, "created_at", None) is None:
                obj.created_at = now
            obj.updated_at = now
            self._store.posts[obj.id] = obj
        elif isinstance(obj, MediaAsset):
            self._store.assets[obj.id] = obj
        elif isinstance(obj, PostTarget):
            if obj not in self._store.targets:
                self._store.targets.append(obj)

    def execute(self, stmt: Any) -> _FakeResult:
        sql_str = str(stmt)
        params = stmt.compile().params
        if "post_targets" in sql_str:
            post_id_val = None
            spec_key_val = None
            for k, v in params.items():
                if "post_id" in k:
                    post_id_val = v if isinstance(v, uuid.UUID) else uuid.UUID(str(v))
                elif "spec_key" in k:
                    spec_key_val = v
            matches = [
                t
                for t in self._store.targets
                if (post_id_val is None or t.post_id == post_id_val)
                and (spec_key_val is None or t.spec_key == spec_key_val)
            ]
            return _FakeResult(matches)
        if "FROM posts" in sql_str:
            ordered = sorted(
                self._store.posts.values(),
                key=lambda p: p.updated_at or datetime.min.replace(tzinfo=timezone.utc),
                reverse=True,
            )
            for p in ordered:
                p.targets = [t for t in self._store.targets if t.post_id == p.id]
            return _FakeResult(ordered)
        return _FakeResult([])

    def flush(self) -> None:
        pass

    def commit(self) -> None:
        now = datetime.now(timezone.utc)
        for p in self._store.posts.values():
            p.updated_at = now

    def refresh(self, _obj: Any) -> None:
        pass

    def expire_all(self) -> None:
        pass

    def close(self) -> None:
        pass


def _install_mock_stage2_stage3(
    monkeypatch: pytest.MonkeyPatch,
    store: _InMemoryStore,
    *,
    video_verdict: str = "good",
    strategy_spy: Optional[MagicMock] = None,
    research_spy: Optional[MagicMock] = None,
) -> None:
    """Patch parent graph dependencies so tests execute 100% offline with zero live calls."""
    monkeypatch.setattr(parent_mod, "SessionLocal", lambda: _FakeSession(store))
    monkeypatch.setattr(
        parent_mod,
        "get_active_storage_config",
        lambda db: StorageSetting(preferred_provider="local", auto_fallback_to_local=True),
    )
    monkeypatch.setattr(
        parent_mod,
        "get_readable_source",
        lambda asset, cfg: f"/tmp/{asset.original_filename}",
    )
    monkeypatch.setattr(
        parent_mod,
        "get_active_search_config",
        lambda db: SearchSetting(preferred_provider="wigolo", auto_fallback=True),
    )
    monkeypatch.setattr(parent_mod, "get_cached_playbook", lambda db, key: None)
    monkeypatch.setattr(
        parent_mod,
        "upsert_cached_playbook",
        lambda db, **kw: MagicMock(expires_at=datetime.now(timezone.utc)),
    )

    if video_verdict == "good":
        monkeypatch.setattr(
            parent_mod,
            "run_video_ingestion",
            lambda **kw: {
                "verdict": "good",
                "verdict_reason": "Clear transcript.",
                "user_action_required": None,
                "content_brief": {
                    "core_thesis": "Claude Desktop now builds and installs native mini-apps in one click.",
                    "niche_category": "AI & Developer Tools",
                    "target_audience": "AI Builders",
                    "tone": "Direct and energetic",
                    "detected_hooks": ["1-click native desktop apps inside Claude."],
                    "key_points": ["Native Mac & Windows install", "Zero code signing"],
                    "chapters": [],
                    "transcript_text": "Anthropic just launched Install as app in Claude Desktop.",
                    "candidate_keywords": ["Claude Desktop", "Install as app"],
                },
                "asr_model_used": "whisper-large-v3-turbo",
                "retry_count": 0,
                "audio_size_bytes": 42000,
                "chunk_count": 1,
                "llm_telemetry": {"llm_provider": "agnes", "llm_model": "agnes-3.0-flash"},
                "timings_ms": {"total_ms": 120},
            },
        )
    else:
        monkeypatch.setattr(
            parent_mod,
            "run_video_ingestion",
            lambda **kw: {
                "verdict": video_verdict,
                "verdict_reason": "Silent music-only video.",
                "user_action_required": "Add a 1-line description of what happens.",
                "content_brief": None,
                "asr_model_used": "whisper-large-v3-turbo",
                "retry_count": 0,
                "audio_size_bytes": 12000,
                "chunk_count": 1,
                "llm_telemetry": {"llm_provider": "none", "llm_model": "deterministic_precheck"},
                "timings_ms": {"total_ms": 40},
            },
        )

    def _default_research(**kw: Any) -> Dict[str, Any]:
        return {
            "research_context": {
                "playbook_mode": "seo_packaging",
                "title_formulas": ["[Tool] Now Builds [Outcome] in 1 Click"],
                "description_structure": ["Lead with 1-sentence value prop before fold."],
                "hashtag_and_tag_strategy": ["2-3 focused hashtags max."],
                "hook_and_cta_patterns": ["Pin a binary question in comments."],
                "things_to_avoid": ["Avoid >5 hashtags or fake tutorial tags."],
                "competitor_structural_takeaways": [],
                "sources": [
                    {
                        "title": "Shorts Packaging 2026",
                        "url": "https://example.com/shorts-seo",
                        "snippet": "Keep titles under 55 chars.",
                        "provider": "wigolo",
                    }
                ],
            },
            "planned_queries": ["YouTube Shorts title description hashtags SEO 2026"],
            "planned_queries_obj": {
                "platform_seo_query": "YouTube Shorts title description hashtags SEO 2026",
                "packaging_templates_query": "AI tools high CTR Shorts title formulas",
                "instruction_approach_query": None,
                "rationale": "Packaging playbook.",
            },
            "search_provider_used": "wigolo",
            "fallback_triggered": False,
            "fallback_reason": None,
            "raw_hits": [],
            "fetched_refs": [],
            "llm_telemetry": {"llm_provider": "agnes", "llm_model": "agnes-3.0-flash"},
            "timings_ms": {"total_ms": 90},
        }

    if research_spy is not None:
        research_spy.side_effect = _default_research
        monkeypatch.setattr(parent_mod, "run_web_research", research_spy)
    else:
        monkeypatch.setattr(parent_mod, "run_web_research", _default_research)

    def _default_strategy(**kw: Any) -> Dict[str, Any]:
        instructions = str(kw.get("user_instructions") or "")
        is_revised = "Shorter hook" in instructions
        title = (
            "1-Click Claude Desktop Apps!"
            if is_revised
            else "Claude Desktop Builds Native Apps in 1 Click"
        )
        return {
            "draft_metadata": {
                "title": title,
                "description": "One-click native apps directly inside Claude Desktop.",
                "tags": ["Claude Desktop", "AI app builder"],
                "hashtags": ["#ClaudeAI", "#Shorts"],
                "pinned_comment": "What app would you build first?",
                "hook_rationale": "Front-loads value prop.",
            },
            "editor_fields": {
                "title": title,
                "caption": "One-click native apps directly inside Claude Desktop.",
                "hashtags": "#ClaudeAI #Shorts",
            },
            "seo_score": 92,
            "passed": True,
            "revision_count": 0,
            "deterministic_violations": [],
            "critic_strengths": ["Punchy title"],
            "critic_feedback": [],
            "llm_telemetry": {"llm_provider": "agnes", "llm_model": "agnes-3.0-flash"},
            "timings_ms": {"total_ms": 80},
        }

    if strategy_spy is not None:
        strategy_spy.side_effect = _default_strategy
        monkeypatch.setattr(parent_mod, "run_seo_strategy", strategy_spy)
    else:
        monkeypatch.setattr(parent_mod, "run_seo_strategy", _default_strategy)


def _initial_state(post: Post, asset: MediaAsset, thread_id: str) -> Dict[str, Any]:
    return {
        "post_id": str(post.id),
        "thread_id": thread_id,
        "asset_ids": [str(asset.id)],
        "post_type": "short_video",
        "target_placements": ["youtube_shorts"],
        "language": "english",
        "user_instructions": "Keep it energetic.",
        "competitor_refs": [],
        "force_refresh_playbook": False,
        "skip_ingestion": False,
        "pipeline_halted": False,
        "regeneration_count": 0,
        "regeneration_feedback": None,
        "approval_decision": None,
        "final_status": "queued",
    }


# --------------------------------------------------------------------------- #
# 1. Parent Graph Pauses at human_approval interrupt() with Generated Targets
# --------------------------------------------------------------------------- #
def test_parent_graph_pauses_at_human_approval_interrupt(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = _InMemoryStore()
    post, asset = store.seed_video_post()
    _install_mock_stage2_stage3(monkeypatch, store)

    graph = parent_mod.build_parent_graph(checkpointer=InMemorySaver())
    thread_id = f"test-pause-{uuid.uuid4().hex[:6]}"
    config = {"configurable": {"thread_id": thread_id}}

    graph.invoke(_initial_state(post, asset, thread_id), config=config)

    snapshot = graph.get_state(config)
    assert snapshot.next == ("human_approval",)
    assert len(snapshot.tasks) == 1
    assert len(snapshot.tasks[0].interrupts) == 1

    payload = snapshot.tasks[0].interrupts[0].value
    assert payload["post_id"] == str(post.id)
    assert "youtube_shorts" in payload["targets"]
    assert payload["targets"]["youtube_shorts"]["seo_score"] == 92
    assert post.status == "awaiting_approval"


# --------------------------------------------------------------------------- #
# 2. Resume with action="approve" Persists User Edits to PostTarget & Post
# --------------------------------------------------------------------------- #
def test_parent_graph_resume_approve_persists_user_edits(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = _InMemoryStore()
    post, asset = store.seed_video_post()
    _install_mock_stage2_stage3(monkeypatch, store)

    graph = parent_mod.build_parent_graph(checkpointer=InMemorySaver())
    thread_id = f"test-approve-{uuid.uuid4().hex[:6]}"
    config = {"configurable": {"thread_id": thread_id}}

    graph.invoke(_initial_state(post, asset, thread_id), config=config)
    assert graph.get_state(config).next == ("human_approval",)

    # Resume with edited copy from the creator
    graph.invoke(
        Command(
            resume={
                "action": "approve",
                "edited_targets": {
                    "youtube_shorts": {
                        "title": "Human-Edited Viral Title",
                        "caption": "Human-edited Shorts description without AI filler.",
                        "hashtags": "#ClaudeAI #Anthropic",
                    }
                },
            }
        ),
        config=config,
    )

    after = graph.get_state(config)
    assert after.next == ()
    assert after.values["final_status"] == "approved"
    assert post.status == "approved"

    yt_targets = [t for t in store.targets if t.post_id == post.id and t.spec_key == "youtube_shorts"]
    assert len(yt_targets) == 1
    assert yt_targets[0].publish_status == "approved"
    assert yt_targets[0].custom_caption == "Human-edited Shorts description without AI filler."
    assert yt_targets[0].generated_metadata["title"] == "Human-Edited Viral Title"
    assert yt_targets[0].generated_metadata["hashtags"] == ["#ClaudeAI", "#Anthropic"]


# --------------------------------------------------------------------------- #
# 3. Resume with action="regenerate" Loops Back to strategy_node & Re-Pauses
# --------------------------------------------------------------------------- #
def test_parent_graph_resume_regenerate_loops_back_and_repauses(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = _InMemoryStore()
    post, asset = store.seed_video_post()
    strategy_spy = MagicMock()
    _install_mock_stage2_stage3(monkeypatch, store, strategy_spy=strategy_spy)

    graph = parent_mod.build_parent_graph(checkpointer=InMemorySaver())
    thread_id = f"test-regen-{uuid.uuid4().hex[:6]}"
    config = {"configurable": {"thread_id": thread_id}}

    graph.invoke(_initial_state(post, asset, thread_id), config=config)
    assert strategy_spy.call_count == 1
    assert graph.get_state(config).next == ("human_approval",)

    # Request revision with creator feedback
    graph.invoke(
        Command(resume={"action": "regenerate", "feedback": "Shorter hook"}),
        config=config,
    )

    after = graph.get_state(config)
    assert strategy_spy.call_count == 2
    second_call_kwargs = strategy_spy.call_args_list[1].kwargs
    assert "Shorter hook" in (second_call_kwargs.get("user_instructions") or "")
    assert after.next == ("human_approval",)
    assert after.values["regeneration_count"] == 1
    payload = after.tasks[0].interrupts[0].value
    assert payload["regeneration_count"] == 1
    assert payload["targets"]["youtube_shorts"]["editor_fields"]["title"] == "1-Click Claude Desktop Apps!"


# --------------------------------------------------------------------------- #
# 4. Halts Cleanly on no_speech (0 Research & 0 Strategy Calls)
# --------------------------------------------------------------------------- #
def test_parent_graph_halts_cleanly_on_no_speech(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = _InMemoryStore()
    post, asset = store.seed_video_post()
    research_spy = MagicMock()
    strategy_spy = MagicMock()
    _install_mock_stage2_stage3(
        monkeypatch,
        store,
        video_verdict="no_speech",
        research_spy=research_spy,
        strategy_spy=strategy_spy,
    )

    graph = parent_mod.build_parent_graph(checkpointer=InMemorySaver())
    thread_id = f"test-nospeech-{uuid.uuid4().hex[:6]}"
    config = {"configurable": {"thread_id": thread_id}}

    final_state = graph.invoke(_initial_state(post, asset, thread_id), config=config)

    snapshot = graph.get_state(config)
    assert snapshot.next == ()
    assert final_state["pipeline_halted"] is True
    assert final_state["final_status"] == "needs_user_note"
    assert post.status == "needs_user_note"
    assert research_spy.call_count == 0
    assert strategy_spy.call_count == 0


# --------------------------------------------------------------------------- #
# 5. LANGGRAPH_STRICT_MSGPACK=true Checkpoint Round-Trip (incl. child web_research_graph)
# --------------------------------------------------------------------------- #
def test_strict_msgpack_checkpoint_roundtrip(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.graphs.research import web_research as wr_mod
    from app.graphs.state import PlannedQueries, ResearchContext, ResearchSource

    monkeypatch.setenv("LANGGRAPH_STRICT_MSGPACK", "true")
    store = _InMemoryStore()
    post, asset = store.seed_video_post()
    _install_mock_stage2_stage3(monkeypatch, store)

    # Exercise the REAL child web_research_graph (inheriting parent's strict checkpointer)
    # with a real SQLAlchemy SearchSetting ORM object to verify zero msgpack errors.
    monkeypatch.setattr(parent_mod, "run_web_research", wr_mod.run_web_research)
    monkeypatch.setattr(
        wr_mod,
        "invoke_structured_with_telemetry",
        lambda schema, msgs: (
            (
                PlannedQueries(
                    platform_seo_query="YouTube Shorts title description hashtags SEO 2026",
                    packaging_templates_query="AI tools high CTR Shorts title formulas",
                    instruction_approach_query=None,
                    rationale="Packaging playbook.",
                ),
                {"llm_provider": "agnes", "llm_model": "agnes-3.0-flash", "latency_ms": 10},
            )
            if schema is PlannedQueries
            else (
                ResearchContext(
                    playbook_mode="seo_packaging",
                    title_formulas=["[Tool] Now Builds [Outcome]"],
                    description_structure=["Lead with value prop."],
                    hashtag_and_tag_strategy=["2-3 focused hashtags."],
                    hook_and_cta_patterns=["Pin a question."],
                    things_to_avoid=["Avoid hashtag stuffing."],
                    competitor_structural_takeaways=[],
                    sources=[
                        ResearchSource(
                            title="Shorts Guide",
                            url="https://example.com/shorts",
                            snippet="Keep titles punchy.",
                            provider="wigolo",
                        )
                    ],
                ),
                {"llm_provider": "agnes", "llm_model": "agnes-3.0-flash", "latency_ms": 15},
            )
        ),
    )
    monkeypatch.setattr(
        wr_mod,
        "execute_research_calls",
        lambda cfg, queries, refs: {
            "provider_used": "wigolo",
            "fallback_triggered": False,
            "fallback_reason": None,
            "hits": [
                {
                    "title": "Shorts Guide",
                    "url": "https://example.com/shorts",
                    "snippet": "Keep titles punchy.",
                    "score": 0.9,
                    "query": queries[0],
                    "provider": "wigolo",
                }
            ],
            "fetched_refs": [],
        },
    )

    strict_saver = InMemorySaver(serde=JsonPlusSerializer())
    graph = parent_mod.build_parent_graph(checkpointer=strict_saver)
    thread_id = f"test-strict-{uuid.uuid4().hex[:6]}"
    config = {"configurable": {"thread_id": thread_id}}

    # Pause & serialize checkpoint (including child subgraph!) under strict msgpack allowlist
    graph.invoke(_initial_state(post, asset, thread_id), config=config)

    # Read state back cleanly (must not raise InvalidModuleError / msgpack TypeError)
    paused_snapshot = graph.get_state(config)
    assert paused_snapshot.next == ("human_approval",)
    assert paused_snapshot.values["post_id"] == str(post.id)

    # Resume to END cleanly
    graph.invoke(Command(resume={"action": "approve", "edited_targets": {}}), config=config)
    done_snapshot = graph.get_state(config)
    assert done_snapshot.next == ()
    assert done_snapshot.values["final_status"] == "approved"


# --------------------------------------------------------------------------- #
# 6. FastAPI Endpoints: /start -> /stream (SSE) -> /state -> /resume
# --------------------------------------------------------------------------- #
def test_pipeline_sse_stream_and_state_recovery_endpoints(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SOCIAL_STUDIO_OFFLINE_TEST", "1")
    store = _InMemoryStore()
    _post, asset = store.seed_video_post()
    _install_mock_stage2_stage3(monkeypatch, store)

    # Inject clean InMemorySaver & override FastAPI get_db dependency
    checkpointer_manager.use_in_memory_checkpointer(InMemorySaver())
    pipeline_api._PENDING_RUNS.clear()

    def _override_get_db():
        yield _FakeSession(store)

    app.dependency_overrides[get_db] = _override_get_db
    try:
        client = TestClient(app)

        # 1. Start pipeline
        start_resp = client.post(
            "/api/pipeline/start",
            json={
                "asset_ids": [str(asset.id)],
                "post_type": "short_video",
                "target_placements": ["youtube_shorts"],
                "language": "english",
                "user_instructions": "Keep it punchy.",
            },
        )
        assert start_resp.status_code == 200, start_resp.text
        start_data = start_resp.json()
        new_post_id = start_data["post_id"]
        assert start_data["status"] == "queued"
        assert start_data["thread_id"].startswith("post-")

        # 2. Stream SSE events until interrupt() pause
        with client.stream("GET", f"/api/pipeline/{new_post_id}/stream") as stream_resp:
            assert stream_resp.status_code == 200
            assert "text/event-stream" in stream_resp.headers["content-type"]
            body_text = "".join(stream_resp.iter_text())

        assert "event: progress" in body_text
        assert "event: node_update" in body_text
        assert "event: interrupt" in body_text

        # 3. Recover durable state via GET /api/pipeline/{post_id}/state
        state_resp = client.get(f"/api/pipeline/{new_post_id}/state")
        assert state_resp.status_code == 200, state_resp.text
        state_data = state_resp.json()
        assert state_data["is_interrupted"] is True
        assert state_data["status"] == "awaiting_approval"
        assert "human_approval" in state_data["next_nodes"]
        assert state_data["interrupt_payload"] is not None
        assert "youtube_shorts" in state_data["targets"]

        # 4. Recent jobs list includes this post
        jobs_resp = client.get("/api/pipeline/posts")
        assert jobs_resp.status_code == 200
        job_ids = [p["id"] for p in jobs_resp.json()["posts"]]
        assert new_post_id in job_ids

        # 5. Resume via POST /api/pipeline/{post_id}/resume (approve with edits)
        resume_resp = client.post(
            f"/api/pipeline/{new_post_id}/resume",
            json={
                "action": "approve",
                "edited_targets": {
                    "youtube_shorts": {
                        "title": "Approved Final Shorts Title",
                        "caption": "Approved final Shorts description.",
                        "hashtags": "#ClaudeAI #Shorts",
                    }
                },
            },
        )
        assert resume_resp.status_code == 200, resume_resp.text
        resume_data = resume_resp.json()
        assert resume_data["status"] == "approved"
        assert resume_data["is_interrupted"] is False
        assert (
            resume_data["targets"]["youtube_shorts"]["editor_fields"]["title"]
            == "Approved Final Shorts Title"
        )
    finally:
        app.dependency_overrides.pop(get_db, None)
        checkpointer_manager.close()
