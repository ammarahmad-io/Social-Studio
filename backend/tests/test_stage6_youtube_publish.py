"""Stage 6A automated pytest suite: 6 fast, mocked, CI-safe tests for YouTube OAuth & Publishing."""

import json
import os
import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from typing import Any, Dict, List
from unittest.mock import MagicMock
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient
from googleapiclient.errors import HttpError

from app.api import oauth as oauth_api
from app.api import publish as publish_api
from app.db.models import MediaAsset, Post, PostTarget, SocialAccount, StorageSetting
from app.db.session import get_db
from app.main import app
from app.services.publishers import youtube as yt_mod
from app.services.publishers.base import PublishError, PublishResult
from app.services.storage import decrypt_secret, encrypt_secret, get_local_path


class _Stage6FakeResult:
    def __init__(self, items: List[Any]) -> None:
        self._items = items

    def scalar_one_or_none(self) -> Any:
        return self._items[0] if self._items else None

    def scalars(self) -> "_Stage6FakeResult":
        return self

    def all(self) -> List[Any]:
        return list(self._items)

    def first(self) -> Any:
        return self._items[0] if self._items else None


class _Stage6DB:
    """In-memory DB session stub supporting SocialAccount, Post, PostTarget, MediaAsset."""

    def __init__(self) -> None:
        self.accounts: Dict[uuid.UUID, SocialAccount] = {}
        self.posts: Dict[uuid.UUID, Post] = {}
        self.targets: List[PostTarget] = []
        self.assets: List[MediaAsset] = []
        self.committed = False

    def get(self, model: Any, pk: Any) -> Any:
        uid = pk if isinstance(pk, uuid.UUID) else uuid.UUID(str(pk))
        if model is SocialAccount:
            return self.accounts.get(uid)
        if model is Post:
            p = self.posts.get(uid)
            if p is not None:
                p.targets = [t for t in self.targets if t.post_id == uid]
                p.media_assets = [a for a in self.assets if a.post_id == uid]
            return p
        return None

    def add(self, obj: Any) -> None:
        now = datetime.now(timezone.utc)
        if getattr(obj, "id", None) is None:
            obj.id = uuid.uuid4()
        if getattr(obj, "created_at", None) is None and hasattr(obj, "created_at"):
            obj.created_at = now
        if getattr(obj, "updated_at", None) is None and hasattr(obj, "updated_at"):
            obj.updated_at = now
        if isinstance(obj, SocialAccount):
            self.accounts[obj.id] = obj
        elif isinstance(obj, Post):
            self.posts[obj.id] = obj
        elif isinstance(obj, PostTarget):
            if obj not in self.targets:
                self.targets.append(obj)
        elif isinstance(obj, MediaAsset):
            if obj not in self.assets:
                self.assets.append(obj)

    def delete(self, obj: Any) -> None:
        if isinstance(obj, SocialAccount):
            self.accounts.pop(obj.id, None)

    def execute(self, stmt: Any) -> _Stage6FakeResult:
        sql = str(stmt)
        params = stmt.compile().params
        if "social_accounts" in sql:
            matches = list(self.accounts.values())
            for k, v in params.items():
                if "platform" in k:
                    matches = [a for a in matches if a.platform == v]
                elif "external_account_id" in k:
                    matches = [a for a in matches if a.external_account_id == v]
                elif "is_active" in k:
                    matches = [a for a in matches if bool(a.is_active) == bool(v)]
            return _Stage6FakeResult(matches)
        if "post_targets" in sql:
            matches = list(self.targets)
            for k, v in params.items():
                if "post_id" in k:
                    uid = v if isinstance(v, uuid.UUID) else uuid.UUID(str(v))
                    matches = [t for t in matches if t.post_id == uid]
            return _Stage6FakeResult(matches)
        if "media_assets" in sql:
            matches = list(self.assets)
            for k, v in params.items():
                if "post_id" in k:
                    uid = v if isinstance(v, uuid.UUID) else uuid.UUID(str(v))
                    matches = [a for a in matches if a.post_id == uid]
            return _Stage6FakeResult(matches)
        return _Stage6FakeResult([])

    def commit(self) -> None:
        self.committed = True

    def refresh(self, _obj: Any) -> None:
        pass


# --------------------------------------------------------------------------- #
# 1. OAuth Authorize & Callback Encrypts Tokens & Never Exposes Them
# --------------------------------------------------------------------------- #
def test_youtube_oauth_authorize_and_callback_encrypts_tokens(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SOCIAL_STUDIO_OFFLINE_TEST", "1")
    monkeypatch.setattr(yt_mod.settings, "GOOGLE_CLIENT_ID", "test-client-id.apps.googleusercontent.com")
    monkeypatch.setattr(yt_mod.settings, "GOOGLE_CLIENT_SECRET", "test-client-secret")
    monkeypatch.setattr(yt_mod.settings, "YOUTUBE_REDIRECT_URI", "http://localhost:8000/api/oauth/youtube/callback")
    monkeypatch.setattr(oauth_api.settings, "FRONTEND_URL", "http://localhost:5173")

    fake_db = _Stage6DB()
    raw_access = "ya29.super-secret-access-token"
    raw_refresh = "1//0g-super-secret-refresh-token"
    expected_verifier = "pkce-generated-code-verifier-12345"
    captured_callback_verifiers: List[Any] = []

    class _FakeFlow:
        def __init__(self) -> None:
            self.code_verifier: Any = None
            self.credentials = SimpleNamespace(
                token=raw_access,
                refresh_token=raw_refresh,
                expiry=datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(hours=1),
                scopes=yt_mod.YOUTUBE_SCOPES,
            )

        def authorization_url(self, **kwargs: Any) -> tuple[str, str]:
            # Simulate google-auth-oauthlib>=1.5 auto-generating PKCE code_verifier
            self.code_verifier = expected_verifier
            st = kwargs["state"]
            return (
                f"https://accounts.google.com/o/oauth2/auth?access_type={kwargs['access_type']}"
                f"&prompt={kwargs['prompt']}&include_granted_scopes={kwargs['include_granted_scopes']}"
                f"&state={st}",
                st,
            )

        def fetch_token(self, code: str) -> None:
            assert code == "valid-auth-code"
            captured_callback_verifiers.append(self.code_verifier)

    class _FakeYouTubeClient:
        def channels(self) -> Any:
            return self

        def list(self, part: str, mine: bool) -> Any:
            assert part == "snippet" and mine is True
            return self

        def execute(self) -> Dict[str, Any]:
            return {
                "items": [
                    {
                        "id": "UC_TEST_CHANNEL_123",
                        "snippet": {
                            "title": "Social Studio Tech",
                            "customUrl": "@socialstudiotech",
                            "thumbnails": {"default": {"url": "https://yt.example.com/avatar.jpg"}},
                        },
                    }
                ]
            }

    monkeypatch.setattr(yt_mod.Flow, "from_client_config", classmethod(lambda cls, *a, **kw: _FakeFlow()))
    monkeypatch.setattr(yt_mod, "build", lambda *a, **kw: _FakeYouTubeClient())

    def _override_db():
        yield fake_db

    app.dependency_overrides[get_db] = _override_db
    try:
        client = TestClient(app)

        # 1. Authorize returns consent URL with offline + consent + state
        auth_resp = client.get("/api/oauth/youtube/authorize")
        assert auth_resp.status_code == 200, auth_resp.text
        auth_url = auth_resp.json()["auth_url"]
        parsed = urlparse(auth_url)
        qs = parse_qs(parsed.query)
        assert qs["access_type"] == ["offline"]
        assert qs["prompt"] == ["consent"]
        state_token = qs["state"][0]

        # 2. Callback exchanges code, passes PKCE code_verifier, encrypts tokens in Neon, and redirects
        cb_resp = client.get(
            f"/api/oauth/youtube/callback?code=valid-auth-code&state={state_token}",
            follow_redirects=False,
        )
        assert cb_resp.status_code == 302
        assert cb_resp.headers["location"] == "http://localhost:5173/?oauth_provider=youtube&oauth_status=connected"
        assert captured_callback_verifiers == [expected_verifier]

        assert len(fake_db.accounts) == 1
        saved = next(iter(fake_db.accounts.values()))
        assert saved.account_name == "Social Studio Tech"
        assert saved.account_handle == "@socialstudiotech"
        assert saved.external_account_id == "UC_TEST_CHANNEL_123"
        assert saved.access_token_encrypted is not None
        assert saved.access_token_encrypted != raw_access
        assert raw_access not in saved.access_token_encrypted
        assert decrypt_secret(saved.access_token_encrypted) == raw_access
        assert saved.refresh_token_encrypted is not None
        assert decrypt_secret(saved.refresh_token_encrypted) == raw_refresh

        # 3. GET /api/oauth/accounts never exposes raw or encrypted tokens
        list_resp = client.get("/api/oauth/accounts")
        assert list_resp.status_code == 200
        body_text = list_resp.text
        assert raw_access not in body_text
        assert raw_refresh not in body_text
        assert saved.access_token_encrypted not in body_text
        assert list_resp.json()["configured_providers"]["youtube"] is True
        assert list_resp.json()["accounts"][0]["account_name"] == "Social Studio Tech"
    finally:
        app.dependency_overrides.pop(get_db, None)


# --------------------------------------------------------------------------- #
# 2. Expired Access Token Auto-Refreshes & Persists New Encrypted Token to Neon
# --------------------------------------------------------------------------- #
def test_youtube_token_auto_refresh_updates_neon(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(yt_mod.settings, "GOOGLE_CLIENT_ID", "cid")
    monkeypatch.setattr(yt_mod.settings, "GOOGLE_CLIENT_SECRET", "csecret")

    fake_db = _Stage6DB()
    old_access = "ya29.expired-token"
    new_access = "ya29.fresh-refreshed-token"
    account = SocialAccount(
        id=uuid.uuid4(),
        platform="youtube",
        account_name="Creator Channel",
        account_handle="@creator",
        external_account_id="UC_REFRESH",
        access_token_encrypted=encrypt_secret(old_access),
        refresh_token_encrypted=encrypt_secret("1//valid-refresh"),
        token_expires_at=datetime.now(timezone.utc) - timedelta(minutes=10),
        scopes=yt_mod.YOUTUBE_SCOPES,
        is_active=True,
    )

    def _fake_refresh(self: Any, _request: Any) -> None:
        self.token = new_access
        self.expiry = datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(hours=1)

    monkeypatch.setattr(yt_mod.Credentials, "refresh", _fake_refresh)

    creds = yt_mod.get_valid_youtube_credentials(fake_db, account)  # type: ignore[arg-type]

    assert creds.token == new_access
    assert fake_db.committed is True
    assert decrypt_secret(account.access_token_encrypted or "") == new_access
    assert account.token_expires_at is not None
    assert account.token_expires_at > datetime.now(timezone.utc)


# --------------------------------------------------------------------------- #
# 3. YouTubePublisher Resumable Upload on Local Video (youtube_shorts)
# --------------------------------------------------------------------------- #
def test_youtube_publisher_resumable_upload_local_video(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_db = _Stage6DB()
    post_id = uuid.uuid4()
    asset_id = uuid.uuid4()
    object_key = f"uploads/stage6-local-{asset_id}.mp4"
    file_path = get_local_path(object_key)
    file_path.write_bytes(b"FAKE_MP4_BINARY_CONTENT" * 100)

    post = Post(id=post_id, post_type="short_video", status="approved", language="english")
    asset = MediaAsset(
        id=asset_id,
        object_key=object_key,
        original_filename="short_demo.mp4",
        mime_type="video/mp4",
        file_size_bytes=file_path.stat().st_size,
        storage_provider="local",
        upload_status="confirmed",
        post_id=post_id,
    )
    target = PostTarget(
        id=uuid.uuid4(),
        post_id=post_id,
        spec_key="youtube_shorts",
        custom_caption="Build desktop apps in 1 click.",
        generated_metadata={
            "title": "Claude Desktop 1-Click Apps <beta>",
            "description": "Build native desktop apps in one click.",
            "hashtags": ["#ClaudeAI", "#Shorts"],
            "youtube_tags": ["claude desktop app", "ai app builder"],
        },
        publish_status="approved",
    )
    account = SocialAccount(
        id=uuid.uuid4(),
        platform="youtube",
        account_handle="@creator",
        external_account_id="UC_LOCAL",
        is_active=True,
    )
    fake_db.add(post)
    fake_db.add(asset)
    fake_db.add(target)

    captured_insert: Dict[str, Any] = {}

    class _FakeInsertRequest:
        def next_chunk(self) -> tuple[Any, Dict[str, Any]]:
            return None, {"id": "ytVid12345"}

    class _FakeVideosResource:
        def insert(self, **kwargs: Any) -> _FakeInsertRequest:
            captured_insert.update(kwargs)
            return _FakeInsertRequest()

    class _FakeYouTube:
        def videos(self) -> _FakeVideosResource:
            return _FakeVideosResource()

    monkeypatch.setattr(yt_mod, "get_valid_youtube_credentials", lambda db, acc: MagicMock())
    monkeypatch.setattr(
        yt_mod,
        "get_active_storage_config",
        lambda db: StorageSetting(preferred_provider="local", auto_fallback_to_local=True),
    )
    monkeypatch.setattr(yt_mod, "build", lambda *a, **kw: _FakeYouTube())
    monkeypatch.setattr(yt_mod, "MediaFileUpload", lambda path, **kw: {"path": path, **kw})

    try:
        res = yt_mod.YouTubePublisher().publish(
            fake_db, post, target, account, visibility="private"  # type: ignore[arg-type]
        )
        assert res.platform == "youtube"
        assert res.placement_key == "youtube_shorts"
        assert res.external_post_id == "ytVid12345"
        assert res.published_url == "https://www.youtube.com/shorts/ytVid12345"
        assert res.privacy_status == "private"

        body = captured_insert["body"]
        assert "<" not in body["snippet"]["title"] and ">" not in body["snippet"]["title"]
        assert "#ClaudeAI" in body["snippet"]["description"]
        assert "#Shorts" in body["snippet"]["description"]
        assert body["snippet"]["tags"] == ["claude desktop app", "ai app builder"]
        assert body["status"]["privacyStatus"] == "private"
        assert captured_insert["media_body"]["resumable"] is True
    finally:
        file_path.unlink(missing_ok=True)


# --------------------------------------------------------------------------- #
# 4. YouTubePublisher Streams R2 Media to Temp File & Cleans Up Afterward
# --------------------------------------------------------------------------- #
def test_youtube_publisher_r2_streams_temp_file_and_cleans_up(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_db = _Stage6DB()
    post_id = uuid.uuid4()
    asset = MediaAsset(
        id=uuid.uuid4(),
        object_key="uploads/r2-video.mp4",
        original_filename="long_tutorial.mp4",
        mime_type="video/mp4",
        file_size_bytes=512,
        storage_provider="r2",
        upload_status="confirmed",
        post_id=post_id,
    )
    post = Post(id=post_id, post_type="long_video", status="approved", language="english")
    target = PostTarget(
        id=uuid.uuid4(),
        post_id=post_id,
        spec_key="youtube_long",
        generated_metadata={
            "title": "Deep Dive Tutorial",
            "description": "Full walkthrough.",
            "hashtags": ["#Tutorial"],
            "youtube_tags": ["deep dive"],
        },
        publish_status="approved",
    )
    account = SocialAccount(
        id=uuid.uuid4(),
        platform="youtube",
        account_handle="@creator",
        external_account_id="UC_R2",
        is_active=True,
    )
    fake_db.add(post)
    fake_db.add(asset)
    fake_db.add(target)

    class _FakeStreamResp:
        def __enter__(self) -> "_FakeStreamResp":
            return self

        def __exit__(self, *args: Any) -> None:
            pass

        def raise_for_status(self) -> None:
            pass

        def iter_bytes(self, chunk_size: int = 1024) -> Any:
            yield b"R2_STREAMED_VIDEO_BYTES"

    captured_media_path: Dict[str, str] = {}

    def _capture_media(path: str, **kw: Any) -> Dict[str, Any]:
        assert os.path.exists(path)
        assert open(path, "rb").read() == b"R2_STREAMED_VIDEO_BYTES"
        captured_media_path["path"] = path
        return {"path": path, **kw}

    class _FakeYouTube:
        def videos(self) -> Any:
            return self

        def insert(self, **kwargs: Any) -> Any:
            return self

        def next_chunk(self) -> tuple[Any, Dict[str, Any]]:
            return None, {"id": "ytLong987"}

    monkeypatch.setattr(yt_mod, "get_valid_youtube_credentials", lambda db, acc: MagicMock())
    monkeypatch.setattr(
        yt_mod,
        "get_active_storage_config",
        lambda db: StorageSetting(preferred_provider="r2", auto_fallback_to_local=True),
    )
    monkeypatch.setattr(
        yt_mod, "get_readable_source", lambda a, cfg: "https://r2.example.com/signed.mp4"
    )
    monkeypatch.setattr(yt_mod.httpx, "stream", lambda *a, **kw: _FakeStreamResp())
    monkeypatch.setattr(yt_mod, "MediaFileUpload", _capture_media)
    monkeypatch.setattr(yt_mod, "build", lambda *a, **kw: _FakeYouTube())

    res = yt_mod.YouTubePublisher().publish(
        fake_db, post, target, account, visibility="unlisted"  # type: ignore[arg-type]
    )

    assert res.external_post_id == "ytLong987"
    assert res.published_url == "https://www.youtube.com/watch?v=ytLong987"
    assert res.privacy_status == "unlisted"
    # Verify temporary file was deleted in finally block
    assert "path" in captured_media_path
    assert not os.path.exists(captured_media_path["path"])


# --------------------------------------------------------------------------- #
# 5. YouTube HTTP 403 quotaExceeded Fails Immediately Without Retry
# --------------------------------------------------------------------------- #
def test_youtube_quota_exceeded_fails_without_retry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_db = _Stage6DB()
    post_id = uuid.uuid4()
    asset_id = uuid.uuid4()
    object_key = f"uploads/stage6-quota-{asset_id}.mp4"
    file_path = get_local_path(object_key)
    file_path.write_bytes(b"VIDEO_BYTES")

    post = Post(id=post_id, post_type="short_video", status="approved", language="english")
    asset = MediaAsset(
        id=asset_id,
        object_key=object_key,
        original_filename="quota.mp4",
        mime_type="video/mp4",
        file_size_bytes=11,
        storage_provider="local",
        upload_status="confirmed",
        post_id=post_id,
    )
    target = PostTarget(
        id=uuid.uuid4(),
        post_id=post_id,
        spec_key="youtube_shorts",
        generated_metadata={"title": "Test", "description": "Desc"},
        publish_status="approved",
    )
    account = SocialAccount(
        id=uuid.uuid4(),
        platform="youtube",
        account_handle="@creator",
        external_account_id="UC_QUOTA",
        is_active=True,
    )
    fake_db.add(post)
    fake_db.add(asset)
    fake_db.add(target)

    chunk_calls = {"count": 0}
    err_content = json.dumps(
        {
            "error": {
                "code": 403,
                "message": "The request cannot be completed because you have exceeded your quota.",
                "errors": [{"reason": "quotaExceeded"}],
            }
        }
    ).encode("utf-8")

    class _QuotaFailRequest:
        def next_chunk(self) -> Any:
            chunk_calls["count"] += 1
            raise HttpError(SimpleNamespace(status=403, reason="Forbidden"), err_content)

    class _FakeYouTube:
        def videos(self) -> Any:
            return self

        def insert(self, **kwargs: Any) -> _QuotaFailRequest:
            return _QuotaFailRequest()

    monkeypatch.setattr(yt_mod, "get_valid_youtube_credentials", lambda db, acc: MagicMock())
    monkeypatch.setattr(
        yt_mod,
        "get_active_storage_config",
        lambda db: StorageSetting(preferred_provider="local", auto_fallback_to_local=True),
    )
    monkeypatch.setattr(yt_mod, "build", lambda *a, **kw: _FakeYouTube())
    monkeypatch.setattr(yt_mod, "MediaFileUpload", lambda path, **kw: {"path": path, **kw})

    try:
        with pytest.raises(PublishError) as exc_info:
            yt_mod.YouTubePublisher().publish(
                fake_db, post, target, account, visibility="private"  # type: ignore[arg-type]
            )
        assert exc_info.value.retryable is False
        assert exc_info.value.error_code == "quotaExceeded"
        assert chunk_calls["count"] == 1  # ZERO retries!
    finally:
        file_path.unlink(missing_ok=True)


# --------------------------------------------------------------------------- #
# 6. POST /api/publish/{post_id} Enforces Approved Gate (409) & Records Results
# --------------------------------------------------------------------------- #
def test_publish_endpoint_requires_approved_post_and_records_results(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SOCIAL_STUDIO_OFFLINE_TEST", "1")
    fake_db = _Stage6DB()
    post_id = uuid.uuid4()
    post = Post(
        id=post_id,
        post_type="short_video",
        status="awaiting_approval",
        language="english",
    )
    target = PostTarget(
        id=uuid.uuid4(),
        post_id=post_id,
        spec_key="youtube_shorts",
        generated_metadata={"title": "Approved Short", "description": "Ready!"},
        publish_status="ready",
    )
    account = SocialAccount(
        id=uuid.uuid4(),
        platform="youtube",
        account_name="Live Channel",
        account_handle="@livechannel",
        external_account_id="UC_LIVE",
        is_active=True,
    )
    fake_db.add(post)
    fake_db.add(target)
    fake_db.add(account)

    class _FakePublisher:
        platform = "youtube"

        def publish(
            self, db: Any, post_obj: Any, target_obj: Any, acc: Any, visibility: str = "private"
        ) -> PublishResult:
            return PublishResult(
                platform="youtube",
                placement_key=target_obj.spec_key,
                external_post_id="live999",
                published_url="https://www.youtube.com/shorts/live999",
                privacy_status=visibility,
            )

    monkeypatch.setattr(
        publish_api,
        "get_publisher_for_placement",
        lambda key: ("youtube", _FakePublisher()),
    )

    def _override_db():
        yield fake_db

    app.dependency_overrides[get_db] = _override_db
    try:
        client = TestClient(app)

        # 1. Blocked with 409 while still awaiting_approval
        blocked_resp = client.post(
            f"/api/publish/{post_id}",
            json={"visibility": "private"},
        )
        assert blocked_resp.status_code == 409

        # 2. Approve post -> publish succeeds & records receipt
        post.status = "approved"
        target.publish_status = "approved"

        ok_resp = client.post(
            f"/api/publish/{post_id}",
            json={"placement_keys": ["youtube_shorts"], "visibility": "private"},
        )
        assert ok_resp.status_code == 200, ok_resp.text
        data = ok_resp.json()
        assert data["post_status"] == "published"
        assert len(data["results"]) == 1
        assert data["results"][0]["ok"] is True
        assert data["results"][0]["external_post_id"] == "live999"
        assert data["results"][0]["published_url"] == "https://www.youtube.com/shorts/live999"

        assert post.status == "published"
        assert target.publish_status == "published"
        assert target.external_post_id == "live999"
        assert target.published_url == "https://www.youtube.com/shorts/live999"
        assert target.published_at is not None
    finally:
        app.dependency_overrides.pop(get_db, None)
