"""Unified Cloudflare R2 + Local Host media storage with automatic fallback to Local Host."""

import logging
import re
from pathlib import Path, PurePosixPath
from typing import Any, Dict, Optional, Tuple

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError
from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import BACKEND_DIR, settings
from app.db.models import MediaAsset, StorageSetting

logger = logging.getLogger(__name__)

PRESIGN_TTL_SECONDS = 900  # 15 minutes
_SAFE_EXT_RE = re.compile(r"^\.[a-z0-9]{1,8}$")
_fernet = Fernet(settings.ENCRYPTION_KEY.encode())  # validated in config.py


class StorageUnavailableError(Exception):
    """Raised when the requested storage provider cannot be used and fallback is not allowed."""


# --------------------------------------------------------------------------- #
# Encryption helpers
# --------------------------------------------------------------------------- #
def encrypt_secret(value: str) -> str:
    return _fernet.encrypt(value.encode("utf-8")).decode("utf-8")


def decrypt_secret(token: str) -> str:
    try:
        return _fernet.decrypt(token.encode("utf-8")).decode("utf-8")
    except InvalidToken as exc:
        raise ValueError(
            "Unable to decrypt stored R2 credential (ENCRYPTION_KEY may have changed). "
            "Re-enter your R2 keys in Storage Settings."
        ) from exc


def _decrypt_optional(token: Optional[str]) -> Optional[str]:
    if not token:
        return None
    try:
        return decrypt_secret(token)
    except ValueError as exc:
        logger.warning("%s", exc)
        return None


# --------------------------------------------------------------------------- #
# Cloudflare R2
# --------------------------------------------------------------------------- #
def build_r2_client(account_id: str, access_key: str, secret_key: str):
    return boto3.client(
        "s3",
        endpoint_url=f"https://{account_id}.r2.cloudflarestorage.com",
        aws_access_key_id=access_key,
        aws_secret_access_key=secret_key,
        region_name="auto",
        config=Config(
            signature_version="s3v4",
            # Modern boto3 adds CRC32 checksums by default, which breaks R2 presigned PUTs (403).
            request_checksum_calculation="when_required",
            response_checksum_validation="when_required",
            connect_timeout=5,
            read_timeout=30,
            retries={"max_attempts": 2},
        ),
    )


def test_r2_connection(
    account_id: Optional[str],
    bucket: Optional[str],
    access_key: Optional[str],
    secret_key: Optional[str],
) -> Tuple[bool, str]:
    if not all([account_id, bucket, access_key, secret_key]):
        return False, "Account ID, bucket name, access key ID and secret access key are all required."
    try:
        client = build_r2_client(account_id, access_key, secret_key)  # type: ignore[arg-type]
        client.head_bucket(Bucket=bucket)
        return True, f"Connected to Cloudflare R2 bucket '{bucket}'."
    except ClientError as exc:
        error = exc.response.get("Error", {})
        code = str(error.get("Code", ""))
        status = exc.response.get("ResponseMetadata", {}).get("HTTPStatusCode")
        if status == 404 or code in {"404", "NoSuchBucket"}:
            return False, f"Bucket '{bucket}' was not found in this R2 account."
        if status in {401, 403} or code in {"403", "AccessDenied", "InvalidAccessKeyId", "SignatureDoesNotMatch"}:
            return False, "Access denied — check the access key, secret key and token permissions for this bucket."
        return False, f"R2 error ({code or status}): {error.get('Message') or exc}"
    except (BotoCoreError, ValueError) as exc:
        return False, f"Could not reach Cloudflare R2: {exc}"


def get_r2_credentials(storage_cfg: StorageSetting) -> Optional[Dict[str, str]]:
    """Return decrypted R2 credentials, or None if incomplete/unreadable."""
    access_key = _decrypt_optional(storage_cfg.r2_access_key_encrypted)
    secret_key = _decrypt_optional(storage_cfg.r2_secret_key_encrypted)
    if not (storage_cfg.r2_account_id and storage_cfg.r2_bucket_name and access_key and secret_key):
        return None
    return {
        "account_id": storage_cfg.r2_account_id,
        "bucket": storage_cfg.r2_bucket_name,
        "access_key": access_key,
        "secret_key": secret_key,
    }


def has_r2_credentials(storage_cfg: StorageSetting) -> bool:
    return bool(
        storage_cfg.r2_account_id
        and storage_cfg.r2_bucket_name
        and storage_cfg.r2_access_key_encrypted
        and storage_cfg.r2_secret_key_encrypted
    )


def _r2_client_for(storage_cfg: StorageSetting) -> Tuple[Any, str]:
    creds = get_r2_credentials(storage_cfg)
    if creds is None:
        raise StorageUnavailableError("Cloudflare R2 credentials are missing or unreadable.")
    client = build_r2_client(creds["account_id"], creds["access_key"], creds["secret_key"])
    return client, creds["bucket"]


# --------------------------------------------------------------------------- #
# Local Host
# --------------------------------------------------------------------------- #
def get_upload_root() -> Path:
    root = Path(settings.LOCAL_UPLOAD_DIR)
    if not root.is_absolute():
        root = BACKEND_DIR / root
    root = root.resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


def get_local_path(object_key: str) -> Path:
    """Resolve an object key inside LOCAL_UPLOAD_DIR, blocking path traversal."""
    root = get_upload_root()
    candidate = (root / object_key).resolve()
    if candidate == root or not candidate.is_relative_to(root):
        raise ValueError("Invalid object key: path escapes the local upload directory.")
    candidate.parent.mkdir(parents=True, exist_ok=True)
    return candidate


def local_upload_url(asset_id: str) -> str:
    return f"{settings.BACKEND_PUBLIC_URL}/api/uploads/local/{asset_id}"


def generate_safe_object_key(asset_id: str, original_filename: str) -> str:
    """uploads/{asset_id}{ext} — never embeds raw filenames (spaces, &, unicode) in storage keys."""
    ext = PurePosixPath(original_filename.replace("\\", "/")).suffix.lower()
    if not _SAFE_EXT_RE.match(ext):
        ext = ""
    return f"uploads/{asset_id}{ext}"


# --------------------------------------------------------------------------- #
# Active configuration
# --------------------------------------------------------------------------- #
def get_active_storage_config(db: Session) -> StorageSetting:
    """Load the singleton StorageSetting row (seeded from .env on first use)."""
    cfg = db.execute(
        select(StorageSetting).order_by(StorageSetting.updated_at.asc()).limit(1)
    ).scalar_one_or_none()
    if cfg is not None:
        return cfg

    cfg = StorageSetting(
        preferred_provider=settings.DEFAULT_STORAGE_MODE,
        auto_fallback_to_local=True,
        r2_account_id=settings.R2_ACCOUNT_ID,
        r2_bucket_name=settings.R2_BUCKET_NAME,
        r2_public_base_url=settings.R2_PUBLIC_BASE_URL,
        r2_access_key_encrypted=encrypt_secret(settings.R2_ACCESS_KEY_ID) if settings.R2_ACCESS_KEY_ID else None,
        r2_secret_key_encrypted=encrypt_secret(settings.R2_SECRET_ACCESS_KEY) if settings.R2_SECRET_ACCESS_KEY else None,
    )
    db.add(cfg)
    db.commit()
    db.refresh(cfg)
    return cfg


# --------------------------------------------------------------------------- #
# Upload / read / write
# --------------------------------------------------------------------------- #
def create_upload_target(
    storage_cfg: StorageSetting,
    asset_id: str,
    object_key: str,
    content_type: str,
    force_local: bool = False,
) -> Dict[str, Any]:
    """Return where the browser should PUT the file: R2 presigned URL or the Local Host endpoint."""
    fallback_reason: Optional[str] = None

    if not force_local and storage_cfg.preferred_provider == "r2":
        creds = get_r2_credentials(storage_cfg)
        if creds is None:
            fallback_reason = "Cloudflare R2 is selected but credentials are missing or unreadable."
        else:
            try:
                client = build_r2_client(creds["account_id"], creds["access_key"], creds["secret_key"])
                url = client.generate_presigned_url(
                    ClientMethod="put_object",
                    Params={"Bucket": creds["bucket"], "Key": object_key, "ContentType": content_type},
                    ExpiresIn=PRESIGN_TTL_SECONDS,
                )
                return {"provider": "r2", "upload_url": url, "method": "PUT", "fallback_reason": None}
            except (BotoCoreError, ClientError, ValueError) as exc:
                fallback_reason = f"Could not presign Cloudflare R2 upload: {exc}"

        if not storage_cfg.auto_fallback_to_local:
            raise StorageUnavailableError(
                f"{fallback_reason} Enable 'Auto-fallback to Local Host' or fix your R2 settings."
            )
        logger.warning("Falling back to local storage for asset %s: %s", asset_id, fallback_reason)

    return {
        "provider": "local",
        "upload_url": local_upload_url(asset_id),
        "method": "PUT",
        "fallback_reason": fallback_reason,
    }


def get_readable_source(asset: MediaAsset, storage_cfg: StorageSetting) -> str:
    """Local disk path for local assets, or a 15-minute presigned GET URL for R2 assets."""
    if asset.storage_provider == "local":
        return str(get_local_path(asset.object_key))

    client, bucket = _r2_client_for(storage_cfg)
    try:
        return client.generate_presigned_url(
            ClientMethod="get_object",
            Params={"Bucket": bucket, "Key": asset.object_key},
            ExpiresIn=PRESIGN_TTL_SECONDS,
        )
    except (BotoCoreError, ClientError) as exc:
        raise StorageUnavailableError(f"Could not presign R2 download: {exc}") from exc


def save_derived_bytes(
    storage_cfg: StorageSetting,
    storage_provider: str,
    object_key: str,
    data: bytes,
    content_type: str,
) -> str:
    """Persist derived bytes (e.g. auto-converted JPEG) to the provider that holds the asset."""
    if storage_provider == "local":
        get_local_path(object_key).write_bytes(data)
        return object_key

    client, bucket = _r2_client_for(storage_cfg)
    try:
        client.put_object(Bucket=bucket, Key=object_key, Body=data, ContentType=content_type)
    except (BotoCoreError, ClientError) as exc:
        raise StorageUnavailableError(f"Could not save derived file to R2: {exc}") from exc
    return object_key


def delete_stored_object(asset: MediaAsset, storage_cfg: StorageSetting) -> None:
    """Remove an asset's file(s) from Local Host or Cloudflare R2 (best-effort)."""
    keys = {asset.object_key}
    if isinstance(asset.preflight_report, dict):
        converted = asset.preflight_report.get("converted")
        if isinstance(converted, dict) and converted.get("original_object_key"):
            keys.add(str(converted["original_object_key"]))

    if asset.storage_provider == "local":
        for key in keys:
            try:
                get_local_path(key).unlink(missing_ok=True)
            except (OSError, ValueError) as exc:
                logger.warning("Could not delete local file %s: %s", key, exc)
        return

    try:
        client, bucket = _r2_client_for(storage_cfg)
        for key in keys:
            client.delete_object(Bucket=bucket, Key=key)
    except (StorageUnavailableError, BotoCoreError, ClientError) as exc:
        logger.warning("Could not delete R2 object(s) for asset %s: %s", asset.id, exc)

