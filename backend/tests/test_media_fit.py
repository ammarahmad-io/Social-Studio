"""Platforms the uploaded media can't be posted to are left out of the run."""

import uuid

import pytest
from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import InMemorySaver

from app.api import pipeline as pipeline_api
from app.db.session import get_db
from app.graphs.checkpointer import checkpointer_manager
from app.main import app
from app.db.models import MediaAsset
from app.services.preflight import split_placements_by_media_fit
from tests.test_master_pipeline import _FakeSession, _InMemoryStore


def _video(mime: str = "video/webm", width: int = 1080, height: int = 1920, duration: float = 47.0) -> MediaAsset:
    return MediaAsset(
        id=uuid.uuid4(),
        object_key=f"uploads/{uuid.uuid4().hex}.bin",
        original_filename="clip.webm",
        mime_type=mime,
        file_size_bytes=20 * 1024 * 1024,
        storage_provider="local",
        width=width,
        height=height,
        duration_sec=duration,
        fps=30.0,
        upload_status="confirmed",
        preflight_report=None,
    )


def test_webm_video_skips_instagram_but_keeps_youtube_and_tiktok():
    fit, skipped = split_placements_by_media_fit(
        [_video("video/webm")], ["youtube_shorts", "tiktok_video", "instagram_reels"]
    )

    assert fit == ["youtube_shorts", "tiktok_video"]
    assert [s["spec_key"] for s in skipped] == ["instagram_reels"]
    assert skipped[0]["label"] == "Instagram Reels"
    assert any("video/webm" in issue for issue in skipped[0]["issues"])


def test_mp4_video_fits_everything():
    fit, skipped = split_placements_by_media_fit(
        [_video("video/mp4")], ["youtube_shorts", "tiktok_video", "instagram_reels"]
    )

    assert fit == ["youtube_shorts", "tiktok_video", "instagram_reels"]
    assert skipped == []


def test_too_long_video_skips_reels():
    fit, skipped = split_placements_by_media_fit([_video("video/mp4", duration=150.0)], ["instagram_reels", "youtube_shorts"])

    assert fit == ["youtube_shorts"]
    assert "exceeds maximum" in skipped[0]["issues"][0]


def test_uses_stored_preflight_metadata_when_available():
    asset = _video("video/mp4")
    asset.preflight_report = {"metadata": {"media_type": "video", "mime_type": "video/webm", "width": 1080,
                                           "height": 1920, "duration_sec": 47.0, "file_size_bytes": 1000, "fps": 30}}

    fit, skipped = split_placements_by_media_fit([asset], ["instagram_reels", "youtube_shorts"])

    assert fit == ["youtube_shorts"]
    assert skipped[0]["spec_key"] == "instagram_reels"


def test_too_many_files_for_a_single_media_placement():
    fit, skipped = split_placements_by_media_fit([_video("video/mp4"), _video("video/mp4")], ["instagram_reels"])

    assert fit == []
    assert "at most 1" in skipped[0]["issues"][0]


# --- POST /api/pipeline/start ------------------------------------------------- #


@pytest.fixture()
def webm_client(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("SOCIAL_STUDIO_OFFLINE_TEST", "1")
    store = _InMemoryStore()
    _post, asset = store.seed_video_post()
    asset.mime_type = "video/webm"
    asset.preflight_report = None
    checkpointer_manager.use_in_memory_checkpointer(InMemorySaver())
    pipeline_api._PENDING_RUNS.clear()

    def _override_get_db():
        yield _FakeSession(store)

    app.dependency_overrides[get_db] = _override_get_db
    try:
        yield TestClient(app), store, asset
    finally:
        app.dependency_overrides.pop(get_db, None)


def test_start_leaves_out_platforms_the_media_does_not_fit(webm_client):
    client, store, asset = webm_client

    resp = client.post(
        "/api/pipeline/start",
        json={
            "asset_ids": [str(asset.id)],
            "post_type": "short_video",
            "target_placements": ["youtube_shorts", "instagram_reels"],
            "language": "english",
        },
    )

    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["target_placements"] == ["youtube_shorts"]
    assert [s["spec_key"] for s in data["skipped_placements"]] == ["instagram_reels"]
    queued = pipeline_api._PENDING_RUNS[data["post_id"]]
    assert queued["target_placements"] == ["youtube_shorts"]
    assert {t.spec_key for t in store.targets} == {"youtube_shorts"}


def test_start_refuses_when_media_fits_no_selected_platform(webm_client):
    client, _store, asset = webm_client

    resp = client.post(
        "/api/pipeline/start",
        json={
            "asset_ids": [str(asset.id)],
            "post_type": "short_video",
            "target_placements": ["instagram_reels"],
            "language": "english",
        },
    )

    assert resp.status_code == 400
    assert "Instagram Reels" in resp.json()["detail"]
