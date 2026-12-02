"""Stage 6A: YouTube OAuth 2.0 & Resumable Video Upload Adapter (Long-Form & Shorts)."""

import json
import logging
import os
import re
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import httpx
from google.auth.transport.requests import Request as GoogleAuthRequest
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import Flow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from googleapiclient.http import MediaFileUpload
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.db.models import MediaAsset, Post, PostTarget, SocialAccount
from app.services.publishers.base import BasePublisher, PublishError, PublishResult
from app.services.storage import (
    StorageUnavailableError,
    decrypt_secret,
    encrypt_secret,
    get_active_storage_config,
    get_local_path,
    get_readable_source,
)

logger = logging.getLogger(__name__)

YOUTUBE_SCOPES: List[str] = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
]
TOKEN_URI = "https://oauth2.googleapis.com/token"
AUTH_URI = "https://accounts.google.com/o/oauth2/auth"
RESUMABLE_CHUNK_BYTES = 8 * 1024 * 1024  # 8 MB chunks
MAX_TRANSIENT_RETRIES = 3
NON_RETRYABLE_REASONS = {
    "quotaExceeded",
    "uploadLimitExceeded",
    "forbidden",
    "youtubeSignupRequired",
    "invalidTitle",
    "invalidDescription",
    "invalidTags",
}


# --------------------------------------------------------------------------- #
# OAuth 2.0 Helpers
# --------------------------------------------------------------------------- #
def is_youtube_oauth_configured() -> bool:
    return bool(settings.GOOGLE_CLIENT_ID and settings.GOOGLE_CLIENT_SECRET)


def _build_client_config() -> Dict[str, Any]:
    if not is_youtube_oauth_configured():
        raise ValueError(
            "YouTube OAuth is not configured. Set GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET in backend/.env."
        )
    return {
        "web": {
            "client_id": settings.GOOGLE_CLIENT_ID,
            "client_secret": settings.GOOGLE_CLIENT_SECRET,
            "auth_uri": AUTH_URI,
            "token_uri": TOKEN_URI,
            "redirect_uris": [settings.YOUTUBE_REDIRECT_URI],
        }
    }


def _to_utc_datetime(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def build_youtube_auth_url(state: str) -> Tuple[str, Optional[str]]:
    """Build Google OAuth 2.0 consent URL requesting offline refresh tokens + PKCE verifier."""
    flow = Flow.from_client_config(
        _build_client_config(),
        scopes=YOUTUBE_SCOPES,
        redirect_uri=settings.YOUTUBE_REDIRECT_URI,
    )
    auth_url, _ = flow.authorization_url(
        access_type="offline",
        include_granted_scopes="true",
        prompt="consent",
        state=state,
    )
    return auth_url, getattr(flow, "code_verifier", None)


def exchange_youtube_code_and_upsert_account(
    db: Session,
    code: str,
    code_verifier: Optional[str] = None,
) -> SocialAccount:
    """Exchange OAuth code (+ PKCE verifier) for tokens, fetch channel profile, encrypt, and upsert in Neon."""
    if settings.YOUTUBE_REDIRECT_URI.startswith(("http://localhost", "http://127.0.0.1")):
        os.environ.setdefault("OAUTHLIB_INSECURE_TRANSPORT", "1")

    flow = Flow.from_client_config(
        _build_client_config(),
        scopes=YOUTUBE_SCOPES,
        redirect_uri=settings.YOUTUBE_REDIRECT_URI,
    )
    if code_verifier:
        flow.code_verifier = code_verifier
    flow.fetch_token(code=code)
    creds = flow.credentials

    if not creds or not creds.token:
        raise ValueError("Google OAuth token exchange did not return an access token.")

    # Fetch authenticated YouTube channel profile
    youtube = build("youtube", "v3", credentials=creds, cache_discovery=False)
    ch_resp = youtube.channels().list(part="snippet", mine=True).execute()
    items = ch_resp.get("items") or []
    if not items:
        raise ValueError(
            "No YouTube channel found for this Google account. Create a channel on YouTube first."
        )

    channel = items[0]
    channel_id = str(channel["id"]).strip()
    snippet = channel.get("snippet") or {}
    channel_title = str(snippet.get("title") or channel_id).strip()
    channel_handle = str(snippet.get("customUrl") or channel_id).strip()
    thumbs = snippet.get("thumbnails") or {}
    avatar_url = (
        (thumbs.get("default") or {}).get("url")
        or (thumbs.get("medium") or {}).get("url")
        or None
    )

    encrypted_access = encrypt_secret(creds.token)
    encrypted_refresh = encrypt_secret(creds.refresh_token) if creds.refresh_token else None
    expires_at = _to_utc_datetime(getattr(creds, "expiry", None))
    granted_scopes = list(creds.scopes or YOUTUBE_SCOPES)

    existing = db.execute(
        select(SocialAccount).where(
            SocialAccount.platform == "youtube",
            SocialAccount.external_account_id == channel_id,
        )
    ).scalar_one_or_none()

    if existing is None:
        account = SocialAccount(
            platform="youtube",
            account_name=channel_title,
            account_handle=channel_handle,
            external_account_id=channel_id,
            avatar_url=avatar_url,
            access_token_encrypted=encrypted_access,
            refresh_token_encrypted=encrypted_refresh,
            token_expires_at=expires_at,
            scopes=granted_scopes,
            is_active=True,
        )
        db.add(account)
    else:
        account = existing
        account.account_name = channel_title
        account.account_handle = channel_handle
        account.avatar_url = avatar_url
        account.access_token_encrypted = encrypted_access
        if encrypted_refresh:
            account.refresh_token_encrypted = encrypted_refresh
        account.token_expires_at = expires_at
        account.scopes = granted_scopes
        account.is_active = True

    db.commit()
    db.refresh(account)
    return account


def get_valid_youtube_credentials(
    db: Session, account: SocialAccount
) -> Credentials:
    """Decrypt YouTube tokens and auto-refresh into Neon if expired or within 5 minutes of expiry."""
    if not account.access_token_encrypted:
        raise PublishError(
            "YouTube account has no stored access token. Reconnect your channel in Connected Accounts.",
            retryable=False,
            error_code="missing_token",
        )

    try:
        access_token = decrypt_secret(account.access_token_encrypted)
        refresh_token = (
            decrypt_secret(account.refresh_token_encrypted)
            if account.refresh_token_encrypted
            else None
        )
    except ValueError as exc:
        raise PublishError(
            f"Unable to decrypt YouTube credentials: {exc}",
            retryable=False,
            error_code="decrypt_failed",
        ) from exc

    expires_at = _to_utc_datetime(account.token_expires_at)
    creds = Credentials(
        token=access_token,
        refresh_token=refresh_token,
        token_uri=TOKEN_URI,
        client_id=settings.GOOGLE_CLIENT_ID,
        client_secret=settings.GOOGLE_CLIENT_SECRET,
        scopes=account.scopes or YOUTUBE_SCOPES,
    )
    if expires_at is not None:
        # google.oauth2.credentials.Credentials stores naive UTC expiry internally
        creds.expiry = expires_at.replace(tzinfo=None)

    now_utc = datetime.now(timezone.utc)
    needs_refresh = expires_at is None or expires_at <= (now_utc + timedelta(minutes=5))
    if needs_refresh:
        if not refresh_token:
            raise PublishError(
                "YouTube access token expired and no refresh token is stored. Please reconnect your YouTube channel.",
                retryable=False,
                error_code="token_expired",
            )
        try:
            creds.refresh(GoogleAuthRequest())
        except Exception as exc:  # noqa: BLE001
            raise PublishError(
                f"Failed to refresh YouTube OAuth token: {exc}. Reconnect your channel in Connected Accounts.",
                retryable=False,
                error_code="refresh_failed",
            ) from exc

        account.access_token_encrypted = encrypt_secret(creds.token)
        account.token_expires_at = _to_utc_datetime(getattr(creds, "expiry", None)) or (
            datetime.now(timezone.utc) + timedelta(minutes=55)
        )
        db.commit()

    return creds


# --------------------------------------------------------------------------- #
# Metadata & Error Helpers
# --------------------------------------------------------------------------- #
def _truncate_utf8(text: str, max_bytes: int = 5000) -> str:
    encoded = text.encode("utf-8")
    if len(encoded) <= max_bytes:
        return text
    return encoded[:max_bytes].decode("utf-8", errors="ignore").rstrip()


def _cap_youtube_tags(raw_tags: List[str], max_chars: int = 500) -> List[str]:
    """Keep plain YouTube keyword tags within YouTube's 500-char API budget."""
    out: List[str] = []
    seen = set()
    used = 0
    for item in raw_tags:
        tag = str(item).strip().lstrip("#").strip()
        if not tag or tag.lower() in seen:
            continue
        cost = len(tag) + (2 if " " in tag else 0) + (1 if out else 0)
        if used + cost > max_chars:
            break
        seen.add(tag.lower())
        out.append(tag)
        used += cost
    return out


_TIMESTAMP_LINE_RE = re.compile(r"^\s*(?:\d{1,2}:)?\d{1,2}:\d{2}\b")
YT_MIN_CHAPTERS = 3
YT_MIN_CHAPTER_SEC = 10


def _chapter_seconds(timestamp: str) -> Optional[int]:
    parts = str(timestamp).strip().split(":")
    if not 2 <= len(parts) <= 3 or not all(p.isdigit() for p in parts):
        return None
    nums = [int(p) for p in parts]
    return nums[0] * 60 + nums[1] if len(nums) == 2 else nums[0] * 3600 + nums[1] * 60 + nums[2]


def _valid_youtube_chapters(chapters: List[Dict[str, Any]]) -> bool:
    """YouTube only shows chapters with >= 3 entries, starting at 00:00, each >= 10s."""
    secs = [_chapter_seconds(c.get("timestamp", "")) for c in chapters]
    if len(secs) < YT_MIN_CHAPTERS or any(s is None for s in secs) or secs[0] != 0:
        return False
    return all(b - a >= YT_MIN_CHAPTER_SEC for a, b in zip(secs, secs[1:]))


def _apply_editor_chapters(description: str, chapters: Any) -> str:
    """Write the editor's chapter list into the description (replacing old chapter lines in place).

    The chapter list in the editor is what the creator sees, so it must be what YouTube gets.
    Chapters YouTube would ignore are skipped (the editor blocks approval for those anyway).
    """
    clean = [c for c in (chapters or []) if isinstance(c, dict) and str(c.get("timestamp", "")).strip()]
    if not clean or not _valid_youtube_chapters(clean):
        return description
    block = [f"{str(c['timestamp']).strip()} {str(c.get('title') or '').strip()}".rstrip() for c in clean]

    lines = description.split("\n")
    stamp_idx = [i for i, line in enumerate(lines) if _TIMESTAMP_LINE_RE.match(line)]
    if stamp_idx:
        first = stamp_idx[0]
        kept = [line for i, line in enumerate(lines) if i not in set(stamp_idx)]
        insert_at = first - sum(1 for i in stamp_idx if i < first)
        return "\n".join(kept[:insert_at] + block + kept[insert_at:]).strip()
    return f"{description}\n\n" + "\n".join(block) if description else "\n".join(block)


def _assemble_youtube_body(
    target: PostTarget, visibility: str
) -> Tuple[Dict[str, Any], str]:
    meta = dict(target.generated_metadata or {})
    raw_title = str(meta.get("title") or "Untitled Video").replace("<", "").replace(">", "").strip()
    title = (raw_title or "Untitled Video")[:100]

    description = str(
        meta.get("description") or meta.get("caption") or target.custom_caption or ""
    ).strip()
    if target.spec_key == "youtube_long":
        description = _apply_editor_chapters(description, meta.get("chapters"))

    raw_hashtags = meta.get("hashtags") or []
    missing_hashtags: List[str] = []
    desc_lower = description.lower()
    for raw_tag in raw_hashtags:
        tok = str(raw_tag).strip().replace(" ", "")
        if not tok:
            continue
        formatted = tok if tok.startswith("#") else f"#{tok}"
        if formatted.lower() not in desc_lower:
            missing_hashtags.append(formatted)

    if missing_hashtags:
        suffix = "\n\n" + " ".join(missing_hashtags) if description else " ".join(missing_hashtags)
        candidate = description + suffix
        if len(candidate.encode("utf-8")) <= 5000:
            description = candidate
    description = _truncate_utf8(description, 5000)

    raw_tags = meta.get("youtube_tags") if "youtube_tags" in meta else meta.get("tags")
    tags = _cap_youtube_tags(raw_tags if isinstance(raw_tags, list) else [], 500)

    privacy_status = visibility if visibility in ("private", "unlisted", "public") else "private"
    body: Dict[str, Any] = {
        "snippet": {
            "title": title,
            "description": description,
            "tags": tags,
            "categoryId": settings.YOUTUBE_DEFAULT_CATEGORY_ID,
        },
        "status": {
            "privacyStatus": privacy_status,
            "selfDeclaredMadeForKids": False,
        },
    }
    return body, privacy_status


def _extract_http_error_reason(exc: HttpError) -> Tuple[int, Optional[str], str]:
    status_code = int(getattr(getattr(exc, "resp", None), "status", 500) or 500)
    reason: Optional[str] = None
    message = str(exc)
    raw_content = getattr(exc, "content", None)
    if raw_content:
        try:
            payload = json.loads(
                raw_content.decode("utf-8", errors="ignore")
                if isinstance(raw_content, (bytes, bytearray))
                else str(raw_content)
            )
            err = payload.get("error") or {}
            if err.get("message"):
                message = str(err["message"])
            errors_list = err.get("errors") or []
            if isinstance(errors_list, list) and errors_list:
                reason = str(errors_list[0].get("reason") or "") or None
        except Exception:  # noqa: BLE001
            pass
    return status_code, reason, message


# --------------------------------------------------------------------------- #
# YouTube Publisher Adapter
# --------------------------------------------------------------------------- #
class YouTubePublisher(BasePublisher):
    """Publishes Long-Form videos & Shorts to YouTube via resumable videos.insert."""

    platform = "youtube"

    def _resolve_video_asset(self, db: Session, post: Post) -> MediaAsset:
        assets = (
            db.execute(
                select(MediaAsset)
                .where(MediaAsset.post_id == post.id)
                .order_by(MediaAsset.sort_order.asc(), MediaAsset.created_at.asc())
            )
            .scalars()
            .all()
        )
        if not assets and post.media_assets:
            assets = list(post.media_assets)
        for asset in assets:
            if (asset.mime_type or "").startswith("video/"):
                return asset
        raise PublishError(
            "No video MediaAsset is attached to this post for YouTube upload.",
            retryable=False,
            error_code="missing_video",
        )

    def _download_r2_to_tempfile(self, signed_url: str, filename: str) -> str:
        ext = Path(filename or "video.mp4").suffix or ".mp4"
        tmp = tempfile.NamedTemporaryFile(prefix="yt_r2_", suffix=ext, delete=False)
        tmp_path = tmp.name
        try:
            with tmp:
                with httpx.stream("GET", signed_url, timeout=120.0, follow_redirects=True) as resp:
                    resp.raise_for_status()
                    for chunk in resp.iter_bytes(chunk_size=1024 * 1024):
                        if chunk:
                            tmp.write(chunk)
            return tmp_path
        except Exception as exc:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
            raise PublishError(
                f"Failed to download video from Cloudflare R2 for YouTube upload: {exc}",
                retryable=True,
                error_code="r2_download_failed",
            ) from exc

    def publish(
        self,
        db: Session,
        post: Post,
        target: PostTarget,
        account: SocialAccount,
        visibility: str = "private",
    ) -> PublishResult:
        creds = get_valid_youtube_credentials(db, account)
        asset = self._resolve_video_asset(db, post)
        storage_cfg = get_active_storage_config(db)

        temp_file_path: Optional[str] = None
        if asset.storage_provider == "local":
            local_path = get_local_path(asset.object_key)
            if not local_path.exists():
                raise PublishError(
                    "Local video file is missing from tmp_uploads/. Re-upload the video to publish.",
                    retryable=False,
                    error_code="missing_local_file",
                )
            video_path = str(local_path)
        else:
            try:
                signed_url = get_readable_source(asset, storage_cfg)
            except StorageUnavailableError as exc:
                raise PublishError(
                    f"Could not generate R2 download URL: {exc}",
                    retryable=True,
                    error_code="r2_presign_failed",
                ) from exc
            temp_file_path = self._download_r2_to_tempfile(signed_url, asset.original_filename)
            video_path = temp_file_path

        body, privacy_status = _assemble_youtube_body(target, visibility)

        try:
            youtube = build("youtube", "v3", credentials=creds, cache_discovery=False)
            media = MediaFileUpload(
                video_path,
                chunksize=RESUMABLE_CHUNK_BYTES,
                resumable=True,
                mimetype=asset.mime_type or "video/mp4",
            )
            request = youtube.videos().insert(
                part="snippet,status",
                body=body,
                media_body=media,
            )

            response: Optional[Dict[str, Any]] = None
            transient_attempts = 0
            while response is None:
                try:
                    _status, response = request.next_chunk()
                except HttpError as exc:
                    status_code, reason, msg = _extract_http_error_reason(exc)
                    # Immediate non-retryable failure on quota / upload limit / 4xx client errors
                    if reason in NON_RETRYABLE_REASONS or (
                        400 <= status_code < 500 and status_code != 429
                    ):
                        raise PublishError(
                            f"YouTube API rejected upload ({reason or status_code}): {msg}",
                            retryable=False,
                            error_code=reason or f"http_{status_code}",
                        ) from exc

                    transient_attempts += 1
                    if transient_attempts >= MAX_TRANSIENT_RETRIES:
                        raise PublishError(
                            f"YouTube upload failed after {MAX_TRANSIENT_RETRIES} attempts (HTTP {status_code}): {msg}",
                            retryable=True,
                            error_code=reason or f"http_{status_code}",
                        ) from exc
                    time.sleep(min(2 * transient_attempts, 5))
                except (OSError, httpx.HTTPError) as exc:
                    transient_attempts += 1
                    if transient_attempts >= MAX_TRANSIENT_RETRIES:
                        raise PublishError(
                            f"Network error during YouTube upload: {exc}",
                            retryable=True,
                            error_code="network_error",
                        ) from exc
                    time.sleep(min(2 * transient_attempts, 5))

            video_id = str((response or {}).get("id") or "").strip()
            if not video_id:
                raise PublishError(
                    "YouTube upload completed without returning a video ID.",
                    retryable=True,
                    error_code="missing_video_id",
                )

            published_url = (
                f"https://www.youtube.com/shorts/{video_id}"
                if target.spec_key == "youtube_shorts"
                else f"https://www.youtube.com/watch?v={video_id}"
            )
            return PublishResult(
                platform=self.platform,
                placement_key=target.spec_key,
                external_post_id=video_id,
                published_url=published_url,
                privacy_status=privacy_status,
            )
        finally:
            if temp_file_path:
                try:
                    os.unlink(temp_file_path)
                except OSError:
                    logger.warning("Failed to remove temporary R2 file %s", temp_file_path)
