from __future__ import annotations

from pathlib import Path

FONT_DIR = Path(__file__).resolve().parent / "resources" / "fonts"
BUNDLED_FONT_NAME = "PretendardVariable.ttf"


def bundled_font_path() -> Path:
    """Return the bundled UI/export font without importing Qt."""

    return FONT_DIR / BUNDLED_FONT_NAME
