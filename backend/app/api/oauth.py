"""Stage 6A FastAPI OAuth 2.0 endpoints (`/api/oauth`) for connected social accounts."""

import logging
import os
import secrets
import time
import uuid
from typing import Any, Dict, Optional, Tuple
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.db.models import SocialAccount
from app.db.session import get_db
from app.services.publishers.youtube import (
    build_youtube_auth_url,
    exchange_youtube_code_and_upsert_account,
    is_youtube_oauth_configured,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/oauth", tags=["OAuth & Connected Accounts"])

_OAUTH_STATE_TTL_SEC = 600  # 10 minutes
# Maps state token -> (expires_at_epoch, optional PKCE code_verifier)
_OAUTH_STATES: Dict[str, Tuple[float, Optional[str]]] = {}


def _prune_expired_states() -> None:
    now = time.time()
    expired = [k for k, (exp, _verifier) in _OAUTH_STATES.items() if exp <= now]
    for k in expired:
        _OAUTH_STATES.pop(k, None)


def _store_oauth_state(state: str, code_verifier: Optional[str]) -> None:
    _prune_expired_states()
    _OAUTH_STATES[state] = (time.time() + _OAUTH_STATE_TTL_SEC, code_verifier)


def _consume_oauth_state(state: Optional[str]) -> Tuple[bool, Optional[str]]:
    if not state:
        return False, None
    entry = _OAUTH_STATES.pop(state, None)
    if entry is None:
        return False, None
    exp, code_verifier = entry
    if exp <= time.time():
        return False, None
    return True, code_verifier


def _serialize_account(account: SocialAccount) -> Dict[str, Any]:
    """Serialize safe SocialAccount metadata ONLY — never expose tokens."""
    return {
        "id": str(account.id),
        "platform": account.platform,
        "account_name": account.account_name or account.account_handle,
        "account_handle": account.account_handle,
        "external_account_id": account.external_account_id,
        "avatar_url": account.avatar_url,
        "is_active": bool(account.is_active),
        "token_expires_at": (
            account.token_expires_at.isoformat() if account.token_expires_at else None
        ),
        "created_at": account.created_at.isoformat() if account.created_at else None,
    }


@router.get("/accounts")
def list_connected_accounts(db: Session = Depends(get_db)) -> Dict[str, Any]:
    """List connected SocialAccount rows (never exposing encrypted or decrypted tokens)."""
    rows = (
        db.execute(select(SocialAccount).order_by(SocialAccount.created_at.desc()))
        .scalars()
        .all()
    )
    return {
        "accounts": [_serialize_account(acc) for acc in rows],
        "configured_providers": {
            "youtube": is_youtube_oauth_configured(),
        },
    }


@router.get("/youtube/authorize")
def youtube_oauth_authorize() -> Dict[str, str]:
    """Generate a Google OAuth 2.0 consent URL with offline refresh token access + PKCE state."""
    if not is_youtube_oauth_configured():
        raise HTTPException(
            status_code=400,
            detail=(
                "YouTube OAuth is not configured yet. Add GOOGLE_CLIENT_ID and "
                "GOOGLE_CLIENT_SECRET to backend/.env and restart FastAPI."
            ),
        )
    state = secrets.token_urlsafe(32)
    try:
        auth_url, code_verifier = build_youtube_auth_url(state)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    _store_oauth_state(state, code_verifier)
    return {"auth_url": auth_url}


@router.get("/youtube/callback")
def youtube_oauth_callback(
    code: Optional[str] = Query(default=None),
    state: Optional[str] = Query(default=None),
    error: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
) -> RedirectResponse:
    """Handle Google OAuth redirect, exchange code (+ PKCE verifier), encrypt tokens in Neon, and redirect to Studio."""
    base_redirect = f"{settings.FRONTEND_URL}/"

    if settings.YOUTUBE_REDIRECT_URI.startswith(("http://localhost", "http://127.0.0.1")):
        os.environ.setdefault("OAUTHLIB_INSECURE_TRANSPORT", "1")

    if error:
        return RedirectResponse(
            url=f"{base_redirect}?oauth_provider=youtube&oauth_status=error&oauth_error={quote(error)}",
            status_code=302,
        )

    valid_state, code_verifier = _consume_oauth_state(state)
    if not valid_state:
        return RedirectResponse(
            url=f"{base_redirect}?oauth_provider=youtube&oauth_status=error&oauth_error={quote('Invalid or expired OAuth state. Please try connecting again.')}",
            status_code=302,
        )

    if not code:
        return RedirectResponse(
            url=f"{base_redirect}?oauth_provider=youtube&oauth_status=error&oauth_error={quote('Missing authorization code from Google.')}",
            status_code=302,
        )

    try:
        exchange_youtube_code_and_upsert_account(db, code, code_verifier=code_verifier)
    except Exception as exc:  # noqa: BLE001
        logger.exception("YouTube OAuth callback failed: %s", exc)
        return RedirectResponse(
            url=f"{base_redirect}?oauth_provider=youtube&oauth_status=error&oauth_error={quote(str(exc)[:220])}",
            status_code=302,
        )

    return RedirectResponse(
        url=f"{base_redirect}?oauth_provider=youtube&oauth_status=connected",
        status_code=302,
    )


@router.delete("/accounts/{account_id}")
def disconnect_social_account(
    account_id: uuid.UUID, db: Session = Depends(get_db)
) -> Dict[str, Any]:
    """Disconnect and remove a SocialAccount row from Neon."""
    account = db.get(SocialAccount, account_id)
    if account is None:
        raise HTTPException(status_code=404, detail="Connected account not found.")
    db.delete(account)
    db.commit()
    return {"ok": True, "account_id": str(account_id)}
