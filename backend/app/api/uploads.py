import uuid
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse, RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.db.models import MediaAsset, Post
from app.db.session import get_db
from app.services.preflight import PreflightError, run_preflight
from app.services.storage import (
    StorageUnavailableError,
    create_upload_target,
    delete_stored_object,
    generate_safe_object_key,
    get_active_storage_config,
    get_local_path,
    get_readable_source,
    get_upload_root,
    local_upload_url,
)
from app.specs.registry import PLATFORM_SPECS_REGISTRY

router = APIRouter(prefix="/api/uploads", tags=["Uploads"])

MB = 1024 * 1024


# --------------------------------------------------------------------------- #
# Schemas
# --------------------------------------------------------------------------- #
class PresignRequest(BaseModel):
    filename: str = Field(..., min_length=1, max_length=255, examples=["reel_promo.mp4"])
    content_type: str = Field(..., examples=["video/mp4"])
    file_size_bytes: int = Field(..., gt=0, examples=[15728640])
    spec_keys: List[str] = Field(default_factory=list, examples=[["instagram_reels", "tiktok_video"]])
    post_id: Optional[uuid.UUID] = None


class PresignResponse(BaseModel):
    asset_id: str
    object_key: str
    storage_provider: str
    upload_url: str
    fallback_reason: Optional[str] = None


class ConfirmUploadRequest(BaseModel):
    asset_id: uuid.UUID
    target_specs: Optional[List[str]] = None


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def _media_type(content_type: str) -> str:
    if content_type.startswith("video/"):
        return "video"
    if content_type.startswith("image/"):
        return "image"
    raise HTTPException(
        status_code=415,
        detail=f"Unsupported content type '{content_type}'. Upload an image or video.",
    )


def _validate_against_specs(payload: PresignRequest) -> None:
    media_type = _media_type(payload.content_type)
    unknown = [k for k in payload.spec_keys if k not in PLATFORM_SPECS_REGISTRY]
    if unknown:
        raise HTTPException(status_code=400, detail=f"Unknown platform spec(s): {', '.join(unknown)}")
    if not payload.spec_keys:
        return

    issues: Dict[str, str] = {}
    for key in payload.spec_keys:
        spec = PLATFORM_SPECS_REGISTRY[key]
        constraint = spec.video if media_type == "video" else spec.image
        if constraint is None:
            issues[key] = f"{spec.label} does not accept {media_type} uploads."
            continue
        mime_ok = payload.content_type in constraint.allowed_mime_types or (
            media_type == "image" and "image/jpeg" in constraint.allowed_mime_types  # auto-convertible
        )
        if not mime_ok:
            issues[key] = f"{spec.label} does not accept {payload.content_type}."
        elif payload.file_size_bytes > constraint.max_file_size_mb * MB:
            issues[key] = f"{spec.label} max file size is {constraint.max_file_size_mb}MB."
        else:
            return  # accepted by at least one selected placement

    raise HTTPException(
        status_code=422,
        detail={"message": "File is not accepted by any selected placement.", "issues": issues},
    )


def _get_asset(db: Session, asset_id: uuid.UUID) -> MediaAsset:
    asset = db.get(MediaAsset, asset_id)
    if asset is None:
        raise HTTPException(status_code=404, detail="Media asset not found.")
    return asset


def _serialize_asset(asset: MediaAsset) -> Dict[str, Any]:
    return {
        "asset_id": str(asset.id),
        "object_key": asset.object_key,
        "original_filename": asset.original_filename,
        "mime_type": asset.mime_type,
        "file_size_bytes": asset.file_size_bytes,
        "storage_provider": asset.storage_provider,
        "upload_status": asset.upload_status,
        "sort_order": asset.sort_order,
        "post_id": str(asset.post_id) if asset.post_id else None,
        "width": asset.width,
        "height": asset.height,
        "duration_sec": asset.duration_sec,
        "fps": asset.fps,
        "preflight_report": asset.preflight_report,
    }


# --------------------------------------------------------------------------- #
# Routes
# --------------------------------------------------------------------------- #
@router.post("/presign", response_model=PresignResponse)
def create_presigned_upload(payload: PresignRequest, db: Session = Depends(get_db)) -> PresignResponse:
    """Validate, pick a storage target (R2 or Local Host), and register a pending MediaAsset."""
    _validate_against_specs(payload)

    sort_order = 0
    if payload.post_id is not None:
        if db.get(Post, payload.post_id) is None:
            raise HTTPException(status_code=404, detail="Post not found.")
        sort_order = db.scalar(
            select(func.count()).select_from(MediaAsset).where(MediaAsset.post_id == payload.post_id)
        ) or 0

    asset_id = uuid.uuid4()
    object_key = generate_safe_object_key(str(asset_id), payload.filename)
    storage_cfg = get_active_storage_config(db)

    try:
        target = create_upload_target(storage_cfg, str(asset_id), object_key, payload.content_type)
    except StorageUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    db.add(
        MediaAsset(
            id=asset_id,
            object_key=object_key,
            original_filename=payload.filename,
            mime_type=payload.content_type,
            file_size_bytes=payload.file_size_bytes,
            storage_provider=target["provider"],
            upload_status="pending",
            post_id=payload.post_id,
            sort_order=sort_order,
        )
    )
    db.commit()

    return PresignResponse(
        asset_id=str(asset_id),
        object_key=object_key,
        storage_provider=target["provider"],
        upload_url=target["upload_url"],
        fallback_reason=target["fallback_reason"],
    )


@router.post("/{asset_id}/fallback-local")
def fallback_to_local(asset_id: uuid.UUID, db: Session = Depends(get_db)) -> Dict[str, Any]:
    """Switch a pending asset to Local Host after a failed browser → R2 upload."""
    asset = _get_asset(db, asset_id)
    storage_cfg = get_active_storage_config(db)
    if not storage_cfg.auto_fallback_to_local:
        raise HTTPException(status_code=400, detail="Auto-fallback to Local Host is disabled in Storage Settings.")
    if asset.upload_status == "confirmed":
        raise HTTPException(status_code=409, detail="Asset is already confirmed; fallback not allowed.")

    asset.storage_provider = "local"
    db.commit()
    return {
        "asset_id": str(asset.id),
        "storage_provider": "local",
        "upload_url": local_upload_url(str(asset.id)),
    }


@router.put("/local/{asset_id}")
async def receive_local_upload(
    asset_id: uuid.UUID, request: Request, db: Session = Depends(get_db)
) -> Dict[str, Any]:
    """Stream the raw request body to LOCAL_UPLOAD_DIR without buffering the file in RAM."""
    asset = _get_asset(db, asset_id)
    if asset.storage_provider != "local":
        raise HTTPException(status_code=409, detail="Asset is not configured for Local Host storage.")
    if asset.upload_status == "confirmed":
        raise HTTPException(status_code=409, detail="Asset is already confirmed.")

    try:
        target_path = get_local_path(asset.object_key)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    # Small tolerance over the declared size; protects the disk from oversized bodies.
    max_bytes = asset.file_size_bytes + max(MB, asset.file_size_bytes // 20)
    tmp_path = target_path.with_name(target_path.name + ".part")
    total_bytes = 0
    try:
        with tmp_path.open("wb") as fh:
            async for chunk in request.stream():
                if not chunk:
                    continue
                total_bytes += len(chunk)
                if total_bytes > max_bytes:
                    raise HTTPException(status_code=413, detail="Upload exceeds the declared file size.")
                fh.write(chunk)
        if total_bytes == 0:
            raise HTTPException(status_code=400, detail="Empty upload body.")
        tmp_path.replace(target_path)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise

    if asset.file_size_bytes != total_bytes:
        asset.file_size_bytes = total_bytes
        db.commit()

    return {"ok": True, "asset_id": str(asset.id), "bytes_written": total_bytes}


@router.post("/confirm")
def confirm_upload(payload: ConfirmUploadRequest, db: Session = Depends(get_db)) -> Dict[str, Any]:
    """Run preflight on the stored file (local path or R2 signed URL) and persist the results."""
    asset = _get_asset(db, payload.asset_id)
    storage_cfg = get_active_storage_config(db)

    if payload.target_specs:
        unknown = [k for k in payload.target_specs if k not in PLATFORM_SPECS_REGISTRY]
        if unknown:
            raise HTTPException(status_code=400, detail=f"Unknown platform spec(s): {', '.join(unknown)}")

    try:
        source = get_readable_source(asset, storage_cfg)
        if asset.storage_provider == "local" and not get_local_path(asset.object_key).exists():
            raise PreflightError("Uploaded file was not found on Local Host storage.")
        report = run_preflight(
            source=source,
            mime_type=asset.mime_type,
            file_size_bytes=asset.file_size_bytes,
            target_specs=payload.target_specs,
            storage_cfg=storage_cfg,
            storage_provider=asset.storage_provider,
            object_key=asset.object_key,
        )
    except (PreflightError, StorageUnavailableError, ValueError) as exc:
        asset.upload_status = "failed"
        asset.preflight_report = {"error": str(exc)}
        db.commit()
        return {"status": "failed", "asset": _serialize_asset(asset), "preflight": asset.preflight_report}

    meta = report["metadata"]
    asset.width = meta.get("width")
    asset.height = meta.get("height")
    asset.duration_sec = meta.get("duration_sec")
    asset.fps = meta.get("fps")
    if report.get("converted"):
        converted = report["converted"]
        asset.object_key = converted["object_key"]
        asset.mime_type = converted["mime_type"]
        asset.file_size_bytes = converted["file_size_bytes"]
    asset.preflight_report = report
    asset.upload_status = "confirmed"
    db.commit()

    return {"status": "confirmed", "asset": _serialize_asset(asset), "preflight": report}


@router.get("/local-stats")
def get_local_upload_stats() -> Dict[str, Any]:
    """Return file count and disk size currently stored in backend/tmp_uploads/."""
    root = get_upload_root()
    file_count = 0
    total_bytes = 0
    for path in root.rglob("*"):
        if path.is_file():
            try:
                total_bytes += path.stat().st_size
                file_count += 1
            except OSError:
                continue
    return {"file_count": file_count, "total_bytes": total_bytes}


@router.delete("/local-cleanup")
def clear_local_uploads() -> Dict[str, Any]:
    """Delete all binary files inside backend/tmp_uploads/ to free local disk space.

    Preserves Neon Post records, ContentBrief, ResearchContext, and approved SEO copy.
    """
    root = get_upload_root()
    deleted_files = 0
    freed_bytes = 0
    for path in list(root.rglob("*")):
        if path.is_file():
            try:
                size = path.stat().st_size
                path.unlink(missing_ok=True)
                deleted_files += 1
                freed_bytes += size
            except OSError:
                continue
    return {
        "ok": True,
        "deleted_files": deleted_files,
        "freed_bytes": freed_bytes,
    }


@router.get("/media/{asset_id}")
def stream_media_preview(asset_id: uuid.UUID, db: Session = Depends(get_db)):
    """Storage-agnostic media preview (Range-capable FileResponse for local, 307 presigned URL for R2)."""
    asset = _get_asset(db, asset_id)

    if asset.storage_provider == "local":
        try:
            file_path = get_local_path(asset.object_key)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        if not file_path.exists() or not file_path.is_file():
            raise HTTPException(
                status_code=404, detail="Local media file not found on disk."
            )
        return FileResponse(
            path=str(file_path),
            media_type=asset.mime_type,
            filename=asset.original_filename,
        )

    storage_cfg = get_active_storage_config(db)
    try:
        signed_url = get_readable_source(asset, storage_cfg)
    except StorageUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return RedirectResponse(url=signed_url, status_code=307)


@router.delete("/{asset_id}")
def delete_upload(asset_id: uuid.UUID, db: Session = Depends(get_db)) -> Dict[str, Any]:
    """DELETE /api/uploads/{asset_id} - Delete the stored file (Local or R2) and database row."""
    asset = _get_asset(db, asset_id)
    storage_cfg = get_active_storage_config(db)
    delete_stored_object(asset, storage_cfg)
    db.delete(asset)
    db.commit()
    return {"ok": True, "asset_id": str(asset_id)}


# Re-exported for convenience in logs / debugging
__all__ = ["router", "settings"]
