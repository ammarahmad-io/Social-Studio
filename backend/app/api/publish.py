"""Stage 6A FastAPI Multi-Platform Publishing Endpoint (`POST /api/publish/{post_id}`)."""

import logging
import uuid
from typing import Any, Dict, List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Post, PostTarget, SocialAccount, utcnow
from app.db.session import get_db
from app.services.publishers.base import PublishError
from app.services.publishers.registry import get_publisher_for_placement

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/publish", tags=["Publishing"])

PUBLISHABLE_POST_STATUSES = {"approved", "partially_published", "published"}


class PublishRequest(BaseModel):
    placement_keys: Optional[List[str]] = None
    visibility: Literal["private", "unlisted", "public"] = "private"
    account_ids: Optional[Dict[str, uuid.UUID]] = None


def _resolve_active_account(
    db: Session,
    platform: str,
    account_ids: Optional[Dict[str, uuid.UUID]],
) -> Optional[SocialAccount]:
    if account_ids and platform in account_ids:
        chosen = db.get(SocialAccount, account_ids[platform])
        if chosen is not None and chosen.platform == platform and chosen.is_active:
            return chosen
        return None

    return (
        db.execute(
            select(SocialAccount)
            .where(SocialAccount.platform == platform, SocialAccount.is_active.is_(True))
            .order_by(SocialAccount.updated_at.desc())
            .limit(1)
        )
        .scalars()
        .first()
    )


@router.post("/{post_id}")
async def publish_post_targets(
    post_id: uuid.UUID,
    payload: PublishRequest,
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Publish approved PostTargets via modular platform adapters with per-target status tracking."""
    post = db.get(Post, post_id)
    if post is None:
        raise HTTPException(status_code=404, detail="Post not found.")

    if post.status not in PUBLISHABLE_POST_STATUSES:
        raise HTTPException(
            status_code=409,
            detail=(
                f"Post must be approved before publishing (current status: '{post.status}'). "
                "Complete the Human-in-the-Loop Approval Gate first."
            ),
        )

    targets = (
        db.execute(select(PostTarget).where(PostTarget.post_id == post.id))
        .scalars()
        .all()
    )
    if not targets and post.targets:
        targets = list(post.targets)

    # Platforms the creator skipped at approval are never published.
    targets = [t for t in targets if t.publish_status != "skipped"]
    if payload.placement_keys:
        requested = set(payload.placement_keys)
        selected_targets = [t for t in targets if t.spec_key in requested]
    else:
        selected_targets = [
            t for t in targets if t.publish_status in ("approved", "failed", "published")
        ] or list(targets)

    if not selected_targets:
        raise HTTPException(
            status_code=400, detail="No matching target placements found for this post."
        )

    results: List[Dict[str, Any]] = []
    succeeded = 0
    failed = 0

    for target in selected_targets:
        try:
            platform, publisher = get_publisher_for_placement(target.spec_key)
        except PublishError as exc:
            target.publish_status = "failed"
            target.error_message = exc.message
            db.commit()
            failed += 1
            results.append(
                {
                    "spec_key": target.spec_key,
                    "platform": "unknown",
                    "ok": False,
                    "publish_status": "failed",
                    "external_post_id": target.external_post_id,
                    "published_url": target.published_url,
                    "error_message": exc.message,
                    "retryable": exc.retryable,
                    "error_code": exc.error_code,
                }
            )
            continue

        account = _resolve_active_account(db, platform, payload.account_ids)
        if account is None:
            msg = (
                f"No {platform.capitalize()} channel connected. "
                "Connect one in Connected Accounts."
            )
            target.publish_status = "failed"
            target.error_message = msg
            db.commit()
            failed += 1
            results.append(
                {
                    "spec_key": target.spec_key,
                    "platform": platform,
                    "ok": False,
                    "publish_status": "failed",
                    "external_post_id": target.external_post_id,
                    "published_url": target.published_url,
                    "error_message": msg,
                    "retryable": False,
                    "error_code": "no_connected_account",
                }
            )
            continue

        target.publish_status = "publishing"
        target.error_message = None
        target.social_account_id = account.id
        db.commit()

        try:
            pub_res = await run_in_threadpool(
                publisher.publish,
                db,
                post,
                target,
                account,
                payload.visibility,
            )
            target.publish_status = "published"
            target.external_post_id = pub_res.external_post_id
            target.published_url = pub_res.published_url
            target.published_at = utcnow()
            target.error_message = None
            db.commit()
            succeeded += 1
            results.append(
                {
                    "spec_key": target.spec_key,
                    "platform": pub_res.platform,
                    "ok": True,
                    "publish_status": "published",
                    "external_post_id": pub_res.external_post_id,
                    "published_url": pub_res.published_url,
                    "privacy_status": pub_res.privacy_status,
                    "published_at": target.published_at.isoformat() if target.published_at else None,
                    "error_message": None,
                }
            )
        except PublishError as exc:
            target.publish_status = "failed"
            target.error_message = exc.message
            db.commit()
            failed += 1
            results.append(
                {
                    "spec_key": target.spec_key,
                    "platform": platform,
                    "ok": False,
                    "publish_status": "failed",
                    "external_post_id": target.external_post_id,
                    "published_url": target.published_url,
                    "error_message": exc.message,
                    "retryable": exc.retryable,
                    "error_code": exc.error_code,
                }
            )
        except Exception as exc:  # noqa: BLE001
            logger.exception("Unexpected publish error for %s: %s", target.spec_key, exc)
            target.publish_status = "failed"
            target.error_message = str(exc)
            db.commit()
            failed += 1
            results.append(
                {
                    "spec_key": target.spec_key,
                    "platform": platform,
                    "ok": False,
                    "publish_status": "failed",
                    "external_post_id": target.external_post_id,
                    "published_url": target.published_url,
                    "error_message": str(exc),
                    "retryable": True,
                    "error_code": "unexpected_error",
                }
            )

    if succeeded == len(selected_targets):
        post.status = "published"
    elif succeeded > 0:
        post.status = "partially_published"
    else:
        post.status = "partially_published" if post.status == "partially_published" else "approved"
    db.commit()

    return {
        "post_id": str(post.id),
        "post_status": post.status,
        "results": results,
    }
