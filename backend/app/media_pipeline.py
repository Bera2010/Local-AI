from __future__ import annotations

import io
from pathlib import Path

from PIL import Image, ImageOps

ALLOWED_FORMATS = {"PNG", "JPEG", "WEBP"}
MIN_DIM = 64
MAX_DIM = 4096
THUMB_MAX_PX = 384


class UploadValidationError(Exception):
    def __init__(self, status_code: int, code: str, message: str):
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message


def sanitize_image_bytes(raw: bytes, max_bytes: int) -> tuple[bytes, dict]:
    if len(raw) == 0:
        raise UploadValidationError(422, "CORRUPT_OR_UNSAFE_IMAGE", "Uploaded file is empty.")
    if len(raw) > max_bytes:
        raise UploadValidationError(
            413,
            "UPLOAD_TOO_LARGE",
            f"File exceeds limit of {max_bytes // (1024 * 1024)} MiB.",
        )

    try:
        with Image.open(io.BytesIO(raw)) as img:
            fmt = (img.format or "").upper()
            if fmt not in ALLOWED_FORMATS:
                raise UploadValidationError(
                    415,
                    "UNSUPPORTED_MEDIA_TYPE",
                    f"Unsupported image format: {fmt or 'unknown'}. Allowed: PNG, JPEG, WEBP.",
                )
            if getattr(img, "is_animated", False):
                raise UploadValidationError(
                    422,
                    "ANIMATED_IMAGE_NOT_ALLOWED",
                    "Animated images are not allowed.",
                )
            img.load()
            img = ImageOps.exif_transpose(img)
            w, h = img.size
            if w < MIN_DIM or h < MIN_DIM or w > MAX_DIM or h > MAX_DIM:
                raise UploadValidationError(
                    422,
                    "IMAGE_DIMENSIONS_OUT_OF_RANGE",
                    f"Image dimensions {w}x{h} outside allowed range {MIN_DIM}-{MAX_DIM}.",
                )
            if img.mode not in ("RGB", "RGBA"):
                img = img.convert("RGB")
            out = io.BytesIO()
            img.save(out, format="PNG", optimize=False)
            sanitized = out.getvalue()
            return sanitized, {
                "original_format": fmt,
                "width": w,
                "height": h,
                "mode": img.mode,
                "original_bytes": len(raw),
                "sanitized_bytes": len(sanitized),
            }
    except UploadValidationError:
        raise
    except Exception as exc:
        raise UploadValidationError(
            422,
            "CORRUPT_OR_UNSAFE_IMAGE",
            f"Failed to decode image safely: {exc}",
        ) from exc


def write_thumbnail(png_path: Path, thumb_path: Path, max_px: int = THUMB_MAX_PX) -> None:
    thumb_path.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(png_path) as img:
        img.thumbnail((max_px, max_px), Image.Resampling.LANCZOS)
        if img.mode not in ("RGB", "RGBA"):
            img = img.convert("RGB")
        img.save(thumb_path, format="WEBP", quality=82)
