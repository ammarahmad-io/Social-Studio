"""Search Settings API (`/api/search`) mirroring Storage Settings conventions."""

from typing import Literal, Optional

from fastapi import APIRouter, Body, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.db.models import SearchSetting
from app.db.session import get_db
from app.services.search_provider import (
    active_search_status,
    get_active_search_config,
    has_tavily_key,
    mask_api_key,
    resolve_tavily_key,
    test_tavily_connection,
    test_wigolo_connection,
    validate_tavily_key_format,
)
from app.services.storage import encrypt_secret

router = APIRouter(prefix="/api/search", tags=["Search"])


class SearchSettingsOut(BaseModel):
    preferred_provider: Literal["wigolo", "tavily", "off"]
    auto_fallback: bool
    wigolo_base_url: str
    has_tavily_key: bool
    tavily_key_hint: Optional[str] = None


class SearchSettingsUpdate(BaseModel):
    preferred_provider: Literal["wigolo", "tavily", "off"]
    auto_fallback: bool = True
    wigolo_base_url: Optional[str] = None
    tavily_api_key: Optional[str] = None
    clear_tavily_key: bool = False


class TestSearchRequest(BaseModel):
    provider: Literal["wigolo", "tavily"]
    wigolo_base_url: Optional[str] = None
    tavily_api_key: Optional[str] = None


class TestSearchResponse(BaseModel):
    ok: bool
    provider: str
    message: str


class SearchStatusOut(BaseModel):
    active: Literal["wigolo", "tavily", "off", "none"]  # "none": nothing can run (e.g. Wigolo down, no Tavily key)
    preferred_provider: Literal["wigolo", "tavily", "off"]
    wigolo_online: bool


def _serialize(cfg: SearchSetting) -> SearchSettingsOut:
    hint = cfg.tavily_key_hint
    if not hint and has_tavily_key(cfg):
        raw = resolve_tavily_key(cfg)
        if raw:
            hint = mask_api_key(raw)
    return SearchSettingsOut(
        preferred_provider=cfg.preferred_provider,  # type: ignore[arg-type]
        auto_fallback=cfg.auto_fallback,
        wigolo_base_url=cfg.wigolo_base_url,
        has_tavily_key=has_tavily_key(cfg),
        tavily_key_hint=hint,
    )


@router.get("/settings", response_model=SearchSettingsOut)
def read_search_settings(db: Session = Depends(get_db)) -> SearchSettingsOut:
    """GET /api/search/settings — never returns raw or decrypted Tavily API keys."""
    return _serialize(get_active_search_config(db))


@router.get("/status", response_model=SearchStatusOut)
def read_search_status(db: Session = Depends(get_db)) -> SearchStatusOut:
    """GET /api/search/status — the search the next run will really use (Wigolo, or Tavily if it took over)."""
    return SearchStatusOut(**active_search_status(get_active_search_config(db)))


@router.put("/settings", response_model=SearchSettingsOut)
def update_search_settings(
    payload: SearchSettingsUpdate, db: Session = Depends(get_db)
) -> SearchSettingsOut:
    cfg = get_active_search_config(db)
    cfg.preferred_provider = payload.preferred_provider
    cfg.auto_fallback = payload.auto_fallback

    if payload.wigolo_base_url is not None and payload.wigolo_base_url.strip():
        cfg.wigolo_base_url = payload.wigolo_base_url.strip().rstrip("/")

    if payload.clear_tavily_key:
        cfg.tavily_api_key_encrypted = None
        cfg.tavily_key_hint = None
    elif payload.tavily_api_key and payload.tavily_api_key.strip():
        try:
            raw_key = validate_tavily_key_format(payload.tavily_api_key)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        cfg.tavily_api_key_encrypted = encrypt_secret(raw_key)
        cfg.tavily_key_hint = mask_api_key(raw_key)

    db.commit()
    db.refresh(cfg)
    return _serialize(cfg)


@router.post("/test", response_model=TestSearchResponse)
def test_search_provider(
    payload: TestSearchRequest = Body(...),
    db: Session = Depends(get_db),
) -> TestSearchResponse:
    """Test Wigolo local health or Tavily API connectivity using body values or saved Neon settings."""
    cfg = get_active_search_config(db)

    if payload.provider == "wigolo":
        target_url = (payload.wigolo_base_url or "").strip().rstrip("/") or cfg.wigolo_base_url
        ok, message = test_wigolo_connection(target_url)
        return TestSearchResponse(ok=ok, provider="wigolo", message=message)

    raw_key = (payload.tavily_api_key or "").strip()
    if raw_key:
        try:
            raw_key = validate_tavily_key_format(raw_key)
        except ValueError as exc:
            return TestSearchResponse(ok=False, provider="tavily", message=str(exc))
    else:
        raw_key = resolve_tavily_key(cfg) or ""
    ok, message = test_tavily_connection(raw_key or None)
    return TestSearchResponse(ok=ok, provider="tavily", message=message)
