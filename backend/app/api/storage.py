from typing import Literal, Optional

from fastapi import APIRouter, Body, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.db.models import StorageSetting
from app.db.session import get_db
from app.services.storage import (
    decrypt_secret,
    encrypt_secret,
    get_active_storage_config,
    has_r2_credentials,
    test_r2_connection,
)

router = APIRouter(prefix="/api/storage", tags=["Storage"])


class StorageSettingsOut(BaseModel):
    preferred_provider: Literal["r2", "local"]
    auto_fallback_to_local: bool
    r2_account_id: Optional[str] = None
    r2_bucket_name: Optional[str] = None
    r2_public_base_url: Optional[str] = None
    has_r2_credentials: bool


class StorageSettingsUpdate(BaseModel):
    preferred_provider: Literal["r2", "local"]
    auto_fallback_to_local: bool = True
    # None = keep existing value, "" = clear
    r2_account_id: Optional[str] = None
    r2_bucket_name: Optional[str] = None
    r2_public_base_url: Optional[str] = None
    # Blank/None = keep existing encrypted key
    r2_access_key: Optional[str] = None
    r2_secret_key: Optional[str] = None


class TestR2Request(BaseModel):
    r2_account_id: Optional[str] = None
    r2_bucket_name: Optional[str] = None
    r2_access_key: Optional[str] = None
    r2_secret_key: Optional[str] = None


class TestR2Response(BaseModel):
    ok: bool
    message: str


def _serialize(cfg: StorageSetting) -> StorageSettingsOut:
    return StorageSettingsOut(
        preferred_provider=cfg.preferred_provider,  # type: ignore[arg-type]
        auto_fallback_to_local=cfg.auto_fallback_to_local,
        r2_account_id=cfg.r2_account_id,
        r2_bucket_name=cfg.r2_bucket_name,
        r2_public_base_url=cfg.r2_public_base_url,
        has_r2_credentials=has_r2_credentials(cfg),
    )


def _clean(value: Optional[str]) -> Optional[str]:
    return value.strip() or None if value is not None else None


@router.get("/settings", response_model=StorageSettingsOut)
def read_storage_settings(db: Session = Depends(get_db)) -> StorageSettingsOut:
    """GET /api/storage/settings — never returns raw or decrypted keys."""
    return _serialize(get_active_storage_config(db))


@router.put("/settings", response_model=StorageSettingsOut)
def update_storage_settings(
    payload: StorageSettingsUpdate, db: Session = Depends(get_db)
) -> StorageSettingsOut:
    cfg = get_active_storage_config(db)
    cfg.preferred_provider = payload.preferred_provider
    cfg.auto_fallback_to_local = payload.auto_fallback_to_local

    for field in ("r2_account_id", "r2_bucket_name", "r2_public_base_url"):
        value = getattr(payload, field)
        if value is not None:
            setattr(cfg, field, _clean(value))

    if _clean(payload.r2_access_key):
        cfg.r2_access_key_encrypted = encrypt_secret(_clean(payload.r2_access_key))  # type: ignore[arg-type]
    if _clean(payload.r2_secret_key):
        cfg.r2_secret_key_encrypted = encrypt_secret(_clean(payload.r2_secret_key))  # type: ignore[arg-type]

    db.commit()
    db.refresh(cfg)
    return _serialize(cfg)


def _saved_secret(token: Optional[str]) -> Optional[str]:
    if not token:
        return None
    try:
        return decrypt_secret(token)
    except ValueError:
        return None


@router.post("/test-r2", response_model=TestR2Response)
def test_r2(
    payload: Optional[TestR2Request] = Body(default=None),
    db: Session = Depends(get_db),
) -> TestR2Response:
    """Test credentials from the body; any blank field falls back to the saved value in Neon."""
    payload = payload or TestR2Request()
    cfg = get_active_storage_config(db)

    ok, message = test_r2_connection(
        account_id=_clean(payload.r2_account_id) or cfg.r2_account_id,
        bucket=_clean(payload.r2_bucket_name) or cfg.r2_bucket_name,
        access_key=_clean(payload.r2_access_key) or _saved_secret(cfg.r2_access_key_encrypted),
        secret_key=_clean(payload.r2_secret_key) or _saved_secret(cfg.r2_secret_key_encrypted),
    )
    return TestR2Response(ok=ok, message=message)
