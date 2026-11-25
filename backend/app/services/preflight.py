"""Dual-source media preflight: works on local disk paths and R2 presigned HTTPS URLs."""

import io
import json
import re
import subprocess
import urllib.error
import urllib.request
from pathlib import Path, PurePosixPath
from typing import Any, Dict, List, Optional, Tuple

from PIL import Image, ImageOps, UnidentifiedImageError

from app.db.models import StorageSetting
from app.services.storage import StorageUnavailableError, save_derived_bytes
from app.specs.registry import (
    PLATFORM_SPECS_REGISTRY,
    DocumentConstraint,
    MediaConstraint,
)

FFPROBE_TIMEOUT_SEC = 60
REMOTE_FETCH_TIMEOUT_SEC = 15
JPEG_QUALITY = 92
_PDF_PAGE_RE = re.compile(rb"/Type\s*/Page\b")


class PreflightError(Exception):
    """Raised when media cannot be inspected at all (unreadable, missing, corrupt)."""


def _is_remote(source: str) -> bool:
    return source.startswith(("http://", "https://"))


def _read_source_bytes(source: str) -> bytes:
    if _is_remote(source):
        with urllib.request.urlopen(source, timeout=REMOTE_FETCH_TIMEOUT_SEC) as response:  # noqa: S310
            return response.read()
    return Path(source).read_bytes()


# --------------------------------------------------------------------------- #
# Inspection
# --------------------------------------------------------------------------- #
def open_image_from_source(source: str) -> Image.Image:
    if _is_remote(source):
        img = Image.open(io.BytesIO(_read_source_bytes(source)))
    else:
        img = Image.open(source)
    img.load()
    return img


def inspect_image(source: str, file_size_bytes: int, mime_type: str) -> Dict[str, Any]:
    with open_image_from_source(source) as img:
        width, height = img.size
        detected_mime = Image.MIME.get(img.format or "", mime_type)
    return {
        "media_type": "image",
        "inferred_post_type": "image_carousel",
        "mime_type": detected_mime,
        "width": width,
        "height": height,
        "file_size_bytes": file_size_bytes,
        "duration_sec": None,
        "fps": None,
        "page_count": None,
    }


def inspect_document(source: str, file_size_bytes: int, mime_type: str) -> Dict[str, Any]:
    """Validate PDF signature and estimate page count (for LinkedIn PDF document carousels)."""
    data = _read_source_bytes(source)
    if not data.startswith(b"%PDF-"):
        raise PreflightError("Uploaded file is not a valid PDF document.")
    page_count = max(1, len(_PDF_PAGE_RE.findall(data)))
    return {
        "media_type": "document",
        "inferred_post_type": "pdf_doc",
        "mime_type": mime_type or "application/pdf",
        "width": None,
        "height": None,
        "file_size_bytes": len(data) or file_size_bytes,
        "duration_sec": None,
        "fps": None,
        "page_count": page_count,
    }


def _parse_fps(raw: Optional[str]) -> Optional[float]:
    if not raw:
        return None
    try:
        if "/" in raw:
            num, den = (float(x) for x in raw.split("/", 1))
            return round(num / den, 2) if den else None
        return round(float(raw), 2)
    except ValueError:
        return None


def inspect_video(source: str, file_size_bytes: int, mime_type: str) -> Dict[str, Any]:
    """ffprobe reads local paths and HTTPS signed URLs (byte-range requests) natively."""
    cmd = [
        "ffprobe", "-v", "error",
        "-print_format", "json",
        "-show_format", "-show_streams",
        source,
    ]
    result = subprocess.run(
        cmd, capture_output=True, text=True, check=True, timeout=FFPROBE_TIMEOUT_SEC
    )
    probe = json.loads(result.stdout or "{}")
    stream = next((s for s in probe.get("streams", []) if s.get("codec_type") == "video"), None)
    if not stream:
        raise PreflightError("No video stream found in the uploaded file.")

    fmt = probe.get("format", {})
    duration = round(float(stream.get("duration") or fmt.get("duration") or 0.0), 2)
    width = int(stream.get("width") or 0)
    height = int(stream.get("height") or 0)

    # Vertical/square videos <= 180s default to short_video; landscape or > 180s default to long_video.
    is_short = duration <= 180.0 and (height >= width or duration <= 90.0)
    inferred_post_type = "short_video" if is_short else "long_video"

    return {
        "media_type": "video",
        "inferred_post_type": inferred_post_type,
        "mime_type": mime_type,
        "width": width,
        "height": height,
        "file_size_bytes": int(fmt.get("size") or file_size_bytes),
        "duration_sec": duration,
        "fps": _parse_fps(stream.get("avg_frame_rate")) or _parse_fps(stream.get("r_frame_rate")),
        "codec": stream.get("codec_name"),
        "page_count": None,
    }


# --------------------------------------------------------------------------- #
# Validation
# --------------------------------------------------------------------------- #
def validate_document_constraint(
    meta: Dict[str, Any], constraint: Optional[DocumentConstraint]
) -> List[str]:
    if constraint is None:
        return ["Placement does not support PDF documents (LinkedIn PDF Carousel only)."]

    issues: List[str] = []
    if meta.get("mime_type") not in constraint.allowed_mime_types:
        issues.append(f"Format {meta.get('mime_type')} not allowed for document uploads.")

    size_mb = (meta.get("file_size_bytes") or 0) / (1024 * 1024)
    if size_mb > constraint.max_file_size_mb:
        issues.append(f"File size {size_mb:.1f}MB exceeds max {constraint.max_file_size_mb}MB.")

    pages = meta.get("page_count") or 0
    if pages > constraint.max_pages:
        issues.append(f"PDF has {pages} pages (max {constraint.max_pages} pages).")

    return issues


def validate_against_constraint(meta: Dict[str, Any], constraint: Optional[MediaConstraint]) -> List[str]:
    if constraint is None:
        return [f"Placement does not support {meta.get('media_type', 'this')} media."]

    issues: List[str] = []
    if meta.get("mime_type") not in constraint.allowed_mime_types:
        issues.append(
            f"Format {meta.get('mime_type')} not allowed (accepted: {', '.join(constraint.allowed_mime_types)})."
        )

    size_mb = (meta.get("file_size_bytes") or 0) / (1024 * 1024)
    if size_mb > constraint.max_file_size_mb:
        issues.append(f"File size {size_mb:.1f}MB exceeds max {constraint.max_file_size_mb}MB.")

    width, height = meta.get("width") or 0, meta.get("height") or 0
    if width < constraint.min_width or height < constraint.min_height:
        issues.append(f"Resolution {width}x{height} is below minimum {constraint.min_width}x{constraint.min_height}.")
    if width > constraint.max_width or height > constraint.max_height:
        issues.append(f"Resolution {width}x{height} exceeds maximum {constraint.max_width}x{constraint.max_height}.")

    duration = meta.get("duration_sec")
    if duration is not None:
        if constraint.min_duration_sec and duration < constraint.min_duration_sec:
            issues.append(f"Duration {duration}s is shorter than minimum {constraint.min_duration_sec}s.")
        if constraint.max_duration_sec and duration > constraint.max_duration_sec:
            issues.append(f"Duration {duration}s exceeds maximum {constraint.max_duration_sec}s.")

    fps = meta.get("fps")
    if fps and constraint.max_fps and fps > constraint.max_fps:
        issues.append(f"Frame rate {fps}fps exceeds maximum {constraint.max_fps}fps.")

    return issues


def evaluate_placements(meta: Dict[str, Any], spec_keys: List[str]) -> Dict[str, Any]:
    results: Dict[str, Any] = {}
    media_type = meta.get("media_type")
    for key in spec_keys:
        spec = PLATFORM_SPECS_REGISTRY[key]
        if media_type == "document":
            issues = validate_document_constraint(meta, spec.document)
        elif media_type == "video":
            issues = validate_against_constraint(meta, spec.video)
        else:
            issues = validate_against_constraint(meta, spec.image)
        results[key] = {"label": spec.label, "passed": not issues, "issues": issues}
    return results


# --------------------------------------------------------------------------- #
# JPEG auto-conversion
# --------------------------------------------------------------------------- #
def needs_jpeg_conversion(meta: Dict[str, Any], spec_keys: List[str]) -> bool:
    if meta.get("media_type") != "image" or meta.get("mime_type") == "image/jpeg":
        return False
    for key in spec_keys:
        constraint = PLATFORM_SPECS_REGISTRY[key].image
        if constraint is None:
            continue
        if constraint.auto_convert_to_jpeg or (
            meta.get("mime_type") not in constraint.allowed_mime_types
            and "image/jpeg" in constraint.allowed_mime_types
        ):
            return True
    return False


def convert_to_jpeg(source: str) -> Tuple[bytes, int, int]:
    with open_image_from_source(source) as original:
        img = ImageOps.exif_transpose(original) or original
        if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
            rgba = img.convert("RGBA")
            rgb = Image.new("RGB", rgba.size, (255, 255, 255))
            rgb.paste(rgba, mask=rgba.getchannel("A"))
        else:
            rgb = img.convert("RGB")
        buffer = io.BytesIO()
        rgb.save(buffer, format="JPEG", quality=JPEG_QUALITY, optimize=True)
        return buffer.getvalue(), rgb.width, rgb.height


# --------------------------------------------------------------------------- #
# Entry point
# --------------------------------------------------------------------------- #
def run_preflight(
    source: str,
    mime_type: str,
    file_size_bytes: int,
    target_specs: Optional[List[str]] = None,
    storage_cfg: Optional[StorageSetting] = None,
    storage_provider: Optional[str] = None,
    object_key: Optional[str] = None,
) -> Dict[str, Any]:
    """Inspect media at `source`, optionally auto-convert to JPEG, and validate against placements."""
    spec_keys = [k for k in (target_specs or list(PLATFORM_SPECS_REGISTRY)) if k in PLATFORM_SPECS_REGISTRY]

    if mime_type.startswith("video/"):
        inspector = inspect_video
    elif mime_type.startswith("image/"):
        inspector = inspect_image
    elif mime_type == "application/pdf":
        inspector = inspect_document
    else:
        raise PreflightError(f"Unsupported media type: {mime_type}")

    try:
        meta = inspector(source, file_size_bytes, mime_type)
    except PreflightError:
        raise
    except subprocess.TimeoutExpired as exc:
        raise PreflightError("ffprobe timed out while reading the video.") from exc
    except subprocess.CalledProcessError as exc:
        raise PreflightError(f"ffprobe could not read this video: {(exc.stderr or '').strip()[:300]}") from exc
    except FileNotFoundError as exc:
        raise PreflightError(f"Media file or ffprobe binary not found: {exc}") from exc
    except UnidentifiedImageError as exc:
        raise PreflightError("The uploaded file is not a readable image.") from exc
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise PreflightError(f"Could not read media source: {exc}") from exc

    converted: Optional[Dict[str, Any]] = None
    if (
        storage_cfg is not None
        and storage_provider
        and object_key
        and needs_jpeg_conversion(meta, spec_keys)
    ):
        try:
            data, width, height = convert_to_jpeg(source)
            new_key = str(PurePosixPath(object_key).with_suffix(".jpg"))
            save_derived_bytes(storage_cfg, storage_provider, new_key, data, "image/jpeg")
        except (StorageUnavailableError, OSError, ValueError, urllib.error.URLError) as exc:
            raise PreflightError(f"JPEG auto-conversion failed: {exc}") from exc
        converted = {
            "object_key": new_key,
            "mime_type": "image/jpeg",
            "file_size_bytes": len(data),
            "original_object_key": object_key,
            "original_mime_type": meta.get("mime_type"),
        }
        meta = {**meta, "mime_type": "image/jpeg", "width": width, "height": height, "file_size_bytes": len(data)}

    placements = evaluate_placements(meta, spec_keys)
    return {
        "metadata": meta,
        "placements": placements,
        "converted": converted,
        "all_passed": all(p["passed"] for p in placements.values()) if placements else True,
    }
