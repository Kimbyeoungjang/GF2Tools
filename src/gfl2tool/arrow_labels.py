from __future__ import annotations

from functools import lru_cache
import re

from PIL import Image, ImageDraw, ImageFont

from .font_resources import bundled_font_path

MAX_ARROW_LABEL_CHARS = 24
_MAX_FONT_PX = 256
_SPACE_RE = re.compile(r"\s+")


def normalize_arrow_text(value: object) -> str:
    """Return a bounded, single-line caption safe for preview and export."""

    text = _SPACE_RE.sub(" ", str(value or "").strip())
    return text[:MAX_ARROW_LABEL_CHARS]


def _label_font(size: int):
    try:
        font = ImageFont.truetype(str(bundled_font_path()), size=size)
    except (OSError, ValueError):
        try:
            return ImageFont.load_default(size=size)
        except TypeError:  # Pillow 10.0 compatibility
            return ImageFont.load_default()

    # PretendardVariable has one weight axis.  Medium/SemiBold keeps short
    # labels readable over the board while one bundled font remains enough.
    set_axes = getattr(font, "set_variation_by_axes", None)
    if callable(set_axes):
        try:
            set_axes([600])
        except (OSError, TypeError, ValueError):
            pass
    return font


@lru_cache(maxsize=192)
def render_arrow_label_rgba(
    text: str,
    font_px: int,
    foreground: tuple[int, int, int, int],
    background: tuple[int, int, int, int],
    outline_width: int,
    pad_x: int,
    pad_y: int,
    radius: int,
) -> tuple[bytes, int, int]:
    """Rasterize an arrow caption without entering Qt's text-shaping path.

    Labelled arrows used to be the only board element that called QPainter font
    metrics and drawText while the tactic canvas was repainting/exporting.  On
    affected Windows Qt runtimes that path could stall both the UI and QImage
    export.  Pillow + the bundled Pretendard font produces a small cached RGBA
    badge; Qt only blits the finished pixels.

    This helper is deliberately defensive: arbitrary user text must never make
    the tactic renderer or image exporter fail.  It contains no Qt imports.
    """

    normalized = normalize_arrow_text(text)
    if not normalized:
        return b"", 0, 0

    size = max(8, min(_MAX_FONT_PX, int(font_px)))
    stroke = max(0, min(16, int(outline_width)))
    px = max(1, min(256, int(pad_x)))
    py = max(1, min(256, int(pad_y)))
    corner = max(0, min(256, int(radius)))
    fg = tuple(max(0, min(255, int(v))) for v in foreground[:4])
    bg = tuple(max(0, min(255, int(v))) for v in background[:4])
    if len(fg) != 4 or len(bg) != 4:
        return b"", 0, 0

    try:
        font = _label_font(size)
        bbox = font.getbbox(normalized)
        text_w = max(1, int(bbox[2] - bbox[0]))
        text_h = max(1, int(bbox[3] - bbox[1]))
        width = max(1, min(8192, text_w + px * 2))
        height = max(1, min(2048, text_h + py * 2))

        image = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        draw = ImageDraw.Draw(image)
        draw.rounded_rectangle(
            (0, 0, width - 1, height - 1),
            radius=min(corner, height // 2),
            fill=bg,
            outline=fg if stroke else None,
            width=stroke or 1,
        )
        draw.text(
            (px - bbox[0], py - bbox[1]),
            normalized,
            font=font,
            fill=fg,
            stroke_width=0,
        )
        return image.tobytes(), width, height
    except (OSError, TypeError, ValueError, MemoryError):
        # A caption is optional decoration.  Never let malformed text/font
        # state abort tactic preview or PNG export; the arrow itself remains.
        return b"", 0, 0
