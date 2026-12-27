"""Budgets for user-attached images, separate from file previews and model tool output."""
from __future__ import annotations

import sys
from io import BytesIO
from pathlib import Path
from typing import Any

from freehand.runtime.agent import image_mime

INPUT_MAX = 20_000_000
IMAGES_MAX = 8
# Eight base64 attachments must still fit in the 64 MB message envelope, with room for text.
OUTPUT_MAX = 4_000_000
OUTPUT_MIN = 1024


def budget(cfg: dict[str, Any]) -> int:
    """A session may need a smaller copy for its model or gateway."""
    limit = cfg.get("image_max_bytes")
    return min(limit, OUTPUT_MAX) if type(limit) is int and limit > 0 else OUTPUT_MAX


def read(path: Path) -> bytes:
    with path.open("rb") as f:
        return f.read(INPUT_MAX + 1)


def prepare(data: bytes, limit: int) -> bytes:
    """Terminal equivalent of the browser canvas path. Never re-encode a fitting attachment."""
    if len(data) > INPUT_MAX:
        raise ValueError("too large · limit 20 MB")
    mime = image_mime(data)
    if not mime:
        raise ValueError("not a valid image")
    if len(data) <= limit:
        return data
    if limit < OUTPUT_MIN:
        raise ValueError("too large")

    # Pillow 13 requires Python 3.11. Never use an older decoder left in a 3.10 environment.
    if sys.version_info < (3, 11):
        raise ValueError("use a smaller image or Python 3.11+")
    from PIL import Image, ImageOps

    try:
        with Image.open(BytesIO(data), formats=("PNG", "JPEG", "GIF", "WEBP")) as source:
            if source.width * source.height > 40_000_000:
                raise ValueError("too many pixels · limit 40 MP")
            jpeg = mime == "image/jpeg"
            source.thumbnail((4096, 4096), Image.Resampling.LANCZOS)
            image = ImageOps.exif_transpose(source).convert("RGB" if jpeg else "RGBA")
            for _ in range(8):
                out = BytesIO()
                if jpeg:
                    image.save(out, "JPEG", quality=90)
                else:
                    image.save(out, "PNG")
                if out.tell() <= limit:
                    return out.getvalue()
                # Preserve small text: scale by the estimated excess area, not a fixed half each time.
                scale = min(0.9, (limit / out.tell()) ** 0.5 * 0.96)
                size = tuple(max(1, round(n * scale)) for n in image.size)
                image = image.resize(size, Image.Resampling.LANCZOS)
    except (OSError, SyntaxError, Image.DecompressionBombError) as exc:
        raise ValueError("could not read this image") from exc
    raise ValueError("too large after resizing")
