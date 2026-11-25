"""In-memory Pillow image normalization & base64 data URI preparation for Vision LLMs."""

import base64
import io
import urllib.request
from typing import Any, Dict

from PIL import Image, ImageOps

from app.config import settings

REMOTE_FETCH_TIMEOUT_SEC = 15
MAX_RAW_JPEG_BYTES = int(2.5 * 1024 * 1024)  # 2.5 MB raw JPEG (~3.33 MB base64, safely < Groq's 4 MB cap)
FALLBACK_JPEG_QUALITY = 65


def _open_image(source: str) -> Image.Image:
    """Open an image from either a local disk path or a signed HTTPS R2 URL."""
    if source.startswith(("http://", "https://")):
        with urllib.request.urlopen(source, timeout=REMOTE_FETCH_TIMEOUT_SEC) as response:  # noqa: S310
            img = Image.open(io.BytesIO(response.read()))
    else:
        img = Image.open(source)
    img.load()
    return img


def _to_rgb(img: Image.Image) -> Image.Image:
    """Convert RGBA/LA/P (with alpha) cleanly onto a white background, or directly to RGB."""
    if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
        rgba = img.convert("RGBA")
        background = Image.new("RGB", rgba.size, (255, 255, 255))
        background.paste(rgba, mask=rgba.getchannel("A"))
        return background
    return img.convert("RGB")


def _encode_jpeg(rgb_img: Image.Image, quality: int) -> bytes:
    buf = io.BytesIO()
    rgb_img.save(buf, format="JPEG", quality=quality, optimize=True)
    return buf.getvalue()


def prepare_image_for_vision(
    source: str,
    max_dim: int | None = None,
    quality: int | None = None,
) -> Dict[str, Any]:
    """Normalize local/R2 image to an EXIF-corrected, resized RGB JPEG base64 data URI."""
    target_dim = max_dim or settings.VISION_MAX_IMAGE_DIM
    target_quality = quality or settings.VISION_JPEG_QUALITY

    with _open_image(source) as original:
        transposed = ImageOps.exif_transpose(original) or original
        rgb = _to_rgb(transposed)

        if rgb.width > target_dim or rgb.height > target_dim:
            rgb.thumbnail((target_dim, target_dim), Image.Resampling.LANCZOS)

        raw_bytes = _encode_jpeg(rgb, target_quality)
        if len(raw_bytes) > MAX_RAW_JPEG_BYTES:
            raw_bytes = _encode_jpeg(rgb, FALLBACK_JPEG_QUALITY)

        width, height = rgb.size

    b64 = base64.b64encode(raw_bytes).decode("ascii")
    return {
        "data_uri": f"data:image/jpeg;base64,{b64}",
        "width": width,
        "height": height,
        "compressed_bytes": len(raw_bytes),
    }
