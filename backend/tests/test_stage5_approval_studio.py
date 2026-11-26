"""Stage 5 automated pytest suite: 5 fast, CI-safe tests for Approval Studio backend upgrades."""

import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List

import pytest
from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from app.api import uploads as uploads_api
from app.db.models import MediaAsset, Post, PostTarget, StorageSetting
from app.db.session import get_db
from app.graphs import parent as parent_mod
from app.graphs.checkpointer import checkpointer_manager
from app.main import app
from app.services.playbook_cache import build_playbook_cache_key, normalize_niche_bucket
from app.services.storage import get_local_path
from tests.test_master_pipeline import (
    _FakeSession,
    _InMemoryStore,
    _initial_state,
    _install_mock_stage2_stage3,
)


# --------------------------------------------------------------------------- #
# 1. Canonical Niche Buckets Produce Identical 7-Day Playbook Cache Keys
# --------------------------------------------------------------------------- #
def test_canonical_niche_buckets_produce_identical_cache_keys() -> None:
    assert normalize_niche_bucket("AI & Product News (SaaS / Claude ecosystem)") == "ai_tech"
    assert normalize_niche_bucket("Tech / AI Tool Announcement & Commentary") == "ai_tech"
    assert normalize_niche_bucket("AI / SaaS") == "ai_tech"
    assert normalize_niche_bucket("AI / Developer Tools / SaaS") == "ai_tech"
    assert normalize_niche_bucket("Personal Finance & Investing") == "business_finance"
    assert normalize_niche_bucket("Software Engineering & DevOps") == "developer_tools"
    # Ensure short 'ai' keyword does not falsely match inside 'daily' or 'entertainment'
    assert normalize_niche_bucket("Daily Travel Vlog") == "lifestyle"
    assert normalize_niche_bucket("Comedy & Entertainment") == "entertainment"
    assert normalize_niche_bucket("Random Unclassified Topic") == "general"

    k1 = build_playbook_cache_key(
        "short_video", ["youtube_shorts", "instagram_reels"], "AI & Product News (SaaS / Claude ecosystem)"
    )
    k2 = build_playbook_cache_key(
        "short_video", ["instagram_reels", "youtube_shorts"], "Tech / AI Tool Announcement & Commentary"
    )
    k3 = build_playbook_cache_key("short_video", ["youtube_shorts", "instagram_reels"], "AI / SaaS")
    k_fin = build_playbook_cache_key(
        "short_video", ["youtube_shorts", "instagram_reels"], "Personal Finance & Investing"
    )

    assert k1 == k2 == k3
    assert k1.endswith(":ai_tech")
    assert k_fin.endswith(":business_finance")
    assert k1 != k_fin


# --------------------------------------------------------------------------- #
# 2. Local Media Preview Endpoint Serves File with HTTP Range (200 / 206 / 404)
# --------------------------------------------------------------------------- #
def test_media_preview_endpoint_serves_local_file_with_range(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SOCIAL_STUDIO_OFFLINE_TEST", "1")
    asset_id = uuid.uuid4()
    object_key = f"uploads/stage5-preview-{asset_id}.mp4"
    file_path = get_local_path(object_key)
    sample_bytes = b"0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    file_path.write_bytes(sample_bytes)

    asset = MediaAsset(
        id=asset_id,
        object_key=object_key,
        original_filename="preview_clip.mp4",
        mime_type="video/mp4",
        file_size_bytes=len(sample_bytes),
        storage_provider="local",
        upload_status="confirmed",
    )

    class _AssetSession:
        def get(self, model: Any, pk: Any) -> Any:
            uid = pk if isinstance(pk, uuid.UUID) else uuid.UUID(str(pk))
            return asset if model is MediaAsset and uid == asset_id else None

    def _override_db():
        yield _AssetSession()

    app.dependency_overrides[get_db] = _override_db
    try:
        client = TestClient(app)

        # Standard 200 GET
        resp_full = client.get(f"/api/uploads/media/{asset_id}")
        assert resp_full.status_code == 200
        assert resp_full.headers["content-type"].startswith("video/mp4")
        assert resp_full.content == sample_bytes

        # HTTP Range request -> 206 Partial Content (bytes 0-9 = 10 bytes)
        resp_range = client.get(
            f"/api/uploads/media/{asset_id}", headers={"Range": "bytes=0-9"}
        )
        assert resp_range.status_code == 206
        assert resp_range.content == b"0123456789"
        assert "bytes 0-9/" in resp_range.headers.get("content-range", "")

        # Unknown UUID -> 404
        resp_404 = client.get(f"/api/uploads/media/{uuid.uuid4()}")
        assert resp_404.status_code == 404
    finally:
        app.dependency_overrides.pop(get_db, None)
        file_path.unlink(missing_ok=True)


# --------------------------------------------------------------------------- #
# 3. R2 Media Preview Endpoint Returns 307 Redirect to Presigned HTTPS URL
# --------------------------------------------------------------------------- #
def test_media_preview_endpoint_redirects_r2_asset(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SOCIAL_STUDIO_OFFLINE_TEST", "1")
    asset_id = uuid.uuid4()
    asset = MediaAsset(
        id=asset_id,
        object_key=f"uploads/{asset_id}.jpg",
        original_filename="slide1.jpg",
        mime_type="image/jpeg",
        file_size_bytes=5000,
        storage_provider="r2",
        upload_status="confirmed",
    )
    signed_url = "https://r2.example.cloudflarestorage.com/bucket/uploads/slide1.jpg?X-Amz-Signature=abc"

    monkeypatch.setattr(
        uploads_api,
        "get_active_storage_config",
        lambda db: StorageSetting(preferred_provider="r2", auto_fallback_to_local=True),
    )
    monkeypatch.setattr(uploads_api, "get_readable_source", lambda a, cfg: signed_url)

    class _AssetSession:
        def get(self, model: Any, pk: Any) -> Any:
            uid = pk if isinstance(pk, uuid.UUID) else uuid.UUID(str(pk))
            return asset if model is MediaAsset and uid == asset_id else None

    def _override_db():
        yield _AssetSession()

    app.dependency_overrides[get_db] = _override_db
    try:
        client = TestClient(app)
        resp = client.get(f"/api/uploads/media/{asset_id}", follow_redirects=False)
        assert resp.status_code == 307
        assert resp.headers["location"] == signed_url
    finally:
        app.dependency_overrides.pop(get_db, None)


# --------------------------------------------------------------------------- #
# 4. GET /api/pipeline/{post_id}/state Includes Ordered media_assets Preview URLs
# --------------------------------------------------------------------------- #
def test_pipeline_state_includes_ordered_media_assets(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SOCIAL_STUDIO_OFFLINE_TEST", "1")
    store = _InMemoryStore()
    post_id = uuid.uuid4()
    now = datetime.now(timezone.utc)
    post = Post(
        id=post_id,
        title="Carousel Post",
        master_caption="Carousel instructions",
        post_type="image_carousel",
        status="awaiting_approval",
        language="english",
        thread_id=None,
        competitor_refs=[],
        created_at=now,
        updated_at=now,
    )
    slide_b = MediaAsset(
        id=uuid.uuid4(),
        object_key="uploads/slide-b.jpg",
        original_filename="slide_2.jpg",
        mime_type="image/jpeg",
        file_size_bytes=2048,
        storage_provider="local",
        sort_order=2,
        width=1080,
        height=1350,
        upload_status="confirmed",
        post_id=post_id,
        created_at=now,
    )
    slide_a = MediaAsset(
        id=uuid.uuid4(),
        object_key="uploads/slide-a.jpg",
        original_filename="slide_0.jpg",
        mime_type="image/jpeg",
        file_size_bytes=2048,
        storage_provider="local",
        sort_order=0,
        width=1080,
        height=1350,
        upload_status="confirmed",
        post_id=post_id,
        created_at=now,
    )
    slide_c = MediaAsset(
        id=uuid.uuid4(),
        object_key="uploads/slide-c.jpg",
        original_filename="slide_1.jpg",
        mime_type="image/jpeg",
        file_size_bytes=2048,
        storage_provider="r2",
        sort_order=1,
        width=1080,
        height=1350,
        upload_status="confirmed",
        post_id=post_id,
        created_at=now,
    )
    store.posts[post_id] = post
    for a in (slide_b, slide_c, slide_a):
        store.assets[a.id] = a

    def _override_db():
        yield _FakeSession(store)

    app.dependency_overrides[get_db] = _override_db
    try:
        client = TestClient(app)
        resp = client.get(f"/api/pipeline/{post_id}/state")
        assert resp.status_code == 200, resp.text
        data = resp.json()
        media = data["media_assets"]
        assert [m["filename"] for m in media] == ["slide_0.jpg", "slide_1.jpg", "slide_2.jpg"]
        assert [m["sort_order"] for m in media] == [0, 1, 2]
        assert media[0]["preview_url"] == f"/api/uploads/media/{slide_a.id}"
        assert media[1]["preview_url"] == f"/api/uploads/media/{slide_c.id}"
        assert media[2]["preview_url"] == f"/api/uploads/media/{slide_b.id}"
    finally:
        app.dependency_overrides.pop(get_db, None)


# --------------------------------------------------------------------------- #
# 5. finalize_approved_node Persists Split hashtags vs. youtube_tags + chapters
# --------------------------------------------------------------------------- #
def test_finalize_approved_node_persists_split_hashtags_and_youtube_tags(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = _InMemoryStore()
    post, asset = store.seed_video_post()
    _install_mock_stage2_stage3(monkeypatch, store)

    graph = parent_mod.build_parent_graph(checkpointer=InMemorySaver())
    thread_id = f"test-stage5-split-{uuid.uuid4().hex[:6]}"
    config = {"configurable": {"thread_id": thread_id}}

    # Pause at human_approval
    graph.invoke(_initial_state(post, asset, thread_id), config=config)
    assert graph.get_state(config).next == ("human_approval",)

    edited_chapters = [
        {"timestamp": "00:00", "title": "Intro Hook"},
        {"timestamp": "00:25", "title": "1-Click App Demo"},
    ]
    graph.invoke(
        Command(
            resume={
                "action": "approve",
                "edited_targets": {
                    "youtube_shorts": {
                        "title": "Claude Desktop 1-Click Apps",
                        "caption": "Build native desktop apps directly inside Claude Desktop.",
                        "hashtags": ["#Claude", "#AITools"],
                        "youtube_tags": ["claude desktop app", "one click ai app builder"],
                        "pinned_comment": "Which utility would you turn into a desktop app first?",
                        "thumbnail_text": "1-CLICK APPS",
                        "chapters": edited_chapters,
                        "alt_texts": [],
                    }
                },
            }
        ),
        config=config,
    )

    assert post.status == "approved"
    yt_targets = [
        t for t in store.targets if t.post_id == post.id and t.spec_key == "youtube_shorts"
    ]
    assert len(yt_targets) == 1
    row = yt_targets[0]
    assert row.publish_status == "approved"
    assert row.seo_score == 92  # preserved from critic
    assert row.custom_caption == "Build native desktop apps directly inside Claude Desktop."

    meta = row.generated_metadata
    assert meta["title"] == "Claude Desktop 1-Click Apps"
    assert meta["hashtags"] == ["#Claude", "#AITools"]
    assert meta["youtube_tags"] == ["claude desktop app", "one click ai app builder"]
    assert meta["tags"] == ["claude desktop app", "one click ai app builder"]
    assert meta["pinned_comment"] == "Which utility would you turn into a desktop app first?"
    assert meta["thumbnail_text"] == "1-CLICK APPS"
    assert meta["chapters"] == edited_chapters


# --------------------------------------------------------------------------- #
# 6. Local Disk Stats & Cleanup Endpoints Free backend/tmp_uploads/ Cleanly
# --------------------------------------------------------------------------- #
def test_local_uploads_stats_and_cleanup_endpoints(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Any,
) -> None:
    monkeypatch.setenv("SOCIAL_STUDIO_OFFLINE_TEST", "1")
    monkeypatch.setattr(uploads_api, "get_upload_root", lambda: tmp_path)

    sub = tmp_path / "uploads"
    sub.mkdir(parents=True, exist_ok=True)
    f1 = sub / "clip1.mp4"
    f2 = sub / "clip2.jpg"
    f1.write_bytes(b"A" * 1024)
    f2.write_bytes(b"B" * 512)

    client = TestClient(app)

    stats_before = client.get("/api/uploads/local-stats")
    assert stats_before.status_code == 200
    assert stats_before.json() == {"file_count": 2, "total_bytes": 1536}

    cleanup_resp = client.delete("/api/uploads/local-cleanup")
    assert cleanup_resp.status_code == 200
    assert cleanup_resp.json() == {
        "ok": True,
        "deleted_files": 2,
        "freed_bytes": 1536,
    }
    assert not f1.exists()
    assert not f2.exists()

    stats_after = client.get("/api/uploads/local-stats")
    assert stats_after.status_code == 200
    assert stats_after.json() == {"file_count": 0, "total_bytes": 0}
